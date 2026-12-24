"""La portada de un documento dice de qué unidades es (24-12-2026).

Un Moderador que no elegía ninguna unidad se llevaba un «Reporte Estadístico
Provincial · todas las unidades» con los datos de las suyas. Solo cambia ese texto:
los nombres de los archivos y los documentos del Administrador siguen igual.
"""

import io
import json
import re
from datetime import date

from django.urls import reverse
from docx import Document
from docx.oxml.ns import qn
from openpyxl import load_workbook
from pypdf import PdfReader

from bolsa.models import Aspirante
from cierres import servicios
from contratos.tests_ver_persona import BaseDePersonas
from nomencladores.models import NCargo
from strorganizativa.models import CargoPlantilla
from usuarios.models import CustomUser

INFORMES = ('exportar_consolidado', 'exportar_resumen_ueb', 'exportar_puestos_clave', 'exportar_misiones',
            'exportar_registro_diario', 'exportar_motivos', 'exportar_altas_bajas')
PROVINCIAL = re.compile(r'estad[ií]stico provincial|total provincial|todas las unidades', re.I)


def texto_de(respuesta):
    contenido = respuesta.content
    if contenido[:4] == b'%PDF':
        return ' '.join(' '.join(p.extract_text() for p in PdfReader(io.BytesIO(contenido)).pages).split())
    tipo = respuesta['Content-Type']
    if 'spreadsheet' in tipo:
        return ' '.join(str(c) for hoja in load_workbook(io.BytesIO(contenido))
                        for fila in hoja.iter_rows(values_only=True) for c in fila if c is not None)
    doc = Document(io.BytesIO(contenido))
    partes = [doc.element.body] + [p._element for s in doc.sections
                                   for p in (s.header, s.first_page_header, s.footer)]
    return ' '.join(''.join(t.text or '' for t in p.iter(qn('w:t')))
                    for parte in partes for p in parte.iter(qn('w:p')))


class BaseDocumentos(BaseDePersonas):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.de_una = CustomUser.objects.create_user(username='mod_una', password='x', es_moderador=True)
        cls.de_una.unidades.set([cls.unidad_a])
        cls.sin_nada = CustomUser.objects.create_user(username='mod_nada', password='x', es_moderador=True)

    def bajar(self, usuario, ruta, **datos):
        self.client.force_login(usuario)
        r = self.client.get(ruta, datos)
        self.assertEqual(r.status_code, 200, ruta)
        return r


