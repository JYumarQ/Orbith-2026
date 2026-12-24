"""Un Moderador no abre ni guarda los datos de quien trabaja en otra unidad (24-12-2026).

Con cambiar el número de la dirección se abría la ficha de cualquiera y sus datos
personales se guardaban. Los aspirantes y las bajas siguen abiertos a todos los
moderadores: hay que poder contratar a cualquiera.
"""

from django.urls import reverse

from contratos.models import CAlta
from contratos.permisos import MENSAJE_TRABAJA_EN_OTRA
from usuarios.models import CustomUser, PerfilPermisos

from .tests_ver_persona import BaseDePersonas


class EditarAjenaTests(BaseDePersonas):

    def rutas(self, contrato):
        return [reverse('updt_aspir', args=[contrato.aspirante_id]),
                reverse('updt_contrato', args=[contrato.pk]),
                reverse('movimiento_contrato', args=[contrato.pk])]

    def test_no_abre_ni_guarda_a_quien_trabaja_en_otra_unidad(self):
        self.client.force_login(self.moderador)
        for ruta in self.rutas(self.contrato_b):
            for respuesta in (self.client.get(ruta), self.client.post(ruta, {'direccion': 'CAMBIADA'})):
                with self.subTest(ruta):
                    self.assertContains(respuesta, MENSAJE_TRABAJA_EN_OTRA, status_code=403)
                    self.assertNotContains(respuesta, 'Berta', status_code=403)

    def test_los_suyos_se_abren_tambien_en_subunidades(self):
        de_p1 = self.nueva_persona(20, 'Paula')
        contrato_p1 = self.contratar(de_p1, self.cargo_p1)
        self.client.force_login(self.moderador)
        for contrato in (self.contrato_a, contrato_p1):
            for ruta in self.rutas(contrato):
                with self.subTest(ruta):
                    self.assertEqual(self.client.get(ruta).status_code, 200)

    def test_aspirantes_y_bajas_de_otra_unidad_siguen_abiertos(self):
        aspirante = self.nueva_persona(21, 'Irma', estado='ASPIRANTE')
        baja = self.nueva_persona(22, 'Olga', estado='BAJA')
        self.dar_de_baja(baja, self.cargo_b)
        self.client.force_login(self.moderador)
        for persona in (aspirante, baja):
            self.assertEqual(self.client.get(reverse('updt_aspir', args=[persona.pk])).status_code, 200)

    def test_administrador_y_gestor_completo_siguen_abriendo_a_todos(self):
        completo = CustomUser.objects.create_user(username='mod_gestor', password='x', es_moderador=True)
        completo.unidades.set([self.unidad_a])
        perfil = PerfilPermisos.objects.create(nombre='Gestor', gestor_completo=True)
        CustomUser.objects.filter(pk=completo.pk).update(perfil_permisos=perfil)
        for usuario in (self.admin, CustomUser.objects.get(pk=completo.pk)):
            self.client.force_login(usuario)
            for ruta in self.rutas(self.contrato_b):
                with self.subTest(usuario=usuario.username, ruta=ruta):
                    self.assertEqual(self.client.get(ruta).status_code, 200)

    def test_un_contrato_cedido_lo_puede_recoger_otra_unidad(self):
        """La bandeja «Mov. Nómina»: una unidad cede y otra completa el movimiento."""
        CAlta.objects.filter(pk=self.contrato_b.pk).update(en_proceso_movimiento=True)
        self.client.force_login(self.moderador)
        self.assertEqual(
            self.client.get(reverse('movimiento_contrato', args=[self.contrato_b.pk])).status_code, 200)
        self.assertEqual(
            self.client.get(reverse('updt_contrato', args=[self.contrato_b.pk])).status_code, 403)
