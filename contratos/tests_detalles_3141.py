"""Detalles vistos al hacer los manuales (25-12-2026): avisos del formulario de
contratar, iconos de lo que descarga un Word y textos desfasados."""
from pathlib import Path

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from bolsa.models import Aspirante
from contratos.tests import _crear_departamento_con_cargo, _crear_provincia_municipio, _reg_militar
from nomencladores.models import NTipoContrato
from usuarios.models import CustomUser
from usuarios.permisos_especiales import PERMISOS

RAIZ = Path(__file__).resolve().parent.parent


def _leer(ruta):
    return (RAIZ / ruta).read_text(encoding='utf-8')


class AvisoDelFormularioDeContratarTests(TestCase):
    """El aviso nombra el campo como se ve en pantalla, no con su nombre interno."""

    @classmethod
    def setUpTestData(cls):
        cls.cargo = _crear_departamento_con_cargo()
        provincia, municipio = _crear_provincia_municipio()
        cls.tipo = NTipoContrato.objects.create(
            descripcion='Indeterminado', ocupa_plaza=True, requiere_motivo=False)
        cls.aspirante = Aspirante.objects.create(
            nivel_educ='SA', nombre='Nueva', papellido='P', sapellido='T', doc_identidad='80010112911',
            estado='ASPIRANTE', sexo='F', raza='BL', provincia=provincia, municipio=municipio)
        cls.admin = CustomUser.objects.create_user(username='admin_avisos_form', password='x', es_admin=True)

    def _aviso(self, **cambios):
        self.client.force_login(self.admin)
        datos = {
            'no_expediente': '00911', 'fecha_alta_entidad': '2026-10-01', 'fecha_alta': '2026-10-01',
            'cargo': self.cargo.pk, 'reg_militar': _reg_militar(), 'tipo_salario': 'FIJ',
            'unidad': self.cargo.departamento.unidad_organizativa_id,
            'departamento': self.cargo.departamento_id, 'tipo': self.tipo.pk, **cambios}
        respuesta = self.client.post(reverse('add_contrato', args=[self.aspirante.doc_identidad]), datos,
                                     HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        return ' '.join(str(v) for k, v in respuesta.json().items() if k != 'html_form')

    def test_registro_militar_con_el_nombre_de_la_pantalla(self):
        aviso = self._aviso(reg_militar='')
        self.assertIn('Registro Militar', aviso)
        self.assertNotIn('Servicio Militar', aviso)

    def test_otro_campo_sale_con_su_etiqueta(self):
        aviso = self._aviso(fecha_alta_entidad='')
        self.assertIn('F. Alta Ininterrumpida', aviso)
        self.assertNotIn('fecha_alta_entidad', aviso)


class TextosEIconosTests(SimpleTestCase):

    def test_el_permiso_del_historico_dice_que_el_motivo_es_opcional(self):
        texto = {codigo: explicacion for codigo, _, explicacion in PERMISOS}['editor_historico']
        self.assertIn('motivo opcional', texto)
        self.assertNotIn('obligatorio', texto)

    def test_lo_que_descarga_un_word_no_lleva_icono_de_pdf(self):
        for ruta in ('templates/pages/contrato/movimiento_nomina.html',
                     'templates/pages/contrato/partials/modal_baja.html',
                     'templates/pages/plantilla/gestor_plantilla.html'):
            with self.subTest(ruta):
                contenido = _leer(ruta)
                self.assertNotIn('fa-file-pdf', contenido)
                self.assertIn('fa-file-word', contenido)

    def test_nomina_lleva_tilde_en_la_lista_de_contratos(self):
        contenido = _leer('templates/pages/contrato/list_contrato.html')
        self.assertNotIn('Mov. Nomina', contenido)
        self.assertEqual(contenido.count('Enviar a Mov. Nómina'), 4)

    def test_los_datos_anteriores_se_recuperan_para_cada_persona(self):
        """El formulario se abre en una ventana sin recargar la página: una marca global
        hacía que solo se recuperaran los de la primera persona."""
        contenido = _leer('static/js/formulario_contrato.js')
        self.assertNotIn('window.datosRecuperados', contenido)
