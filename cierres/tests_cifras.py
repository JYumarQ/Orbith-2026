"""La fotografía de un cierre es pulsable (22-12-2026): cada cifra enseña quién había
detrás ese día, y la lista suma siempre lo que se pulsó."""

import io
from datetime import date

from django.urls import reverse

from bolsa.models import Aspirante
from contratos.models import CAlta
from nomencladores.models import NTipoContrato
from strorganizativa.models import CargoPlantilla

from . import cifras
from .tests import BaseCierres


class CifrasDeLaFotografiaTests(BaseCierres):

    def setUp(self):
        # Ana (Indeterminado) ya ocupa plaza en `cargo`; se añade un Determinado ahí y
        # una persona en un cargo fuera de la plantilla aprobada.
        self.determinado = NTipoContrato.objects.create(descripcion='Determinado', ocupa_plaza=False)
        self.fuera = CargoPlantilla.objects.create(
            ncargo=self.otro_ncargo, departamento=self.departamento, cant_aprobada=3,
            orden_informe=3, en_plantilla=False)
        self.luis = self._persona('85010112346', 'Luis')
        CAlta.objects.create(aspirante=self.luis, no_expediente='00101', tipo=self.determinado,
                             cargo=self.cargo, fecha_alta=date(2026, 1, 15))
        CAlta.objects.create(aspirante=self._persona('85010112347', 'Eva'), no_expediente='00102',
                             tipo=self.tipo_contrato, cargo=self.fuera, fecha_alta=date(2026, 1, 15))
        self.cierre = self.declarar()
        self.fila = self.cierre.cargos.get(cargo_id_original=self.cargo.pk)
        self.client.force_login(self.admin)

    def _persona(self, ci, nombre):
        return Aspirante.objects.create(
            nivel_educ='SA', nombre=nombre, papellido='Pérez', sapellido='Gómez', doc_identidad=ci,
            estado='ACTIVO', sexo='M', raza='BL', provincia=self.provincia, municipio=self.municipio)

    def _expedientes(self, cifra, cargo=None):
        return sorted(f['expediente'] for f in cifras.obtener(self.cierre, cifra, cargo).filas)

    def _get(self, usuario=None, nombre='cifra_cierre', **params):
        if usuario:
            self.client.force_login(usuario)
        return self.client.get(reverse(nombre, args=[self.cierre.pk]), params)

    def test_cada_cifra_de_un_cargo_ensena_a_los_suyos(self):
        pk = str(self.fila.pk)
        self.assertEqual(self._expedientes('cubiertas', pk), ['00100'])
        self.assertEqual(self._expedientes('determinados', pk), ['00101'])
        self.assertEqual(self._expedientes('adiestramiento', pk), [])
        self.assertEqual(self._expedientes('aprobadas', pk), ['00100', '00101'])
        self.assertIn('9 vacantes', cifras.obtener(self.cierre, 'aprobadas', pk).nota)

    def test_las_tarjetas_suman_lo_que_dicen_sin_los_cargos_fuera_de_plantilla(self):
        self.assertEqual(self._expedientes('cubiertas'), ['00100'])
        self.assertEqual(self._expedientes('trabajadores'), ['00100', '00101', '00102'])
        for cifra, total in (('aprobadas', self.cierre.total_plazas_aprobadas),
                             ('vacantes', self.cierre.plazas_vacantes)):
            filas = cifras.obtener(self.cierre, cifra).filas
            self.assertEqual(sum(f[cifra] for f in filas), total)
            self.assertEqual(len(filas), 2)

    def test_la_lista_es_la_de_aquel_dia_aunque_la_persona_se_borre(self):
        CAlta.objects.filter(aspirante=self.luis).delete()
        Aspirante.objects.filter(pk=self.luis.pk).delete()
        respuesta = self._get(cifra='determinados', cargo=self.fila.pk)
        self.assertContains(respuesta, 'Luis Pérez Gómez')
        self.assertNotContains(respuesta, 'abrirModalHistorico')   # ya no hay histórico que abrir

    def test_la_fotografia_marca_lo_pulsable_y_los_cargos_fuera_de_plantilla(self):
        respuesta = self.client.get(reverse('detalle_cierre', args=[self.cierre.pk]))
        url = reverse('cifra_cierre', args=[self.cierre.pk])
        self.assertContains(respuesta, f'{url}?cifra=trabajadores')
        self.assertContains(respuesta, f'{url}?cifra=cubiertas&cargo={self.fila.pk}')
        self.assertNotContains(respuesta, f'?cifra=adiestramiento&cargo={self.fila.pk}')   # es un 0
        self.assertNotContains(respuesta, '?cifra=vacantes&cargo=')                        # no abre nada
        self.assertContains(respuesta, 'Fuera de plantilla</span>')

    def test_permisos_y_peticiones_raras(self):
        self.assertEqual(self._get(self.moderador, cifra='trabajadores').status_code, 200)
        for nombre in ('cifra_cierre', 'cifra_cierre_excel'):
            self.assertEqual(self._get(self.ajeno, nombre, cifra='trabajadores').status_code, 404)
        otro = self.declarar(unidad=self.unidad, hoy=date(2026, 9, 22))
        self.client.force_login(self.admin)
        for params in ({'cifra': 'salario'}, {}, {'cifra': 'vacantes', 'cargo': self.fila.pk},
                       {'cifra': 'cubiertas', 'cargo': 'x'},
                       {'cifra': 'cubiertas', 'cargo': otro.cargos.first().pk}):   # de otro cierre
            self.assertEqual(self._get(**params).status_code, 404, params)

    def test_el_excel_lleva_la_misma_lista(self):
        import openpyxl
        respuesta = self._get(nombre='cifra_cierre_excel', cifra='trabajadores')
        self.assertEqual(respuesta.status_code, 200)
        hoja = openpyxl.load_workbook(io.BytesIO(respuesta.content))['Trabajadores']
        textos = [c for fila in hoja.iter_rows(values_only=True) for c in fila if c]
        for expediente in ('00100', '00101', '00102'):
            self.assertIn(expediente, textos)
        self.assertEqual(self._get(nombre='cifra_cierre_excel', cifra='vacantes').status_code, 200)
