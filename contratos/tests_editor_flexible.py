"""Editor del histórico flexible (decisiones del usuario, 08-12-2026): etapas antiguas,
alta anterior, quitar una baja con recontratación detrás y la F. Alta Ininterrumpida
de cada etapa. Los meses cerrados se corrigen siempre y al moderador solo se le avisa
si cambia quién estaba, su plaza o su salario."""

from datetime import timedelta

from bolsa.models import Aspirante
from notificaciones.models import Notificacion

from . import antiguedad
from . import editor_historico as eh
from .models import CAlta, CBaja, TMovimiento
from .tests_editor_historico import EditorHistoricoMesesCerradosTests
from .vistas_editor_historico import _eventos_json


class EditorFlexibleTests(EditorHistoricoMesesCerradosTests):
    """Persona con dos contratos (el primero cerrado) y tres meses cerrados: c1 en el
    primer contrato, c2 entre los dos (sin ella) y c3 en el segundo."""

    def avisos(self, nombre=None):
        filtro = {'codigo_regla': 'CIE-CORREGIDO'}
        if nombre:
            filtro['object_id'] = str(self.cierres[nombre].pk)
        return Notificacion.objects.filter(**filtro).count()

    # --- F. Alta Ininterrumpida de cada etapa -------------------------------------

    def test_lee_la_f_alta_ininterrumpida_de_cada_etapa(self):
        antigua = self.f['alta1'] - timedelta(days=30)
        CBaja.objects.filter(pk=self.baja.pk).update(fecha_alta_entidad=antigua)
        CAlta.objects.filter(pk=self.contrato.pk).update(fecha_alta_entidad=self.f['alta2'])
        altas = [e for e in eh.cargar(self.persona).eventos if e.tipo == eh.ALTA]
        self.assertEqual([a.fecha_alta_entidad for a in altas], [antigua, self.f['alta2']])

    def test_la_de_una_etapa_cerrada_se_guarda_en_su_baja(self):
        nueva = self.f['alta1'] - timedelta(days=365)
        self.guardar({'op': 'editar', 'evento': 'mov:%d' % self.m_alta1.pk,
                      'campos': {'fecha_alta_entidad': nueva.isoformat()}})
        self.assertEqual(CBaja.objects.get(pk=self.baja.pk).fecha_alta_entidad, nueva)

    def test_no_puede_ser_posterior_al_alta(self):
        _, _, errores, _ = self.preparar({'op': 'editar', 'evento': 'mov:%d' % self.m_alta2.pk, 'campos': {
            'fecha_alta_entidad': (self.f['alta2'] + timedelta(days=1)).isoformat()}})
        self.assertTrue(any('no puede ser posterior al alta' in e for e in errores), errores)

    # --- Etapas antiguas -----------------------------------------------------------

    def test_una_etapa_antigua_se_guarda_con_su_baja_y_cuenta_en_la_antiguedad(self):
        inicio = self.f['alta1'] - timedelta(days=2000)
        fin = inicio + timedelta(days=730)
        CAlta.objects.filter(pk=self.contrato.pk).update(fecha_alta_entidad=self.f['alta2'])
        antiguedad.recalcular_persona(self.persona.pk)
        antes = CAlta.objects.get(pk=self.contrato.pk).fecha_antiguedad
        res = self.guardar({'op': 'etapa',
                            'campos': {'fecha': inicio.isoformat(), 'fecha_alta_entidad': inicio.isoformat(),
                                       'cargo_id': self.cargo.pk, 'tipo_id': self.indeterminado.pk},
                            'baja': {'fecha': fin.isoformat(), 'causa_baja_id': self.causa.pk}})
        baja = CBaja.objects.get(aspirante=self.persona, fecha_baja=fin)
        self.assertEqual((baja.fecha_alta, baja.fecha_alta_entidad, baja.causa_baja_id),
                         (inicio, inicio, self.causa.pk))
        self.assertTrue(TMovimiento.objects.filter(aspirante=self.persona, fecha_efectiva=inicio,
                                                   tipo_movimiento='Alta Inicial', contrato=None).exists())
        self.assertTrue(TMovimiento.objects.filter(aspirante=self.persona, fecha_efectiva=fin,
                                                   tipo_movimiento='Baja').exists())
        self.assertEqual(len(eh.ciclos(eh.cargar(self.persona))), 3)
        # 730 días son 2.00 años más de antigüedad (2 años enteros del calendario desde el
        # 21-12-2026), y ningún mes cerrado cambia.
        self.assertEqual(CAlta.objects.get(pk=self.contrato.pk).fecha_antiguedad, antiguedad.restar_annos(antes, 2))
        self.assertEqual(res['meses'], [])
        self.assertEqual(self.avisos(), 0)

    def test_una_etapa_antigua_sin_lo_basico_no_se_guarda(self):
        inicio = self.f['alta1'] - timedelta(days=2000)
        _, _, errores, _ = self.preparar({'op': 'etapa', 'campos': {'fecha': inicio.isoformat()},
                                          'baja': {'fecha': (inicio + timedelta(days=100)).isoformat()}})
        texto = ' '.join(errores)
        for falta in ('F. Alta Ininterrumpida de la etapa', 'elija el cargo', 'elija la causa',
                      'falta el tipo de contrato'):
            self.assertIn(falta, texto)

    def test_una_etapa_que_se_pisa_con_otra_no_se_guarda(self):
        dentro = self.f['alta1'] + timedelta(days=10)
        _, _, errores, _ = self.preparar({'op': 'etapa', 'campos': {
            'fecha': dentro.isoformat(), 'fecha_alta_entidad': dentro.isoformat(),
            'cargo_id': self.cargo.pk, 'tipo_id': self.indeterminado.pk},
            'baja': {'fecha': (dentro + timedelta(days=20)).isoformat(), 'causa_baja_id': self.causa.pk}})
        self.assertTrue(any('antes tiene que haber una baja' in e for e in errores), errores)

    # --- Alta anterior ---------------------------------------------------------------

    def test_un_alta_anterior_pasa_el_alta_a_movimiento_y_corrige_la_foto_sin_avisar(self):
        from cierres.models import CierreContrato
        # La foto de ejemplo, igual que el histórico salvo la fecha (como en la prueba del
        # Alta que faltaba): así lo único que cambia es la fecha de alta.
        CierreContrato.objects.filter(pk=self.fila('c3').pk).update(tipo_salario='FIJ')
        nueva = self.f['alta2'] - timedelta(days=60)      # después de c2: no entra en ese mes
        res = self.guardar({'op': 'alta_anterior', 'evento': 'mov:%d' % self.m_alta2.pk,
                            'campos': {'fecha': nueva.isoformat(), 'cargo_id': self.cargo.pk}})
        self.assertEqual(TMovimiento.objects.get(pk=self.m_alta2.pk).tipo_movimiento, 'Movimiento de Nómina')
        alta = TMovimiento.objects.get(aspirante=self.persona, fecha_efectiva=nueva)
        self.assertEqual((alta.tipo_movimiento, alta.contrato_id), ('Alta Inicial', self.contrato.pk))
        contrato = CAlta.objects.get(pk=self.contrato.pk)
        self.assertEqual(contrato.fecha_alta, nueva)
        self.assertEqual(contrato.fecha_cargo_actual, self.f['mov2'])
        # c3 (segundo contrato): solo cambia una fecha del pasado → se corrige sin aviso.
        self.assertEqual(self.fila('c3').fecha_alta, nueva)
        self.assertIn('Corregido el', self.cierre('c3').correcciones)
        self.assertEqual(len(res['meses']), 1)
        self.assertEqual(self.avisos(), 0)

    def test_un_alta_anterior_que_mete_a_la_persona_en_un_mes_cerrado_si_avisa(self):
        nueva = self.cortes['c2'] - timedelta(days=10)      # antes del corte de c2, después de la baja
        self.guardar({'op': 'alta_anterior', 'evento': 'mov:%d' % self.m_alta2.pk,
                      'campos': {'fecha': nueva.isoformat()}})
        self.assertIsNotNone(self.fila('c2'))
        self.assertEqual(self.avisos('c2'), 1)

    def test_el_alta_anterior_tiene_que_ser_antes(self):
        with self.assertRaises(eh.ErrorDeBorrador):
            self.preparar({'op': 'alta_anterior', 'evento': 'mov:%d' % self.m_alta2.pk,
                           'campos': {'fecha': (self.f['alta2'] + timedelta(days=1)).isoformat()}})

    # --- Quitar una baja ---------------------------------------------------------------

    def test_quitar_una_baja_une_las_etapas(self):
        res = self.guardar({'op': 'quitar_baja', 'evento': 'mov:%d' % self.m_baja1.pk})
        self.assertFalse(CBaja.objects.filter(pk=self.baja.pk).exists())
        self.assertFalse(TMovimiento.objects.filter(pk=self.m_baja1.pk).exists())
        self.assertEqual(TMovimiento.objects.get(pk=self.m_alta2.pk).tipo_movimiento, 'Movimiento de Nómina')
        contrato = CAlta.objects.get(pk=self.contrato.pk)
        self.assertEqual(contrato.fecha_alta, self.f['alta1'])
        # La etapa unida empieza en la primera: su alta (no tenía F. Alta Ininterrumpida).
        self.assertEqual(contrato.fecha_alta_entidad, self.f['alta1'])
        self.assertEqual(set(TMovimiento.objects.filter(aspirante=self.persona)
                             .values_list('contrato_id', flat=True)), {self.contrato.pk})
        self.assertEqual(len(eh.ciclos(eh.cargar(self.persona))), 1)
        self.assertIn(('Baja del %s' % self.f['baja1'].strftime('%d/%m/%Y'), 'Baja quitada', 'existía',
                       'las dos etapas se unen'), res['cambios'])
        # c2, entre las dos etapas: ahora la persona estaba → entra y se avisa.
        self.assertIsNotNone(self.fila('c2'))
        self.assertEqual(self.avisos('c2'), 1)

    def test_no_se_quita_una_baja_sin_recontratacion_detras(self):
        otra = Aspirante.objects.create(
            nivel_educ='SA', nombre='Ana', papellido='Sin', sapellido='Vuelta', doc_identidad='80010114099',
            estado='BAJA', sexo='F', raza='BL', provincia=self.persona.provincia,
            municipio=self.persona.municipio)
        TMovimiento.objects.create(aspirante=otra, no_expediente='01499', fecha_efectiva=self.f['alta1'],
                                   tipo_movimiento='Alta Inicial', cargo_anterior='---',
                                   cargo_nuevo='Especialista B', salario_anterior=0, salario_nuevo=4000,
                                   tipo_contrato_nuevo='Indeterminado')
        baja = TMovimiento.objects.create(aspirante=otra, no_expediente='01499', fecha_efectiva=self.f['baja1'],
                                          tipo_movimiento='Baja', cargo_anterior='Especialista B',
                                          cargo_nuevo='---', salario_anterior=4000, salario_nuevo=0)
        with self.assertRaises(eh.ErrorDeBorrador):
            eh.preparar(otra, [{'op': 'quitar_baja', 'evento': 'mov:%d' % baja.pk}])

    def test_la_pantalla_sabe_que_baja_se_puede_quitar(self):
        datos = {e['clave']: e for e in _eventos_json(eh.cargar(self.persona))}
        self.assertTrue(datos['mov:%d' % self.m_baja1.pk]['puede_quitar'])
        self.assertFalse(datos['mov:%d' % self.m_alta1.pk]['puede_quitar'])
        self.assertEqual(datos['mov:%d' % self.m_alta1.pk]['fecha_alta_entidad'], '')
