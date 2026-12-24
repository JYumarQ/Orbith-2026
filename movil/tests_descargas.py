"""Descargas desde el teléfono: el mismo archivo que en el PC, y apuntadas en Auditoría."""

import re
import zipfile
from datetime import date
from io import BytesIO
from unittest.mock import patch

from django.http import HttpResponse
from django.test import Client
from django.urls import reverse
from openpyxl import load_workbook

from auditoria.models import AccionAuditoria, EventoAuditoria
from bolsa.models import Aspirante
from cierres import servicios
from configuracion.models import Configuracion
from contratos.models import CAlta
from movil.armazon import direccion_movil
from movil.sesion import CLAVE_MES
from movil.tests_plantilla import BaseFase2
from nomencladores.models import NCargo
from ranking.models import Actividad, ActividadXP
from strorganizativa.models import CargoPlantilla

EXCEL = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
WORD = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'


def contenido(respuesta):
    """Lo que se lee en el archivo, sin la hora a la que se hizo."""
    datos, tipo = respuesta.content, respuesta['Content-Type']
    if tipo == EXCEL:
        libro = load_workbook(BytesIO(datos))
        leido = [(hoja.title, [[c for c in fila] for fila in hoja.iter_rows(values_only=True)]) for hoja in libro]
    elif tipo == WORD:
        archivo = zipfile.ZipFile(BytesIO(datos))
        leido = [re.sub(r'<[^>]+>', '|', archivo.read(n).decode()) for n in sorted(archivo.namelist())
                 if re.match(r'word/(document|header|footer)', n)]
    else:
        from pypdf import PdfReader
        leido = [p.extract_text() for p in PdfReader(BytesIO(datos)).pages]
    return re.sub(r'\d{1,2}:\d{2}(:\d{2})?( ?[ap]\.? ?m\.?)?', 'HORA', repr(leido), flags=re.I)


class BaseDescargas(BaseFase2):

    def apuntadas(self):
        return EventoAuditoria.objects.filter(accion=AccionAuditoria.DESCARGA_TELEFONO)

    def en_el_pc(self, usuario, direccion, **datos):
        pc = Client()
        pc.force_login(usuario)
        r = pc.get(direccion, datos)
        self.assertEqual(r.status_code, 200, direccion)
        return r

    def assertMismoArchivo(self, telefono, pc):
        self.assertEqual(telefono['Content-Type'], pc['Content-Type'])
        self.assertEqual(contenido(telefono), contenido(pc))


