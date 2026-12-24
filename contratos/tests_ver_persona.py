"""Quién puede abrir los datos de una persona (23-12-2026).

El histórico, su PDF, el detalle de un movimiento y los documentos en Word se pedían
por número sin comprobar la unidad: cambiando ese número se abría a cualquiera. Ahora
manda `contratos.permisos.puede_ver_persona`: quien está o estuvo en alguna de las
unidades de la cuenta, y entonces se ve completo.
"""

from datetime import date

from django.test import TestCase
from django.urls import reverse

from bolsa.models import Aspirante
from contratos.models import CAlta, CBaja, TMovimiento
from contratos.permisos import MENSAJE_PERSONA_AJENA, puede_ver_persona
from nomencladores.models import (NCargo, NGrupoEscala, NMunicipio, NProvincia, NTipoContrato,
                                  NTipoUnidadOrganizativa)
from strorganizativa.models import CargoPlantilla, Departamento, UnidadOrganizativa
from usuarios.models import CustomUser, PerfilPermisos


class BaseDePersonas(TestCase):
    """Unidades A y B, una principal con su brigada P1 y personas inventadas. El
    moderador tiene asignadas A y la principal (que no puede tener departamentos)."""

    @classmethod
    def setUpTestData(cls):
        cls.provincia = NProvincia.objects.create(nombre='Provincia Prueba', siglas='PPR')
        cls.municipio = NMunicipio.objects.create(
            nombre='Municipio Prueba', provincia=cls.provincia, siglas='MPR')
        cls.tipo = NTipoContrato.objects.create(
            descripcion='Contrato de prueba', ocupa_plaza=True, requiere_motivo=False)
        normal = NTipoUnidadOrganizativa.objects.create(
            descripcion='UEB', es_principal=False, es_subunidad=False)
        principal = NTipoUnidadOrganizativa.objects.create(
            descripcion='División', es_principal=True, es_subunidad=False)
        sub = NTipoUnidadOrganizativa.objects.create(
            descripcion='Brigada', es_principal=False, es_subunidad=True)
        cls.grupo = NGrupoEscala.objects.create(nivel='IV')
        cls.ncargo = NCargo.objects.create(descripcion='Especialista Prueba', cat_ocupacional='TEC',
                                           grupo_escala=cls.grupo, salario_basico=4000)
        cls.unidad_a = UnidadOrganizativa.objects.create(
            descripcion='Unidad A', tipo=normal, grupo_nomina=1, orden_informe=1)
        cls.principal = UnidadOrganizativa.objects.create(
            descripcion='División P', tipo=principal, grupo_nomina=3, orden_informe=3)
        cls.unidad_p1 = UnidadOrganizativa.objects.create(
            descripcion='Brigada P1', tipo=sub, padre=cls.principal, grupo_nomina=4, orden_informe=1)
        cls.unidad_b = UnidadOrganizativa.objects.create(
            descripcion='Unidad B', tipo=normal, grupo_nomina=2, orden_informe=2)
        cls.cargo_a, cls.cargo_p1, cls.cargo_b = (
            cls.nuevo_cargo(u) for u in (cls.unidad_a, cls.unidad_p1, cls.unidad_b))

        cls.de_a = cls.nueva_persona(1, 'Ana')
        cls.contrato_a = cls.contratar(cls.de_a, cls.cargo_a)
        cls.de_b = cls.nueva_persona(2, 'Berta')
        cls.contrato_b = cls.contratar(cls.de_b, cls.cargo_b)

        cls.admin = CustomUser.objects.create_user(username='adm_vp', password='x', es_admin=True)
        cls.observador = CustomUser.objects.create_user(
            username='obs_vp', password='x', es_observador=True, todas_las_unidades=True)
        cls.moderador = CustomUser.objects.create_user(username='mod_vp', password='x', es_moderador=True)
        cls.moderador.unidades.set([cls.unidad_a, cls.principal])

    @classmethod
    def nuevo_cargo(cls, unidad):
        departamento = Departamento.objects.create(
            descripcion='Dpto %s' % unidad.descripcion, unidad_organizativa=unidad, orden_informe=1)
        return CargoPlantilla.objects.create(
            ncargo=cls.ncargo, departamento=departamento, cant_aprobada=5, orden_informe=1)

    @classmethod
    def nueva_persona(cls, numero, nombre, estado='ACTIVO', **extra):
        return Aspirante.objects.create(
            nombre=nombre, papellido='Pérez', sapellido='Prueba', nivel_educ='SA',
            doc_identidad='900101123%02d' % numero, estado=estado, sexo='F', raza='BL',
            provincia=cls.provincia, municipio=cls.municipio, **extra)

    @classmethod
    def contratar(cls, persona, cargo, **extra):
        return CAlta.objects.create(
            aspirante=persona, no_expediente='%05d' % (persona.pk % 100000), tipo=cls.tipo,
            cargo=cargo, fecha_alta=date(2024, 3, 1), **extra)

    @classmethod
    def dar_de_baja(cls, persona, cargo, **extra):
        return CBaja.objects.create(
            aspirante=persona, no_expediente='%05d' % (persona.pk % 100000), tipo=cls.tipo, cargo=cargo,
            fecha_alta=date(2020, 1, 10), fecha_baja=date(2023, 6, 30), **extra)

    @classmethod
    def mover(cls, contrato, de, a):
        return TMovimiento.objects.create(
            aspirante=contrato.aspirante, contrato=contrato, no_expediente=contrato.no_expediente,
            fecha_efectiva=date(2025, 2, 1), cargo_anterior='Cargo de antes', cargo_nuevo='Cargo de ahora',
            unidad_anterior=de.descripcion, unidad_nueva=a.descripcion,
            unidad_anterior_fk=de, unidad_nueva_fk=a, salario_anterior=3000, salario_nuevo=4000)


