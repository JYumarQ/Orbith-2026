"""Detalles del Dashboard corregidos el 25-12-2026 (3.14.1): orden de las unidades en las
ventanas, tarjetas del Observador, contador del DPS y la × del filtro de unidades."""
from io import BytesIO
from pathlib import Path

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from openpyxl import load_workbook

from nomencladores.models import NCargo, NGrupoEscala, NTipoUnidadOrganizativa
from strorganizativa.models import CargoPlantilla, Departamento, UnidadOrganizativa
from usuarios.models import CustomUser

from .tests import DashboardInteractivaTests

RAIZ = Path(__file__).resolve().parent.parent
#: Cada principal seguida de sus subunidades, aunque los números de orden se repitan.
ORDEN = ['Dirección General', 'Informática', 'Organización', 'UEB Nuevitas', 'Taller', 'Almacén']
#: Las principales no tienen departamentos propios.
CON_DEPARTAMENTOS = ['Informática', 'Organización', 'Taller', 'Almacén']


class OrdenDeLasUnidadesTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        principal = NTipoUnidadOrganizativa.objects.create(descripcion='Principal', es_principal=True)
        sub = NTipoUnidadOrganizativa.objects.create(descripcion='Subunidad', es_subunidad=True)
        cargo = NCargo.objects.create(
            descripcion='Técnico', cat_ocupacional='TEC', salario_basico=100,
            grupo_escala=NGrupoEscala.objects.create(nivel='X'))

        def unidad(nombre, orden, padre=None):
            nueva = UnidadOrganizativa.objects.create(
                descripcion=nombre, tipo=sub if padre else principal, padre=padre,
                grupo_nomina=orden, orden_informe=orden)
            if padre:
                depto = Departamento.objects.create(
                    descripcion='Depto ' + nombre, unidad_organizativa=nueva, orden_informe=1)
                CargoPlantilla.objects.create(ncargo=cargo, departamento=depto, cant_aprobada=1, orden_informe=1)
            return nueva
        # Se crean desordenadas a propósito.
        nuevitas = unidad('UEB Nuevitas', 2)
        general = unidad('Dirección General', 1)
        unidad('Almacén', 2, nuevitas)
        unidad('Organización', 2, general)
        unidad('Taller', 1, nuevitas)
        unidad('Informática', 1, general)
        cls.admin = CustomUser.objects.create_user(username='admin_orden', password='x', es_admin=True)

    def setUp(self):
        self.client.force_login(self.admin)

    def _filas(self, clave):
        respuesta = self.client.get(reverse('dashboard_ventana', args=[clave]))
        return respuesta.context['tablas'][0]['tabla'].filas

    def test_ventana_unidades(self):
        self.assertEqual([f['nombre'] for f in self._filas('unidades')], ORDEN)

    def test_ventana_departamentos(self):
        self.assertEqual([f['unidad'] for f in self._filas('departamentos')], CON_DEPARTAMENTOS)

    def test_ventana_plazas(self):
        respuesta = self.client.get(reverse('dashboard_plazas'), {'vista': 'todas'})
        self.assertEqual([c.departamento.unidad_organizativa.descripcion for c in respuesta.context['cargos']],
                         CON_DEPARTAMENTOS)

    def test_el_excel_sale_en_el_mismo_orden(self):
        for clave, hoja in (('unidades', 'Unidades'), ('departamentos', 'Departamentos'), ('plazas', 'Plazas')):
            respuesta = self.client.get(reverse('dashboard_ventana_excel', args=[clave]), {'vista': 'todas'})
            datos = load_workbook(BytesIO(respuesta.content))[hoja]
            columna = [datos.cell(row=f, column=1).value for f in range(1, datos.max_row + 1)]
            self.assertEqual([v for v in columna if v in ORDEN],
                             ORDEN if clave == 'unidades' else CON_DEPARTAMENTOS, clave)


class ContadorDelDpsTests(DashboardInteractivaTests):

    def test_la_fila_total_no_se_cuenta(self):
        respuesta = self.client.get(reverse('dashboard_ventana', args=['dps']), {'campo': 'raza'})
        filas = respuesta.context['tablas'][0]['tabla'].filas
        self.assertTrue(filas[-1]['es_total'])
        self.assertEqual(respuesta.context['tablas'][0]['total'], len(filas) - 1)


class TarjetasDelObservadorTests(TestCase):

    def _dashboard(self, **rol):
        self.client.force_login(CustomUser.objects.create_user(
            username='cuenta_tarjetas', password='x', todas_las_unidades=True, **rol))
        return self.client.get(reverse('dashboard'))

    def test_el_observador_no_ve_recordatorios_ni_advertencias(self):
        respuesta = self._dashboard(es_observador=True)
        self.assertContains(respuesta, 'tab-cumple-cercanos')
        for marca in ('id="recordatorios-lista"', 'id="advertencias-lista"', 'id="recordatorios-ver-mas"'):
            self.assertNotContains(respuesta, marca)

    def test_el_administrador_las_sigue_viendo(self):
        respuesta = self._dashboard(es_admin=True)
        for marca in ('id="recordatorios-lista"', 'id="advertencias-lista"', 'id="recordatorios-ver-mas"'):
            self.assertContains(respuesta, marca)


class QuitarUnidadDelFiltroTests(SimpleTestCase):

    def test_la_x_abre_la_lista_antes_de_desmarcar(self):
        """La pantalla se recarga al cerrar la lista: con ella cerrada, la × no avisaba."""
        codigo = (RAIZ / 'static/js/selector_unidades.js').read_text(encoding='utf-8')
        manejador = codigo.split("quitar.addEventListener('click'")[1].split('});')[0]
        self.assertIn("if (!raiz.classList.contains('open')) abrir();", manejador)
        self.assertLess(manejador.index('abrir();'), manejador.index('selected = false'))
