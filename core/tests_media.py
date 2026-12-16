"""Orbith entrega los ficheros subidos, solo con sesión iniciada (16-12-2026, 3.11.1).

Con DEBUG=False (lo pide el INSTALAR desde la 3.10.1) nadie los entregaba y las fotos de
perfil y el logo dejaron de verse en el servidor.

    python manage.py test core.tests_media
"""

import shutil
import tempfile
from pathlib import Path

from django.test import TestCase, override_settings

from usuarios.models import CustomUser


class ServirMediaTests(TestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.carpeta = tempfile.mkdtemp()
        (Path(cls.carpeta) / 'img' / 'avatares').mkdir(parents=True)
        (Path(cls.carpeta) / 'img' / 'avatares' / 'foto.png').write_bytes(b'\x89PNG prueba')
        cls.ajustes = override_settings(MEDIA_ROOT=cls.carpeta, DEBUG=False)
        cls.ajustes.enable()

    @classmethod
    def tearDownClass(cls):
        cls.ajustes.disable()
        shutil.rmtree(cls.carpeta, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.usuario = CustomUser.objects.create_user(username='ve_fotos', password='x', es_observador=True)

    def test_con_sesion_se_ve_aunque_debug_este_apagado(self):
        self.client.force_login(self.usuario)
        respuesta = self.client.get('/media/img/avatares/foto.png')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(b''.join(respuesta.streaming_content), b'\x89PNG prueba')
        self.assertIn('private', respuesta['Cache-Control'])

    def test_sin_sesion_no(self):
        # El portero de Orbith manda a la pantalla de entrada antes de llegar a la foto.
        respuesta = self.client.get('/media/img/avatares/foto.png')
        self.assertIn(respuesta.status_code, (302, 404))
        self.assertNotIn(b'PNG prueba', b''.join(getattr(respuesta, 'streaming_content', [respuesta.content])))

    def test_no_se_sale_de_la_carpeta(self):
        self.client.force_login(self.usuario)
        self.assertIn(self.client.get('/media/../core/settings.py').status_code, (400, 404))
        self.assertEqual(self.client.get('/media/img/avatares/no_existe.png').status_code, 404)
