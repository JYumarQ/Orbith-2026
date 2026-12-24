"""«Ver datos»: datos personales y del contrato en solo lectura (23-12-2026).

Hasta ahora solo se veían en los formularios de edición: el Observador no podía
abrirlos y los demás tenían que entrar en «Editar» para mirar.
"""

import re
from datetime import date
from decimal import Decimal
from unittest.mock import PropertyMock, patch

from django.urls import reverse

from contratos.datos_persona import datos_de_persona
from contratos.models import CAlta, CBaja
from nomencladores.models import NCausaAltaBaja, NPagoAdicional

from .tests_ver_persona import BaseDePersonas


class VerDatosTests(BaseDePersonas):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.completa = cls.nueva_persona(
            10, 'Gema', direccion='Calle Inventada 12', movil_personal='50000001',
            fijo_personal='32000002', nota_adicional='<b>Nota</b>', serie_ci='ABC123456')
        cls.instructor = NPagoAdicional.objects.create(
            tipo=NPagoAdicional.TIPOS[0][0], descripcion='Pago de prueba', importe=Decimal('150.00'))
        cls.contrato = cls.contratar(cls.completa, cls.cargo_a, tipo_salario='FIJ',
                                     fecha_alta_entidad=date(2015, 5, 4), duracion=90)

    def abrir(self, persona, usuario=None):
        self.client.force_login(usuario or self.observador)
        return self.client.get(reverse('ver_datos_persona', args=[persona.pk]))

    def test_los_tres_roles_ven_datos_personales_y_contrato(self):
        for usuario in (self.observador, self.moderador, self.admin):
            respuesta = self.abrir(self.completa, usuario)
            self.assertEqual(respuesta.status_code, 200, usuario.username)
            for texto in ('Gema Pérez Prueba', self.completa.doc_identidad, 'ABC123456',
                          'Calle Inventada 12', '50000001', '32000002', 'Municipio Prueba',
                          'Provincia Prueba', 'Femenino', 'Blanca', 'Sin Acreditar',
                          'Especialista Prueba', 'Dpto Unidad A', 'Unidad A', 'Contrato de prueba',
                          self.contrato.no_expediente, '01/03/2024', '04/05/2015', '90 días',
                          'Fijo', '4000.00'):
                self.assertContains(respuesta, texto)

    def test_es_solo_texto_sin_formulario(self):
        html = self.abrir(self.completa).content.decode()
        self.assertIsNone(re.search(r'<(form|input|select|textarea)\b', html))
        self.assertNotIn(' name=', html)

    def test_lo_escrito_por_la_gente_no_se_ejecuta(self):
        self.assertContains(self.abrir(self.completa), '&lt;b&gt;Nota&lt;/b&gt;')

    def test_persona_ajena_403_con_su_motivo(self):
        respuesta = self.abrir(self.de_b, self.moderador)
        self.assertEqual(respuesta.status_code, 403)
        self.assertContains(respuesta, 'no pertenece ni perteneció a tus unidades', status_code=403)
        self.assertNotContains(respuesta, 'Berta', status_code=403)

    def test_persona_que_no_existe_404(self):
        self.client.force_login(self.admin)
        self.assertEqual(
            self.client.get(reverse('ver_datos_persona', args=[987654])).status_code, 404)

    def test_baja_ensena_fecha_causa_y_observaciones_de_la_ultima(self):
        persona = self.nueva_persona(11, 'Hilda', estado='BAJA')
        causa = NCausaAltaBaja.objects.create(descripcion='Causa inventada')
        self.dar_de_baja(persona, self.cargo_b)
        CBaja.objects.create(
            aspirante=persona, no_expediente='00777', tipo=self.tipo, cargo=self.cargo_a,
            fecha_alta=date(2024, 1, 2), fecha_baja=date(2025, 8, 9), causa_baja=causa,
            observaciones='Observación de prueba')
        respuesta = self.abrir(persona)
        for texto in ('09/08/2025', 'Causa inventada', 'Observación de prueba', 'Unidad A', '00777'):
            self.assertContains(respuesta, texto)
        self.assertNotContains(respuesta, '30/06/2023')

    def test_aspirante_solo_datos_personales(self):
        persona = self.nueva_persona(12, 'Irma', estado='ASPIRANTE')
        respuesta = self.abrir(persona)
        self.assertContains(respuesta, 'Irma')
        self.assertContains(respuesta, 'Todavía no tiene contrato')

    def test_vacios_salen_como_raya_y_nunca_none(self):
        contrato = self.contrato_a
        type(contrato).objects.filter(pk=contrato.pk).update(
            cargo=None, tipo=None, fecha_alta=None, tipo_salario='FIJ')
        respuesta = self.abrir(self.de_a)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, '—')
        self.assertNotContains(respuesta, 'None')

    def test_total_es_la_escala_mas_los_otros(self):
        type(self.contrato_a).objects.filter(pk=self.contrato_a.pk).update(tipo_salario='FIJ')
        with patch.object(CAlta, 'importe_otros', new_callable=PropertyMock,
                          return_value=Decimal('350.00')):
            salario = dict(dict(datos_de_persona(self.de_a)['contrato'])['Salario'])
        self.assertEqual((salario['Salario Escala'], salario['Otros (suma de los cinco)'],
                          salario['Total (escala + otros)']), ('4000.00', '350.00', '4350.00'))

    def test_solo_admite_consultar(self):
        self.client.force_login(self.admin)
        self.assertEqual(
            self.client.post(reverse('ver_datos_persona', args=[self.de_a.pk])).status_code, 405)

    def test_consultar_no_cambia_nada(self):
        antes = type(self.contrato).objects.filter(pk=self.contrato.pk).values().get()
        self.abrir(self.completa)
        self.assertEqual(type(self.contrato).objects.filter(pk=self.contrato.pk).values().get(), antes)

    def test_boton_en_las_tres_listas_activo_para_el_observador(self):
        aspirante = self.nueva_persona(13, 'Julia', estado='ASPIRANTE')
        baja = self.nueva_persona(14, 'Karla', estado='BAJA')
        self.dar_de_baja(baja, self.cargo_a)
        self.client.force_login(self.observador)
        for lista, persona in (('list_contrato', self.de_a), ('list_aspir', aspirante), ('list_baja', baja)):
            html = self.client.get(reverse(lista)).content.decode()
            boton = re.search(r'<button[^>]*id="btn-ver-datos"[^>]*>', html)
            self.assertIsNotNone(boton, lista)
            self.assertNotIn('solo consulta', boton.group())
            self.assertIn(reverse('ver_datos_persona', args=[persona.pk]), html, lista)
