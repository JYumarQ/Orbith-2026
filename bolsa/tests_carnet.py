"""Carnés cuyo 7º dígito (el siglo) no cuadra (23-11-2026).

    python manage.py test bolsa.tests_carnet
"""

from datetime import date

from django.contrib.contenttypes.models import ContentType
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from nomencladores.models import NMunicipio, NProvincia
from usuarios.models import CustomUser

from .carnet import leer_carnet, texto_edad_rara
from .models import Aspirante

HOY = date(2026, 11, 23)


class LecturaDelCarnetTests(SimpleTestCase):

    def test_los_que_cuadran_no_cambian(self):
        self.assertEqual(leer_carnet('85010112400', HOY).fecha_nacimiento, date(1985, 1, 1))
        self.assertEqual(leer_carnet('05031575412', HOY).fecha_nacimiento, date(2005, 3, 15))
        self.assertFalse(leer_carnet('05031575412', HOY).siglo_no_cuadra)

    def test_siglo_xxi_con_fecha_futura_toma_el_xx(self):
        lectura = leer_carnet('70012688098', HOY)
        self.assertEqual(lectura.fecha_nacimiento, date(1970, 1, 26))
        self.assertTrue(lectura.siglo_no_cuadra)
        self.assertEqual((lectura.digito_siglo, lectura.fecha_segun_digito), ('8', date(2070, 1, 26)))

    def test_el_9_siglo_xix_toma_el_xx(self):
        lectura = leer_carnet('85010191234', HOY)
        self.assertEqual(lectura.fecha_nacimiento, date(1985, 1, 1))
        self.assertTrue(lectura.siglo_no_cuadra)

    def test_fecha_que_no_existe_sigue_sin_fecha(self):
        self.assertIsNone(leer_carnet('85023112345', HOY).fecha_nacimiento)
        self.assertIsNone(leer_carnet('85023172345', HOY).fecha_nacimiento)
        self.assertIsNone(leer_carnet('', HOY).fecha_nacimiento)

    def test_edad_rara(self):
        self.assertEqual(texto_edad_rara(30), '')
        self.assertEqual(texto_edad_rara(18), '')
        self.assertEqual(texto_edad_rara(75), '')
        self.assertIn('17 años', texto_edad_rara(17))
        self.assertIn('76 años', texto_edad_rara(76))


class CarnetQueNoCuadraTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        provincia = NProvincia.objects.create(nombre='Camagüey')
        municipio = NMunicipio.objects.create(nombre='Florida', provincia=provincia)
        cls.persona = Aspirante.objects.create(
            nivel_educ='SA', nombre='Ana', papellido='Pérez', sapellido='Gil',
            doc_identidad='70012688098', estado='ACTIVO', sexo='F', raza='BL',
            provincia=provincia, municipio=municipio)
        cls.admin = CustomUser.objects.create_user(username='adm_carnet', password='x', es_admin=True)

    def setUp(self):
        self.client.force_login(self.admin)

    def _consultar(self, ci):
        return self.client.get(reverse('validar_datos_aspirante'),
                               {'doc_identidad': ci, 'aspirante_id': self.persona.pk}).json()

    def test_al_guardar_la_edad_sale_bien_y_el_carnet_no_se_toca(self):
        self.persona.refresh_from_db()
        self.assertEqual(self.persona.fecha_nacimiento, date(1970, 1, 26))
        self.assertEqual(self.persona.doc_identidad, '70012688098')
        self.assertGreater(self.persona.get_edad, 50)

    def test_el_formulario_avisa_en_rojo(self):
        datos = self._consultar('70012688098')
        self.assertEqual(datos['fecha_nacimiento'], '26/01/1970')
        self.assertIn('7º dígito del carné (8)', datos['aviso_siglo'])
        self.assertIn('26/01/2070', datos['aviso_siglo'])
        self.assertFalse(datos['siglo_comprobado'])
        self.assertEqual(self._consultar('85010112400')['aviso_siglo'], '')

    def test_edad_rara_en_el_formulario(self):
        hace_diez = date.today().replace(year=date.today().year - 10)
        ci = hace_diez.strftime('%y%m%d') + '70000'
        self.assertIn('10 años', self._consultar(ci)['aviso_edad_rara'])

    def test_asp_011_lo_lista_y_comprobado_lo_pone_en_gris(self):
        from subsanacion.contexto import ContextoAnalisis
        from subsanacion.models import Hallazgo
        from subsanacion.reglas import obtener_regla

        hallazgos = list(obtener_regla('ASP-011').ejecutar(ContextoAnalisis()))
        self.assertEqual([h.object_id for h in hallazgos], [str(self.persona.pk)])

        # Al guardar la persona ya se revisó (ASP-011 va en REGLAS_EXTRA): el aviso existe.
        aviso = Hallazgo.objects.get(
            codigo_regla='ASP-011', content_type=ContentType.objects.get_for_model(Aspirante),
            object_id=str(self.persona.pk), vigente=True)
        self.assertEqual(aviso.estado, Hallazgo.PENDIENTE)
        self.assertFalse(self.persona.aviso_siglo_carnet['comprobado'])

        # RRHH comprueba el carné físico y lo marca «Falso positivo».
        aviso.estado = Hallazgo.FALSO_POSITIVO
        aviso.save(update_fields=['estado'])

        datos = self._consultar('70012688098')
        self.assertTrue(datos['siglo_comprobado'])
        self.assertIn('Carné comprobado', datos['aviso_siglo'])
        self.assertTrue(self.persona.aviso_siglo_carnet['comprobado'])
        # Con otro carnet, lo comprobado ya no vale.
        self.assertFalse(self._consultar('70012687098')['siglo_comprobado'])

    def test_ficha_y_contrato_muestran_el_aviso(self):
        respuesta = self.client.get(reverse('updt_aspir', args=[self.persona.pk]))
        self.assertContains(respuesta, 'edad-siglo-no-cuadra')
        self.assertContains(respuesta, '7º dígito del carné (8)')

    def test_el_word_usa_la_misma_fecha(self):
        from contratos.views import ExportarContratoWordView

        self.assertEqual(ExportarContratoWordView()._extraer_fecha_nacimiento('70012688098'), '26/01/1970')