class RegistroDeDescargasTest(BaseDescargas):

    def test_se_apunta_una_vez_con_lo_que_se_descargo(self):
        self.entrar(self.observador)
        self.elegir(self.unidad_a, self.unidad_b)
        r = self.ver('bajar_resumen')
        self.assertEqual(r['Content-Type'], EXCEL)
        self.assertIn('attachment', r['Content-Disposition'])
        self.assertIn('no-store', r['Cache-Control'])
        evento = self.apuntadas().get()
        self.assertEqual((evento.usuario, evento.modulo, evento.descriptor),
                         (self.observador, 'movil', 'Resumen de la plantilla'))
        self.assertEqual(evento.datos_despues, {
            'Documento': 'Resumen de la plantilla', 'Formato': 'Excel', 'Período': 'Información actual',
            'Unidades': 'Unidad A, Unidad B'})

    def test_dice_el_mes_y_el_alcance(self):
        servicios.declarar_actualizada(self.unidad_a, self.admin, hoy=date(2026, 9, 22))
        self.entrar(self.admin)
        self.client.post(reverse('movil:mes'), {'mes': '2026-09'})
        self.assertEqual(self.client.session[CLAVE_MES], '2026-09')
        self.ver('bajar_resumen')
        datos = self.apuntadas().get().datos_despues
        self.assertEqual(datos['Período'], 'Cierre de Septiembre 2026')
        self.assertEqual(datos['Unidades'], 'Toda la Empresa')

    def test_si_falla_lo_dice_y_no_se_apunta(self):
        self.entrar(self.admin)
        casos = ({'side_effect': ValueError('detalle interno')},
                 {'return_value': HttpResponse('Error al generar: detalle interno', status=500)},
                 {'return_value': HttpResponse('detalle interno')})
        for caso in casos:
            with self.subTest(caso), patch('informes_anexo.views.ResumenExcelView.get', **caso):
                if 'side_effect' in caso:
                    with self.assertLogs('movil.descargas', 'ERROR'):
                        r = self.ver('bajar_resumen', estado=500)
                else:
                    r = self.ver('bajar_resumen', estado=500)
                self.assertContains(r, 'No se pudo crear el archivo', status_code=500)
                self.assertNotContains(r, 'detalle interno', status_code=500)
        self.assertFalse(self.apuntadas().exists())

    def test_no_suma_ranking_y_en_el_pc_si(self):
        descargas = ActividadXP.objects.filter(actividad=Actividad.DESCARGA)
        self.entrar(self.observador)
        self.ver('bajar_resumen')
        self.assertFalse(descargas.exists())
        self.en_el_pc(self.observador, reverse('informes_anexo:resumen_excel'))
        self.assertEqual(descargas.count(), 1)

    def test_sin_la_marca_del_telefono_no_descarga(self):
        self.client.force_login(self.admin)
        self.assertRedirects(self.client.get(reverse('movil:bajar_resumen')), reverse('movil:entrar'))
        self.assertFalse(self.apuntadas().exists())

    def test_al_entrar_no_se_vuelve_a_una_descarga(self):
        self.assertEqual(direccion_movil(reverse('movil:bajar_resumen')), '')
        self.assertEqual(direccion_movil(reverse('movil:resumen')), reverse('movil:resumen'))

    def test_solo_con_una_direccion_normal(self):
        self.entrar(self.admin)
        self.assertEqual(self.client.post(reverse('movil:bajar_resumen')).status_code, 405)

    def test_auditoria_la_ensena(self):
        self.entrar(self.observador)
        self.ver('bajar_resumen')
        r = self.en_el_pc(self.admin, reverse('auditoria:index'), accion='DTE', modulo='movil')
        self.assertContains(r, 'Descarga desde el teléfono')
        self.assertContains(r, 'Resumen de la plantilla')
        self.assertIn(('movil', 'Teléfono'), r.context['opciones_filtro']['modulos'])


