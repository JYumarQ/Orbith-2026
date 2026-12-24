"""Los siete Informes RRHH en el teléfono: cada cifra lleva a su lista y todo coincide con el PC."""

import re
from datetime import date, datetime, timedelta, timezone
from html import unescape

from django.urls import reverse

from cierres import servicios
from configuracion.models import Configuracion
from contratos.models import CAlta
from informes.models import PlanMensualRegistro
from movil.tests_descargas import BaseDescargas
from nomencladores.models import NCargo, NFamiliaCargo, NMotivoContrato, NTipoContrato, NTipoFamilia
from ranking.models import ActividadXP
from strorganizativa.models import UnidadOrganizativa

CLAVES = {
    'consolidado': ('informe_economia', 'exportar_consolidado_'),
    'trabajadores-ueb': ('informe_trabajadores_ueb', 'exportar_resumen_ueb_'),
    'puestos-clave': ('informe_puestos_clave', 'exportar_puestos_clave_'),
    'misiones': ('informe_misiones', 'exportar_misiones_'),
    'registro-diario': ('informe_registro_diario', 'exportar_registro_diario_'),
    'motivos': ('informe_motivos_contrato', 'exportar_motivos_'),
    'altas-bajas': ('informe_altas_bajas', 'exportar_altas_bajas_'),
}
CON_PERSONAS = {'misiones', 'motivos', 'altas-bajas'}
ENLACE = re.compile(r'<a [^>]*href="([^"]*/cifra/\?[^"]*)"[^>]*>(.*?)</a>', re.S)


class BaseInformes(BaseDescargas):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Configuracion.objects.create(nombre_empresa='Empresa Prueba', provincia_entidad=cls.provincia)
        NCargo.objects.filter(pk=cls.ncargo.pk).update(puesto_clave=True)
        cls.tipo_familia = NTipoFamilia.objects.create(nombre='Familia tipo')
        familia = NFamiliaCargo.objects.create(nombre='Linieros', tipo_familia=cls.tipo_familia)
        familia.cargos.add(cls.ncargo)
        cls.motivo = NMotivoContrato.objects.create(
            descripcion='Sustitución', tipo_contrato=cls.determinado)
        NTipoContrato.objects.filter(pk=cls.determinado.pk).update(requiere_motivo=True)
        CAlta.objects.filter(aspirante=cls.eventual).update(
            motivo=cls.motivo, duracion=10, fecha_alta=date.today() - timedelta(days=3))
        CAlta.objects.filter(aspirante=cls.de_a).update(
            mision=True, pais='Angola', mision_dias=30, mision_importe=1250)

    def enlaces(self, r):
        """`[(dirección, número que se ve)]` de cada cifra de la pantalla."""
        salida = []
        for direccion, dentro in ENLACE.findall(r.content.decode()):
            texto = re.sub(r'<svg.*?</svg>', '', dentro, flags=re.S)
            cifra = re.findall(r'<(?:b|span) data-n>([\d\xa0]+)', texto)
            self.assertTrue(cifra, dentro)
            salida.append((unescape(direccion), int(cifra[0].replace('\xa0', ''))))
        return salida


