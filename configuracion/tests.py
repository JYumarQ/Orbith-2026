from django.contrib.admin.sites import AdminSite
from django.test import RequestFactory, TestCase

from usuarios.models import CustomUser

from .models import Configuracion


class AuditoriaAdminTests(TestCase):
    """Editar la Configuración desde el Admin de Django ahora deja rastro en
    `auditoria.EventoAuditoria`, gracias a `AuditoriaAdminMixin` (compartido con el
    resto de apps, ver `contratos.tests.AuditoriaAdminTests` para el caso original
    que motivó esto). No se prueba "eliminar": es un singleton sin permiso de
    borrado en la práctica (solo existe una fila y el negocio no la borra)."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = CustomUser.objects.create_user(
            username='admin_configuracion', password='x', es_admin=True)

    def test_editar_la_configuracion_desde_el_admin_queda_auditado(self):
        from auditoria.models import EventoAuditoria
        from configuracion.admin import ConfiguracionAdmin

        config = Configuracion.objects.create(nombre_empresa='Empresa de prueba')

        admin_instance = ConfiguracionAdmin(Configuracion, AdminSite())
        request = RequestFactory().get('/')
        request.user = self.admin
        config.nombre_empresa = 'Empresa Renombrada'
        admin_instance.save_model(request, config, form=None, change=True)

        evento = EventoAuditoria.objects.filter(
            object_id=str(config.pk), accion='UPD').latest('fecha')
        self.assertEqual(evento.usuario_id, self.admin.pk)
        self.assertEqual(evento.modulo, 'configuracion')


class LogoDeRespaldoTests(TestCase):
    """Logo de los documentos (08-12-2026): manda el de Parámetros Generales; si no hay
    ninguno o su fichero falta en el disco, el de la UNE que trae Orbith."""

    def test_sin_logo_o_con_el_fichero_perdido_usa_el_de_respaldo(self):
        from .models import ruta_del_logo

        config = Configuracion.objects.create(nombre_empresa='Empresa Eléctrica Camagüey')
        self.assertTrue(ruta_del_logo(config).endswith('logo_une.png'))
        self.assertTrue(ruta_del_logo(None).endswith('logo_une.png'))
        config.logo = 'img/empr/no_existe.png'
        self.assertTrue(ruta_del_logo(config).endswith('logo_une.png'))

    def test_el_logo_subido_manda(self):
        import os
        import shutil
        import tempfile

        from django.test import override_settings

        from .models import ruta_del_logo

        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, ignore_errors=True)
        with override_settings(MEDIA_ROOT=carpeta):
            os.makedirs(os.path.join(carpeta, 'img', 'empr'))
            with open(os.path.join(carpeta, 'img', 'empr', 'propio.png'), 'wb') as fichero:
                fichero.write(b'png')
            config = Configuracion.objects.create(nombre_empresa='Empresa Eléctrica Camagüey',
                                                  logo='img/empr/propio.png')
            self.assertTrue(ruta_del_logo(config).endswith('propio.png'))
            self.assertEqual(config.ruta_logo, ruta_del_logo(config))
