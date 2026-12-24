"""El asistente del Informe Inteligente: lo que se monta en el teléfono es la misma
configuración que envía el PC. Y guardar y compartir."""

from datetime import date

from django.urls import reverse

from cierres import servicios
from contratos.models import CAlta
from informe_inteligente.metadata import OPERADORES_POR_TIPO, REGISTRO_MODELOS
from informe_inteligente.models import InformeFavorito, InformePersonalizado, UltimoInformeEjecutado
from informe_inteligente.views import guardar_informe
from movil.tests_inteligente import VACIA, BaseInteligente, de_unidades
from notificaciones.models import Notificacion
from progreso.models import TareaGuiaUsuario
from ranking.models import ActividadXP


class BaseAsistente(BaseInteligente):

    def setUp(self):
        self.entrar(self.admin)

    def enviar(self, ruta, *args, **datos):
        return self.client.post(reverse('movil:' + ruta, args=args), datos)

    def paso(self, numero, **datos):
        return self.enviar('inteligente_paso', numero, **datos)

    def configuracion(self):
        return self.borrador()['configuracion']


class PasosTest(BaseAsistente):

    def test_empieza_con_las_unidades_y_el_mes_de_la_app(self):
        servicios.declarar_actualizada(self.unidad_a, self.admin, hoy=date(2026, 9, 22))
        self.elegir(self.unidad_a, self.principal)
        self.enviar('mes', mes='2026-09')
        self.assertRedirects(self.client.get(reverse('movil:inteligente_nuevo')),
                             reverse('movil:inteligente_paso', args=[1]))
        self.assertEqual(self.configuracion()['filtros'], [de_unidades(self.unidad_a, self.principal)])
        self.assertEqual(self.borrador()['mes'], '2026-09')

    def test_de_principio_a_fin_igual_que_en_el_pc(self):
        self.client.get(reverse('movil:inteligente_nuevo'))
        r = self.ver('inteligente_paso', 1)
        for definicion in REGISTRO_MODELOS.values():
            self.assertContains(r, definicion['label'])
        self.assertRedirects(self.paso(1, ir='siguiente'), reverse('movil:inteligente_paso', args=[2]))
        self.assertRedirects(self.paso(2, campo=['cargo', 'edad', 'nombre_completo'], ir='siguiente',
                                       orden='nombre_completo,cargo,edad'),
                             reverse('movil:inteligente_paso', args=[3]))
        self.enviar('inteligente_filtro', 'sexo', operador='en_lista', valor=['M', 'F'])
        self.assertRedirects(self.paso(3, ir='siguiente'), reverse('movil:inteligente_paso', args=[4]))
        self.assertRedirects(self.paso(4, desglose=['unidad_organizativa', 'sexo'], tarjeta=['mujeres', 'total'],
                                       filas='raza', columnas='sexo', ordenar_por='edad', direccion='desc', ir='siguiente'),
                             reverse('movil:inteligente_resultado'))
        # El PC envía agrupaciones y tarjetas en el orden de su lista, y los datos en el que se marcan.
        self.assertEqual(self.configuracion(), {
            'campos': ['nombre_completo', 'cargo', 'edad'],
            'filtros': [{'campo': 'sexo', 'operador': 'en_lista', 'valor': ['M', 'F']}],
            'desglosar_por': ['sexo', 'unidad_organizativa'], 'tarjetas': ['total', 'mujeres'],
            'cruce': {'filas': 'raza', 'columnas': 'sexo'}, 'ordenar_por': 'edad', 'orden_direccion': 'desc'})
        self.assertComoEnElPC(self.admin, **self.configuracion())

    def test_el_orden_sin_javascript(self):
        """Lo ya marcado conserva su sitio y lo nuevo va al final."""
        self.poner(campos=['edad', 'cargo'])
        self.paso(2, campo=['nombre_completo', 'cargo', 'edad', 'inventado'])
        self.assertEqual(self.configuracion()['campos'], ['edad', 'cargo', 'nombre_completo'])

    def test_sin_datos_no_se_sigue(self):
        self.poner()
        r = self.paso(2, ir='siguiente')
        self.assertContains(r, 'Elige al menos un dato para seguir')
        self.assertRedirects(self.paso(2, ir='anterior'), reverse('movil:inteligente_paso', args=[1]))

    def test_cambiar_de_fuente_empieza_de_cero(self):
        self.poner(nombre='Mío', campos=['nombre_completo', 'cargo'], filtros=[
            de_unidades(self.unidad_a), {'campo': 'sexo', 'operador': 'igual', 'valor': 'F'}])
        self.paso(1, fuente='CAlta')
        self.assertEqual(self.configuracion()['campos'], ['nombre_completo', 'cargo'])
        self.assertRedirects(self.paso(1, fuente='CBaja'), reverse('movil:inteligente_paso', args=[1]))
        self.assertEqual(self.configuracion(), {**VACIA, 'filtros': [de_unidades(self.unidad_a)]})
        self.assertEqual((self.borrador()['fuente'], self.borrador()['nombre']), ('CBaja', ''))
        self.paso(1, fuente='Aspirante')
        self.assertEqual(self.configuracion(), VACIA)
        self.paso(1, fuente='Inventada')
        self.assertEqual(self.borrador()['fuente'], 'Aspirante')

    def test_quitar_un_dato_quita_su_orden(self):
        self.poner(campos=['cargo', 'edad'], ordenar_por='edad')
        self.paso(2, campo=['cargo'], ir='siguiente')
        self.assertEqual(self.configuracion()['ordenar_por'], '')

    def test_cruce_a_medias(self):
        self.poner(campos=['cargo'])
        for filas, columnas in (('raza', ''), ('sexo', 'sexo')):
            r = self.paso(4, filas=filas, columnas=columnas, ir='siguiente')
            self.assertContains(r, 'elige uno para las filas y otro distinto para las columnas')
        self.paso(4, ir='siguiente')
        self.assertIsNone(self.configuracion()['cruce'])

    def test_con_un_mes_no_se_ofrece_lo_que_no_guarda(self):
        servicios.declarar_actualizada(self.unidad_a, self.admin, hoy=date(2026, 9, 22))
        self.poner(mes='2026-09', campos=['cargo'])
        for numero in (2, 3, 4):
            self.assertNotContains(self.ver('inteligente_paso', numero), 'familia_cargo')
        self.assertContains(self.ver('inteligente_paso', 2), 'no se guardan en los cierres')
        self.poner(campos=['cargo'])
        self.assertContains(self.ver('inteligente_paso', 2), 'value="familia_cargo"')

    def test_los_pasos_existen_y_piden_borrador(self):
        self.assertRedirects(self.client.get(reverse('movil:inteligente_paso', args=[2])), reverse('movil:inteligente'))
        self.poner()
        self.ver('inteligente_paso', 5, estado=404)
        self.ver('inteligente_paso', 0, estado=404)

    def test_el_paso_4_resume_el_informe(self):
        self.poner(campos=['cargo', 'edad'], filtros=[
            de_unidades(self.unidad_a), {'campo': 'sexo', 'operador': 'diferente', 'valor': 'M'}])
        r = self.ver('inteligente_paso', 4)
        for texto in ('Contratos / Trabajadores Activos', 'Cargo, Edad', 'Sexo no es Masculino', 'Unidad A',
                      'Información actual'):
            self.assertContains(r, texto)


