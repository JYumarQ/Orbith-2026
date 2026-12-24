"""El Informe Inteligente en el teléfono: el mismo resultado que en el PC."""

import json
import re
from datetime import date
from unittest.mock import patch

from django.contrib.contenttypes.models import ContentType
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from auditoria.models import EventoAuditoria
from cierres import servicios
from informe_inteligente.metadata import PLANTILLAS_RAPIDAS, REGISTRO_MODELOS
from informe_inteligente.models import InformeFavorito, InformePersonalizado, UltimoInformeEjecutado
from informe_inteligente.views import guardar_informe
from movil.sesion import CLAVE_INTELIGENTE, CLAVE_MES
from movil.tests_descargas import BaseDescargas
from notificaciones.models import Notificacion
from progreso.models import TareaGuiaUsuario
from ranking.models import ActividadXP
from usuarios.middleware import CLAVE_ACTIVIDAD

VACIA = {'campos': [], 'filtros': [], 'desglosar_por': [], 'tarjetas': [], 'cruce': None,
         'ordenar_por': '', 'orden_direccion': 'asc'}


def de_unidades(*unidades):
    return {'campo': 'unidad_organizativa', 'operador': 'en_lista', 'valor': [u.descripcion for u in unidades]}


class BaseInteligente(BaseDescargas):

    LISTADO = {**VACIA, 'campos': ['nombre_completo', 'cargo', 'fecha_alta', 'sexo'], 'ordenar_por': 'cargo',
               'desglosar_por': ['sexo', 'unidad_organizativa'], 'tarjetas': ['total', 'mujeres'],
               'cruce': {'filas': 'raza', 'columnas': 'sexo'}}

    def entrar(self, usuario):
        # Con una sesión abierta, la entrada no cambia de cuenta.
        self.client.logout()
        return super().entrar(usuario)

    def pc(self, usuario, ruta, fuente, configuracion, mes='', **extra):
        cliente = Client()
        cliente.force_login(usuario)
        return cliente.post(reverse('informe_inteligente:' + ruta), {
            'modelo_raiz': fuente, 'configuracion': json.dumps(configuracion), 'periodo': mes, **extra})

    def poner(self, fuente='CAlta', mes='', nombre='', informe=None, **cambios):
        """Deja un informe a medio hacer en la sesión, sin pasar por el asistente."""
        sesion = self.client.session
        sesion[CLAVE_INTELIGENTE] = {'fuente': fuente, 'configuracion': {**VACIA, **cambios}, 'mes': mes,
                                     'nombre': nombre, 'informe': informe, 'perdidos': []}
        sesion.save()
        return sesion[CLAVE_INTELIGENTE]['configuracion']

    def borrador(self):
        return self.client.session[CLAVE_INTELIGENTE]

    def assertComoEnElPC(self, usuario, fuente='CAlta', mes='', **cambios):
        configuracion = self.poner(fuente, mes, **cambios)
        aqui, pc = self.ver('inteligente_resultado'), self.pc(
            usuario, 'generar_vista_previa', fuente, configuracion, mes)
        self.assertEqual(pc.status_code, 200)
        for clave in ('indicadores', 'desgloses', 'cruce', 'campos_elegidos', 'total_registros'):
            self.assertEqual(aqui.context[clave], pc.context[clave], clave)
        self.assertEqual([f['valores'] for f in aqui.context['filas']], pc.context['filas'])
        return aqui


