"""Antigüedad: un solo cálculo (`contratos.antiguedad`, decisiones del 08-12-2026).

Los casos son los ejemplos que dio el usuario (María, la persona que vuelve con
4.56 años, Anastasia…) y el de la captura del Excel de RRHH."""
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from bolsa.models import Aspirante
from contratos import antiguedad
from contratos.forms import CAltaForm
from contratos.models import CAlta, CBaja, TMovimiento
from contratos.tests import _crear_departamento_con_cargo, _crear_provincia_municipio, _reg_militar
from nomencladores.models import NTipoContrato
from prenomina.captura import annos_de_servicio
from prenomina.models import NEscalaAnnosServicio
from usuarios.models import CustomUser, PerfilPermisos

HOY = date(2026, 12, 8)


class FormulaDeRRHH(SimpleTestCase):

    def test_el_ejemplo_del_excel_de_rrhh(self):
        # =REDONDEAR((30/11/2026 - 03/02/2020)/365;2) = 6.83
        self.assertEqual(antiguedad.decimal_de_dias((date(2026, 11, 30) - date(2020, 2, 3)).days),
                         Decimal('6.83'))

    def test_los_periodos_de_maria(self):
        self.assertEqual(antiguedad.decimal_de_dias((date(2010, 11, 30) - date(2005, 2, 24)).days),
                         Decimal('5.77'))
        self.assertEqual(antiguedad.decimal_de_dias((HOY - date(2020, 4, 4)).days), Decimal('6.68'))

    def test_redondea_como_excel(self):
        self.assertEqual(antiguedad.decimal_de_dias(364), Decimal('1.00'))   # 0,9973
        self.assertEqual(antiguedad.decimal_de_dias(362), Decimal('0.99'))   # 0,9918
        self.assertEqual(antiguedad.decimal_de_dias(0), Decimal('0.00'))
        self.assertEqual(antiguedad.decimal_de_dias(-5), Decimal('0.00'))

    def test_junta_los_periodos_que_se_pisan_o_se_tocan(self):
        a, b, c, d = date(2000, 1, 1), date(2005, 1, 1), date(2003, 1, 1), date(2008, 1, 1)
        self.assertEqual(antiguedad.juntar([(c, d), (a, b)]), [(a, d)])
        self.assertEqual(antiguedad.juntar([(a, b), (b, d)]), [(a, d)])
        self.assertEqual(antiguedad.juntar([(a, c), (b, d)]), [(a, c), (b, d)])
        self.assertEqual(antiguedad.juntar([(b, a), (None, d)]), [])


