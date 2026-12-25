"""Ventanas del Gestor de Plantilla (25-12-2026): los errores se explican, y un Orden de
Prioridad ocupado avisa sin bloquear para poder intercalar."""
from datetime import date
from pathlib import Path

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from bolsa.models import Aspirante
from contratos.models import CAlta
from contratos.tests import _crear_provincia_municipio
from nomencladores.models import NCargo, NGrupoEscala, NTipoContrato, NTipoUnidadOrganizativa
from usuarios.models import CustomUser

from .models import CargoPlantilla, Departamento, UnidadOrganizativa

RAIZ = Path(__file__).resolve().parent.parent


class ErroresQueSeExplicanTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.admin = CustomUser.objects.create_user(username='admin_ventanas', password='x', es_admin=True)
        cls.ueb = NTipoUnidadOrganizativa.objects.create(descripcion='UEB')
        cls.florida = UnidadOrganizativa.objects.create(
            descripcion='Florida', tipo=cls.ueb, grupo_nomina=7, orden_informe=1)
        cls.nuevitas = UnidadOrganizativa.objects.create(
            descripcion='Nuevitas', tipo=cls.ueb, grupo_nomina=8, orden_informe=2)
        cls.depto = Departamento.objects.create(
            descripcion='Dirección', unidad_organizativa=cls.florida, orden_informe=1)
        grupo = NGrupoEscala.objects.create(nivel='X')
        cls.tecnico, cls.chofer = (
            NCargo.objects.create(descripcion=d, cat_ocupacional='TEC', grupo_escala=grupo, salario_basico=100)
            for d in ('Técnico', 'Chofer'))
        cls.cargo = CargoPlantilla.objects.create(
            ncargo=cls.tecnico, departamento=cls.depto, cant_aprobada=2, orden_informe=1)
        cls.otro = CargoPlantilla.objects.create(
            ncargo=cls.chofer, departamento=cls.depto, cant_aprobada=1, orden_informe=2)
        provincia, municipio = _crear_provincia_municipio()
        persona = Aspirante.objects.create(
            nivel_educ='SA', nombre='Eva', papellido='P', sapellido='T', doc_identidad='80010112911',
            estado='ACTIVO', sexo='F', raza='BL', provincia=provincia, municipio=municipio)
        CAlta.objects.create(
            aspirante=persona, no_expediente='00911', cargo=cls.cargo, fecha_alta=date(2026, 1, 1),
            tipo=NTipoContrato.objects.create(descripcion='Indeterminado', ocupa_plaza=True, requiere_motivo=False))

    def setUp(self):
        self.client.force_login(self.admin)

    def _enviar(self, url, datos):
        return self.client.post(url, datos, HTTP_HX_REQUEST='true')

    def _unidad(self, **cambios):
        return {'tipo': self.ueb.pk, 'descripcion': 'Sibanicú', 'grupo_nomina': 9, 'orden_informe': 3, **cambios}

    def _cargo(self, **cambios):
        return {'ncargo': self.tecnico.pk, 'departamento': self.depto.pk, 'unidad': self.florida.pk,
                'cant_aprobada': 2, 'orden_informe': 1, 'en_plantilla': 'on', **cambios}

    def test_crear_unidad_con_grupo_de_nomina_repetido(self):
        respuesta = self._enviar(reverse('add_uniorg'), self._unidad(grupo_nomina=7))
        self.assertContains(respuesta, 'El grupo de nómina 7 ya lo tiene')

    def test_editar_unidad_con_grupo_de_nomina_repetido(self):
        respuesta = self._enviar(reverse('updt_uniorg', args=[self.nuevitas.pk]), self._unidad(
            descripcion='Nuevitas', grupo_nomina=7, orden_informe=2))
        self.assertContains(respuesta, 'El grupo de nómina 7 ya lo tiene')

    def test_crear_unidad_sin_descripcion_dice_cual_falta(self):
        respuesta = self._enviar(reverse('add_uniorg'), self._unidad(descripcion=''))
        self.assertContains(respuesta, 'class="text-danger small mt-1 fw-bold"')

    def test_editar_cargo_con_menos_plazas_que_las_cubiertas(self):
        respuesta = self._enviar(reverse('updt_cargo', args=[self.cargo.pk]), self._cargo(cant_aprobada=0))
        self.assertContains(respuesta, 'no puede aprobar menos de 1')

    def test_editar_cargo_repetido_en_el_departamento(self):
        respuesta = self._enviar(reverse('updt_cargo', args=[self.otro.pk]), self._cargo(orden_informe=2))
        self.assertContains(respuesta, 'ya existe dentro de la plantilla aprobada en el departamento')


class TextosDeLasVentanasTests(SimpleTestCase):

    def _leer(self, ruta):
        return (RAIZ / ruta).read_text(encoding='utf-8')

    def test_el_orden_ocupado_avisa_sin_bloquear(self):
        """`is-invalid` bloquea Guardar, y la pregunta de intercalar sale al guardar."""
        codigo = self._leer('templates/pages/plantilla/partials/campo_orden_prioridad.html')
        ocupado = codigo.split("estado === 'ocupado'")[1].split('} else if')[0]
        self.assertNotIn('is-invalid', ocupado)
        self.assertIn('Al guardar', ocupado)
        self.assertIn("classList.add('is-invalid')", codigo.split("estado === 'invalido'")[1])

    def test_el_color_no_se_queda_en_la_lista_oculta(self):
        codigo = self._leer('static/js/validacion_visual.js')
        self.assertIn('$campo.add($objetivo).removeClass(CLASES_COLOR)', codigo)

    def test_el_historial_de_cierres_menciona_las_correcciones(self):
        html = ' '.join(self._leer('templates/pages/cierres/partials/historial.html').split())
        self.assertIn('Los cambios posteriores no la modifican, salvo las correcciones del histórico de un '
                      'trabajador, que quedan anotadas en el cierre.', html)
