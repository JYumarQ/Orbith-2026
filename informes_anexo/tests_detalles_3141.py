"""Fallos de los Anexos 17 corregidos el 25-12-2026 (3.14.1), vistos al hacer su manual."""
from io import BytesIO
from pathlib import Path

from django.test import SimpleTestCase
from django.urls import reverse
from openpyxl import load_workbook

from nomencladores.models import NTipoUnidadOrganizativa
from strorganizativa.models import CargoPlantilla, Departamento, UnidadOrganizativa

from .excel import libro17_2
from .tests_resumen import BaseResumen

RAIZ = Path(__file__).resolve().parent.parent
PARCIALES = 'templates/pages/informes_anexo/partials/'


def puede_firmar(contrato):
    """Solo firma quien ocupa un cargo de Cuadro."""
    ncargo = contrato.cargo.ncargo
    ncargo.cat_ocupacional = 'CDI'
    ncargo.save()


def textos(hoja):
    return [str(c.value) for fila in hoja.iter_rows() for c in fila if c.value is not None]


class PantallaDelAnexo17Tests(BaseResumen):

    def test_el_selector_de_unidades_va_dentro_del_formulario(self):
        """Fuera de él, filtrar o elegir firmante perdía las unidades y el Excel salía
        de toda la empresa sin avisar."""
        for nombre in ('anexo17', 'anexo17_1', 'anexo17_2'):
            html = self.ver(nombre).content.decode()
            formulario = html.split('id="formFiltrosAnexo17"')[1].split('</form>')[0]
            self.assertIn('id="filtro_unidades_anexo"', formulario, nombre)

    def test_el_municipio_es_el_de_la_unidad_elegida(self):
        self.unidad.municipio = self.municipio
        self.unidad.save()
        ver = lambda **p: self.ver('anexo17', **p).context['cab_municipio']
        self.assertEqual(ver(uo=self.unidad.pk), self.municipio.nombre)
        self.assertEqual(ver(uo=self.otra_unidad.pk), '')
        self.assertEqual(ver(), '')   # varias unidades: ninguno es «el» del informe
        self.assertContains(self.ver('anexo17', uo=self.unidad.pk),
                            '<span class="anx-meta-valor">%s</span>' % self.municipio.nombre)

    def test_la_tabla_lleva_titulos_y_el_conteo_en_singular(self):
        depto = Departamento.objects.create(
            descripcion='Archivo', unidad_organizativa=self.unidad, orden_informe=9)
        CargoPlantilla.objects.create(ncargo=self.otro_ncargo, departamento=depto, cant_aprobada=1, orden_informe=1)
        panel = self.client.get(reverse('informes_anexo:anexo17_panel_unidad', args=[self.unidad.pk]))
        for titulo in ('Cargo', 'Categoría', 'Plazas', 'Rol', 'Nivel de preparación', 'Grupo escala'):
            self.assertContains(panel, '>%s</th>' % titulo)
        self.assertContains(panel, '>1 cargo<')
        self.assertNotContains(panel, '>1 cargos<')

    def test_el_firmante_elegido_a_mano_se_puede_cambiar(self):
        puede_firmar(self.aspirante.calta_contratos.get())
        respuesta = self.client.get(reverse('informes_anexo:anexo17'),
                                    {'director_ch': self.aspirante.pk}, HTTP_HX_REQUEST='true')
        self.assertContains(respuesta, 'hx-vals=\'{"director_ch": ""}\'')
        self.assertNotContains(respuesta, 'hx-vals=\'{"director_gral": ""}\'')

    def test_el_aviso_del_boton_dice_lo_que_trae_cada_libro(self):
        self.assertContains(self.ver('anexo17'), 'portada, resumen y una hoja por unidad.')
        self.assertContains(self.ver('anexo17_2'), 'portada y una hoja por departamento.')


class CifrasOrdenadasTests(BaseResumen):

    def test_los_cargos_salen_con_cada_principal_y_sus_subunidades(self):
        sub = NTipoUnidadOrganizativa.objects.create(descripcion='Sub', es_subunidad=True)
        principal = NTipoUnidadOrganizativa.objects.create(descripcion='Principal', es_principal=True)
        CargoPlantilla.objects.all().update(activo=False)
        for i, nombre in ((102, 'B'), (101, 'A')):
            raiz = UnidadOrganizativa.objects.create(
                descripcion=nombre, tipo=principal, grupo_nomina=i, orden_informe=i)
            for orden in (2, 1):
                hija = UnidadOrganizativa.objects.create(
                    descripcion='%s%d' % (nombre, orden), tipo=sub, padre=raiz, grupo_nomina=i, orden_informe=orden)
                depto = Departamento.objects.create(descripcion='D', unidad_organizativa=hija, orden_informe=1)
                CargoPlantilla.objects.create(
                    ncargo=self.otro_ncargo, departamento=depto, cant_aprobada=1, orden_informe=1)
        filas = self.ver('cifra_anexo').context['filas']
        self.assertEqual([f['unidad'] for f in filas], ['A1', 'A2', 'B1', 'B2'])