class PuedeVerPersonaTests(BaseDePersonas):

    def historico(self, persona, usuario=None):
        self.client.force_login(usuario or self.moderador)
        return self.client.get(reverse('historico_trabajador', args=[persona.pk]))

    def test_activa_en_su_unidad_se_ve(self):
        respuesta = self.historico(self.de_a)
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.json()['data'])

    def test_activa_en_otra_unidad_no_se_ve(self):
        respuesta = self.historico(self.de_b)
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(respuesta.json()['mensaje'],
                         'Esta persona no pertenece ni perteneció a tus unidades.')
        self.assertNotIn('data', respuesta.json())
        self.assertNotIn('Berta', respuesta.content.decode())

    def test_estuvo_en_su_unidad_por_movimiento_se_ve_completa(self):
        self.mover(self.contrato_b, self.unidad_a, self.unidad_b)
        respuesta = self.historico(self.de_b)
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('Unidad B', respuesta.content.decode())

    def test_movimiento_enlazado_solo_por_el_contrato_tambien_cuenta(self):
        movimiento = self.mover(self.contrato_b, self.unidad_a, self.unidad_b)
        TMovimiento.objects.filter(pk=movimiento.pk).update(aspirante=None)
        self.assertEqual(self.historico(self.de_b).status_code, 200)

    def test_baja_de_su_unidad_se_ve_y_la_de_otra_no(self):
        de_a = self.nueva_persona(3, 'Carla', estado='BAJA')
        de_b = self.nueva_persona(4, 'Delia', estado='BAJA')
        self.dar_de_baja(de_a, self.cargo_a)
        self.dar_de_baja(de_b, self.cargo_b)
        self.assertEqual(self.historico(de_a).status_code, 200)
        self.assertEqual(self.historico(de_b).status_code, 403)

    def test_subunidad_de_su_principal_se_ve(self):
        persona = self.nueva_persona(5, 'Elsa')
        self.contratar(persona, self.cargo_p1)
        self.assertEqual(self.historico(persona).status_code, 200)

    def test_permiso_gestor_completo_ve_a_todos(self):
        perfil = PerfilPermisos.objects.create(nombre='Gestor', gestor_completo=True)
        CustomUser.objects.filter(pk=self.moderador.pk).update(perfil_permisos=perfil)
        self.assertEqual(self.historico(self.de_b).status_code, 200)

    def test_administrador_y_observador_con_todas_ven_a_todos(self):
        for usuario in (self.admin, self.observador):
            for persona in (self.de_a, self.de_b):
                self.assertEqual(self.historico(persona, usuario).status_code, 200)

    def test_cuentas_sin_unidades_no_ven_a_nadie(self):
        for rol in ('es_moderador', 'es_observador'):
            usuario = CustomUser.objects.create_user(username='sin_' + rol, password='x', **{rol: True})
            self.assertEqual(self.historico(self.de_a, usuario).status_code, 403, rol)

    def test_aspirante_sin_contratos_no_da_403(self):
        persona = self.nueva_persona(6, 'Fela', estado='ASPIRANTE')
        self.assertEqual(self.historico(persona).status_code, 200)

    def test_persona_que_no_existe_sigue_como_antes(self):
        self.client.force_login(self.moderador)
        respuesta = self.client.get(reverse('historico_trabajador', args=[987654]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['data'], [])

    def test_sin_sesion_no_ve_a_nadie(self):
        from django.contrib.auth.models import AnonymousUser
        self.assertFalse(puede_ver_persona(AnonymousUser(), self.de_a.pk))

    def test_el_modal_explica_el_rechazo(self):
        """El navegador enseña el mensaje del servidor, no «Error en la red»."""
        self.client.force_login(self.admin)
        html = self.client.get(reverse('list_contrato')).content.decode()
        self.assertIn('response.status === 403', html)


class DocumentosDePersonaAjenaTests(BaseDePersonas):
    """Las otras puertas con la misma regla: PDF, detalle, movimiento y contrato."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.mov_a = cls.mover(cls.contrato_a, cls.unidad_a, cls.unidad_a)
        cls.mov_b = cls.mover(cls.contrato_b, cls.unidad_b, cls.unidad_b)

    def comprobar(self, nombre, propio, ajeno):
        self.client.force_login(self.moderador)
        respuesta = self.client.get(reverse(nombre, args=[ajeno]))
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(self.client.get(reverse(nombre, args=[propio])).status_code, 200)
        self.client.force_login(self.observador)
        self.assertEqual(self.client.get(reverse(nombre, args=[ajeno])).status_code, 200)

    def test_pdf_del_historico(self):
        self.comprobar('exportar_historico_pdf', self.de_a.pk, self.de_b.pk)

    def test_detalle_de_un_movimiento(self):
        self.comprobar('movimiento_detalle_readonly', self.mov_a.pk, self.mov_b.pk)

    def test_documento_de_un_movimiento(self):
        self.comprobar('imprimir_movimiento', self.mov_a.pk, self.mov_b.pk)

    def test_documento_por_la_ruta_generica(self):
        self.comprobar('imprimir_modelo_movimiento', self.contrato_a.pk, self.contrato_b.pk)

    def test_word_del_contrato_al_abrir_y_al_descargar(self):
        self.comprobar('exportar_contrato_word', self.contrato_a.pk, self.contrato_b.pk)
        self.client.force_login(self.moderador)
        respuesta = self.client.post(reverse('exportar_contrato_word', args=[self.contrato_b.pk]),
                                     {'tipo_documento': 'creacion'})
        self.assertEqual(respuesta.status_code, 403)

    def test_mensaje_unico(self):
        self.assertEqual(MENSAJE_PERSONA_AJENA, 'Esta persona no pertenece ni perteneció a tus unidades.')