class AntiguedadDeLaPersona(TestCase):

    def setUp(self):
        self.cargo = _crear_departamento_con_cargo()
        provincia, municipio = _crear_provincia_municipio()
        self.tipo = NTipoContrato.objects.create(
            descripcion='Contrato Determinado', ocupa_plaza=False, requiere_motivo=False)
        self.persona = Aspirante.objects.create(
            nivel_educ='SA', nombre='María', papellido='Años', sapellido='Servicio',
            doc_identidad='90010112393', estado='ACTIVO', sexo='F', raza='BL',
            provincia=provincia, municipio=municipio)

    def _baja(self, desde, hasta, entidad=None):
        return CBaja.objects.create(aspirante=self.persona, no_expediente='77001', tipo=self.tipo,
                                    fecha_alta=desde, fecha_alta_entidad=entidad, fecha_baja=hasta)

    def _contrato(self, fecha_alta_ininterrumpida, fecha_alta=None):
        return CAlta.objects.create(
            aspirante=self.persona, no_expediente='77001', tipo=self.tipo, cargo=self.cargo,
            fecha_alta=fecha_alta or fecha_alta_ininterrumpida,
            fecha_alta_entidad=fecha_alta_ininterrumpida)

    def _a_mano(self, anos, hasta):
        Aspirante.objects.filter(pk=self.persona.pk).update(anos_anteriores=Decimal(anos),
                                                            anos_anteriores_hasta=hasta)
        self.persona.refresh_from_db()

    def test_maria_suma_sus_dos_etapas(self):
        """24/02/2005–30/11/2010 y desde el 04/04/2020: 5.77 + 6.68 = 12.45 años (el
        total, como el Excel de RRHH). Desde el 21-12-2026 del histórico solo cuentan
        los años enteros (5): su fecha de antigüedad es el 04/04/2015 y el aumento cae
        en el aniversario de su F. Alta Ininterrumpida."""
        self._baja(date(2005, 2, 24), date(2010, 11, 30))
        contrato = self._contrato(date(2020, 4, 4))
        a = antiguedad.de_contrato(contrato, HOY)
        self.assertEqual(a.anteriores.valor, Decimal('5'))
        self.assertEqual(a.anteriores.exacto, Decimal('5.77'))
        self.assertEqual(a.anteriores.sobra, Decimal('0.77'))
        self.assertEqual(a.anteriores.fuente, 'historico')
        self.assertEqual(a.total, Decimal('12.45'))
        self.assertEqual(a.fecha_antiguedad, date(2015, 4, 4))
        self.assertEqual(a.cumplidos, 11)
        self.assertEqual(a.proximo, date(2027, 4, 4))
        # Guardada en el contrato al crearlo.
        self.assertEqual(CAlta.objects.get(pk=contrato.pk).fecha_antiguedad, date(2015, 4, 4))

    def test_quien_nunca_paro_sigue_con_su_fecha_de_siempre(self):
        """Anastasia: en la Unión desde 2000 sin parar. Su fecha de antigüedad es su F.
        Alta Ininterrumpida y cumple años como siempre."""
        contrato = self._contrato(date(2000, 1, 1), fecha_alta=date(2015, 3, 1))
        a = antiguedad.de_contrato(contrato, HOY)
        self.assertEqual(a.fecha_antiguedad, date(2000, 1, 1))
        self.assertEqual(a.cumplidos, 26)
        self.assertEqual(a.proximo, date(2027, 1, 1))

    def test_vuelve_hoy_con_4_escritos_a_mano(self):
        """Pone 4 (solo enteros desde el 21-12-2026): cumple 5 en el aniversario de su
        F. Alta Ininterrumpida; la fórmula de RRHH llega a 5 un día antes."""
        self._a_mano('4', HOY)
        contrato = self._contrato(HOY)
        a = antiguedad.de_contrato(contrato, HOY)
        self.assertEqual(a.anteriores.fuente, 'manual')
        self.assertEqual(a.total, Decimal('4.00'))
        self.assertEqual(a.cumplidos, 4)
        self.assertEqual(a.proximo, date(2027, 12, 8))
        self.assertEqual((a.fecha_formula, a.dias_diferencia), (date(2027, 12, 7), 1))

    def test_la_diferencia_crece_con_los_bisiestos(self):
        """20 años desde el 01/01/2000: la fórmula (días ÷ 365) llega 6 días antes del
        aniversario (5 bisiestos más un día del redondeo a 2 decimales)."""
        self.assertEqual(antiguedad.fecha_por_formula(date(2000, 1, 1), 20), date(2019, 12, 26))
        self.assertEqual(antiguedad.diferencia_con_la_formula(date(2000, 1, 1), date(1995, 1, 1), 25),
                         (date(2019, 12, 26), 6))

    def test_lo_escrito_manda_y_lo_de_despues_se_suma_solo(self):
        """8.00 escritos al entrar el 01/01/2020; esa etapa cierra el 01/01/2023 y vuelve
        en 2024: los 3 años de esa etapa se suman solos. Una etapa antigua añadida luego
        al histórico (2005–2010) ya estaba dentro de los 8.00 y no se vuelve a contar."""
        self._a_mano('8.00', date(2020, 1, 1))
        self._baja(date(2020, 1, 1), date(2023, 1, 1), entidad=date(2020, 1, 1))
        self._baja(date(2005, 1, 1), date(2010, 1, 1))
        contrato = self._contrato(date(2024, 1, 1))
        anteriores = antiguedad.de_contrato(contrato, HOY).anteriores
        self.assertEqual(anteriores.manual, Decimal('8.00'))
        self.assertEqual(anteriores.sumado_despues, Decimal('3.00'))
        self.assertEqual(anteriores.valor, Decimal('11.00'))
        self.assertEqual(anteriores.historico, Decimal('8.00'))   # 5 + 3, para comparar

    def test_una_etapa_dentro_del_periodo_actual_no_cuenta_dos_veces(self):
        """«Tras la baja»: la F. Alta Ininterrumpida (1997) se conservó tras una baja de
        2022–2026: esa etapa ya cae dentro del período actual."""
        self._baja(date(2022, 8, 18), date(2026, 7, 31))
        contrato = self._contrato(date(1997, 3, 3), fecha_alta=date(2026, 9, 1))
        a = antiguedad.de_contrato(contrato, HOY)
        self.assertEqual(a.anteriores.valor, Decimal('0.00'))
        self.assertEqual(a.fecha_antiguedad, date(1997, 3, 3))

    def test_el_recontratado_suma_su_etapa_anterior(self):
        """Caso real de la copia: 27/04/2025–16/06/2026 (1.14) y vuelve el 21/09/2026."""
        self._baja(date(2025, 4, 27), date(2026, 6, 16))
        contrato = self._contrato(date(2026, 9, 21))
        a = antiguedad.de_contrato(contrato, HOY)
        self.assertEqual((a.anteriores.valor, a.anteriores.exacto), (Decimal('1'), Decimal('1.14')))
        self.assertEqual(a.fecha_antiguedad, date(2025, 9, 21))
        self.assertEqual(a.cumplidos, 1)

    def test_sin_f_alta_ininterrumpida_no_hay_antiguedad(self):
        contrato = self._contrato(None, fecha_alta=date(2024, 1, 1))
        a = antiguedad.de_contrato(contrato, HOY)
        self.assertIsNone(a.fecha_antiguedad)
        self.assertEqual(a.cumplidos, 0)
        self.assertIsNone(CAlta.objects.get(pk=contrato.pk).fecha_antiguedad)

    def test_una_correccion_recalcula_sin_apuntar_ajuste(self):
        """Desde el 21-12-2026 corregir los años no pide movimiento de nómina: se
        recalcula la fecha de antigüedad y no se apunta ningún ajuste."""
        contrato = self._contrato(date(2020, 4, 4))
        self._a_mano('5', date(2020, 4, 4))
        antiguedad.recalcular_persona(self.persona.pk, hoy=HOY)
        contrato = CAlta.objects.get(pk=contrato.pk)
        self.assertEqual(contrato.fecha_antiguedad, date(2015, 4, 4))
        self.assertIsNone(contrato.ajuste_antiguedad)

    def test_cerrar_una_etapa_recalcula_el_contrato_vigente(self):
        contrato = self._contrato(date(2026, 9, 21))
        self._baja(date(2025, 4, 27), date(2026, 6, 16))   # se registra después (editor)
        self.assertEqual(CAlta.objects.get(pk=contrato.pk).fecha_antiguedad, date(2025, 9, 21))