class DescargasDeLaFase2Test(BaseDescargas):

    ANEXOS = (('17', 'anexo17_excel'), ('17-1', 'anexo17_1_excel'), ('17-2', 'anexo17_2_excel'),
              ('juntos', 'anexo_excel_combinado'))

    def test_resumen_igual_que_en_el_pc_hoy_y_con_cierre(self):
        servicios.declarar_actualizada(self.unidad_a, self.admin, hoy=date(2026, 9, 22))
        self.entrar(self.observador)
        for mes, consulta in (('', {}), ('2026-09', {'fuente': 'cierre', 'periodo': '2026-09'})):
            with self.subTest(mes=mes):
                self.client.post(reverse('movil:mes'), {'mes': mes})
                self.assertMismoArchivo(self.ver('bajar_resumen'), self.en_el_pc(
                    self.observador, reverse('informes_anexo:resumen_excel'), **consulta))

    def test_resumen_y_cierres_solo_para_su_rol(self):
        cierre = servicios.declarar_actualizada(self.unidad_b, self.admin, hoy=date(2026, 9, 22))
        self.entrar(self.moderador)
        self.ver('bajar_resumen', estado=403)
        self.ver('bajar_resumen_cifra', estado=403)
        self.ver('bajar_cierre_cifra', cierre.pk, cifra='aprobadas', estado=404)
        self.client.logout()
        self.entrar(self.observador)
        self.ver('bajar_cierre_cifra', cierre.pk, cifra='aprobadas', estado=403)
        self.assertFalse(self.apuntadas().exists())

    def test_anexos_iguales_que_en_el_pc_para_cada_rol(self):
        for usuario in (self.admin, self.observador, self.moderador):
            self.entrar(usuario)
            for clave, ruta in self.ANEXOS:
                with self.subTest(usuario=usuario.username, anexo=clave):
                    self.assertMismoArchivo(self.ver('bajar_anexo', clave),
                                            self.en_el_pc(usuario, reverse('informes_anexo:' + ruta)))
            self.client.logout()
        self.assertEqual(self.apuntadas().count(), 12)

    def test_anexo_con_una_subunidad_trae_su_unidad_principal_y_no_la_empresa(self):
        self.entrar(self.admin)
        self.elegir(self.unidad_p1)
        for clave, ruta in self.ANEXOS:
            with self.subTest(clave):
                archivo = self.ver('bajar_anexo', clave)
                self.assertMismoArchivo(archivo, self.en_el_pc(
                    self.admin, reverse('informes_anexo:' + ruta), uo=self.principal.pk))
                self.assertNotRegex(contenido(archivo), r'Unidad A\b')
        self.assertContains(self.ver('anexo17'), 'División P completa')
        self.assertEqual(self.apuntadas().first().datos_despues['Unidades'], 'División P')

    def test_anexo_no_hace_caso_de_lo_escrito_a_mano(self):
        self.entrar(self.moderador)
        limpio = contenido(self.ver('bajar_anexo', '17'))
        self.assertEqual(contenido(self.ver('bajar_anexo', '17', uo=self.unidad_b.pk, q='zzz')), limpio)
        self.ver('bajar_anexo', '18', estado=404)

    def test_listas_de_inicio_iguales_que_en_el_dashboard(self):
        self.entrar(self.moderador)
        for clave, consulta in (('activos', {}), ('activos', {'sexo': 'F'}), ('altas', {}), ('bajas', {})):
            with self.subTest(clave=clave, consulta=consulta):
                self.assertMismoArchivo(
                    self.ver('bajar_lista', clave, **consulta),
                    self.en_el_pc(self.moderador, reverse('dashboard_ventana_excel', args=[clave]), **consulta))
        self.ver('bajar_lista', 'salario', estado=404)

    def test_listas_de_cifras_iguales_que_en_el_pc(self):
        cierre = servicios.declarar_actualizada(self.unidad_a, self.admin, hoy=date(2026, 9, 22))
        self.entrar(self.admin)
        casos = (('bajar_resumen_cifra', (), 'informes_anexo:resumen_cifra', {'columna': 'cubiertas'}),
                 ('bajar_resumen_cifra', (), 'informes_anexo:resumen_cifra', {'columna': 'vacantes'}),
                 ('bajar_anexo_cifra', (), 'informes_anexo:cifra_anexo', {'cat': 'obreros'}),
                 ('bajar_anexo_cifra', (), 'informes_anexo:cifra_anexo', {'cargo': self.cargo_a.pk}),
                 ('bajar_cierre_cifra', (cierre.pk,), 'cifra_cierre_excel', {'cifra': 'trabajadores'}))
        for aqui, args, alli, consulta in casos:
            with self.subTest(aqui=aqui, consulta=consulta):
                self.assertMismoArchivo(self.ver(aqui, *args, **consulta), self.en_el_pc(
                    self.admin, reverse(alli, args=args), excel='1', **consulta))

    def test_la_lista_de_un_anexo_con_subunidad_trae_solo_lo_que_se_ve(self):
        self.entrar(self.admin)
        self.elegir(self.unidad_p1)
        texto = contenido(self.ver('bajar_anexo_cifra'))
        self.assertIn('Brigada P1', texto)
        self.assertNotIn('Unidad A', texto)

    def test_boton_y_aviso_solo_donde_tocan(self):
        """El aviso, si el archivo lleva datos de personas; sin nada que bajar, no hay botón."""
        self.entrar(self.admin)
        aviso, hoja = 'Lleva datos personales', 'id="hoja-bajar"'
        for con_aviso, pagina in (
                (False, self.ver('resumen')), (False, self.ver('anexo17')), (False, self.ver('anexo17_1')),
                (True, self.ver('anexo17_2')), (True, self.ver('lista', 'activos')),
                (True, self.ver('resumen_cifra', columna='cubiertas')),
                (False, self.ver('resumen_cifra', columna='vacantes'))):
            self.assertContains(pagina, hoja, count=1)
            (self.assertContains if con_aviso else self.assertNotContains)(pagina, aviso)
        self.assertContains(self.ver('lista', 'activos', sexo='F'),
                            reverse('movil:bajar_lista', args=['activos']) + '?sexo=F')
        self.elegir(self.principal)
        self.assertNotContains(self.ver('lista', 'altas'), hoja)

    def test_cuenta_sin_unidades_no_descarga(self):
        from usuarios.models import CustomUser
        sin_nada = CustomUser.objects.create_user(username='sin_f3', password='x', es_moderador=True)
        self.entrar(sin_nada)
        self.assertContains(self.ver('bajar_anexo', '17'), 'Tu cuenta no tiene unidades asignadas')
        self.assertFalse(self.apuntadas().exists())