class EntradaTest(BaseInteligente):

    def test_esta_en_el_menu_de_todos(self):
        for usuario in (self.admin, self.moderador, self.observador):
            self.entrar(usuario)
            r = self.ver('inteligente')
            self.assertContains(r, 'class="m on" href="%s"' % reverse('movil:inteligente'))
            self.assertContains(r, 'Crear informe')

    def test_cada_uno_ve_solo_lo_suyo(self):
        propio = guardar_informe(self.moderador, 'Los míos', 'CAlta', self.LISTADO)
        ajeno = guardar_informe(self.admin, 'Secreto del jefe', 'CAlta', self.LISTADO)
        self.entrar(self.moderador)
        r = self.ver('inteligente')
        self.assertContains(r, 'Los míos')
        self.assertNotContains(r, 'Secreto del jefe')
        self.assertEqual(self.client.get(reverse('movil:inteligente_guardado', args=[propio.pk])).status_code, 302)
        for ruta in ('inteligente_guardado', 'inteligente_compartido'):
            self.assertContains(self.ver(ruta, ajeno.pk, estado=404), 'Esa página no existe', status_code=404)

    def test_compartidos_conmigo(self):
        informe = guardar_informe(self.admin, 'Para todos', 'CAlta', self.LISTADO)
        borrado = guardar_informe(self.admin, 'Ya no está', 'CAlta', self.LISTADO)
        for este in (informe, informe, borrado):
            Notificacion.objects.create(
                titulo='Informe compartido', mensaje='x', destinatario=self.moderador,
                content_type=ContentType.objects.get_for_model(InformePersonalizado), object_id=str(este.pk))
        borrado.delete()
        self.entrar(self.moderador)
        r = self.ver('inteligente')
        self.assertEqual([i.nombre for i in r.context['compartidos']], ['Para todos'])
        self.assertContains(r, '60 días')
        self.client.get(reverse('movil:inteligente_compartido', args=[informe.pk]))
        self.assertIsNone(self.borrador()['informe'])
        self.assertEqual(self.borrador()['nombre'], 'Para todos')

    def test_las_seis_plantillas_dan_lo_mismo_que_en_el_pc(self):
        self.entrar(self.admin)
        r = self.ver('inteligente')
        for plantilla in PLANTILLAS_RAPIDAS['CAlta']:
            enlace = reverse('movil:inteligente_plantilla', args=[plantilla['key']])
            self.assertContains(r, enlace)
            self.assertRedirects(self.client.get(enlace), reverse('movil:inteligente_resultado'))
            aqui = self.ver('inteligente_resultado')
            pc = self.pc(self.admin, 'generar_vista_previa', 'CAlta', plantilla['configuracion'])
            self.assertEqual(aqui.context['total_registros'], pc.context['total_registros'])
            self.assertEqual(aqui.context['desgloses'], pc.context['desgloses'])
            self.assertEqual([f['valores'] for f in aqui.context['filas']], pc.context['filas'])
        self.ver('inteligente_plantilla', 'no-existe', estado=404)

    def test_lo_guardado_abre_con_sus_unidades_y_la_informacion_actual(self):
        servicios.declarar_actualizada(self.unidad_a, self.admin, hoy=date(2026, 9, 22))
        informe = guardar_informe(self.admin, 'De B', 'CAlta', {**self.LISTADO, 'filtros': [de_unidades(self.unidad_b)]})
        self.entrar(self.admin)
        self.elegir(self.unidad_a)
        self.client.post(reverse('movil:mes'), {'mes': '2026-09'})
        self.client.get(reverse('movil:inteligente_guardado', args=[informe.pk]))
        r = self.ver('inteligente_resultado')
        self.assertContains(r, 'Unidad B')
        self.assertContains(r, 'Información actual')
        self.assertEqual(r.context['total_registros'], 1)
        # Cambiarlas aquí no toca ni el informe guardado ni el resto de la app.
        self.client.post(reverse('movil:inteligente_unidades'), {'uo': [self.unidad_a.pk]})
        self.client.post(reverse('movil:inteligente_mes'), {'mes': '2026-09'})
        self.assertEqual(self.borrador()['mes'], '2026-09')
        self.assertEqual(self.borrador()['configuracion']['filtros'], [de_unidades(self.unidad_a)])
        informe.refresh_from_db()
        self.assertEqual(informe.configuracion['filtros'], [de_unidades(self.unidad_b)])
        self.assertEqual(self.client.session[CLAVE_MES], '2026-09')
        self.assertContains(self.ver('plantilla'), 'Unidad A')

    def test_formas_antiguas_de_guardar(self):
        informe = guardar_informe(self.admin, 'Viejo', 'CAlta', {
            'campos': ['nombre_completo', 'edad'], 'desglosar_por': 'sexo', 'ordenar_por': 'cargo',
            'filtros': [{'campo': 'edad', 'operador': 'mayor', 'valor': 18},
                        {'campo': 'unidad_organizativa', 'operador': 'igual', 'valor': 'Unidad A'},
                        {'campo': 'cargo', 'operador': 'igual', 'valor': ''}]})
        self.entrar(self.admin)
        self.client.get(reverse('movil:inteligente_guardado', args=[informe.pk]))
        # Lo mismo que envía el PC después de cargarlo en sus paneles.
        self.assertEqual(self.borrador()['configuracion'], {
            **VACIA, 'campos': ['nombre_completo', 'edad'], 'desglosar_por': ['sexo'],
            'filtros': [de_unidades(self.unidad_a), {'campo': 'edad', 'operador': 'mayor', 'valor': '18'}]})

    def test_lo_que_ya_no_existe_se_dice(self):
        informe = guardar_informe(self.admin, 'Roto', 'CAlta', {
            'campos': ['nombre_completo', 'color_de_ojos'],
            'filtros': [{'campo': 'signo', 'operador': 'igual', 'valor': 'Leo'},
                        {'campo': 'unidad_organizativa', 'operador': 'en_lista', 'valor': ['Unidad Borrada']}]})
        self.entrar(self.admin)
        self.client.get(reverse('movil:inteligente_guardado', args=[informe.pk]))
        r = self.ver('inteligente_resultado')
        for falta in ('color_de_ojos', 'signo', 'Unidad Borrada', 'Cambiar datos o filtros'):
            self.assertContains(r, falta)

    def test_guardado_sin_nada_que_ensennar(self):
        informe = guardar_informe(self.admin, 'Roto', 'CAlta', {'campos': ['color_de_ojos']})
        fuente = guardar_informe(self.admin, 'Sin fuente', 'CAlta', {'campos': ['sexo']})
        InformePersonalizado.objects.filter(pk=fuente.pk).update(modelo_raiz='Nomina')
        self.entrar(self.admin)
        for este in (informe, fuente):
            self.client.get(reverse('movil:inteligente_guardado', args=[este.pk]))
            self.assertContains(self.ver('inteligente_resultado'), 'No se puede ver el informe')

    def test_cuenta_sin_unidades(self):
        self.moderador.unidades.clear()
        self.entrar(self.moderador)
        self.assertContains(self.ver('inteligente'), 'Tu cuenta no tiene unidades asignadas')


