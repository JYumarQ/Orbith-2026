"""Desglose cruzado del Informe Inteligente (dos campos: uno en filas y otro en columnas).

Pedido el 21-12-2026: «desglose de totales con distribución de sexo por raza». Se hizo
para cualquier par de campos agrupables, con cantidad y % del total en cada casilla.

    python manage.py test informe_inteligente.tests_cruce
"""

import io
import json
from datetime import date

from django.test import TestCase
from django.urls import reverse

from usuarios.models import CustomUser


class DesgloseCruzadoTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        from bolsa.models import Aspirante
        from contratos.models import CAlta
        from nomencladores.models import (NCargo, NGrupoEscala, NMunicipio, NProvincia,
                                          NTipoContrato, NTipoUnidadOrganizativa)
        from strorganizativa.models import CargoPlantilla, Departamento, UnidadOrganizativa

        tipo = NTipoUnidadOrganizativa.objects.create(descripcion='UEB')
        unidad = UnidadOrganizativa.objects.create(
            descripcion='UEB Centro', tipo=tipo, grupo_nomina=1, orden_informe=1)
        departamento = Departamento.objects.create(
            descripcion='Produccion', unidad_organizativa=unidad, orden_informe=1)
        ncargo = NCargo.objects.create(
            descripcion='Operario', cat_ocupacional='OPE',
            grupo_escala=NGrupoEscala.objects.create(nivel='V'), salario_basico=3000)
        cargo = CargoPlantilla.objects.create(
            ncargo=ncargo, departamento=departamento, cant_aprobada=10, orden_informe=1)
        provincia = NProvincia.objects.create(nombre='Camaguey', siglas='CMG')
        municipio = NMunicipio.objects.create(nombre='Centro', provincia=provincia, siglas='CEN')
        tipo_contrato = NTipoContrato.objects.create(descripcion='Indeterminado', ocupa_plaza=True)

        # Blanca: 2 F y 1 M · Negra: 1 M · Mestiza: 1 F  → 5 en total (3 F, 2 M).
        personas = [('BL', 'F'), ('BL', 'F'), ('BL', 'M'), ('NE', 'M'), ('ME', 'F')]
        for numero, (raza, sexo) in enumerate(personas, start=1):
            aspirante = Aspirante.objects.create(
                nivel_educ='SA', nombre='Trab%d' % numero, papellido='Prueba',
                sapellido='Test', doc_identidad='%011d' % (90010100000 + numero),
                estado='ACTIVO', sexo=sexo, raza=raza,
                provincia=provincia, municipio=municipio)
            CAlta.objects.create(
                aspirante=aspirante, no_expediente='%05d' % numero, tipo=tipo_contrato,
                cargo=cargo, fecha_alta=date(2020, 1, 15), fecha_alta_entidad=date(2020, 1, 15))

        cls.admin = CustomUser.objects.create_user(
            username='admin_ii_cruce', password='x', es_admin=True)

    def _cruce(self, filas='raza', columnas='sexo'):
        from informe_inteligente import motor

        queryset, definicion = motor._construir_queryset_filtrado('CAlta', {'filtros': []}, self.admin)
        return motor.calcular_desglose_cruzado(queryset, definicion, filas, columnas, queryset.count())

    def test_raza_por_sexo_cuenta_cada_pareja(self):
        cruce = self._cruce()
        self.assertEqual(cruce['etiqueta_filas'], 'Raza')
        self.assertEqual(cruce['etiqueta_columnas'], 'Sexo')
        # Columnas de más a menos: F (3) y M (2); el sexo se escribe en sigla, como en la tabla.
        self.assertEqual([c['valor'] for c in cruce['columnas']], ['F', 'M'])
        self.assertEqual([c['cantidad'] for c in cruce['columnas']], [3, 2])
        # Filas de más a menos; a igualdad, por orden alfabético.
        tabla = {f['valor']: [c['cantidad'] for c in f['casillas']] + [f['cantidad']]
                 for f in cruce['filas']}
        self.assertEqual([f['valor'] for f in cruce['filas']], ['Blanca', 'Mestiza', 'Negra'])
        self.assertEqual(tabla, {'Blanca': [2, 1, 3], 'Mestiza': [1, 0, 1], 'Negra': [0, 1, 1]})
        self.assertEqual(cruce['total'], 5)

    def test_porcentajes_sobre_el_total_del_informe(self):
        cruce = self._cruce()
        blanca = cruce['filas'][0]
        self.assertEqual([c['porcentaje'] for c in blanca['casillas']], [40.0, 20.0])
        self.assertEqual(blanca['porcentaje'], 60.0)
        self.assertEqual(cruce['columnas'][0]['porcentaje'], 60.0)
        self.assertEqual(cruce['porcentaje_total'], 100.0)

    def test_al_reves_tambien_cuadra(self):
        cruce = self._cruce(filas='sexo', columnas='raza')
        self.assertEqual([f['valor'] for f in cruce['filas']], ['F', 'M'])
        self.assertEqual([c['valor'] for c in cruce['columnas']], ['Blanca', 'Mestiza', 'Negra'])
        self.assertEqual(cruce['filas'][0]['casillas'][0]['cantidad'], 2)  # mujeres blancas

    def test_el_sexo_en_columnas_lleva_su_color(self):
        self.assertTrue(all(c['color'] for c in self._cruce()['columnas']))

    def test_hacen_falta_dos_campos_distintos(self):
        from informe_inteligente.motor import ConfiguracionInformeInvalida

        with self.assertRaises(ConfiguracionInformeInvalida):
            self._cruce(filas='sexo', columnas='sexo')
        with self.assertRaises(ConfiguracionInformeInvalida):
            self._cruce(filas='raza', columnas='')

    # ------------------------------------------------------------------ vistas

    def _post(self, nombre_url, cruce, **extra):
        self.client.force_login(self.admin)
        configuracion = {'campos': ['nombre_completo', 'sexo', 'raza'], 'filtros': []}
        if cruce is not None:
            configuracion['cruce'] = cruce
        datos = {'modelo_raiz': 'CAlta', 'configuracion': json.dumps(configuracion)}
        datos.update(extra)
        return self.client.post(reverse('informe_inteligente:' + nombre_url), datos)

    def test_la_vista_previa_muestra_la_tabla_cruzada(self):
        respuesta = self._post('generar_vista_previa', {'filas': 'raza', 'columnas': 'sexo'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'ii-cruce')
        self.assertContains(respuesta, 'Raza × sexo')

    def test_sin_cruce_no_hay_tabla(self):
        respuesta = self._post('generar_vista_previa', None)
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, 'ii-cruce')

    def test_un_solo_campo_da_un_aviso_y_no_un_error(self):
        respuesta = self._post('generar_vista_previa', {'filas': 'raza', 'columnas': ''})
        self.assertEqual(respuesta.status_code, 400)
        self.assertContains(respuesta, 'otro para las columnas', status_code=400)

    def test_el_excel_lleva_el_cruce_con_numeros(self):
        import openpyxl

        respuesta = self._post('exportar_excel', {'filas': 'raza', 'columnas': 'sexo'})
        self.assertEqual(respuesta.status_code, 200)
        hoja = openpyxl.load_workbook(io.BytesIO(respuesta.content))['Resumen']
        valores = [[c for c in fila] for fila in hoja.iter_rows(values_only=True)]
        cabecera = next(f for f in valores if 'Raza' in f and 'F' in f)
        blanca = next(f for f in valores if 'Blanca' in f)
        inicio = cabecera.index('F')
        # Solo cantidades (22-12-2026) y el % del total en su columna.
        self.assertEqual(blanca[inicio:inicio + 4], [2, 1, 3, 60.0])
        self.assertEqual(cabecera[inicio + 3], '% del total')
        total = next(f for f in valores if f[1] == 'Total')
        self.assertEqual(total[inicio:inicio + 4], [3, 2, 5, 100.0])
        de_las_columnas = next(f for f in valores if f[1] == '% del total')
        self.assertEqual(de_las_columnas[inicio:inicio + 3], [60.0, 40.0, 100.0])

    def test_el_word_y_el_pdf_salen_con_el_cruce(self):
        from docx import Document

        respuesta = self._post('exportar_word', {'filas': 'raza', 'columnas': 'sexo'})
        self.assertEqual(respuesta.status_code, 200)
        documento = Document(io.BytesIO(respuesta.content))
        textos = [p.text for p in documento.paragraphs]
        self.assertTrue(any('Raza × sexo' in t for t in textos), textos)

        respuesta = self._post('exportar_pdf', {'filas': 'raza', 'columnas': 'sexo'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta['Content-Type'], 'application/pdf')