class LibroDel17_2Tests(BaseResumen):

    def _libro(self, **params):
        respuesta = self.ver('anexo17_2_excel', **params)
        self.assertEqual(respuesta.status_code, 200)
        return load_workbook(BytesIO(respuesta.content))

    def test_la_portada_separa_plazas_y_personas_sin_plaza(self):
        portada = self._libro(uo=self.unidad.pk)['Portada']
        cifras = {f[1].value: f[2].value for f in portada.iter_rows() if f[1].value}
        self.assertEqual([cifras.get(c) for c in ('Plazas aprobadas', 'Cubiertas', 'Vacantes', 'Adiestrados',
                                                  'Contratados', 'Fuera de la plantilla aprobada')],
                         [14, 1, 13, 0, 1, 1])
        self.assertNotIn('Plazas registradas', cifras)

    def test_cada_hoja_lleva_las_firmas(self):
        puede_firmar(self.aspirante.calta_contratos.get())
        libro = self._libro(uo=self.unidad.pk, director_ch=self.aspirante.pk)
        self.assertGreater(len(libro.sheetnames), 1)
        for nombre in libro.sheetnames[1:]:
            dice = ' '.join(textos(libro[nombre]))
            self.assertIn('Propuesto por: %s' % self.aspirante.nombre, dice, nombre)
            self.assertIn('Aprobado por:', dice, nombre)
            self.assertEqual(dice.count('Generado por Orbith'), 1, nombre)

    def test_la_unidad_va_delante_solo_si_hay_varias(self):
        depto = Departamento.objects.create(
            descripcion=self.departamento.descripcion, unidad_organizativa=self.otra_unidad, orden_informe=1)
        CargoPlantilla.objects.create(ncargo=self.otro_ncargo, departamento=depto, cant_aprobada=1, orden_informe=1)
        una = self._libro(uo=self.unidad.pk).sheetnames
        self.assertIn(self.departamento.descripcion[:31], una)
        varias = self._libro().sheetnames[1:]
        self.assertTrue(all(' - ' in n and len(n) <= 31 for n in varias), varias)
        self.assertTrue(any(n.startswith(self.otra_unidad.descripcion[:12]) for n in varias), varias)

    def test_nombres_largos_conservan_las_dos_partes(self):
        nombre = libro17_2.nombre_de_la_hoja
        self.assertEqual(nombre('Nuevitas', 'Dirección'), 'Nuevitas - Dirección')
        self.assertEqual(nombre('Dirección de Organización y Sistemas', 'Grupo de Seguridad y Protección'),
                         'Dirección de - Grupo de Segurid')

    def test_los_que_empiezan_igual_conservan_su_ultima_palabra(self):
        parques = ['DIP Parque Solar Fotovoltaico %s' % n for n in ('Ortigal', 'Guaimaro', 'Lesca')]
        brigadas = ['Brigada de Construcción y Mantenimiento No.%d' % n for n in (1, 2)]
        self.assertEqual([libro17_2.nombre_de_la_hoja(p, 'Grupo de Operaciones', parques) for p in parques],
                         ['DIP… Ortigal - Grupo de Operaci', 'DIP… Guaimaro - Grupo de Operac',
                          'DIP Pa… Lesca - Grupo de Operac'])
        self.assertEqual([libro17_2.nombre_de_la_hoja('Guáimaro', b, (), brigadas) for b in brigadas],
                         ['Guáimaro - Brigada de Con… No.1', 'Guáimaro - Brigada de Con… No.2'])

    def test_las_columnas_de_la_tarifa_caben(self):
        """Medido en Excel con Calibri 12: «15,73977» pide 9,71 de ancho y «188,88888», 11."""
        hoja = self._libro(uo=self.unidad.pk).worksheets[1]
        for letra, minimo in (('F', 13.9), ('I', 11), ('J', 11), ('M', 9.8), ('N', 9.8), ('O', 9.8)):
            self.assertGreaterEqual(hoja.column_dimensions[letra].width, minimo, letra)
        self.assertEqual(hoja.column_dimensions['I'].width, libro17_2.ANCHOS[8])


class PortadaEnUnaPaginaTests(BaseResumen):

    def test_la_portada_cabe_en_el_ancho_de_una_pagina(self):
        for nombre in ('anexo17_excel', 'anexo17_2_excel'):
            portada = load_workbook(BytesIO(self.ver(nombre).content))['Portada']
            self.assertTrue(portada.sheet_properties.pageSetUpPr.fitToPage, nombre)
            self.assertEqual((portada.page_setup.fitToWidth, portada.page_setup.fitToHeight), (1, 0))


class TextosTests(SimpleTestCase):

    def _leer(self, ruta):
        return (RAIZ / ruta).read_text(encoding='utf-8')

    def test_elegir_unidades_conserva_el_firmante(self):
        codigo = self._leer(PARCIALES + 'selector_y_pestanas.html')
        self.assertIn('#bloqueFirmasAnexo17 input[type="hidden"]', codigo)

    def test_la_subunidad_tiene_estilo(self):
        self.assertIn('.anx-tree-hija {', self._leer(PARCIALES + 'estilos_anexo.html'))

    def test_textos_corregidos(self):
        self.assertNotIn('(filtrado)».\n', self._leer(PARCIALES + 'modal_filtros_export.html'))
        self.assertIn('la palabra «filtrado»', self._leer(PARCIALES + 'modal_filtros_export.html'))
        self.assertIn('el salario en blanco', self._leer('static/js/recorrido_anexos.js'))