class FiltrosTest(BaseAsistente):

    def filtrar(self, campo, fuente='CAlta', **datos):
        self.poner(fuente, campos=['nombre_completo'] if fuente == 'CAlta' else ['cargo'])
        return self.enviar('inteligente_filtro', campo, **datos)

    def assertFiltro(self, campo, operador, valor, datos):
        r = self.filtrar(campo, operador=operador, **datos)
        self.assertRedirects(r, reverse('movil:inteligente_paso', args=[3]))
        self.assertEqual(self.configuracion()['filtros'], [{'campo': campo, 'operador': operador, 'valor': valor}])
        self.assertContains(self.ver('inteligente_paso', 3), REGISTRO_MODELOS['CAlta']['campos'][campo]['label'])
        self.assertComoEnElPC(self.admin, **self.configuracion())

    def test_cada_condicion_da_lo_mismo_que_en_el_pc(self):
        probadas = set()
        for campo, operador, valor, datos in (
                ('sexo', 'igual', 'F', {'valor': 'F'}), ('sexo', 'diferente', 'F', {'valor': 'F'}),
                ('sexo', 'en_lista', ['M', 'F'], {'valor': ['F', 'M']}),
                ('categoria_ocupacional', 'no_en_lista', ['Cuadro'], {'valor': ['Cuadro']}),
                ('raza', 'es_nulo', None, {}), ('raza', 'no_es_nulo', None, {'valor': 'BL'}),
                ('nombre_completo', 'igual', 'Ana Pérez Prueba', {'texto': ' Ana Pérez Prueba '}),
                ('nombre_completo', 'diferente', 'Ana', {'texto': 'Ana'}),
                ('nombre_completo', 'contiene', 'ana', {'texto': 'ana'}),
                ('direccion', 'es_nulo', None, {}), ('direccion', 'no_es_nulo', None, {}),
                ('edad', 'igual', '36', {'numero': '36'}), ('edad', 'diferente', '36', {'numero': '36'}),
                ('edad', 'mayor', '18', {'numero': '18'}), ('salario', 'menor', '4000.5', {'numero': '4000,5'}),
                ('edad', 'es_nulo', None, {}), ('edad', 'no_es_nulo', None, {}),
                ('fecha_alta', 'entre_fechas', {'desde': '2024-01-01', 'hasta': '2024-12-31'},
                 {'desde': '2024-01-01', 'hasta': '2024-12-31'}),
                ('fecha_nacimiento', 'entre_fechas', {'desde': '12-20', 'hasta': '1-5'},
                 {'desde_mes': '12', 'desde_dia': '20', 'hasta_mes': '1', 'hasta_dia': '5'}),
                ('fecha_nacimiento', 'mes', '1', {'mes': '1'}),
                ('fecha_nacimiento', 'semana', {'offset_semanas': -2}, {'semana': '-2'}),
                ('fecha_alta', 'mayor', '2024-01-01', {'fecha': '2024-01-01'}),
                ('fecha_alta', 'menor', '2024-01-01', {'fecha': '2024-01-01'}),
                ('fecha_alta', 'es_nulo', None, {}), ('fecha_alta', 'no_es_nulo', None, {}),
                ('mision', 'igual', 'false', {'si_no': 'false'})):
            with self.subTest(campo=campo, operador=operador):
                self.assertFiltro(campo, operador, valor, datos)
            probadas.add((REGISTRO_MODELOS['CAlta']['campos'][campo]['tipo'], operador))
        self.assertEqual(probadas, {(t, o) for t, lista in OPERADORES_POR_TIPO.items() for o in lista})

    def test_incompleto_o_imposible_avisa_y_no_se_annade(self):
        for campo, datos, aviso in (
                ('sexo', {'operador': 'en_lista'}, 'Marca al menos un valor'),
                ('sexo', {'operador': 'en_lista', 'valor': ['X']}, 'Marca al menos un valor'),
                ('sexo', {'operador': 'igual', 'valor': ['M', 'F']}, 'un solo valor'),
                ('sexo', {'operador': 'mayor', 'valor': 'M'}, 'Elige una condición'),
                ('sexo', {}, 'Elige una condición'),
                ('nombre_completo', {'operador': 'contiene', 'texto': '  '}, 'Escribe'),
                ('edad', {'operador': 'mayor', 'numero': 'mucho'}, 'Escribe un número'),
                ('edad', {'operador': 'mayor', 'numero': 'NaN'}, 'Escribe un número'),
                ('fecha_alta', {'operador': 'mayor', 'fecha': '2026-99-01'}, 'Pon la fecha'),
                ('fecha_alta', {'operador': 'entre_fechas', 'desde': '2026-01-01'}, 'Pon las dos fechas'),
                ('fecha_alta', {'operador': 'entre_fechas', 'desde': '2026-02-01', 'hasta': '2026-01-01'}, 'va antes'),
                ('fecha_nacimiento', {'operador': 'mes', 'mes': '13'}, 'Elige un mes'),
                ('fecha_nacimiento', {'operador': 'semana', 'semana': 'x'}, 'Elige una semana'),
                ('fecha_nacimiento', {'operador': 'entre_fechas', 'desde_mes': '1'}, 'Pon las dos fechas'),
                ('mision', {'operador': 'igual'}, 'Sí o No')):
            with self.subTest(campo=campo, datos=datos):
                self.assertContains(self.filtrar(campo, **datos), aviso)
                self.assertEqual(self.configuracion()['filtros'], [])

    def test_solo_se_ofrece_lo_que_se_puede_filtrar(self):
        self.poner(campos=['cargo'])
        r = self.ver('inteligente_paso', 3)
        self.assertContains(r, reverse('movil:inteligente_filtro', args=['sexo']))
        # La unidad se elige arriba, y el cumpleaños se filtra por la fecha de nacimiento.
        for campo in ('unidad_organizativa', 'cumpleanos', 'inventado'):
            self.assertNotContains(r, reverse('movil:inteligente_filtro', args=[campo]))
            self.ver('inteligente_filtro', campo, estado=404)

    def test_cambiar_y_quitar(self):
        self.poner(campos=['cargo'], filtros=[
            de_unidades(self.unidad_a), {'campo': 'sexo', 'operador': 'igual', 'valor': 'F'},
            {'campo': 'edad', 'operador': 'mayor', 'valor': '59'}])
        r = self.client.get(reverse('movil:inteligente_filtro', args=['edad']), {'n': 1})
        self.assertContains(r, 'value="59"')
        self.client.post(reverse('movil:inteligente_filtro', args=['edad']) + '?n=1',
                         {'operador': 'menor', 'numero': '30'})
        self.assertEqual(self.configuracion()['filtros'][2], {'campo': 'edad', 'operador': 'menor', 'valor': '30'})
        self.assertEqual(len(self.configuracion()['filtros']), 3)
        self.enviar('inteligente_quitar', n='0')
        self.assertEqual([f['campo'] for f in self.configuracion()['filtros']], ['unidad_organizativa', 'edad'])
        for malo in ('9', '-1', 'x'):
            self.assertRedirects(self.enviar('inteligente_quitar', n=malo), reverse('movil:inteligente_paso', args=[3]))
        self.assertEqual(len(self.configuracion()['filtros']), 2)

    def test_un_valor_escrito_a_mano_en_el_pc_no_se_pierde(self):
        self.poner(campos=['cargo'], filtros=[{'campo': 'cargo', 'operador': 'en_lista', 'valor': ['Cargo a mano']}])
        self.assertContains(self.client.get(reverse('movil:inteligente_filtro', args=['cargo']), {'n': 0}), 'Cargo a mano')
        self.client.post(reverse('movil:inteligente_filtro', args=['cargo']) + '?n=0',
                         {'operador': 'en_lista', 'valor': ['Cargo a mano', 'Especialista Prueba']})
        self.assertCountEqual(self.configuracion()['filtros'][0]['valor'], ['Cargo a mano', 'Especialista Prueba'])

    def test_lo_escrito_no_queda_en_la_direccion(self):
        r = self.filtrar('carne_identidad', operador='igual', texto=self.de_a.doc_identidad)
        self.assertNotIn(self.de_a.doc_identidad, r['Location'])
        self.assertNotIn(self.de_a.doc_identidad, self.ver('inteligente_resultado').request['QUERY_STRING'])


