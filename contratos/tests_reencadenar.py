"""Al borrar un movimiento, el «antes» del siguiente se rehace (21-12-2026).

Caso real (Gloria María, 13-11-2026): un movimiento bajó el tridente de III a II, el
siguiente lo devolvió a III (y guardó «antes: Tridente II») y después se borró el
primero. El segundo siguió diciendo que venía de Tridente II, pero el anterior que
queda dejó Tridente III: el histórico no encajaba y Subsanación avisaba (MOV-015).
"""

from datetime import date
from decimal import Decimal

from django.test import TestCase

from auditoria.models import EventoAuditoria
from bolsa.models import Aspirante
from nomencladores.models import NTipoContrato

from .models import CAlta, TMovimiento
from .tests import _crear_departamento_con_cargo, _crear_provincia_municipio


class ReencadenarAlBorrarTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.cargo = _crear_departamento_con_cargo()
        provincia, municipio = _crear_provincia_municipio()
        tipo = NTipoContrato.objects.create(descripcion='Indeterminado', ocupa_plaza=True)
        cls.persona = Aspirante.objects.create(
            nivel_educ='SA', nombre='Gloria', papellido='Prueba', sapellido='Test',
            doc_identidad='72022207250', estado='ACTIVO', sexo='F', raza='BL',
            provincia=provincia, municipio=municipio)
        cls.contrato = CAlta.objects.create(
            aspirante=cls.persona, no_expediente='73237', tipo=tipo, cargo=cls.cargo,
            fecha_alta=date(2022, 11, 16))

    def _mov(self, fecha, tipo, antes, despues, salario_antes, salario_despues):
        return TMovimiento.objects.create(
            aspirante=self.persona, contrato=self.contrato, no_expediente='73237',
            fecha_efectiva=fecha, tipo_movimiento=tipo, cargo_anterior='Especialista B',
            cargo_nuevo='Especialista B', tridente_anterior=antes, tridente_nuevo=despues,
            salario_anterior=salario_antes, salario_nuevo=salario_despues)

    def test_borrar_un_movimiento_rehace_el_antes_del_siguiente(self):
        self._mov(date(2022, 11, 16), 'Alta Inicial', None, 'Tridente III', 7056, 7056)
        self._mov(date(2026, 9, 1), 'Movimiento de Nómina', 'Tridente III', 'Tridente III', 7056, 8349)
        equivocado = self._mov(date(2026, 11, 2), 'Movimiento de Nómina', 'Tridente III', 'Tridente II', 8349, 7977)
        siguiente = self._mov(date(2026, 11, 3), 'Movimiento de Nómina', 'Tridente II', 'Tridente III', 7977, 8349)

        equivocado.delete()

        siguiente.refresh_from_db()
        self.assertEqual(siguiente.tridente_anterior, 'Tridente III')
        self.assertEqual(siguiente.salario_anterior, Decimal('8349.00'))
        evento = EventoAuditoria.objects.filter(object_id=str(siguiente.pk)).latest('id')
        self.assertIn('rehecho al borrar', evento.descriptor)
        self.assertEqual(evento.datos_antes['tridente_anterior'], 'Tridente II')
        self.assertEqual(evento.datos_despues['tridente_anterior'], 'Tridente III')

    def test_si_el_siguiente_es_un_alta_no_se_toca(self):
        self._mov(date(2020, 1, 1), 'Alta Inicial', None, 'Tridente I', 3000, 3000)
        borrado = self._mov(date(2021, 1, 1), 'Movimiento de Nómina', 'Tridente I', 'Tridente II', 3000, 4000)
        alta = self._mov(date(2022, 1, 1), 'Alta Inicial', None, 'Tridente III', 5000, 5000)

        borrado.delete()

        alta.refresh_from_db()
        self.assertIsNone(alta.tridente_anterior)

    def test_borrar_el_ultimo_no_toca_nada(self):
        self._mov(date(2020, 1, 1), 'Alta Inicial', None, 'Tridente I', 3000, 3000)
        ultimo = self._mov(date(2021, 1, 1), 'Movimiento de Nómina', 'Tridente II', 'Tridente II', 1, 2)
        ultimo.delete()
        self.assertEqual(TMovimiento.objects.filter(aspirante=self.persona).count(), 1)