class ResultadoTest(BaseInteligente):

    def test_las_mismas_cifras_que_en_el_pc_para_cada_rol(self):
        for usuario, total in ((self.admin, 6), (self.observador, 6), (self.moderador, 5)):
            self.entrar(usuario)
            r = self.assertComoEnElPC(usuario, **self.LISTADO)
            self.assertEqual(r.context['total_registros'], total)
            self.assertComoEnElPC(usuario, **{**self.LISTADO, 'filtros': [de_unidades(self.unidad_a)]})

    def test_las_cinco_fuentes(self):
        self.mover(self.contrato_a, self.unidad_b, self.unidad_a)
        self.nueva_persona(60, 'Gema', estado='ASPIRANTE')
        for usuario in (self.admin, self.moderador):
            self.entrar(usuario)
            for fuente, definicion in REGISTRO_MODELOS.items():
                r = self.assertComoEnElPC(usuario, fuente, campos=list(definicion['campos']))
                self.assertContains(r, definicion['label'])

    def test_con_un_mes_cerrado(self):
        servicios.declarar_actualizada(self.unidad_a, self.admin, hoy=date(2026, 9, 22))
        self.entrar(self.admin)
        r = self.assertComoEnElPC(self.admin, mes='2026-09', **self.LISTADO)
        self.assertContains(r, 'Septiembre 2026')
        self.assertComoEnElPC(self.admin, 'CargoPlantilla', mes='2026-09', campos=['cargo', 'vacantes'],
                              desglosar_por=['plazas_por_unidad_organizativa'])

    def test_mes_que_no_guarda_un_dato(self):
        servicios.declarar_actualizada(self.unidad_a, self.admin, hoy=date(2026, 9, 22))
        self.entrar(self.admin)
        self.poner(mes='2026-09', campos=['nombre_completo', 'familia_cargo'])
        r = self.ver('inteligente_resultado')
        etiqueta = REGISTRO_MODELOS['CAlta']['campos']['familia_cargo']['label']
        self.assertContains(r, etiqueta)
        self.assertContains(r, 'Ver la información actual')
        self.assertNotContains(r, 'Descargar')

    def test_el_mes_solo_sale_donde_lo_hay(self):
        servicios.declarar_actualizada(self.unidad_a, self.admin, hoy=date(2026, 9, 22))
        self.entrar(self.admin)
        for fuente, mes, unidades in (('CAlta', True, True), ('CargoPlantilla', True, True), ('CBaja', False, True),
                                      ('Aspirante', False, False), ('TMovimiento', False, False)):
            # Aunque en el borrador quede un mes de cuando se miraba otra fuente.
            self.poner(fuente, mes='2026-09', campos=[list(REGISTRO_MODELOS[fuente]['campos'])[0]])
            r = self.ver('inteligente_resultado')
            self.assertEqual('data-abre="hoja-mes"' in r.content.decode(), mes, fuente)
            self.assertEqual('data-abre="hoja-unidades"' in r.content.decode(), unidades, fuente)

    def test_filas_que_se_abren_y_llevan_a_la_ficha(self):
        self.entrar(self.admin)
        self.poner(**self.LISTADO)
        r = self.ver('inteligente_resultado')
        self.assertContains(r, reverse('movil:ficha', args=[self.de_a.pk]))
        self.assertContains(r, '01/03/2024')
        fila = next(f for f in r.context['filas'] if f['persona'] == self.de_a.pk)
        self.assertEqual(fila['titulo'], fila['valores']['nombre_completo'])
        self.poner('CargoPlantilla', campos=['cargo', 'cant_aprobada'])
        self.assertNotContains(self.ver('inteligente_resultado'), 'Abrir su ficha')

    def test_treinta_por_pagina_sin_repetir(self):
        self.entrar(self.admin)
        configuracion = self.poner(campos=['no_expediente'])
        with patch('movil.vistas_inteligente.POR_PAGINA', 4):
            paginas = [self.client.get(reverse('movil:inteligente_resultado'), {'page': n}) for n in (1, 2)]
        aqui = [f['valores'] for r in paginas for f in r.context['filas']]
        self.assertEqual(aqui, self.pc(self.admin, 'generar_vista_previa', 'CAlta', configuracion).context['filas'])

    def test_unidades_ajenas_salen_en_cero_y_se_explica(self):
        self.entrar(self.moderador)
        r = self.assertComoEnElPC(self.moderador, **{**self.LISTADO, 'filtros': [de_unidades(self.unidad_b)]})
        self.assertEqual(r.context['total_registros'], 0)
        self.assertContains(r, 'no son de tu cuenta')

    def test_un_filtro_imposible_no_rompe_la_pantalla(self):
        self.entrar(self.admin)
        for campo, operador, valor in (('edad', 'mayor', 'mucho'),
                                       ('fecha_alta', 'entre_fechas', None), ('fecha_alta', 'mayor', '2026-99-99'),
                                       ('fecha_alta', 'mes', 'enero'), ('sexo', 'inventado', 'F')):
            with self.subTest(campo=campo, operador=operador):
                self.poner(campos=['nombre_completo'], filtros=[{'campo': campo, 'operador': operador, 'valor': valor}])
                r = self.ver('inteligente_resultado')
                self.assertContains(r, 'No se puede ver el informe')
                self.assertContains(r, 'Cambiar datos o filtros')

    def test_sin_borrador_se_vuelve_a_la_entrada(self):
        self.entrar(self.admin)
        self.assertRedirects(self.client.get(reverse('movil:inteligente_resultado')), reverse('movil:inteligente'))

    def test_una_pagina_lenta_no_deshace_lo_ultimo_que_se_toco(self):
        """Orbith apunta la última actividad en la sesión y Django la guarda entera al acabar la
        página: si mientras tanto se tocaba otra cosa, volvía lo de antes."""
        self.entrar(self.admin)
        self.poner(campos=['cargo'])
        sesion = self.client.session
        sesion[CLAVE_ACTIVIDAD] = 0 if sesion.get(CLAVE_ACTIVIDAD) is None else sesion[CLAVE_ACTIVIDAD] - 600
        sesion.save()

        def mientras_tanto(usuario):
            self.poner(campos=['edad'])
            return []

        with patch('movil.vistas_inteligente.compartidos_con', mientras_tanto):
            self.ver('inteligente')
        self.assertEqual(self.borrador()['configuracion']['campos'], ['edad'])
        self.assertGreater(self.client.session[CLAVE_ACTIVIDAD], sesion[CLAVE_ACTIVIDAD])

    def test_verlo_no_deja_rastro(self):
        self.entrar(self.admin)
        self.poner(**self.LISTADO)
        with CaptureQueriesContext(connection) as consultas:
            for ruta in ('inteligente', 'inteligente_resultado'):
                self.ver(ruta)
            self.client.get(reverse('movil:inteligente_plantilla', args=['cuadros']))
        self.assertEqual([q['sql'] for q in consultas if re.match(r'(INSERT|UPDATE|DELETE)', q['sql'])
                          and not re.search('django_session|ultima_actividad', q['sql'])], [])
        self.assertFalse(UltimoInformeEjecutado.objects.exists())