class _Hoy(date):
    """`date` con el «hoy» de los ejemplos (08/12/2026) para el cálculo en vivo."""
    @classmethod
    def today(cls):
        return HOY


class QuienEscribeLosAnteriores(TestCase):
    """Al crear el contrato los pone quien lo crea; después, solo el Administrador y
    el permiso especial «Ajustar años de servicio» (decisión del 08-12-2026)."""

    AVISO = 'Solo el Administrador o quien tenga el permiso especial «Ajustar años de servicio»'

    def setUp(self):
        cargo = _crear_departamento_con_cargo()
        provincia, municipio = _crear_provincia_municipio()
        self.tipo = NTipoContrato.objects.create(
            descripcion='Contrato Determinado', ocupa_plaza=False, requiere_motivo=False)
        persona = Aspirante.objects.create(
            nivel_educ='SA', nombre='Pedro', papellido='Años', sapellido='Permiso',
            doc_identidad='90010112394', estado='ACTIVO', sexo='M', raza='BL',
            provincia=provincia, municipio=municipio)
        self.contrato = CAlta.objects.create(
            aspirante=persona, no_expediente='77002', tipo=self.tipo, cargo=cargo,
            fecha_alta=date(2020, 4, 4), fecha_alta_entidad=date(2020, 4, 4))
        self.admin = CustomUser.objects.create_user(username='adm_ant', password='x', es_admin=True)
        self.moderador = CustomUser.objects.create_user(username='mod_ant', password='x', es_moderador=True)
        perfil = PerfilPermisos.objects.create(nombre='Antigüedad', ajustar_annos_servicio=True)
        self.con_permiso = CustomUser.objects.create_user(
            username='mod_ant_permiso', password='x', es_moderador=True, perfil_permisos=perfil)

    def _errores(self, usuario, **datos):
        datos = {'tipo': str(self.tipo.pk), 'fecha_alta': '2020-04-04', 'fecha_alta_entidad': '2020-04-04',
                 'anos_anteriores_accion': 'poner', 'anos_anteriores': '5', **datos}
        form = CAltaForm(data=datos, instance=self.contrato, user=usuario)
        form.is_valid()
        return ' '.join(form.non_field_errors())

    def test_el_moderador_sin_permiso_no_los_cambia_al_editar(self):
        self.assertIn(self.AVISO, self._errores(self.moderador))

    def test_el_administrador_y_el_permiso_especial_si(self):
        self.assertNotIn(self.AVISO, self._errores(self.admin))
        self.assertNotIn(self.AVISO, self._errores(self.con_permiso))

    def test_al_crear_los_pone_quien_crea_el_contrato(self):
        self.assertTrue(antiguedad.puede_ajustar(self.moderador, creando=True))
        self.assertFalse(antiguedad.puede_ajustar(self.moderador))

    def test_poner_sin_numero_es_un_error(self):
        self.assertIn('Escriba los años de servicio anteriores', self._errores(self.admin, anos_anteriores=''))

    def test_con_decimales_es_un_error(self):
        """Solo años enteros desde el 21-12-2026."""
        datos = {'tipo': str(self.tipo.pk), 'fecha_alta': '2020-04-04', 'fecha_alta_entidad': '2020-04-04',
                 'anos_anteriores_accion': 'poner', 'anos_anteriores': '5.40'}
        form = CAltaForm(data=datos, instance=self.contrato, user=self.admin)
        form.is_valid()
        self.assertIn('años enteros', ' '.join(form.errors.get('anos_anteriores', [])))
        self.assertEqual(antiguedad.leer_cambio({'anos_anteriores_accion': 'poner', 'anos_anteriores': '5.40'}),
                         ('', None, ''))
        self.assertEqual(antiguedad.leer_cambio({'anos_anteriores_accion': 'poner', 'anos_anteriores': '5.00'}),
                         ('poner', 5, ''))

    def test_aplicar_y_quitar_en_la_persona(self):
        persona = self.contrato.aspirante
        datos = {'anos_anteriores_accion': 'poner', 'anos_anteriores': '5', 'anos_anteriores_motivo': 'Unión'}
        self.assertTrue(antiguedad.aplicar_cambio(persona, datos, self.admin, date(2020, 4, 4)))
        persona.refresh_from_db()
        self.assertEqual((persona.anos_anteriores, persona.anos_anteriores_hasta, persona.anos_anteriores_motivo,
                          persona.anos_anteriores_por), (5, date(2020, 4, 4), 'Unión', self.admin))
        self.assertTrue(antiguedad.aplicar_cambio(persona, {'anos_anteriores_accion': 'quitar'}, self.admin, None))
        persona.refresh_from_db()
        self.assertIsNone(persona.anos_anteriores)
        # Sin acción, o con un número imposible, no se toca nada.
        self.assertFalse(antiguedad.aplicar_cambio(persona, {}, self.admin, None))
        self.assertFalse(antiguedad.aplicar_cambio(
            persona, {'anos_anteriores_accion': 'poner', 'anos_anteriores': '81'}, self.admin, None))

    def test_el_ano_a_medio_teclear_no_es_una_fecha(self):
        """Al escribir «2010», el navegador manda antes «0002», «0020» y «0201» (24-12-2026)."""
        self.client.force_login(self.admin)
        url = reverse('cargar_annos_servicio')
        type(self.contrato.aspirante).objects.filter(pk=self.contrato.aspirante_id).update(anos_anteriores=10)
        for escrito in ('0002-05-03', '0020-05-03', '0201-05-03'):
            respuesta = self.client.get(url, {'fecha_alta_entidad': escrito, 'contrato': self.contrato.pk,
                                              'aspirante': self.contrato.aspirante_id})
            self.assertEqual(respuesta.status_code, 200, escrito)
            self.assertIsNone(respuesta.context['a'], escrito)

    def test_la_casilla_en_vivo(self):
        self.client.force_login(self.admin)
        url = reverse('cargar_annos_servicio')
        base = {'fecha_alta_entidad': '2020-04-04', 'aspirante': self.contrato.aspirante_id,
                'contrato': self.contrato.pk}
        with mock.patch('contratos.antiguedad.date', _Hoy):
            html = self.client.get(url, base).content.decode()
            self.assertIn('value="6.68"', html)
            self.assertIn('los calcula Orbith con el histórico', html)
            html = self.client.get(url, {**base, 'anos_anteriores_accion': 'poner',
                                         'anos_anteriores': '5'}).content.decode()
        self.assertIn('value="11.68"', html)
        self.assertIn('11 cumplidos', html)
        self.assertIn('el aumento a 12 años es el 04/04/2027', html)
        self.assertIn('llega a 12 años el 02/04/2027, 2 días antes', html)
        self.assertIn('cambio sin guardar', html)
        # Un Moderador sin permiso no puede cambiarlos en un contrato ya creado.
        self.client.force_login(self.moderador)
        with mock.patch('contratos.antiguedad.date', _Hoy):
            html = self.client.get(url, {**base, 'anos_anteriores_accion': 'poner',
                                         'anos_anteriores': '5'}).content.decode()
        self.assertIn('data-puede="0"', html)
        self.assertIn('value="6.68"', html)