class GuardarYCompartirTest(BaseAsistente):

    def test_guardar_uno_nuevo_sale_en_el_pc(self):
        configuracion = self.poner(**self.LISTADO)
        self.assertRedirects(self.enviar('inteligente_guardar', nombre=' Mi plantilla '),
                             reverse('movil:inteligente_resultado'), fetch_redirect_response=False)
        informe = InformePersonalizado.objects.get()
        self.assertEqual((informe.nombre, informe.usuario, informe.modelo_raiz, informe.configuracion),
                         ('Mi plantilla', self.admin, 'CAlta', configuracion))
        self.assertTrue(InformeFavorito.objects.filter(usuario=self.admin, informe=informe).exists())
        self.assertEqual((self.borrador()['nombre'], self.borrador()['informe']), ('Mi plantilla', informe.pk))
        self.assertContains(self.ver('inteligente_resultado'), 'Guardado en tus favoritos')
        # No suma en el Ranking ni en la Guía, ni cambia el último informe que recuerda el PC.
        self.assertFalse(TareaGuiaUsuario.objects.exists())
        self.assertFalse(ActividadXP.objects.filter(usuario=self.admin).exists())
        self.assertFalse(UltimoInformeEjecutado.objects.exists())

    def test_cambios_o_uno_nuevo(self):
        informe = guardar_informe(self.admin, 'Mío', 'CAlta', self.LISTADO, 'Con descripción')
        self.client.get(reverse('movil:inteligente_guardado', args=[informe.pk]))
        self.assertNotContains(self.ver('inteligente_resultado'), 'Guardar los cambios')
        self.paso(2, campo=['nombre_completo'])
        self.assertContains(self.ver('inteligente_resultado'), 'Guardar los cambios')
        self.enviar('inteligente_guardar', nombre='Otro', como='cambios')
        informe.refresh_from_db()
        self.assertEqual((informe.nombre, informe.descripcion, informe.configuracion['campos']),
                         ('Mío', 'Con descripción', ['nombre_completo']))
        self.enviar('inteligente_guardar', nombre='Otro')
        self.assertEqual(sorted(InformePersonalizado.objects.values_list('nombre', flat=True)), ['Mío', 'Otro'])

    def test_no_se_toca_un_informe_ajeno(self):
        ajeno = guardar_informe(self.observador, 'Ajeno', 'CAlta', self.LISTADO)
        self.poner(informe=ajeno.pk, campos=['sexo'])
        self.enviar('inteligente_guardar', nombre='Robado', como='cambios')
        ajeno.refresh_from_db()
        self.assertEqual((ajeno.nombre, ajeno.configuracion), ('Ajeno', self.LISTADO))
        self.enviar('inteligente_compartir', destinatarios=[self.moderador.pk])
        self.assertFalse(Notificacion.objects.filter(object_id=str(ajeno.pk), titulo__startswith='Informe').exists())

    def test_nombres_que_no_valen(self):
        self.poner(**self.LISTADO)
        for nombre, aviso in (('', 'necesita un nombre'), ('x' * 151, '150 caracteres')):
            self.enviar('inteligente_guardar', nombre=nombre)
            self.assertContains(self.ver('inteligente_resultado'), aviso)
        self.assertNotContains(self.ver('inteligente_resultado'), '150 caracteres')
        self.assertFalse(InformePersonalizado.objects.exists())

    def test_compartir_con_varios(self):
        self.poner(**self.LISTADO)
        self.assertContains(self.ver('inteligente_resultado'), 'Guárdalo primero')
        self.enviar('inteligente_guardar', nombre='Para el equipo')
        r = self.ver('inteligente_resultado')
        self.assertContains(r, 'name="destinatarios" value="%s"' % self.moderador.pk)
        self.assertNotContains(r, 'name="destinatarios" value="%s"' % self.admin.pk)
        self.enviar('inteligente_compartir', destinatarios=[self.moderador.pk, self.observador.pk])
        self.assertContains(self.ver('inteligente_resultado'), 'Compartido con 2 personas')
        avisos = Notificacion.objects.filter(content_type__model='informepersonalizado')
        self.assertEqual({a.destinatario for a in avisos}, {self.moderador, self.observador})
        self.enviar('inteligente_compartir')
        self.assertContains(self.ver('inteligente_resultado'), 'Seleccione al menos un usuario')
        self.entrar(self.moderador)
        self.assertContains(self.ver('inteligente'), 'Para el equipo')
        # Cada uno ve solo lo suyo.
        informe = InformePersonalizado.objects.get()
        self.client.get(reverse('movil:inteligente_compartido', args=[informe.pk]))
        self.assertEqual(self.ver('inteligente_resultado').context['total_registros'],
                         CAlta.objects.exclude(cargo=self.cargo_b).count())