class DocumentosDelTrabajadorTest(BaseDescargas):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Configuracion.objects.create(nombre_empresa='Empresa Prueba', direccion='Calle 1',
                                     provincia_entidad=cls.provincia)
        cls.mov_a = cls.mover(cls.contrato_a, cls.unidad_a, cls.unidad_a)
        cls.mov_b = cls.mover(cls.contrato_b, cls.unidad_b, cls.unidad_b)

    def test_historico_igual_que_en_el_pc_y_se_baja(self):
        self.entrar(self.moderador)
        r = self.ver('bajar_historico', self.de_a.pk)
        self.assertMismoArchivo(r, self.en_el_pc(
            self.moderador, reverse('exportar_historico_pdf', args=[self.de_a.pk])))
        self.assertTrue(r['Content-Disposition'].startswith('attachment'))
        evento = self.apuntadas().get()
        self.assertEqual(evento.descriptor, 'Histórico laboral de Ana Pérez Prueba')
        self.assertEqual(evento.objeto_afectado, self.de_a)
        self.assertEqual(evento.unidad, self.unidad_a)
        self.assertEqual(evento.datos_despues['Unidades'], 'Unidad A')
        self.assertNotIn(self.de_a.doc_identidad, repr(evento.datos_despues) + evento.descriptor)

    def test_movimiento_igual_que_en_el_pc(self):
        self.entrar(self.moderador)
        self.assertMismoArchivo(self.ver('bajar_movimiento', self.mov_a.pk), self.en_el_pc(
            self.moderador, reverse('imprimir_movimiento', args=[self.mov_a.pk])))
        self.assertIn('de Ana Pérez Prueba', self.apuntadas().get().descriptor)

    def test_lo_ajeno_y_lo_que_no_existe_404(self):
        self.entrar(self.moderador)
        self.ver('bajar_historico', self.de_b.pk, estado=404)
        self.ver('bajar_movimiento', self.mov_b.pk, estado=404)
        for ruta in ('contrato', 'contrato_listo', 'bajar_contrato'):
            self.ver(ruta, self.contrato_b.pk, estado=404)
            self.ver(ruta, 999999, estado=404)
        r = self.client.post(reverse('movil:contrato_listo', args=[self.contrato_b.pk]), self.datos())
        self.assertEqual(r.status_code, 404)
        self.assertFalse(self.apuntadas().exists())

    def test_la_ficha_ofrece_sus_documentos(self):
        self.entrar(self.admin)
        r = self.ver('ficha', self.de_a.pk)
        for enlace in (reverse('movil:bajar_historico', args=[self.de_a.pk]),
                       reverse('movil:bajar_movimiento', args=[self.mov_a.pk]),
                       reverse('movil:contrato', args=[self.contrato_a.pk])):
            self.assertContains(r, 'href="%s"' % enlace)
        # De baja no hay contrato que imprimir; sin contrato ni histórico, nada.
        self.assertNotContains(self.ver('ficha', self.se_fue.pk), '/movil/contrato/')
        nueva = self.ver('ficha', self.nueva_persona(60, 'Nueva', estado='ASPIRANTE').pk)
        self.assertNotContains(nueva, '/movil/contrato/')
        self.assertNotContains(nueva, '/movil/descargar/')

    # --- Contrato y modificación ---

    def datos(self, **extra):
        return {'tipo_documento': 'creacion', 'firma_cuadro': self.cuadro().pk, 'fecha_efectiva': '2026-12-01',
                'jornada_texto': 'Lunes a Viernes', 'periodo_pago': 'Mensual',
                'municipio_entidad': self.municipio.pk, **extra}

    def cuadro(self):
        persona = Aspirante.objects.filter(nombre='Gloria').first()
        if persona is None:
            persona = self.nueva_persona(50, 'Gloria')
            jefe = NCargo.objects.create(descripcion='Director Prueba', cat_ocupacional='CDI',
                                         grupo_escala=self.grupo, salario_basico=9000)
            self.contratar(persona, CargoPlantilla.objects.create(
                ncargo=jefe, departamento=self.cargo_a.departamento, cant_aprobada=1, orden_informe=9))
        return persona

    def preparar(self, contrato, **extra):
        r = self.client.post(reverse('movil:contrato_listo', args=[contrato.pk]), self.datos(**extra))
        self.assertRedirects(r, reverse('movil:contrato_listo', args=[contrato.pk]))
        return self.ver('bajar_contrato', contrato.pk)

    def en_el_asistente(self, contrato, **extra):
        pc = Client()
        pc.force_login(self.admin)
        return pc.post(reverse('exportar_contrato_word', args=[contrato.pk]),
                       {**self.datos(**extra), 'provincia_entidad': self.provincia.pk})

    def test_contrato_y_modificacion_iguales_que_en_el_pc(self):
        self.entrar(self.admin)
        for extra, titulo in (({}, 'Contrato de trabajo'),
                              ({'tipo_documento': 'modificacion', 'observaciones': 'Cambio de cargo'},
                               'Modificación al contrato')):
            with self.subTest(titulo):
                archivo = self.preparar(self.contrato_a, **extra)
                self.assertMismoArchivo(archivo, self.en_el_asistente(self.contrato_a, **extra))
                self.assertIn('Municipio Prueba', contenido(archivo))
                self.assertEqual(self.apuntadas().first().descriptor, '%s de Ana Pérez Prueba' % titulo)

    def test_dos_contratos_seguidos_no_se_mezclan(self):
        self.entrar(self.admin)
        self.preparar(self.contrato_a, jornada_texto='Jornada de Ana')
        de_berta = contenido(self.preparar(self.contrato_b, jornada_texto='Jornada de Berta'))
        de_ana = contenido(self.ver('bajar_contrato', self.contrato_a.pk))
        self.assertIn('Jornada de Ana', de_ana)
        self.assertNotIn('Berta', de_ana)
        self.assertIn('Jornada de Berta', de_berta)

    def test_propone_lo_mismo_que_el_pc(self):
        self.entrar(self.admin)
        aqui = self.ver('contrato', self.contrato_a.pk).context
        alli = self.en_el_pc(self.admin, reverse('exportar_contrato_word', args=[self.contrato_a.pk])).context
        self.assertEqual(aqui['form'].initial, alli['form'].initial)
        self.assertEqual(aqui['municipio_unidad_id'], alli['municipio_unidad_id'])

    def test_lo_que_falta_se_dice_y_no_se_prepara(self):
        self.entrar(self.admin)
        direccion = reverse('movil:contrato_listo', args=[self.contrato_a.pk])
        for extra, aviso in (({'tipo_documento': 'modificacion'}, 'Debe indicar el motivo del cambio'),
                             ({'firma_cuadro': ''}, 'Elige quién firma'),
                             ({'municipio_entidad': 'x'}, 'Ese municipio no existe')):
            with self.subTest(aviso):
                r = self.client.post(direccion, self.datos(jornada_texto='Lo escrito', **extra))
                self.assertContains(r, aviso)
                self.assertContains(r, 'Lo escrito')
        self.assertRedirects(self.client.get(direccion), reverse('movil:contrato', args=[self.contrato_a.pk]))
        self.assertRedirects(self.client.get(reverse('movil:bajar_contrato', args=[self.contrato_a.pk])),
                             reverse('movil:contrato', args=[self.contrato_a.pk]))
        self.assertFalse(self.apuntadas().exists())

    def test_no_cambia_el_contrato(self):
        self.entrar(self.admin)
        antes = CAlta.objects.filter(pk=self.contrato_a.pk).values().get()
        self.preparar(self.contrato_a)
        self.assertEqual(CAlta.objects.filter(pk=self.contrato_a.pk).values().get(), antes)

    def test_al_volver_estan_los_datos_escritos(self):
        self.entrar(self.admin)
        self.preparar(self.contrato_a, jornada_texto='Turnos rotativos')
        self.assertContains(self.ver('contrato', self.contrato_a.pk), 'Turnos rotativos')
