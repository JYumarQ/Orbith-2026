"""Renovación EXPLÍCITA del contrato determinado (15-12-2026, versión 3.11.1).

Decisiones del usuario: en el movimiento de nómina se elige «Se mantiene / Se renueva»;
viene marcada según los cambios (renueva si cambian los días, el tipo, el motivo o la
plaza, o si el contrato ya venció); el vencimiento cuenta desde el último movimiento
que renovó; los movimientos que ya existían se marcan con esa misma regla; el editor
del histórico la ve y la corrige; los cierres de mes guardan desde cuándo cuentan los
días y sus informes lo usan.

    python manage.py test contratos.tests_renovacion
"""

import importlib
from datetime import date, timedelta
from types import SimpleNamespace

from django.apps import apps
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from bolsa.models import Aspirante
from cierres.tests import BaseCierres
from nomencladores.models import NCargo, NTipoContrato
from strorganizativa.models import CargoPlantilla
from usuarios.models import CustomUser

from . import editor_historico as eh
from .models import CAlta, TMovimiento, con_inicio_del_periodo, renueva_por_defecto
from .tests import _crear_departamento_con_cargo, _crear_provincia_municipio


class _BaseRenovacion(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.cargo = _crear_departamento_con_cargo()
        cls.cargo_nuevo = CargoPlantilla.objects.create(
            ncargo=NCargo.objects.create(descripcion='Jefe de Grupo', cat_ocupacional='TEC',
                                         grupo_escala=cls.cargo.ncargo.grupo_escala, salario_basico=4500),
            departamento=cls.cargo.departamento, cant_aprobada=5, orden_informe=2)
        provincia, municipio = _crear_provincia_municipio()
        cls.determinado = NTipoContrato.objects.create(
            descripcion='Determinado', ocupa_plaza=True, requiere_motivo=False)
        cls.indeterminado = NTipoContrato.objects.create(
            descripcion='Indeterminado', ocupa_plaza=True, requiere_motivo=False)
        cls.aspirante = Aspirante.objects.create(
            nivel_educ='NS', nombre='Rosa', papellido='Mora', sapellido='Paz',
            doc_identidad='80010114003', estado='ACTIVO', sexo='F', raza='BL',
            provincia=provincia, municipio=municipio)
        cls.admin = CustomUser.objects.create_user(username='admin_renovacion', password='x', es_admin=True)

    def setUp(self):
        self.hoy = timezone.localdate()

    def _contrato(self, hace_dias=100, dias=180, tipo=None):
        alta = self.hoy - timedelta(days=hace_dias)
        tipo = tipo or self.determinado
        contrato = CAlta.objects.create(
            aspirante=self.aspirante, no_expediente='01403', tipo=tipo, cargo=self.cargo,
            tipo_salario='FIJ', fecha_alta=alta, duracion=dias if tipo == self.determinado else None)
        TMovimiento.objects.create(
            contrato=contrato, aspirante=self.aspirante, no_expediente='01403', fecha_efectiva=alta,
            cargo_anterior='---', cargo_nuevo='Especialista B', salario_anterior=0, salario_nuevo=4000,
            tipo_movimiento='Alta Inicial', tipo_contrato_nuevo=tipo.descripcion,
            duracion_nueva=contrato.duracion)
        return contrato

    def _mov(self, contrato, fecha, renueva=False, **campos):
        datos = dict(contrato=contrato, aspirante=self.aspirante, no_expediente='01403',
                     fecha_efectiva=fecha, tipo_movimiento='Movimiento de Nómina',
                     cargo_anterior='Especialista B', cargo_nuevo='Especialista B',
                     salario_anterior=4000, salario_nuevo=4100, tipo_contrato_nuevo='Determinado',
                     duracion_nueva=contrato.duracion, renueva_contrato=renueva)
        datos.update(campos)
        return TMovimiento.objects.create(**datos)


class RenovacionEnElMovimientoTests(_BaseRenovacion):
    """La pantalla del movimiento de nómina y su guardado."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def _movimiento(self, contrato, cargo=None, dias_despues=1, **extra):
        cargo = cargo or self.cargo
        datos = {'fecha_efectiva': (contrato.fecha_alta + timedelta(days=dias_despues)).isoformat(),
                 'unidad': cargo.departamento.unidad_organizativa_id,
                 'departamento': cargo.departamento_id, 'cargo': cargo.pk,
                 'tipo': contrato.tipo_id, 'duracion': contrato.duracion or '',
                 'tipo_salario': 'FIJ', 'salarioEscala': '4500'}
        datos.update(extra)
        return self.client.post(reverse('movimiento_contrato', args=[contrato.pk]), datos,
                                HTTP_X_REQUESTED_WITH='XMLHttpRequest')

    def _guardado(self, respuesta, contrato):
        self.assertTrue(respuesta.json().get('form_is_valid'), respuesta.content[:400])
        return contrato.trazabilidad.get(tipo_movimiento='Movimiento de Nómina')

    def test_renovar_con_los_mismos_dias_no_pide_confirmacion(self):
        contrato = self._contrato()
        mov = self._guardado(self._movimiento(contrato, renovacion='renueva'), contrato)
        self.assertTrue(mov.renueva_contrato)
        contrato.refresh_from_db()
        self.assertEqual(contrato.inicio_periodo, mov.fecha_efectiva)
        self.assertEqual(contrato.fecha_vencimiento, mov.fecha_efectiva + timedelta(days=180))

    def test_se_mantiene_aunque_cambie_el_cargo_si_asi_se_elige(self):
        contrato = self._contrato()
        mov = self._guardado(self._movimiento(contrato, cargo=self.cargo_nuevo, renovacion='mantiene'), contrato)
        self.assertFalse(mov.renueva_contrato)
        contrato.refresh_from_db()
        self.assertEqual(contrato.inicio_periodo, contrato.fecha_alta)

    def test_sin_eleccion_un_movimiento_sin_cambios_no_alarga_el_contrato(self):
        """El caso del movimiento por años de servicio: solo cambia «Otros»."""
        contrato = self._contrato()
        vence = contrato.fecha_vencimiento
        mov = self._guardado(self._movimiento(contrato, confirmar_sin_cambios='1'), contrato)
        self.assertFalse(mov.renueva_contrato)
        contrato.refresh_from_db()
        self.assertEqual(contrato.fecha_vencimiento, vence)

    def test_sin_eleccion_el_cambio_de_cargo_renueva(self):
        contrato = self._contrato()
        mov = self._guardado(self._movimiento(contrato, cargo=self.cargo_nuevo), contrato)
        self.assertTrue(mov.renueva_contrato)

    def test_sin_eleccion_un_contrato_ya_vencido_se_renueva(self):
        contrato = self._contrato(hace_dias=200)          # venció hace 20 días
        mov = self._guardado(self._movimiento(contrato, dias_despues=195, confirmar_sin_cambios='1'), contrato)
        self.assertTrue(mov.renueva_contrato)

    def test_pasar_a_indeterminado_nunca_renueva(self):
        contrato = self._contrato()
        mov = self._guardado(self._movimiento(contrato, tipo=self.indeterminado.pk, duracion='',
                                              renovacion='renueva'), contrato)
        self.assertFalse(mov.renueva_contrato)
        contrato.refresh_from_db()
        self.assertIsNone(contrato.fecha_vencimiento)

    def test_la_pantalla_trae_la_eleccion_y_el_vencimiento(self):
        contrato = self._contrato()
        respuesta = self.client.get(reverse('movimiento_contrato', args=[contrato.pk]))
        self.assertContains(respuesta, 'bloque-renovacion')
        self.assertContains(respuesta, 'data-vence="%s"' % contrato.fecha_vencimiento.isoformat())
        self.assertContains(respuesta, 'linea-vencimiento')
        self.assertContains(respuesta, 'js/vencimiento_contrato.js')

    def test_editar_contrato_trae_la_linea_del_vencimiento(self):
        contrato = self._contrato()
        respuesta = self.client.get(reverse('updt_contrato', args=[contrato.pk]))
        self.assertContains(respuesta, 'linea-vencimiento')
        self.assertContains(respuesta, 'data-inicio="%s"' % contrato.fecha_alta.isoformat())
        self.assertContains(respuesta, 'js/vencimiento_contrato.js')

    def test_contratacion_trae_la_linea_desde_la_fecha_de_alta_que_se_escribe(self):
        candidata = Aspirante.objects.create(
            nivel_educ='NS', nombre='Ana', papellido='Sol', sapellido='Luz', doc_identidad='80010114011',
            estado='ASPIRANTE', sexo='F', raza='BL', provincia=self.aspirante.provincia,
            municipio=self.aspirante.municipio)
        respuesta = self.client.get(reverse('add_contrato', args=[candidata.doc_identidad]))
        self.assertContains(respuesta, 'linea-vencimiento')
        self.assertContains(respuesta, 'data-inicio-campo="#id_fecha_alta"')
        self.assertContains(respuesta, 'js/vencimiento_contrato.js')


class InicioDelPeriodoTests(_BaseRenovacion):

    def test_solo_cuentan_los_movimientos_que_renuevan(self):
        contrato = self._contrato()
        sin_renovar = contrato.fecha_alta + timedelta(days=10)
        self._mov(contrato, sin_renovar)
        self.assertEqual(contrato.inicio_periodo, contrato.fecha_alta)
        self.assertEqual(con_inicio_del_periodo(CAlta.objects.filter(pk=contrato.pk)).get().inicio_periodo,
                         contrato.fecha_alta)

        renovando = sin_renovar + timedelta(days=10)
        self._mov(contrato, renovando, renueva=True)
        self.assertEqual(contrato.inicio_periodo, renovando)
        self.assertEqual(con_inicio_del_periodo(CAlta.objects.filter(pk=contrato.pk)).get().inicio_periodo,
                         renovando)

    def test_la_regla_que_propone_la_pantalla(self):
        self.assertFalse(renueva_por_defecto(determinado=False, cambia_condiciones=True,
                                             cambia_plaza=True, vencido=True))
        self.assertFalse(renueva_por_defecto(determinado=True, cambia_condiciones=False,
                                             cambia_plaza=False, vencido=False))
        for cambio in ({'cambia_condiciones': True}, {'cambia_plaza': True}, {'vencido': True}):
            datos = {'cambia_condiciones': False, 'cambia_plaza': False, 'vencido': False, **cambio}
            self.assertTrue(renueva_por_defecto(determinado=True, **datos), cambio)

    def test_ctr018_un_movimiento_que_no_renueva_no_quita_el_vencido(self):
        from subsanacion.contexto import ContextoAnalisis
        from subsanacion.reglas.contratos import ContratoDeterminadoVencido

        contrato = self._contrato(hace_dias=200)          # venció hace 20 días
        mov = self._mov(contrato, self.hoy - timedelta(days=5))

        def vencidos():
            return {h.object_id for h in ContratoDeterminadoVencido().ejecutar(ContextoAnalisis())}

        self.assertIn(str(contrato.pk), vencidos())
        TMovimiento.objects.filter(pk=mov.pk).update(renueva_contrato=True)
        self.assertNotIn(str(contrato.pk), vencidos())


class MarcarRenovacionesAnterioresTests(_BaseRenovacion):
    """La migración 0037 marca los movimientos que ya existían con la regla de la pantalla."""

    def _marcar(self):
        TMovimiento.objects.update(renueva_contrato=False)
        migracion = importlib.import_module('contratos.migrations.0037_tmovimiento_renueva_contrato')
        migracion.marcar_renovaciones(apps, None)

    def test_marca_como_lo_propondria_la_pantalla(self):
        contrato = self._contrato(hace_dias=400)
        alta = contrato.fecha_alta
        solo_salario = self._mov(contrato, alta + timedelta(days=30))
        cambio_cargo = self._mov(contrato, alta + timedelta(days=60), cargo_nuevo='Jefe de Grupo')
        # Mismo estado que el anterior, pero el período del 60 venció el 240.
        tras_vencer = self._mov(contrato, alta + timedelta(days=260), cargo_anterior='Jefe de Grupo',
                                cargo_nuevo='Jefe de Grupo')
        otros_dias = self._mov(contrato, alta + timedelta(days=280), cargo_anterior='Jefe de Grupo',
                               cargo_nuevo='Jefe de Grupo', duracion_nueva=90)

        self._marcar()

        marcados = dict(TMovimiento.objects.values_list('pk', 'renueva_contrato'))
        self.assertFalse(marcados[solo_salario.pk])
        self.assertTrue(marcados[cambio_cargo.pk])
        self.assertTrue(marcados[tras_vencer.pk])
        self.assertTrue(marcados[otros_dias.pk])

    def test_marca_tambien_las_etapas_terminadas(self):
        """Revisión de la 3.11.1: al causar baja el contrato se borra y sus movimientos
        quedan sin enlace; aun así se marcan (los usan los cierres de mes)."""
        contrato = self._contrato(hace_dias=400)
        renovo = self._mov(contrato, contrato.fecha_alta + timedelta(days=60), cargo_nuevo='Jefe de Grupo')
        TMovimiento.objects.create(
            aspirante=self.aspirante, no_expediente='01403', fecha_efectiva=contrato.fecha_alta + timedelta(days=90),
            tipo_movimiento='Baja', cargo_anterior='Jefe de Grupo', cargo_nuevo='---',
            salario_anterior=4100, salario_nuevo=0)
        TMovimiento.objects.filter(aspirante=self.aspirante).update(contrato=None)
        self._marcar()
        renovo.refresh_from_db()
        self.assertTrue(renovo.renueva_contrato)

    def test_un_indeterminado_nunca_se_marca(self):
        contrato = self._contrato(tipo=self.indeterminado)
        mov = self._mov(contrato, contrato.fecha_alta + timedelta(days=10), cargo_nuevo='Jefe de Grupo',
                        tipo_contrato_nuevo='Indeterminado', duracion_nueva=None)
        self._marcar()
        mov.refresh_from_db()
        self.assertFalse(mov.renueva_contrato)


class EditorDelHistoricoTests(_BaseRenovacion):

    def setUp(self):
        super().setUp()
        self.contrato = self._contrato(hace_dias=300)
        self.mov = self._mov(self.contrato, self.contrato.fecha_alta + timedelta(days=30))

    def test_lee_y_corrige_la_renovacion(self):
        clave = 'mov:%d' % self.mov.pk
        self.assertFalse(eh.cargar(self.aspirante).evento(clave).renueva)

        _, propuesto, errores, res = eh.preparar(
            self.aspirante, [{'op': 'editar', 'evento': clave, 'campos': {'renueva': '1'}}])
        self.assertEqual(errores, [])
        self.assertTrue(propuesto.evento(clave).renueva)
        self.assertIn(('Movimiento de Nómina del %s' % self.mov.fecha_efectiva.strftime('%d/%m/%Y'),
                       'Renueva el contrato', 'No', 'Sí'), res['cambios'])

        eh.guardar(self.aspirante, [{'op': 'editar', 'evento': clave, 'campos': {'renueva': '1'}}],
                   'Era una renovación', usuario=self.admin)
        self.mov.refresh_from_db()
        self.assertTrue(self.mov.renueva_contrato)
        self.assertEqual(self.contrato.inicio_periodo, self.mov.fecha_efectiva)

    def test_el_alta_que_pasa_a_movimiento_renueva_y_se_puede_desmarcar(self):
        """Revisión de la 3.11.1: «Renueva» se aplica después de convertir el alta."""
        alta = self.contrato.trazabilidad.get(tipo_movimiento='Alta Inicial')
        clave = 'mov:%d' % alta.pk
        anterior = {'op': 'alta_anterior', 'evento': clave,
                    'campos': {'fecha': (alta.fecha_efectiva - timedelta(days=100)).isoformat()}}
        _, propuesto, _, _ = eh.preparar(self.aspirante, [anterior])
        self.assertEqual(propuesto.evento(clave).tipo, eh.MOV)
        self.assertTrue(propuesto.evento(clave).renueva)
        _, propuesto, _, _ = eh.preparar(
            self.aspirante, [{'op': 'editar', 'evento': clave, 'campos': {'renueva': '0'}}, anterior])
        self.assertFalse(propuesto.evento(clave).renueva)

    def test_un_alta_no_puede_renovar(self):
        alta = self.contrato.trazabilidad.get(tipo_movimiento='Alta Inicial')
        with self.assertRaises(eh.ErrorDeBorrador):
            eh.preparar(self.aspirante, [{'op': 'editar', 'evento': 'mov:%d' % alta.pk,
                                          'campos': {'renueva': '1'}}])

    def test_el_mes_cerrado_ve_el_inicio_del_periodo(self):
        from cierres.correcciones import _iguales, situacion_en

        historico = eh.cargar(self.aspirante)
        sin = situacion_en(historico, self.hoy)
        self.assertEqual(sin['inicio_periodo'], self.contrato.fecha_alta)

        _, propuesto, _, _ = eh.preparar(
            self.aspirante, [{'op': 'editar', 'evento': 'mov:%d' % self.mov.pk, 'campos': {'renueva': '1'}}])
        con = situacion_en(propuesto, self.hoy)
        self.assertEqual(con['inicio_periodo'], self.mov.fecha_efectiva)
        # Solo cambia la renovación: el mes cerrado sí tiene que corregirse.
        self.assertFalse(_iguales(sin, con))


class CierreGuardaElInicioDelPeriodoTests(BaseCierres):
    """La foto del cierre guarda desde cuándo cuentan los días, y el informe de un mes
    cerrado calcula con él el vencimiento (antes, siempre desde la fecha de alta)."""

    def test_la_foto_guarda_el_inicio_y_el_informe_lo_usa(self):
        from informes.fuentes import fuente_de_cierre

        determinado = NTipoContrato.objects.create(descripcion='Determinado', ocupa_plaza=True)
        CAlta.objects.filter(pk=self.contrato.pk).update(tipo=determinado, duracion=180)
        renovacion = date(2026, 7, 1)      # alta 15/01/2026 + 180 días venció el 14/07/2026
        TMovimiento.objects.create(
            contrato_id=self.contrato.pk, aspirante=self.aspirante, no_expediente='00100',
            fecha_efectiva=renovacion, tipo_movimiento='Movimiento de Nómina',
            cargo_anterior='Especialista B', cargo_nuevo='Especialista B',
            salario_anterior=4000, salario_nuevo=4000, renueva_contrato=True)

        cierre = self.declarar(hoy=date(2026, 8, 22))
        self.assertEqual(cierre.contratos.get().inicio_periodo, renovacion)

        fila = fuente_de_cierre(SimpleNamespace(anno=2026, mes=8)).contratos[0]
        self.assertEqual(fila.fecha_vencimiento, renovacion + timedelta(days=180))
        self.assertGreater(fila.dias_restantes, 0)
