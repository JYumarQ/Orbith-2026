"""Qué dice Orbith cuando no se ha elegido ninguna unidad (24-12-2026).

Antes ponía «Todas las unidades» a todo el mundo, también a quien solo ve dos. Las
frases son las que ya usaban los Anexos y salen de un solo sitio.
"""

import re

from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from contratos.models import CAlta
from contratos.tests_ver_persona import BaseDePersonas
from usuarios.alcance import rotulo_de_alcance
from usuarios.models import CustomUser

TODO = 'Toda la Empresa'
LO_MIO = 'Todas mis unidades'


class RotuloDeAlcanceTests(BaseDePersonas):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.de_una = CustomUser.objects.create_user(username='mod_una', password='x', es_moderador=True)
        cls.de_una.unidades.set([cls.principal, cls.unidad_p1])  # una, con su subunidad
        cls.obs_acotado = CustomUser.objects.create_user(username='obs_dos', password='x', es_observador=True)
        cls.obs_acotado.unidades.set([cls.unidad_a, cls.unidad_b])
        cls.casos = ((cls.admin, TODO), (cls.observador, TODO), (cls.moderador, LO_MIO),
                     (cls.obs_acotado, LO_MIO), (cls.de_una, 'División P'))

    def test_la_frase_de_cada_cuenta(self):
        for usuario, frase in self.casos:
            with self.subTest(usuario.username):
                self.assertEqual(rotulo_de_alcance(usuario), frase)

    def test_subunidad_suelta_sin_su_principal(self):
        suelta = CustomUser.objects.create_user(username='mod_suelta', password='x', es_moderador=True)
        suelta.unidades.set([self.unidad_p1])
        self.assertEqual(rotulo_de_alcance(suelta), self.unidad_p1.descripcion)
        # Los Anexos pasan sus raíces: el nombre de sus archivos no cambia.
        self.assertEqual(rotulo_de_alcance(suelta, []), LO_MIO)

    def cajas(self, usuario, ruta):
        """Los textos «sin elegir» de los selectores de unidad de una pantalla."""
        self.client.force_login(usuario)
        r = self.client.get(ruta)
        self.assertEqual(r.status_code, 200, ruta)
        html = r.content.decode()
        return re.findall(r'aria-label="Elegir unidad">\s*<div class="chip-multiselect-chips" data-vacio="([^"]*)"', html)

    def test_todos_los_selectores_dicen_lo_mismo(self):
        rutas = ('dashboard', 'informe_economia', 'informe_trabajadores_ueb', 'informe_puestos_clave',
                 'informe_misiones', 'informe_registro_diario', 'informe_motivos_contrato',
                 'informe_altas_bajas', 'list_contrato', 'list_baja', 'informe_inteligente:index',
                 'informes_anexo:anexo17')
        for nombre in rutas:
            for usuario, frase in self.casos:
                with self.subTest(pantalla=nombre, usuario=usuario.username):
                    self.assertEqual(self.cajas(usuario, reverse(nombre)), [frase])

    def test_el_resumen_de_la_plantilla(self):
        self.assertEqual(self.cajas(self.admin, reverse('informes_anexo:resumen')), [TODO])

    def test_los_desplegables_de_unidad(self):
        from notificaciones.models import Notificacion
        # Los tres son filtros que solo ve el Administrador.
        Notificacion.objects.create(
            titulo='Aviso de prueba', mensaje='x', tipo=Notificacion.Tipo.ALERTA, codigo_regla='CTR-001',
            content_type=ContentType.objects.get_for_model(CAlta), object_id=str(self.contrato_a.pk),
            unidad=self.unidad_a, destinatario=self.admin)
        self.client.force_login(self.admin)
        html = self.client.get(reverse('lista_notificaciones'), {'tab': 'advertencias'}).content.decode()
        self.assertRegex(html, r'id="filter_unidad_select"[^>]*>\s*<option value="">%s</option>' % TODO)
        for nombre in ('auditoria:index', 'list_solicitudes'):
            with self.subTest(nombre):
                html = self.client.get(reverse(nombre)).content.decode()
                self.assertRegex(html, r'id="filter_unidad"[^>]*>\s*<option value="">%s</option>' % TODO)

    def test_la_ventana_de_trabajadores_por_ueb(self):
        for usuario, frase in self.casos:
            self.client.force_login(usuario)
            with self.subTest(usuario.username):
                r = self.client.get(reverse('informe_trabajadores_ueb_detalle'), {'columna': 'total'})
                self.assertContains(r, frase)
                self.assertNotContains(r, 'Todas las unidades')

    def test_el_telefono(self):
        for usuario, frase in self.casos[:4]:
            with self.subTest(usuario.username):
                self.client.post(reverse('movil:entrar'), {'username': usuario.username, 'password': 'x'})
                r = self.client.get(reverse('movil:inicio'))
                self.assertContains(r, 'aria-label="Unidades: %s. Cambiar"' % frase)
                self.client.post(reverse('movil:salir'))
