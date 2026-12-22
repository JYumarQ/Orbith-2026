"""Resumen de la plantilla y cifras pulsables de los Anexos 17 y 17.1 (22-12-2026).

Lo que se vigila: que la lista detrás de una cifra sume SIEMPRE esa cifra, que lo de
fuera de plantilla no se cuele en las cifras oficiales y que cada rol vea lo suyo."""

import io
from datetime import date, datetime, timezone

from django.urls import reverse

from bolsa.models import Aspirante
from cierres.tests import BaseCierres
from contratos.models import CAlta
from nomencladores.models import NTipoContrato
from strorganizativa.models import CargoPlantilla, Departamento, UnidadOrganizativa
from usuarios.models import CustomUser


class BaseResumen(BaseCierres):
    """UEB Central: Especialista B (TEC, 10 plazas, Ana la ocupa y Luis es Determinado),
    Operario (OPE, 4 vacías) y, fuera de plantilla, 3 plazas con Eva."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        determinado = NTipoContrato.objects.create(descripcion='Determinado', ocupa_plaza=False)
        cls.fuera = CargoPlantilla.objects.create(
            ncargo=cls.otro_ncargo, departamento=cls.departamento, cant_aprobada=3,
            orden_informe=3, en_plantilla=False)
        for ci, nombre, exp, tipo, cargo in (
                ('85010112346', 'Luis', '00101', determinado, cls.cargo),
                ('85010112347', 'Eva', '00102', cls.tipo_contrato, cls.fuera)):
            persona = Aspirante.objects.create(
                nivel_educ='SA', nombre=nombre, papellido='Pérez', sapellido='Gómez', doc_identidad=ci,
                estado='ACTIVO', sexo='M', raza='BL', provincia=cls.provincia, municipio=cls.municipio)
            CAlta.objects.create(aspirante=persona, no_expediente=exp, tipo=tipo, cargo=cargo,
                                 fecha_alta=date(2026, 1, 15))
        cls.observador = CustomUser.objects.create_user(username='obs_resumen', password='x', es_observador=True)

    def setUp(self):
        self.client.force_login(self.admin)

    def ver(self, nombre, **params):
        return self.client.get(reverse('informes_anexo:%s' % nombre), params)

    def expedientes(self, respuesta):
        return sorted(f['expediente'] for f in respuesta.context['filas'])


class ResumenTests(BaseResumen):

    def test_las_cifras_y_lo_de_fuera_aparte(self):
        contexto = self.ver('resumen').context
        total = contexto['total']
        self.assertEqual((total.aprobadas, total.cubiertas, total.vacantes, total.ocupacion), (14, 1, 13, 7.1))
        self.assertEqual((contexto['total_fuera'].aprobadas, contexto['total_fuera'].personas), (3, 1))
        categorias = {c['clave']: (c['fila'].aprobadas, c['porcentaje']) for c in contexto['categorias']}
        self.assertEqual((categorias['tecnicos'], categorias['obreros']), ((10, 71.4), (4, 28.6)))
        self.assertEqual([(g['grupo'], g['total']) for g in contexto['grupos']], [('IV', 14)])

    def test_cada_cifra_ensena_lo_que_suma(self):
        for params, suma in (({}, 14), ({'cat': 'obreros'}, 4), ({'grupo': 'IV'}, 14),
                             ({'ambito': 'u%s' % self.unidad.pk}, 14), ({'fuera': '1'}, 3),
                             ({'ambito': 'u%s' % self.otra_unidad.pk}, 0)):
            self.assertEqual(self.ver('resumen_cifra', **params).context['totales'][0], suma, params)
        self.assertEqual(self.ver('resumen_cifra', columna='vacantes').context['totales'][2], 13)
        # «Cubiertas» son las personas que ocupan plaza: ni el Determinado ni la de fuera.
        self.assertEqual(self.expedientes(self.ver('resumen_cifra', columna='cubiertas')), ['00100'])
        self.assertEqual(self.expedientes(self.ver('resumen_cifra', columna='personas', fuera='1')), ['00102'])
        # Un cargo, toda su gente.
        gente = self.ver('resumen_cifra', cargo=self.cargo.pk)
        self.assertEqual(self.expedientes(gente), ['00100', '00101'])
        self.assertIn('no ocupan plaza', gente.context['nota'])

    def test_un_mes_cerrado_no_cambia_con_los_datos_de_hoy(self):
        self.declarar()
        CAlta.objects.filter(aspirante=self.aspirante).delete()
        mes = {'fuente': 'cierre', 'periodo': '2026-08'}
        self.assertEqual(self.ver('resumen').context['total'].cubiertas, 0)
        # Una unidad con plazas, que ya existía y no cerró ese mes, se avisa.
        UnidadOrganizativa.objects.filter(pk=self.otra_unidad.pk).update(
            created_at=datetime(2026, 1, 1, tzinfo=timezone.utc))
        CargoPlantilla.objects.create(ncargo=self.ncargo, cant_aprobada=2, orden_informe=1, departamento=(
            Departamento.objects.create(descripcion='Ventas', unidad_organizativa=self.otra_unidad, orden_informe=1)))
        contexto = self.ver('resumen', **mes).context
        self.assertEqual(contexto['total'].cubiertas, 1)
        self.assertEqual(self.expedientes(self.ver('resumen_cifra', columna='cubiertas', **mes)), ['00100'])
        self.assertIn('UEB Norte', contexto['unidades_sin_cierre'])

    def test_quien_entra_y_que_ve(self):
        rutas = ('resumen', 'resumen_cifra', 'resumen_excel')
        for ruta in rutas:
            self.client.force_login(self.observador)
            self.assertEqual(self.ver(ruta).status_code, 200, ruta)
            self.client.force_login(self.moderador)
            self.assertEqual(self.ver(ruta).status_code, 403, ruta)
            self.client.logout()
            self.assertEqual(self.ver(ruta).status_code, 302, ruta)
        # El Observador con una unidad asignada ve solo esa, también en las listas.
        self.observador.unidades.add(self.otra_unidad)
        self.client.force_login(self.observador)
        self.assertEqual(self.ver('resumen').context['total'].aprobadas, 0)
        self.assertEqual(self.ver('resumen_cifra', cargo=self.cargo.pk).status_code, 404)

    def test_el_menu_ya_no_dice_proximamente(self):
        self.assertContains(self.ver('resumen'), reverse('informes_anexo:resumen'))
        self.assertNotContains(self.ver('resumen'), 'Próximamente</span>')
        self.client.force_login(self.moderador)
        self.assertNotContains(self.ver('anexo17_1'), 'href="%s"' % reverse('informes_anexo:resumen'))

    def test_excel_y_peticiones_raras(self):
        import openpyxl
        libro = openpyxl.load_workbook(io.BytesIO(self.ver('resumen_excel').content))
        self.assertEqual(libro.sheetnames, ['Portada', 'Por unidad', 'Por categoría', 'Por grupo de escala',
                                            'Fuera de plantilla'])
        fila = next(f for f in libro['Por unidad'].iter_rows(values_only=True) if f[0] == 'Total')
        self.assertEqual(fila[:5], ('Total', 14, 1, 13, 7.1))
        self.assertEqual(self.ver('resumen_cifra', columna='cubiertas', excel='1').status_code, 200)
        for params in ({'columna': 'salario'}, {'cat': 'x'}, {'cargo': 'x'}, {'cargo': '999999'}):
            self.assertEqual(self.ver('resumen_cifra', **params).status_code, 404, params)


class CifrasDeLosAnexosTests(BaseResumen):

    def test_la_lista_suma_la_casilla(self):
        for params, suma in (({'cat': 'tecnicos'}, 10), ({}, 14), ({'raiz': self.unidad.pk}, 14),
                             ({'depto': self.departamento.pk, 'cat': 'obreros'}, 4), ({'fuera': '1'}, 3),
                             ({'raiz': self.otra_unidad.pk}, 0),
                             # Con el filtro del Anexo 17 puesto, la tarjeta cuenta lo filtrado.
                             ({'categoria': 'OPE'}, 4)):
            self.assertEqual(self.ver('cifra_anexo', **params).context['totales'][0], suma, params)
        self.assertEqual(self.expedientes(self.ver('cifra_anexo', cargo=self.cargo.pk)), ['00100', '00101'])
        self.assertIn('fuera de la plantilla', self.ver('cifra_anexo', cargo=self.fuera.pk).context['nota'])
        self.assertEqual(self.ver('cifra_anexo', cat='x').status_code, 404)
        self.assertEqual(self.ver('cifra_anexo', cat='tecnicos', excel='1').status_code, 200)

    def test_el_moderador_solo_lo_de_sus_unidades(self):
        self.client.force_login(self.moderador)
        self.assertEqual(self.ver('cifra_anexo').context['totales'][0], 14)
        self.client.force_login(self.ajeno)
        self.assertEqual(self.ver('cifra_anexo', raiz=self.unidad.pk).context['totales'][0], 0)
        self.assertEqual(self.ver('cifra_anexo', cargo=self.cargo.pk).status_code, 404)

    def test_las_tablas_llevan_sus_cifras_pulsables(self):
        panel = self.client.get(reverse('informes_anexo:anexo17_1_panel_unidad', args=[self.unidad.pk]))
        self.assertContains(panel, 'data-p-depto="%s"' % self.departamento.pk)
        self.assertContains(panel, 'data-p-fuera="1"')
        panel = self.client.get(reverse('informes_anexo:anexo17_panel_unidad', args=[self.unidad.pk]))
        self.assertContains(panel, 'data-p-cargo="%s"' % self.cargo.pk)
        panel = self.client.get(reverse('informes_anexo:anexo17_2_panel_unidad', args=[self.unidad.pk]))
        self.assertContains(panel, reverse('historico_trabajador', args=[self.aspirante.pk]))