class AsistenteConAnteriores(TestCase):
    """Los años anteriores escritos al CREAR van a la persona antes del Alta Inicial,
    y el «Otros» del alta ya los cuenta."""

    def test_van_a_la_persona_y_al_alta(self):
        cargo = _crear_departamento_con_cargo()
        provincia, municipio = _crear_provincia_municipio()
        tipo = NTipoContrato.objects.create(descripcion='Indeterminado', ocupa_plaza=True, requiere_motivo=False)
        persona = Aspirante.objects.create(
            nivel_educ='SA', nombre='Nueva', papellido='De', sapellido='Union', doc_identidad='80010112903',
            estado='ASPIRANTE', sexo='F', raza='BL', provincia=provincia, municipio=municipio)
        admin = CustomUser.objects.create_user(username='adm_asist_ant', password='x', es_admin=True)
        self.client.force_login(admin)
        xhr = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
        unidad = cargo.departamento.unidad_organizativa_id
        paso1 = self.client.post(reverse('add_contrato', args=[persona.doc_identidad]), {
            'no_expediente': '00903', 'fecha_alta_entidad': '2026-10-01', 'fecha_alta': '2026-10-01',
            'cargo': cargo.pk, 'reg_militar': _reg_militar(), 'tipo_salario': 'FIJ',
            'unidad': unidad, 'departamento': cargo.departamento_id, 'tipo': tipo.pk,
            'anos_anteriores_accion': 'poner', 'anos_anteriores': '4',
            'anos_anteriores_motivo': 'Unión 2000-2004'}, **xhr)
        self.assertTrue(paso1.json().get('redirect_to_wizard'), paso1.content[:300])
        final = self.client.post(reverse('finalizar_contrato_wizard', args=[persona.doc_identidad]), {
            'generar_movimiento': 'true', 'fecha_efectiva': '2026-10-01', 'fecha_solicitud': '2026-10-01',
            'unidad': unidad, 'departamento': cargo.departamento_id, 'cargo': cargo.pk,
            'tipo_salario': 'FIJ', 'tipo': tipo.pk, 'salarioEscala': '4000'}, **xhr)
        self.assertEqual(final.status_code, 200, final.content[:400])
        persona.refresh_from_db()
        self.assertEqual(persona.anos_anteriores, 4)
        self.assertEqual(persona.anos_anteriores_hasta, date(2026, 10, 1))
        self.assertEqual(persona.anos_anteriores_motivo, 'Unión 2000-2004')
        self.assertEqual(persona.anos_anteriores_por, admin)
        contrato = CAlta.objects.get(no_expediente='00903')
        self.assertEqual(contrato.fecha_antiguedad, date(2022, 10, 1))
        alta = TMovimiento.objects.get(contrato=contrato, tipo_movimiento='Alta Inicial')
        cuatro = NEscalaAnnosServicio.cuantia_de(NEscalaAnnosServicio.como_diccionario(), 4)
        self.assertEqual(alta.otros_nuevo, cuatro)


