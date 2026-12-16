"""Años de servicio anteriores y el Moderador (15-12-2026, versión 3.11.1).

Decisiones del usuario: con el permiso especial «Ajustar años de servicio» un cambio SOLO
de años se guarda directo, sin solicitud; si además cambia otros datos, todo va en la
solicitud y al aprobarla se aplican también los años (antes se perdían); sin el permiso,
se le ofrece «Pedírselo al Administrador» con una solicitud personalizada ya escrita.

    python manage.py test contratos.tests_annos_moderador
"""

from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from bolsa.models import Aspirante
from nomencladores.models import NTipoContrato
from solicitudes import servicios
from solicitudes.models import Solicitud
from usuarios.models import CustomUser, PerfilPermisos

from .models import CAlta
from .tests import _crear_departamento_con_cargo, _crear_provincia_municipio, _reg_militar


class AnnosAnterioresDelModeradorTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.cargo = _crear_departamento_con_cargo()
        provincia, municipio = _crear_provincia_municipio()
        cls.tipo = NTipoContrato.objects.create(descripcion='Indeterminado', ocupa_plaza=False,
                                                requiere_motivo=False)
        cls.persona = Aspirante.objects.create(
            nivel_educ='SA', nombre='Luis', papellido='Gil', sapellido='Sol',
            doc_identidad='80010114021', estado='ACTIVO', sexo='M', raza='BL',
            provincia=provincia, municipio=municipio)
        unidad = cls.cargo.departamento.unidad_organizativa
        cls.admin = CustomUser.objects.create_user(username='admin_annos', password='x', es_admin=True)
        perfil = PerfilPermisos.objects.create(nombre='Años', ajustar_annos_servicio=True)
        cls.con_permiso = CustomUser.objects.create_user(
            username='mod_con_permiso', password='x', es_moderador=True, perfil_permisos=perfil)
        cls.sin_permiso = CustomUser.objects.create_user(
            username='mod_sin_permiso', password='x', es_moderador=True)
        cls.con_permiso.unidades.add(unidad)
        cls.sin_permiso.unidades.add(unidad)

    def setUp(self):
        self.alta = timezone.localdate() - timedelta(days=300)
        self.contrato = CAlta.objects.create(
            aspirante=self.persona, no_expediente='01420', tipo=self.tipo, cargo=self.cargo,
            tipo_salario='FIJ', fecha_alta=self.alta, fecha_alta_entidad=self.alta)

    def _datos(self, **extra):
        datos = {'no_expediente': '01420', 'tipo': self.tipo.pk, 'cargo': self.cargo.pk,
                 'unidad': self.cargo.departamento.unidad_organizativa_id,
                 'departamento': self.cargo.departamento_id, 'tipo_salario': 'FIJ',
                 'fecha_alta': self.alta.isoformat(), 'fecha_alta_entidad': self.alta.isoformat(),
                 'reg_militar': _reg_militar(),
                 'anos_anteriores_accion': 'poner', 'anos_anteriores': '4.56',
                 'anos_anteriores_motivo': 'Expediente laboral'}
        datos.update(extra)
        return datos

    def _guardar(self, usuario, **extra):
        self.client.force_login(usuario)
        return self.client.post(reverse('updt_contrato', args=[self.contrato.pk]), self._datos(**extra),
                                HTTP_HX_REQUEST='true')

    def test_con_permiso_solo_los_anos_se_guardan_directo(self):
        self._guardar(self.con_permiso)
        self.persona.refresh_from_db()
        self.assertEqual(self.persona.anos_anteriores, Decimal('4.56'))
        self.assertEqual(self.persona.anos_anteriores_por, self.con_permiso)
        self.assertFalse(Solicitud.objects.exists())

    def test_con_permiso_tambien_vuelve_al_calculo_de_orbith(self):
        self._guardar(self.con_permiso)
        self._guardar(self.con_permiso, anos_anteriores_accion='quitar', anos_anteriores='')
        self.persona.refresh_from_db()
        self.assertIsNone(self.persona.anos_anteriores)

    def test_con_otros_cambios_va_en_la_solicitud_y_al_aprobar_se_aplican(self):
        self._guardar(self.con_permiso, no_expediente='01499')
        self.persona.refresh_from_db()
        self.assertIsNone(self.persona.anos_anteriores)          # todavía no
        solicitud = Solicitud.objects.get()

        servicios.aprobar(solicitud, self.admin, datos=self._datos(no_expediente='01499'))

        self.persona.refresh_from_db()
        self.assertEqual(self.persona.anos_anteriores, Decimal('4.56'))
        self.assertEqual(self.persona.anos_anteriores_por, self.con_permiso)
        self.contrato.refresh_from_db()
        self.assertEqual(self.contrato.no_expediente, '01499')

    def test_sin_permiso_no_se_guardan(self):
        self._guardar(self.sin_permiso)
        self.persona.refresh_from_db()
        self.assertIsNone(self.persona.anos_anteriores)

    def test_sin_permiso_se_le_ofrece_pedirselo_al_administrador(self):
        self.client.force_login(self.sin_permiso)
        respuesta = self.client.get(reverse('cargar_annos_servicio'), {
            'fecha_alta_entidad': self.alta.isoformat(), 'aspirante': self.persona.pk,
            'contrato': self.contrato.pk})
        self.assertContains(respuesta, 'data-url-pedir="%s?contrato=%s"' % (
            reverse('add_solicitud_personalizada'), self.contrato.pk))
        self.assertContains(respuesta, 'data-directo="0"')

    def test_con_permiso_se_le_avisa_de_que_guarda_directo(self):
        self.client.force_login(self.con_permiso)
        respuesta = self.client.get(reverse('cargar_annos_servicio'), {
            'fecha_alta_entidad': self.alta.isoformat(), 'aspirante': self.persona.pk,
            'contrato': self.contrato.pk})
        self.assertContains(respuesta, 'data-directo="1"')
        self.assertContains(respuesta, 'Años de servicio: <strong>')

    def test_la_solicitud_personalizada_llega_ya_escrita(self):
        self.client.force_login(self.sin_permiso)
        respuesta = self.client.get(reverse('add_solicitud_personalizada'), {
            'contrato': self.contrato.pk, 'asunto': 'Años de servicio anteriores',
            'descripcion': 'Pido poner 4.56 años de servicio anteriores.'})
        self.assertContains(respuesta, 'Pido poner 4.56 años de servicio anteriores.')
