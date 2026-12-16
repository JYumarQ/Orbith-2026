"""Mantenimiento con aviso de 5 minutos (16-12-2026, versión 3.12.0).

    python manage.py test usuarios.tests_mantenimiento
"""

from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from configuracion.models import Configuracion
from usuarios import mantenimiento
from usuarios.models import CustomUser


class MantenimientoAvisadoTests(TestCase):

    def setUp(self):
        self.config = Configuracion.objects.create(nombre_empresa='Empresa de prueba')
        self.admin = CustomUser.objects.create_user(username='admin_m', password='ClaveSegura123', es_admin=True)
        self.normal = CustomUser.objects.create_user(username='mod_m', password='ClaveSegura123', es_moderador=True)

    def _hora_pasada(self):
        Configuracion.objects.filter(pk=self.config.pk).update(
            mantenimiento_desde=timezone.now() - timedelta(seconds=1))

    def test_avisar_deja_trabajar_y_manda_la_cuenta_atras(self):
        mantenimiento.avisar()
        self.client.force_login(self.normal)
        respuesta = self.client.get(reverse('list_aspir'))
        self.assertEqual(respuesta.status_code, 200)
        segundos, hora = respuesta[mantenimiento.CABECERA].split(';')
        self.assertTrue(290 <= int(segundos) <= 300)
        self.assertRegex(hora, r'^\d\d:\d\d$')
        # La ventana sale al cargar la página, con los mismos datos.
        self.assertContains(respuesta, 'id="orbithAvisoMantenimiento"')
        self.assertContains(respuesta, 'data-hora="%s"' % hora)

    def test_sin_aviso_la_cabecera_dice_ninguno(self):
        self.client.force_login(self.normal)
        respuesta = self.client.get(reverse('list_aspir'))
        self.assertEqual(respuesta[mantenimiento.CABECERA], 'ninguno')
        self.assertNotContains(respuesta, 'data-segundos=')

    def test_a_la_hora_entra_en_mantenimiento_y_saca_al_usuario(self):
        self.client.force_login(self.normal)
        mantenimiento.avisar()
        self._hora_pasada()
        respuesta = self.client.get(reverse('list_aspir'))
        self.assertRedirects(respuesta, reverse('login'), fetch_redirect_response=False)
        self.config.refresh_from_db()
        self.assertTrue(self.config.modo_mantenimiento)
        self.assertIsNone(self.config.mantenimiento_desde)

    def test_el_administrador_no_sale(self):
        self.client.force_login(self.admin)
        mantenimiento.avisar()
        self._hora_pasada()
        respuesta = self.client.get(reverse('list_usuarios'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta[mantenimiento.CABECERA], 'ninguno')

    def test_pasada_la_hora_no_se_puede_entrar(self):
        mantenimiento.avisar()
        self._hora_pasada()
        # Por el formulario de entrada de verdad (client.login se lo salta).
        r = self.client.post(reverse('login'), {'username': 'mod_m', 'password': 'ClaveSegura123'})
        self.assertFalse(r.wsgi_request.user.is_authenticated)
        r = self.client.post(reverse('login'), {'username': 'admin_m', 'password': 'ClaveSegura123'})
        self.assertTrue(r.wsgi_request.user.is_authenticated)

    def test_durante_el_aviso_si_se_puede_entrar(self):
        mantenimiento.avisar()
        r = self.client.post(reverse('login'), {'username': 'mod_m', 'password': 'ClaveSegura123'})
        self.assertTrue(r.wsgi_request.user.is_authenticated)

    def test_botones_del_administrador(self):
        self.client.force_login(self.admin)
        r = self.client.post(reverse('activar_mantenimiento'))
        self.assertTrue(r.json()['exito'])
        self.config.refresh_from_db()
        self.assertFalse(self.config.modo_mantenimiento)
        self.assertIsNotNone(self.config.mantenimiento_desde)

        self.client.post(reverse('cancelar_aviso_mantenimiento'))
        self.config.refresh_from_db()
        self.assertIsNone(self.config.mantenimiento_desde)

        self.client.post(reverse('activar_mantenimiento'), {'cuando': 'ahora'})
        self.config.refresh_from_db()
        self.assertTrue(self.config.modo_mantenimiento)

        self.client.post(reverse('desactivar_mantenimiento'))
        self.config.refresh_from_db()
        self.assertFalse(self.config.modo_mantenimiento)
        self.assertIsNone(self.config.mantenimiento_desde)

    def test_un_usuario_normal_no_puede_avisar_ni_cancelar(self):
        self.client.force_login(self.normal)
        self.client.post(reverse('activar_mantenimiento'))
        mantenimiento.avisar()
        self.client.post(reverse('cancelar_aviso_mantenimiento'))
        self.config.refresh_from_db()
        self.assertIsNotNone(self.config.mantenimiento_desde)
