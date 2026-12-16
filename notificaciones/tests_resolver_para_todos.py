"""Lo que deja de ser cierto se resuelve para TODOS los destinatarios (15-12-2026, 3.11.1).

Caso real de la empresa: el «contrato vencido» del expediente 76065 seguía saliendo
después de renovarlo, porque cada copia del aviso solo se cerraba cuando SU
destinatario buscaba incidencias, y el panel del registro junta las copias de todos.
En la copia del 14-12 había 6052 advertencias activas y 4957 ya estaban corregidas.

    python manage.py test notificaciones.tests_resolver_para_todos
"""

from unittest.mock import patch

from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.utils import timezone

from nomencladores.models import NProvincia
from subsanacion.constantes import CRITICIDAD_BAJA
from subsanacion.models import Hallazgo
from subsanacion.signals import hallazgo_revisado

from .avisos import avisar_hallazgos_en_caliente
from .escaneo import escanear_globalmente_y_notificar_por_unidad, escanear_para_usuario
from .limpieza import resolver_avisos_ya_corregidos
from .models import Notificacion


class _Regla:
    def __init__(self, codigo):
        self.codigo = codigo
        self.criticidad = CRITICIDAD_BAJA
        self.evaluable_en_caliente = True
        self.modelo = 'nomencladores.nprovincia'
        self.modulo = 'contratos'

    def obtener_modelo(self):
        return NProvincia