class PortadaTests(BaseDocumentos):

    def rutas(self):
        # El Word de Trabajadores por UEB no tiene portada: va en su propia prueba.
        return [reverse('%s_%s' % (n, f)) for n in INFORMES for f in ('excel', 'pdf', 'word')
                if (n, f) != ('exportar_resumen_ueb', 'word')]

    def test_informes_rrhh_sin_elegir_unidad(self):
        for ruta in self.rutas():
            with self.subTest(ruta):
                todo = self.bajar(self.admin, ruta)
                self.assertRegex(texto_de(todo), PROVINCIAL)

                dos = self.bajar(self.moderador, ruta)
                self.assertNotRegex(texto_de(dos), PROVINCIAL)
                self.assertRegex(texto_de(dos), r'Unidad A, División P|División P, Unidad A')
                self.assertEqual(dos['Content-Disposition'], todo['Content-Disposition'])

                una = texto_de(self.bajar(self.de_una, ruta))
                self.assertNotRegex(una, PROVINCIAL)
                self.assertIn('Reporte de Unidad Empresarial', una)
                self.assertNotIn('División P', una)

    def test_elegida_a_mano_manda_y_sigue_en_el_nombre_del_archivo(self):
        r = self.bajar(self.moderador, reverse('exportar_misiones_excel'), ueb=self.unidad_a.pk)
        self.assertIn('Reporte de Unidad Empresarial · Unidad A', texto_de(r))
        self.assertIn('Unidad_A', r['Content-Disposition'])

    def test_cuenta_sin_unidades_no_firma_un_informe_provincial(self):
        for formato in ('excel', 'pdf', 'word'):
            texto = texto_de(self.bajar(self.sin_nada, reverse('exportar_misiones_' + formato)))
            self.assertNotRegex(texto, PROVINCIAL)
            self.assertIn('Sin unidades asignadas', texto)

    def test_puestos_clave_solo_dice_provincial_si_lo_es(self):
        ruta = reverse('exportar_puestos_clave_pdf')
        self.assertIn('RESUMEN TOTAL PROVINCIAL', texto_de(self.bajar(self.admin, ruta)))
        for texto in (texto_de(self.bajar(self.moderador, ruta)),
                      texto_de(self.bajar(self.admin, ruta, ueb=self.unidad_a.pk))):
            self.assertIn('RESUMEN TOTAL', texto)
            self.assertNotIn('RESUMEN TOTAL PROVINCIAL', texto)

    def test_excel_de_las_ventanas_del_dashboard(self):
        for clave in ('activos', 'altas', 'bajas', 'unidades', 'departamentos', 'salario', 'plazas'):
            ruta = reverse('dashboard_ventana_excel', args=[clave])
            with self.subTest(clave):
                self.assertRegex(texto_de(self.bajar(self.admin, ruta)), PROVINCIAL)
                texto = texto_de(self.bajar(self.moderador, ruta))
                self.assertNotRegex(texto, PROVINCIAL)
                self.assertRegex(texto, r'Reporte de 2 unidades · (Unidad A, División P|División P, Unidad A)')

    def test_informe_inteligente(self):
        datos = {'modelo_raiz': 'CAlta',
                 'configuracion': json.dumps({'campos': ['nombre_completo'], 'filtros': []})}
        for nombre in ('exportar_excel', 'exportar_pdf', 'exportar_word'):
            with self.subTest(nombre):
                ruta = reverse('informe_inteligente:' + nombre)
                self.client.force_login(self.admin)
                r = self.client.post(ruta, datos)
                self.assertEqual(r.status_code, 200)
                self.assertIn('Todas las unidades', texto_de(r))
                self.client.force_login(self.moderador)
                texto = texto_de(self.client.post(ruta, datos))
                self.assertNotIn('Todas las unidades', texto)
                self.assertRegex(texto, r'Unidad A, División P|División P, Unidad A')

    # --- Documentos que no decían de qué unidades eran ----------------------------

    def test_sabana_de_contratos_lo_dice_en_una_hoja_aparte(self):
        ruta = reverse('exportar_contratos_excel')
        for usuario, datos, unidades in (
                (self.admin, {}, 'Toda la Empresa'), (self.moderador, {}, 'Unidad A, División P'),
                (self.moderador, {'unidad': self.unidad_a.pk}, 'Unidad A')):
            with self.subTest(usuario=usuario.username, datos=datos):
                libro = load_workbook(io.BytesIO(self.bajar(usuario, ruta, **datos).content))
                self.assertEqual(libro.sheetnames, ['Trabajadores Activos', 'Información'])
                self.assertEqual(libro.active.title, 'Trabajadores Activos')
                self.assertEqual(libro['Trabajadores Activos']['A1'].value, 'No. Expediente')
                filas = {f[0]: f[1] for f in libro['Información'].iter_rows(values_only=True)}
                self.assertEqual(list(filas), ['Unidades', 'Exportado por', 'Generado'])
                self.assertEqual((filas['Unidades'], filas['Exportado por']), (unidades, usuario.username))

    def test_word_de_trabajadores_por_ueb_lo_dice_bajo_el_mes(self):
        ruta = reverse('exportar_resumen_ueb_word')
        for usuario, datos, unidades in (
                (self.admin, {}, 'Toda la Empresa'), (self.moderador, {}, 'Unidad A, División P'),
                (self.admin, {'ueb': self.unidad_b.pk}, 'Unidad B')):
            with self.subTest(usuario=usuario.username, datos=datos):
                doc = Document(io.BytesIO(self.bajar(usuario, ruta, **datos).content))
                self.assertRegex(doc.paragraphs[0].text, r'Año: \d{4}\nUnidades: %s$' % unidades)

    def test_subsanacion_lo_dice_al_final_de_la_linea_gris(self):
        for usuario, unidades in ((self.admin, 'Toda la Empresa'), (self.moderador, 'Unidad A, División P')):
            with self.subTest(usuario.username):
                libro = load_workbook(io.BytesIO(
                    self.bajar(usuario, reverse('subsanacion:exportar_excel')).content))
                self.assertTrue(libro.active['A2'].value.endswith(' · Unidades: ' + unidades))
                self.assertIn('Unidades: ' + unidades,
                              texto_de(self.bajar(usuario, reverse('subsanacion:exportar_pdf'))))


