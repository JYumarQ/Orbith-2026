"""Los cinco fallos del Informe Inteligente que salieron al llevarlo al teléfono (24-12-2026)."""

import io
import json
from datetime import date

import docx
from django.urls import reverse

from cierres import servicios
from cierres.models import CierreCargo
from contratos.tests_ver_persona import BaseDePersonas
from informe_inteligente.exportacion import describir_filtros
from informe_inteligente.metadata import (DESGLOSES_ESPECIALES_POR_MODELO, FUENTES_HISTORICAS, REGISTRO_MODELOS,
                                          campos_sin_historico, definicion_viva)

MES = '2026-09'


def de_unidades(*nombres):
    return {'campo': 'unidad_organizativa', 'operador': 'en_lista', 'valor': list(nombres)}


class FallosDelPCTests(BaseDePersonas):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        servicios.declarar_actualizada(cls.unidad_a, cls.admin, hoy=date(2026, 9, 22))

    def pedir(self, ruta, fuente, usuario=None, mes='', **configuracion):
        self.client.force_login(usuario or self.admin)
        r = self.client.post(reverse('informe_inteligente:' + ruta), {
            'modelo_raiz': fuente, 'configuracion': json.dumps({'filtros': [], **configuracion}), 'periodo': mes})
        self.assertEqual(r.status_code, 200)
        return r

    def portada(self, *filtros, usuario=None):
        r = self.pedir('exportar_word', 'CAlta', usuario, campos=['cargo'], filtros=list(filtros))
        cabecera = docx.Document(io.BytesIO(r.content)).sections[0].header
        return cabecera.tables[0]._cells[1].text if len(cabecera.tables[0]._cells) > 2 else \
            cabecera.tables[0]._cells[0].text

    def test_se_descarga_un_mes_cerrado(self):
        for fuente in FUENTES_HISTORICAS:
            for formato in ('pdf', 'word', 'excel'):
                with self.subTest(fuente=fuente, formato=formato):
                    self.pedir('exportar_' + formato, fuente, mes=MES, campos=['cargo'])
        r = self.pedir('exportar_word', 'CAlta', mes=MES, campos=['cargo'])
        textos = [p.text for p in docx.Document(io.BytesIO(r.content)).paragraphs]
        self.assertIn('CONTRATOS / TRABAJADORES ACTIVOS', textos)

    def test_cada_dato_se_puede_pedir_solo(self):
        """Uno a uno: juntos, un dato podía tapar el fallo de otro."""
        for fuente in REGISTRO_MODELOS:
            for mes in ('', MES) if fuente in FUENTES_HISTORICAS else ('',):
                for campo in set(definicion_viva(fuente)['campos']) - (campos_sin_historico(fuente) if mes else set()):
                    with self.subTest(fuente=fuente, mes=mes, campo=campo):
                        self.pedir('generar_vista_previa', fuente, mes=mes, campos=[campo])

    def test_vacantes_y_plazas_por_unidad_de_un_mes_cerrado(self):
        especial = DESGLOSES_ESPECIALES_POR_MODELO['CargoPlantilla'][0]['key']
        for mes in ('', MES):
            r = self.pedir('generar_vista_previa', 'CargoPlantilla', mes=mes, campos=['vacantes'],
                           filtros=[de_unidades('Unidad A')], desglosar_por=[especial])
            self.assertEqual([f['vacantes'] for f in r.context['filas']], [4])
            desglose = r.context['desgloses'][0]['filas']
            self.assertEqual([(f['valor'], f['cantidad']) for f in desglose], [('Unidad A', 5)])
        # En Cierres se sigue calculando sola.
        self.assertEqual(CierreCargo.objects.get().vacantes, 4)

    def test_la_portada_nombra_las_unidades_del_filtro(self):
        self.assertIn('Todas las unidades', self.portada())
        una = self.portada(de_unidades('Unidad A'))
        self.assertIn('Unidad A', una)
        self.assertNotIn('Todas las unidades', una)
        self.assertIn('Unidad A, Unidad B', self.portada(de_unidades('Unidad B', 'Unidad A')))
        self.assertIn('Unidad B', self.portada(
            {'campo': 'unidad_organizativa', 'operador': 'igual', 'valor': 'Unidad B'}))
        # Excluir una unidad no es elegirla.
        self.assertIn('Todas las unidades', self.portada(
            {'campo': 'unidad_organizativa', 'operador': 'no_en_lista', 'valor': ['Unidad A']}))

    def test_la_portada_no_promete_unidades_que_la_cuenta_no_ve(self):
        portada = self.portada(de_unidades('Unidad A', 'Unidad B'), usuario=self.moderador)
        self.assertIn('Unidad A', portada)
        self.assertNotIn('Unidad B', portada)

    def test_los_filtros_se_leen_con_nombres_y_no_con_codigos(self):
        campos = REGISTRO_MODELOS['CAlta']
        for campo, operador, valor, texto in (
                ('raza', 'igual', 'BL', 'Raza es Blanca'),
                ('raza', 'en_lista', ['BL', 'NE'], 'Raza es alguno de Blanca, Negra'),
                ('mision', 'igual', 'true', 'Misión es Sí'),
                ('mision', 'igual', 'false', 'Misión es No'),
                # La empresa escribe el sexo y el nivel educacional en siglas, como en la tabla.
                ('sexo', 'igual', 'F', 'Sexo es F'),
                ('categoria_ocupacional', 'en_lista', ['Cuadro'], 'Categoría Ocupacional es alguno de Cuadro'),
                ('cargo', 'en_lista', ['Escrito a mano'], 'Cargo es alguno de Escrito a mano'),
                ('raza', 'es_nulo', None, 'Raza está vacío')):
            with self.subTest(campo=campo, operador=operador):
                self.assertEqual(describir_filtros(campos, {
                    'filtros': [{'campo': campo, 'operador': operador, 'valor': valor}]}), [texto])