class InformesTest(BaseInformes):

    def test_menu_y_portada_para_los_tres_roles(self):
        for usuario in (self.admin, self.observador, self.moderador):
            self.entrar(usuario)
            r = self.ver('informes')
            self.assertContains(self.ver('inicio'), reverse('movil:informes'))
            for clave in CLAVES:
                self.assertContains(r, reverse('movil:informe', args=[clave]))
                self.ver('informe', clave)
            self.client.logout()
        self.assertFalse(ActividadXP.objects.exists())

    def test_cada_cifra_lleva_a_su_lista(self):
        for usuario in (self.admin, self.moderador):
            self.entrar(usuario)
            for clave in CLAVES:
                for extra in ({}, {'agrupar': 'desglosado'}) if clave == 'puestos-clave' else ({},):
                    enlaces = self.enlaces(self.ver('informe', clave, **extra))
                    self.assertTrue(enlaces, clave)
                    for direccion, numero in enlaces:
                        with self.subTest(usuario=usuario.username, direccion=direccion):
                            r = self.client.get(direccion)
                            self.assertEqual(r.status_code, 200)
                            total = r.context['total']
                            if r.context['tipo'] == 'cargos':
                                campo = 'vacantes' if 'columna=vac' in direccion else 'aprobadas'
                                total = sum(f[campo] for f in r.context['filas'])
                            self.assertEqual(total, numero)
            self.client.logout()

    def test_las_mismas_cifras_que_en_el_pc(self):
        self.entrar(self.admin)
        pc = {c: self.en_el_pc(self.admin, reverse(n)).context for c, (n, _e) in CLAVES.items()}
        aqui = {c: self.ver('informe', c).context for c in CLAVES}
        self.assertEqual(aqui['consolidado']['cifra'], pc['consolidado']['totales']['t_tot'])
        self.assertEqual(aqui['trabajadores-ueb']['cifra'], pc['trabajadores-ueb']['total_general'])
        self.assertEqual(aqui['puestos-clave']['cifra'], pc['puestos-clave']['stats']['cubierta'])
        self.assertEqual(aqui['misiones']['cifra'], pc['misiones']['total_misiones'])
        self.assertEqual(aqui['registro-diario']['cifra'], pc['registro-diario']['plan_real'])
        self.assertEqual(aqui['motivos']['cifra'], pc['motivos']['total_contratos'])
        self.assertEqual(aqui['altas-bajas']['cifra'], pc['altas-bajas']['saldo_texto'])

    def test_solo_las_unidades_de_la_cuenta(self):
        self.entrar(self.moderador)
        r = self.ver('informe', 'trabajadores-ueb', ueb=self.unidad_b.pk)
        self.assertNotContains(r, 'Unidad B')
        r = self.ver('informe_cifra', 'trabajadores-ueb', columna='total', unidad=self.unidad_b.pk)
        self.assertNotContains(r, 'Berta')
        self.elegir(self.unidad_a)
        nombres = {f['unidad'] for f in self.ver('informe_cifra', 'consolidado', columna='t_tot').context['filas']}
        self.assertEqual(nombres, {'Unidad A'})

    def test_cuenta_sin_unidades(self):
        from usuarios.models import CustomUser
        self.entrar(CustomUser.objects.create_user(username='sin_inf', password='x', es_moderador=True))
        self.assertContains(self.ver('informe', 'consolidado'), 'Tu cuenta no tiene unidades asignadas')

    def test_direcciones_escritas_a_mano(self):
        self.entrar(self.admin)
        self.ver('informe', 'otro', estado=404)
        self.ver('bajar_informe', 'consolidado', 'odt', estado=404)
        for clave in CLAVES:
            with self.subTest(clave):
                self.ver('informe', clave, tipo_familia='x', mes='99', anno='x', ueb='x', fuente='cierre', periodo='x')
                self.ver('informe_cifra', clave, columna='zzz', estado=404)

    def test_un_mes_cerrado(self):
        servicios.declarar_actualizada(self.unidad_a, self.admin, hoy=date(2026, 9, 22))
        UnidadOrganizativa.objects.update(created_at=datetime(2024, 1, 1, tzinfo=timezone.utc))
        self.entrar(self.admin)
        self.client.post(reverse('movil:mes'), {'mes': '2026-09'})
        for clave in CLAVES:
            r = self.ver('informe', clave)
            with self.subTest(clave):
                if clave == 'altas-bajas':
                    self.assertNotContains(r, 'Septiembre 2026')
                    continue
                self.assertContains(r, 'Septiembre 2026')
                self.assertContains(r, 'sin cierre de')
                self.assertMismoArchivo(
                    self.ver('bajar_informe', clave, 'excel'),
                    self.en_el_pc(self.admin, reverse(CLAVES[clave][1] + 'excel'), fuente='cierre', periodo='2026-09'))
                self.assertEqual(self.apuntadas().first().datos_despues['Período'], 'Cierre de Septiembre 2026')

    def test_persona_que_ya_no_esta_en_orbith_sale_sin_enlace(self):
        servicios.declarar_actualizada(self.unidad_a, self.admin, hoy=date(2026, 9, 22))
        ficha = reverse('movil:ficha', args=[self.hombre.pk])
        self.entrar(self.admin)
        self.client.post(reverse('movil:mes'), {'mes': '2026-09'})
        self.assertContains(self.ver('informe_cifra', 'consolidado', columna='t_tot'), ficha)
        CAlta.objects.filter(aspirante=self.hombre).delete()
        self.hombre.delete()
        r = self.ver('informe_cifra', 'consolidado', columna='t_tot')
        self.assertContains(r, 'Daniel')
        self.assertNotContains(r, ficha)

    def test_informe_vacio_lo_dice_y_no_se_descarga(self):
        self.entrar(self.admin)
        self.elegir(self.unidad_b)
        for clave in ('misiones', 'motivos'):
            r = self.ver('informe', clave)
            self.assertContains(r, 'class="vacio"')
            self.assertNotContains(r, 'id="hoja-bajar"')