class ResolverParaTodosTests(TestCase):

    def setUp(self):
        from nomencladores.models import NTipoUnidadOrganizativa
        from strorganizativa.models import UnidadOrganizativa
        from usuarios.models import CustomUser

        def usuario(nombre, **rol):
            u = CustomUser(username=nombre, is_active=True, **rol)
            u.set_password('contraseña-de-prueba')
            u.save()
            return u

        tipo = NTipoUnidadOrganizativa.objects.create(descripcion='Tipo de prueba')
        unidad = UnidadOrganizativa.objects.create(
            codigo_interno=1, descripcion='Unidad A', tipo=tipo, grupo_nomina=1)
        self.admin = usuario('admin_que_busca', es_admin=True)
        self.otro_admin = usuario('admin_que_no_entra', es_admin=True)
        self.moderador = usuario('moderador_a', es_moderador=True)
        self.moderador.unidades.add(unidad)

        self.provincia = NProvincia.objects.create(nombre='Provincia de prueba')
        self.tipo = ContentType.objects.get_for_model(NProvincia)
        self.regla = _Regla('TODOS-001')

    def _aviso(self, destinatario, codigo='TODOS-001', clave=''):
        return Notificacion.objects.create(
            titulo='Aviso', mensaje='Detalle', tipo=Notificacion.Tipo.ALERTA,
            estado=Notificacion.Estado.ACTIVA, severidad=CRITICIDAD_BAJA,
            codigo_regla=codigo, clave_extra=clave, content_type=self.tipo,
            object_id=str(self.provincia.pk), destinatario=destinatario)

    def _hallazgo(self, vigente, codigo='TODOS-001', clave=''):
        ahora = timezone.now()
        return Hallazgo.objects.create(
            codigo_regla=codigo, content_type=self.tipo, object_id=str(self.provincia.pk),
            clave_extra=clave, modulo='contratos', criticidad=CRITICIDAD_BAJA,
            titulo='Hallazgo', primera_deteccion=ahora, ultima_deteccion=ahora,
            vigente=vigente, estado=Hallazgo.PENDIENTE if vigente else Hallazgo.CORREGIDO)

    def _estado(self, aviso):
        aviso.refresh_from_db()
        return aviso.estado

    # --- Búsqueda de incidencias ------------------------------------------------

    def test_la_busqueda_del_admin_cierra_las_copias_de_todos(self):
        avisos = [self._aviso(self.admin), self._aviso(self.otro_admin), self._aviso(self.moderador)]

        with patch('notificaciones.escaneo.evaluar_reglas_en_caliente', return_value=[]), \
             patch('notificaciones.escaneo.reglas_de_la_busqueda', return_value=[self.regla]):
            escanear_para_usuario(self.admin)

        self.assertEqual({self._estado(a) for a in avisos}, {Notificacion.Estado.RESUELTA})

    def test_la_busqueda_del_moderador_no_toca_lo_que_no_reviso(self):
        del_otro = self._aviso(self.otro_admin)

        with patch('notificaciones.escaneo.evaluar_reglas_en_caliente', return_value=[]), \
             patch('notificaciones.escaneo.reglas_de_la_busqueda', return_value=[self.regla]), \
             patch('notificaciones.escaneo._registros_de_unidades', return_value={}):
            escanear_para_usuario(self.moderador)

        self.assertEqual(self._estado(del_otro), Notificacion.Estado.ACTIVA)

    def test_la_busqueda_del_moderador_cierra_las_de_todos_en_sus_registros(self):
        del_otro, mio = self._aviso(self.otro_admin), self._aviso(self.moderador)
        registros = {'nomencladores.nprovincia': [self.provincia.pk]}

        with patch('notificaciones.escaneo.evaluar_reglas_en_caliente', return_value=[]), \
             patch('notificaciones.escaneo.reglas_de_la_busqueda', return_value=[self.regla]), \
             patch('notificaciones.escaneo._registros_de_unidades', return_value=registros):
            escanear_para_usuario(self.moderador)

        self.assertEqual(self._estado(del_otro), Notificacion.Estado.RESUELTA)
        self.assertEqual(self._estado(mio), Notificacion.Estado.RESUELTA)

    def test_lo_que_sigue_detectandose_no_se_cierra(self):
        from subsanacion.reglas.base import HallazgoDetectado

        del_otro = self._aviso(self.otro_admin)
        sigue = [(self.regla, [HallazgoDetectado(object_id=str(self.provincia.pk), titulo='Sigue')])]

        with patch('notificaciones.escaneo.evaluar_reglas_en_caliente', return_value=sigue), \
             patch('notificaciones.escaneo.reglas_de_la_busqueda', return_value=[self.regla]):
            escanear_para_usuario(self.admin)

        self.assertEqual(self._estado(del_otro), Notificacion.Estado.ACTIVA)

    def test_el_escaneo_automatico_cierra_las_copias_de_todos(self):
        avisos = [self._aviso(self.admin), self._aviso(self.moderador)]

        with patch('notificaciones.escaneo.evaluar_reglas_en_caliente', return_value=[]), \
             patch('notificaciones.escaneo.obtener_reglas', return_value=[self.regla]):
            escanear_globalmente_y_notificar_por_unidad()

        self.assertEqual({self._estado(a) for a in avisos}, {Notificacion.Estado.RESUELTA})

    # --- Al guardar el registro ----------------------------------------------------

    def _guardar(self, usuario):
        with patch('notificaciones.avisos.evaluar_reglas_de_instancia', return_value=[]), \
             patch('notificaciones.avisos.get_current_user', return_value=usuario), \
             patch('notificaciones.avisos.obtener_reglas', return_value=[self.regla]):
            avisar_hallazgos_en_caliente(self.provincia)

    def test_al_guardar_se_cierran_las_copias_de_todos(self):
        del_otro = self._aviso(self.otro_admin)
        self._guardar(self.admin)
        self.assertEqual(self._estado(del_otro), Notificacion.Estado.RESUELTA)

    def test_al_guardar_sin_usuario_tambien_se_cierran(self):
        del_otro = self._aviso(self.otro_admin)
        self._guardar(None)
        self.assertEqual(self._estado(del_otro), Notificacion.Estado.RESUELTA)

    # --- Subsanación cierra el hallazgo ---------------------------------------------

    def test_hallazgo_corregido_cierra_los_avisos_de_todos(self):
        hallazgo = self._hallazgo(vigente=False)
        avisos = [self._aviso(self.admin), self._aviso(self.otro_admin)]
        de_otra_regla = self._aviso(self.otro_admin, codigo='OTRA-001')

        hallazgo_revisado.send(
            sender=Hallazgo, hallazgo=hallazgo, estado_anterior=Hallazgo.PENDIENTE,
            estado_nuevo=Hallazgo.CORREGIDO, usuario=None, nota='', automatica=True)

        self.assertEqual({self._estado(a) for a in avisos}, {Notificacion.Estado.RESUELTA})
        self.assertEqual(self._estado(de_otra_regla), Notificacion.Estado.ACTIVA)

    def test_otros_cambios_de_estado_no_cierran_avisos(self):
        hallazgo = self._hallazgo(vigente=True)
        aviso = self._aviso(self.otro_admin)

        hallazgo_revisado.send(
            sender=Hallazgo, hallazgo=hallazgo, estado_anterior=Hallazgo.CORREGIDO,
            estado_nuevo=Hallazgo.PENDIENTE, usuario=None, nota='', automatica=True)

        self.assertEqual(self._estado(aviso), Notificacion.Estado.ACTIVA)

    def test_reconciliar_una_regla_que_ya_no_detecta_cierra_los_avisos(self):
        """De punta a punta: el análisis deja de detectar el hallazgo y la campana
        de un administrador que no ha entrado se pone al día sola."""
        from subsanacion.contexto import ContextoAnalisis
        from subsanacion.servicios import reconciliar_regla

        self._hallazgo(vigente=True)
        aviso = self._aviso(self.otro_admin)
        regla = _Regla('TODOS-001')
        regla.ejecutar = lambda contexto: iter(())

        reconciliar_regla(regla, None, ContextoAnalisis())

        self.assertEqual(self._estado(aviso), Notificacion.Estado.RESUELTA)

    # --- Limpieza (diaria y al instalar) ------------------------------------------------

    def test_la_limpieza_cierra_los_avisos_de_hallazgos_ya_cerrados(self):
        self._hallazgo(vigente=False, clave='cerrado')
        cerrados = [self._aviso(self.admin, clave='cerrado'), self._aviso(self.otro_admin, clave='cerrado')]

        self._hallazgo(vigente=True, clave='abierto')
        abierto = self._aviso(self.otro_admin, clave='abierto')

        sin_hallazgo = self._aviso(self.otro_admin, clave='sin_hallazgo')

        self.assertEqual(resolver_avisos_ya_corregidos(), 2)
        self.assertEqual({self._estado(a) for a in cerrados}, {Notificacion.Estado.RESUELTA})
        self.assertEqual(self._estado(abierto), Notificacion.Estado.ACTIVA)
        self.assertEqual(self._estado(sin_hallazgo), Notificacion.Estado.ACTIVA)

    def test_la_limpieza_no_toca_leido(self):
        self._hallazgo(vigente=False)
        aviso = self._aviso(self.otro_admin)
        Notificacion.objects.filter(pk=aviso.pk).update(leido=True)

        resolver_avisos_ya_corregidos()

        aviso.refresh_from_db()
        self.assertEqual(aviso.estado, Notificacion.Estado.RESUELTA)
        self.assertTrue(aviso.leido)

    def test_la_limpieza_no_toca_las_reglas_que_se_evaluan_al_guardar(self):
        """Revisión de la 3.11.1: su hallazgo puede estar cerrado con el problema de
        vuelta; esos avisos los ponen al día el guardado y la búsqueda."""
        self._hallazgo(vigente=False)
        aviso = self._aviso(self.otro_admin)
        with patch('subsanacion.reglas.obtener_reglas', return_value=[self.regla]):
            self.assertEqual(resolver_avisos_ya_corregidos(), 0)
        self.assertEqual(self._estado(aviso), Notificacion.Estado.ACTIVA)