class DescargasInteligenteTest(BaseInteligente):

    def assertMismosDocumentos(self, usuario, fuente='CAlta', mes='', nombre='', **cambios):
        configuracion = self.poner(fuente, mes, nombre, **cambios)
        for formato in ('pdf', 'word', 'excel'):
            aqui = self.ver('bajar_inteligente', formato)
            pc = self.pc(usuario, 'exportar_' + formato, fuente, configuracion, mes, informe_nombre=nombre)
            self.assertMismoArchivo(aqui, pc)
            self.assertEqual(aqui['Content-Disposition'], pc['Content-Disposition'])

    def test_los_mismos_documentos_que_el_pc(self):
        servicios.declarar_actualizada(self.unidad_a, self.admin, hoy=date(2026, 9, 22))
        for usuario in (self.admin, self.moderador):
            self.entrar(usuario)
            self.assertMismosDocumentos(usuario, **self.LISTADO)
            self.assertMismosDocumentos(usuario, nombre='Con nombre', **{
                **self.LISTADO, 'filtros': [de_unidades(self.unidad_a)]})
        self.assertMismosDocumentos(self.moderador, mes='2026-09', **self.LISTADO)

    def test_se_apunta_en_auditoria(self):
        self.entrar(self.observador)
        self.poner(nombre='Mi lista', **{**self.LISTADO, 'filtros': [de_unidades(self.unidad_a, self.unidad_b)]})
        self.ver('bajar_inteligente', 'excel')
        self.assertEqual(self.apuntadas().get().datos_despues, {
            'Documento': 'Informe Inteligente: Mi lista', 'Formato': 'Excel', 'Período': 'Información actual',
            'Unidades': 'Unidad A, Unidad B'})
        self.poner('Aspirante', campos=['sexo'])
        self.ver('bajar_inteligente', 'pdf')
        ultimo = self.apuntadas().latest('fecha').datos_despues
        self.assertEqual(ultimo['Unidades'], 'Sin filtro de unidad')
        self.assertEqual(ultimo['Documento'], 'Informe Inteligente: Aspirantes (Bolsa de Empleo)')

    def test_informe_muy_grande(self):
        self.entrar(self.admin)
        configuracion = self.poner(**self.LISTADO)
        self.assertNotContains(self.ver('inteligente_descargar'), 'Solo el resumen')
        with patch('informe_inteligente.exportacion.LIMITE_DE_FILAS', 2):
            r = self.ver('inteligente_descargar')
            self.assertContains(r, 'Primeras 2 filas')
            self.assertContains(r, 'Solo el resumen')
            for modo in ('recortado', 'resumen'):
                aqui = self.client.get(reverse('movil:bajar_inteligente', args=['word']), {'modo': modo})
                self.assertMismoArchivo(aqui, self.pc(
                    self.admin, 'exportar_word', 'CAlta', configuracion, modo=modo))
            # El Excel sale siempre completo.
            aqui = self.client.get(reverse('movil:bajar_inteligente', args=['excel']), {'modo': 'resumen'})
            self.assertMismoArchivo(aqui, self.pc(self.admin, 'exportar_excel', 'CAlta', configuracion))

    def test_columnas_que_no_caben(self):
        self.entrar(self.admin)
        self.poner(campos=['nombre_completo'])
        self.assertNotContains(self.ver('inteligente_descargar'), 'no caben')
        self.poner(campos=list(REGISTRO_MODELOS['CAlta']['campos']))
        self.assertContains(self.ver('inteligente_descargar'), 'no caben')

    def test_lo_que_no_se_puede_bajar(self):
        self.entrar(self.admin)
        self.poner(**self.LISTADO)
        self.ver('bajar_inteligente', 'csv', estado=404)
        self.poner(campos=['nombre_completo'], filtros=[{'campo': 'edad', 'operador': 'mayor', 'valor': 'mucho'}])
        self.assertContains(self.ver('bajar_inteligente', 'pdf', estado=400), 'No se puede ver el informe',
                            status_code=400)
        self.assertFalse(self.apuntadas().exists())