class TrabajadoresPorUEBSoloLasSuyasTests(BaseDocumentos):
    """Salían las 33 unidades, con un 0 en las que la cuenta no puede ver: parecía que
    allí no trabajaba nadie (24-12-2026)."""

    def filas(self, usuario, **datos):
        r = self.bajar(usuario, reverse('informe_trabajadores_ueb'), **datos)
        return [(d['nombre'], d['total']) for d in r.context['datos_uebs']]

    def test_quien_ve_la_empresa_sigue_viendo_todas(self):
        todas = [('Unidad A', 1), ('Unidad B', 1), ('División P', 0)]
        self.assertEqual(self.filas(self.admin), todas)
        self.assertEqual(self.filas(self.observador), todas)

    def test_el_moderador_ve_solo_las_suyas_aunque_alguna_tenga_cero(self):
        self.assertEqual(self.filas(self.moderador), [('Unidad A', 1), ('División P', 0)])
        self.assertEqual(self.filas(self.de_una), [('Unidad A', 1)])
        self.assertEqual(self.filas(self.sin_nada), [])
        self.assertEqual(self.filas(self.de_una, ueb=self.unidad_b.pk), [('Unidad A', 0)])

    def test_con_solo_una_subunidad_sale_su_principal(self):
        self.contratar(self.nueva_persona(9, 'Paula'), self.cargo_p1)
        self.de_una.unidades.set([self.unidad_p1])
        self.assertEqual(self.filas(self.de_una), [('División P', 1)])

    def test_con_un_mes_cerrado(self):
        servicios.declarar_actualizada(self.unidad_a, self.admin, hoy=date(2026, 9, 22))
        servicios.declarar_actualizada(self.unidad_b, self.admin, hoy=date(2026, 9, 22))
        mes = {'fuente': 'cierre', 'periodo': '2026-09'}
        self.assertIn(('Unidad B', 1), self.filas(self.admin, **mes))
        self.assertEqual(self.filas(self.de_una, **mes), [('Unidad A', 1)])

    def test_los_documentos_tampoco_nombran_las_ajenas(self):
        for formato in ('excel', 'pdf', 'word'):
            ruta = reverse('exportar_resumen_ueb_' + formato)
            with self.subTest(formato):
                self.assertIn('Unidad B', texto_de(self.bajar(self.admin, ruta)))
                texto = texto_de(self.bajar(self.de_una, ruta))
                self.assertIn('Unidad A', texto)
                self.assertNotIn('Unidad B', texto)
                self.assertNotIn('División P', texto)

    def test_sin_trabajadores_los_documentos_salen(self):
        """El Excel daba error 500: no hay «Mayor plantilla» que nombrar."""
        for formato in ('excel', 'pdf', 'word'):
            with self.subTest(formato):
                self.bajar(self.sin_nada, reverse('exportar_resumen_ueb_' + formato))
        texto = texto_de(self.bajar(self.sin_nada, reverse('exportar_resumen_ueb_excel')))
        self.assertIn('Mayor plantilla 0 —', texto)


class AltasBajasLargoTests(BaseDePersonas):
    """El PDF de toda la empresa daba error 500: las celdas unidas de arriba abajo no
    dejan partir la tabla de resumen, y con muchos cargos no cabe en una página."""

    def test_el_pdf_sale_con_muchos_cargos_y_las_mismas_cifras(self):
        for i in range(90):
            cargo = NCargo.objects.create(descripcion='Cargo largo %03d' % i, cat_ocupacional='TEC',
                                          grupo_escala=self.grupo, salario_basico=4000)
            plaza = CargoPlantilla.objects.create(ncargo=cargo, departamento=self.cargo_a.departamento,
                                                  cant_aprobada=1, orden_informe=i + 2)
            persona = Aspirante.objects.create(
                nombre='Persona', papellido='Pérez', sapellido='Prueba', nivel_educ='SA', sexo='F',
                raza='BL', estado='ACTIVO', doc_identidad='900102%05d' % i,
                provincia=self.provincia, municipio=self.municipio)
            self.contratar(persona, plaza)
        self.client.force_login(self.admin)
        r = self.client.get(reverse('exportar_altas_bajas_pdf'), {'mes': 3, 'anno': 2024})
        self.assertEqual(r.status_code, 200)
        texto = texto_de(r)
        for i in (0, 45, 89):
            self.assertIn('Cargo largo %03d' % i, texto)
        # Las 90 y las dos personas de base, una sola vez en el resumen de altas.
        self.assertEqual(texto.count('----- 92 0 '), 1)