class LoUsanTodos(TestCase):
    """CTR-025 y el Informe inteligente salen de la fecha de antigüedad."""

    def setUp(self):
        cargo = _crear_departamento_con_cargo()
        provincia, municipio = _crear_provincia_municipio()
        tipo = NTipoContrato.objects.create(descripcion='Contrato Determinado', ocupa_plaza=False,
                                            requiere_motivo=False)
        self.persona = Aspirante.objects.create(
            nivel_educ='SA', nombre='María', papellido='Usan', sapellido='Todos',
            doc_identidad='90010112395', estado='ACTIVO', sexo='F', raza='BL',
            provincia=provincia, municipio=municipio)
        self.contrato = CAlta.objects.create(
            aspirante=self.persona, no_expediente='77003', tipo=tipo, cargo=cargo,
            fecha_alta=date(2020, 4, 4), fecha_alta_entidad=date(2020, 4, 4))
        self.admin = CustomUser.objects.create_user(username='adm_usan', password='x', es_admin=True)

    def _corregir(self):
        antiguedad.aplicar_cambio(self.persona, {'anos_anteriores_accion': 'poner', 'anos_anteriores': '5'},
                                  self.admin, date(2020, 4, 4))
        antiguedad.recalcular_persona(self.persona.pk)
        return CAlta.objects.get(pk=self.contrato.pk)

    def _ctr025(self):
        from subsanacion.reglas.contratos import CambioDeAnnosDeServicioSinMovimiento
        return [h for h in CambioDeAnnosDeServicioSinMovimiento().ejecutar({})
                if h.object_id == str(self.contrato.pk)]

    def test_ctr025_no_pide_movimiento_por_una_correccion(self):
        """Decisión del 21-12-2026: el aviso de «años corregidos» era falso."""
        self._corregir()
        CAlta.objects.filter(pk=self.contrato.pk).update(
            ajuste_antiguedad={'fecha': '2026-12-08', 'antes': 6, 'despues': 12})
        self.assertFalse(any('corregidos' in h.titulo for h in self._ctr025()))

    def test_informe_inteligente_cuenta_los_anteriores(self):
        from informe_inteligente.motor import construir_queryset
        contrato = self._corregir()
        fila = construir_queryset('CAlta', {'campos': ['antiguedad']}, self.admin).get(pk=contrato.pk)
        self.assertEqual(fila.antiguedad, annos_de_servicio(date(2015, 4, 4), date.today()))

    def test_ctr026_avisa_si_la_f_alta_ininterrumpida_es_anterior_a_la_ultima_baja(self):
        from subsanacion.reglas.contratos import FechaIninterrumpidaAnteriorALaBaja
        CBaja.objects.create(aspirante=self.persona, no_expediente='77003', tipo=self.contrato.tipo,
                             fecha_alta=date(2015, 1, 1), fecha_baja=date(2018, 1, 1))
        ids = lambda: [h.object_id for h in FechaIninterrumpidaAnteriorALaBaja().ejecutar({})]
        self.assertNotIn(str(self.contrato.pk), ids())          # volvió en 2020: bien
        CAlta.objects.filter(pk=self.contrato.pk).update(fecha_alta_entidad=date(2010, 1, 1))
        self.assertIn(str(self.contrato.pk), ids())             # 2010, antes de la baja de 2018

