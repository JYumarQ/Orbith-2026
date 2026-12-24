"""Lo que comparten la pantalla del PC y la del teléfono: calcular, exportar, guardar y
compartir sin pasar por un formulario. Y el texto de los filtros en los documentos."""

import io
import json
from datetime import date, timedelta

import openpyxl
from django.test import TestCase
from django.urls import reverse

from notificaciones.models import Notificacion
from usuarios.models import CustomUser

from .exportacion import OPERADORES, describir_filtros
from .metadata import OPERADORES_POR_TIPO, REGISTRO_MODELOS
from .models import InformeFavorito, InformePersonalizado, UltimoInformeEjecutado
from .motor import ConfiguracionInformeInvalida
from .views import compartir_informe, documento, guardar_informe, preparar_datos

CONFIGURACION = {'campos': ['nombre_completo', 'sexo'], 'filtros': []}


class FuncionesComunesTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.ana = CustomUser.objects.create_user(username='ana_comunes', password='x', es_admin=True)
        cls.luis = CustomUser.objects.create_user(username='luis_comunes', password='x', es_admin=True)

    def test_preparar_datos_no_necesita_un_formulario_ni_deja_rastro(self):
        datos = preparar_datos(self.ana, 'CAlta', CONFIGURACION)
        self.assertEqual(datos['total_registros'], 0)
        self.assertEqual([c['key'] for c in datos['campos_elegidos']], ['nombre_completo', 'sexo'])
        self.assertFalse(UltimoInformeEjecutado.objects.exists())

    def test_preparar_datos_rechaza_lo_que_no_vale(self):
        for modelo, configuracion, periodo in (
                ('NoExiste', CONFIGURACION, None), ('CAlta', {'campos': []}, None),
                ('CAlta', CONFIGURACION, '1999-01')):
            with self.assertRaises(ConfiguracionInformeInvalida):
                preparar_datos(self.ana, modelo, configuracion, periodo)

    def test_el_documento_es_el_mismo_que_baja_el_pc(self):
        datos = preparar_datos(self.ana, 'CAlta', CONFIGURACION)
        self.client.force_login(self.ana)
        for formato in ('pdf', 'word', 'excel'):
            aqui = documento(self.ana, datos, formato, nombre='Mi informe')
            pc = self.client.post(reverse('informe_inteligente:exportar_%s' % formato), {
                'modelo_raiz': 'CAlta', 'configuracion': json.dumps(CONFIGURACION),
                'informe_nombre': 'Mi informe'})
            self.assertEqual(aqui.status_code, 200)
            for cabecera in ('Content-Type', 'Content-Disposition'):
                self.assertEqual(aqui[cabecera], pc[cabecera])

    def test_el_excel_nunca_se_recorta(self):
        datos = preparar_datos(self.ana, 'CAlta', CONFIGURACION)
        libro = openpyxl.load_workbook(io.BytesIO(documento(self.ana, datos, 'excel', modo='resumen').content))
        completo = openpyxl.load_workbook(io.BytesIO(documento(self.ana, datos, 'excel').content))
        self.assertEqual(libro.sheetnames, completo.sheetnames)

    def test_guardar_crea_y_actualiza(self):
        informe = guardar_informe(self.ana, ' Uno ', 'CAlta', CONFIGURACION, 'Detalle')
        self.assertEqual((informe.nombre, informe.descripcion, informe.usuario), ('Uno', 'Detalle', self.ana))
        self.assertTrue(InformeFavorito.objects.filter(usuario=self.ana, informe=informe).exists())
        guardar_informe(self.ana, 'Dos', 'Aspirante', {'campos': ['sexo']}, informe=informe)
        informe.refresh_from_db()
        self.assertEqual((informe.nombre, informe.modelo_raiz, informe.descripcion), ('Dos', 'Aspirante', None))
        self.assertEqual(InformePersonalizado.objects.count(), 1)

    def test_guardar_rechaza_lo_que_no_vale(self):
        for nombre, modelo, configuracion, descripcion in (
                ('', 'CAlta', CONFIGURACION, ''), ('x' * 151, 'CAlta', CONFIGURACION, ''),
                ('Uno', 'NoExiste', CONFIGURACION, ''), ('Uno', 'CAlta', {}, ''),
                ('Uno', 'CAlta', CONFIGURACION, 'x' * 301)):
            with self.assertRaises(ConfiguracionInformeInvalida):
                guardar_informe(self.ana, nombre, modelo, configuracion, descripcion)
        self.assertFalse(InformePersonalizado.objects.exists())

    def test_compartir_avisa_a_cada_uno_menos_a_si_mismo(self):
        informe = guardar_informe(self.ana, 'Uno', 'CAlta', CONFIGURACION)
        self.assertEqual(compartir_informe(self.ana, informe, [self.luis.pk, str(self.ana.pk), 'abc']), 1)
        self.assertEqual(Notificacion.objects.get().destinatario, self.luis)
        with self.assertRaises(ConfiguracionInformeInvalida):
            compartir_informe(self.ana, informe, [self.ana.pk])


class TextoDeLosFiltrosTests(TestCase):
    """Bajo el título de los documentos va una línea por filtro, sin nombres internos."""

    def lineas(self, *filtros):
        return describir_filtros(REGISTRO_MODELOS['CAlta'], {'filtros': [
            {'campo': campo, 'operador': operador, 'valor': valor} for campo, operador, valor in filtros]})

    def test_todas_las_condiciones_se_leen_en_espannol(self):
        # Son las mismas claves: una condición nueva sin su texto saldría con el nombre interno.
        self.assertEqual({o for lista in OPERADORES_POR_TIPO.values() for o in lista}, set(OPERADORES))

    def test_listas_y_vacios(self):
        self.assertEqual(self.lineas(
            ('unidad_organizativa', 'en_lista', ['Nuevitas', 'Minas']),
            ('unidad_organizativa', 'no_en_lista', ['Minas']),
            ('unidad_organizativa', 'diferente', 'Minas'),
            ('fecha_alta', 'es_nulo', None), ('fecha_alta', 'no_es_nulo', None)),
            ['Unidad Organizativa es alguno de Nuevitas, Minas', 'Unidad Organizativa no es ninguno de Minas',
             'Unidad Organizativa no es Minas', 'Fecha de Alta está vacío', 'Fecha de Alta no está vacío'])

    def test_fechas_como_se_escriben_aqui(self):
        lunes = date.today() - timedelta(days=date.today().weekday()) + timedelta(weeks=1)
        self.assertEqual(self.lineas(
            ('fecha_alta', 'entre_fechas', {'desde': '2026-01-01', 'hasta': '2026-06-30'}),
            ('fecha_nacimiento', 'entre_fechas', {'desde': '12-20', 'hasta': '1-5'}),
            ('fecha_nacimiento', 'mes', '3'),
            ('fecha_nacimiento', 'semana', {'offset_semanas': 1})),
            ['Fecha de Alta entre 01/01/2026 y 30/06/2026', 'Fecha de Nacimiento entre 20/12 y 05/01',
             'Fecha de Nacimiento en el mes de marzo',
             'Fecha de Nacimiento en la semana del %s al %s' % (
                 lunes.strftime('%d/%m'), (lunes + timedelta(days=6)).strftime('%d/%m'))])

    def test_un_valor_dannado_no_rompe_el_documento(self):
        self.assertEqual(len(self.lineas(
            ('fecha_alta', 'entre_fechas', None), ('fecha_alta', 'mes', 'x'),
            ('fecha_alta', 'mes', '13'), ('fecha_alta', 'semana', 'x'))), 4)