class DescargasDeInformesTest(BaseInformes):

    def test_los_tres_formatos_iguales_que_en_el_pc(self):
        self.entrar(self.observador)
        for clave, (_n, exportar) in CLAVES.items():
            for formato in ('pdf', 'word', 'excel'):
                with self.subTest(clave=clave, formato=formato):
                    self.assertMismoArchivo(self.ver('bajar_informe', clave, formato),
                                            self.en_el_pc(self.observador, reverse(exportar + formato)))
        self.assertEqual(self.apuntadas().count(), 21)

    def test_con_una_unidad_y_sus_filtros(self):
        self.entrar(self.moderador)
        self.elegir(self.unidad_a)
        filtros = {'tipo_familia': self.tipo_familia.pk, 'agrupar': 'desglosado'}
        r = self.ver('informe', 'puestos-clave', **filtros)
        enlace = re.search(r'href="([^"]*descargar/informe/puestos-clave/excel/[^"]*)"', r.content.decode()).group(1)
        self.assertMismoArchivo(self.client.get(unescape(enlace)), self.en_el_pc(
            self.moderador, reverse('exportar_puestos_clave_excel'), ueb=self.unidad_a.pk, **filtros))
        self.assertEqual(self.apuntadas().get().datos_despues['Unidades'], 'Unidad A')

    def test_aviso_solo_en_los_que_llevan_personas(self):
        self.entrar(self.admin)
        self.assertTrue(CON_PERSONAS)
        for clave in CLAVES:
            comprobar = self.assertContains if clave in CON_PERSONAS else self.assertNotContains
            comprobar(self.ver('informe', clave), 'Lleva datos personales')


class CadaInformeTest(BaseInformes):

    def test_puestos_clave_por_familia_y_por_unidad(self):
        self.entrar(self.admin)
        def botones(r):
            return [o['texto'] for o in r.context['opciones'][0]]

        r = self.ver('informe', 'puestos-clave')
        self.assertEqual(botones(r), ['Lista de cargos', 'Por familias'])
        NTipoFamilia.objects.create(nombre='Otro tipo')
        self.assertEqual(botones(self.ver('informe', 'puestos-clave')),
                         ['Lista de cargos', 'Por familias: Familia tipo', 'Por familias: Otro tipo'])
        self.assertContains(self.ver('informe', 'puestos-clave', tipo_familia=self.tipo_familia.pk), 'Linieros')
        r = self.ver('informe', 'puestos-clave', agrupar='desglosado')
        self.assertContains(r, 'Brigada P1')

    def test_registro_diario_ensena_el_plan_y_no_lo_cambia(self):
        hoy = date.today()
        PlanMensualRegistro.objects.create(mes=hoy.month, anno=hoy.year, ueb_id='', familia_id='', valor=77)
        self.entrar(self.admin)
        r = self.ver('informe', 'registro-diario')
        self.assertContains(r, '77')
        self.assertNotContains(r, '<input type="number"')
        self.assertEqual(self.client.post(reverse('movil:informe', args=['registro-diario'])).status_code, 405)
        self.assertEqual(PlanMensualRegistro.objects.get().valor, 77)

    def test_misiones_con_dias_e_importe(self):
        self.entrar(self.admin)
        self.assertContains(self.ver('informe', 'misiones'), '1250.00')
        r = self.ver('informe_cifra', 'misiones', columna='total')
        for texto in ('Ana', 'Angola', '30 días', '1250.00'):
            self.assertContains(r, texto)
        CAlta.objects.filter(aspirante=self.de_a).update(mision_dias=None, mision_importe=None)
        self.assertContains(self.ver('informe_cifra', 'misiones', columna='total'), 'Sin días ni importe')

    def test_motivos_con_su_vencimiento(self):
        self.entrar(self.admin)
        self.assertContains(self.ver('informe', 'motivos'), 'Sustitución')
        vence = (date.today() + timedelta(days=7)).strftime('%d/%m/%Y')
        self.assertContains(self.ver('informe_cifra', 'motivos', columna='critico'), 'Vence el %s' % vence)

    def test_altas_y_bajas_abre_en_el_mes_anterior(self):
        self.entrar(self.admin)
        hoy = date.today()
        anterior = date(hoy.year, hoy.month, 1) - timedelta(days=1)
        r = self.ver('informe', 'altas-bajas')
        self.assertEqual((r.context['anno'], r.context['mes']), (anterior.year, anterior.month))
        r = self.ver('informe', 'altas-bajas', anno=2024, mes=3)
        self.assertContains(r, 'Marzo 2024')
        self.assertMismoArchivo(self.ver('bajar_informe', 'altas-bajas', 'excel', anno=2024, mes=3),
                                self.en_el_pc(self.admin, reverse('exportar_altas_bajas_excel'), anno=2024, mes=3))
        self.assertEqual(self.apuntadas().get().datos_despues['Período'], 'Marzo 2024')

    def test_el_grafico_cuenta_lo_mismo_que_el_informe(self):
        for usuario, unidades in ((self.admin, ()), (self.moderador, ()), (self.admin, (self.principal,))):
            self.entrar(usuario)
            self.elegir(*unidades)
            for m in self.ver('informe', 'altas-bajas').context['meses_grafico']:
                r = self.ver('informe', 'altas-bajas', anno=m['anno'], mes=m['mes'])
                self.assertEqual((m['altas'], m['bajas']), (r.context['altas'], r.context['bajas']))
            self.client.logout()
