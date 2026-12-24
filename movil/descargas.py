"""Los archivos que se bajan desde el teléfono: los mismos que hace el PC.

Todas las direcciones empiezan por `/movil/descargar/` y se piden con GET, que es lo que
sabe descargar un teléfono. Aquí no se arma ningún documento: se llama a la vista del PC,
se comprueba que el archivo salió y se apunta en Auditoría.
"""

import logging
from copy import copy
from functools import wraps

from django.core.exceptions import PermissionDenied
from django.http import Http404, QueryDict
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_GET

from auditoria.models import AccionAuditoria
from auditoria.servicios import registrar
from bolsa.models import Aspirante
from cierres.periodos import desde_clave
from cierres.views import cifra_excel
from contratos.datos_persona import contrato_de
from contratos.models import TMovimiento
from contratos.views import (ExportarContratoWordView, ExportarHistoricoPDFView,
                             ModeloMovimientoDocxView, _persona_del_registro)
from core.nombres_descarga import nombre_de_persona
from dashboard.ventanas import VENTANAS, ventana_excel
from informe_inteligente.motor import ConfiguracionInformeInvalida
from informe_inteligente.views import documento as documento_inteligente
from informes_anexo import cifras
from informes_anexo.views import (MODO_17, MODO_17_1, MODO_AMBOS, ExportarAnexo17_2ExcelView,
                                  ExportarAnexoExcelView, ResumenExcelView, cifra_del_resumen)
from progreso.middleware import FORMATO_POR_CONTENT_TYPE
from usuarios.alcance import rotulo_de_alcance

from .armazon import aviso, de_unidades, pantalla_movil
from .ficha import exigir_persona
from .inteligente import admite_unidades, calcular, mes_de, nombre_de, unidades_de
from .sesion import CLAVE_MES, con_mes
from .views import LISTAS
from .vistas_anexos import alcance
from .vistas_cierres import cifra_pedida, solo_cierres
from .vistas_contrato import TITULOS, contrato_visible, datos_guardados
from .vistas_informes import informe_pedido, periodo_del_informe
from .vistas_inteligente import con_borrador, no_se_puede, rotulo_del_mes
from .vistas_plantilla import solo_resumen

logger = logging.getLogger(__name__)

HOY = 'Información actual'
ROTULOS = {'pdf': 'PDF', 'word': 'Word', 'excel': 'Excel'}
# Informe Inteligente con demasiadas filas: las primeras o solo las cifras.
MODOS = ('recortado', 'resumen')


class NoSalio(Exception):
    """La vista del PC respondió, pero no con un archivo."""


# --------------------------------------------------------------------------
# Entregar y apuntar
# --------------------------------------------------------------------------

def descarga(vista):
    """Decorador de todas las descargas. Si el archivo no se puede crear, lo dice con el
    aspecto de la app y sin detalles internos; entonces tampoco se apunta."""
    @pantalla_movil
    @require_GET
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        try:
            return vista(request, *args, **kwargs)
        except (PermissionDenied, Http404):
            raise
        except Exception:
            logger.exception('No se pudo crear el archivo de %s', request.path)
            return aviso(request, 500, 'No se pudo crear el archivo',
                         'Inténtalo otra vez. Si sigue igual, avisa a un Administrador de Orbith.')
    return envoltura


def entregar(request, respuesta, documento, periodo=HOY, unidades=None, persona=None, unidad=None):
    """El archivo de `respuesta`, apuntado en Auditoría: quién, cuándo, qué, formato,
    período y unidades. `persona`: el trabajador, si el documento es suyo."""
    formato = FORMATO_POR_CONTENT_TYPE.get(respuesta.get('Content-Type', '').split(';')[0].strip())
    if respuesta.status_code != 200 or not formato:
        raise NoSalio('%s: respondió %s' % (documento, respuesta.status_code))
    # El PDF del histórico se abre dentro del navegador en el PC; aquí se baja.
    respuesta['Content-Disposition'] = respuesta.get('Content-Disposition', '').replace(
        'inline', 'attachment', 1)
    registrar(
        usuario=request.user, accion=AccionAuditoria.DESCARGA_TELEFONO, modulo='movil',
        instancia=persona, unidad=unidad, descriptor=documento,
        datos_despues={'Documento': documento, 'Formato': ROTULOS[formato], 'Período': periodo,
                       'Unidades': unidades or nombres_de_unidades(request)})
    return respuesta


def nombres_de_unidades(request):
    filtro = request.filtro_movil
    elegidas = filtro['filtro_uo_seleccionadas_txt']
    return ', '.join(u.descripcion for u in filtro['filtro_uo_opciones'] if str(u.pk) in elegidas) \
        or rotulo_de_alcance(request.user)


def periodo_elegido(request):
    periodo = desde_clave(request.session.get(CLAVE_MES) or '')
    return 'Cierre de %s' % periodo.etiqueta if periodo else HOY


# --------------------------------------------------------------------------
# Resumen, Anexos, Cierres y las listas de sus cifras
# --------------------------------------------------------------------------

@descarga
@de_unidades
def lista(request, uo_ids, filtro, clave):
    if clave not in LISTAS:
        raise Http404('Lista desconocida.')
    return entregar(request, ventana_excel(request, clave), VENTANAS[clave](request).titulo)


@descarga
@de_unidades
@solo_resumen
def resumen(request, uo_ids, filtro):
    con_mes(request)
    return entregar(request, ResumenExcelView.as_view()(request), 'Resumen de la plantilla',
                    periodo_elegido(request))


def _excel_de_cifra(request, documento, cifra, periodo=HOY):
    request.GET['excel'] = '1'
    return entregar(request, cifras.responder(request, **cifra), '%s: %s' % (documento, cifra['titulo']), periodo)


@descarga
@de_unidades
@solo_resumen
def resumen_cifra(request, uo_ids, filtro):
    con_mes(request)
    return _excel_de_cifra(request, 'Resumen de la plantilla', cifra_del_resumen(request),
                           periodo_elegido(request))


# Dirección: nombre del documento y la vista del PC que lo hace.
ANEXOS = {
    '17': ('Anexo 17', ExportarAnexoExcelView, {'modo': MODO_17}),
    '17-1': ('Anexo 17.1', ExportarAnexoExcelView, {'modo': MODO_17_1}),
    'juntos': ('Anexos 17 y 17.1', ExportarAnexoExcelView, {'modo': MODO_AMBOS}),
    '17-2': ('Anexo 17.2', ExportarAnexo17_2ExcelView, {}),
}


@descarga
@de_unidades
def anexo(request, uo_ids, filtro, clave):
    """El libro va por unidades principales, como en el PC. Una subunidad elegida sola se
    cambia por su principal: el PC no la entiende y sacaría todas las del usuario."""
    if clave not in ANEXOS:
        raise Http404('Ese Anexo no existe.')
    documento, vista, extra = ANEXOS[clave]
    raices = alcance(request, uo_ids, filtro)[1]
    request.GET = QueryDict(mutable=True)
    unidades = None
    if filtro['filtro_uo_seleccionadas_txt']:
        request.GET.setlist('uo', [str(r.pk) for r in raices])
        unidades = ', '.join(r.descripcion for r in raices)
    return entregar(request, vista.as_view()(request, **extra), documento, unidades=unidades)


@descarga
@de_unidades
def anexo_cifra(request, uo_ids, filtro):
    permitidas, raices = alcance(request, uo_ids, filtro)
    cifra = cifras.describir_cifra_de_anexo(request, permitidas, raices, {})
    if cifra is None:
        raise Http404('La cifra no existe o está fuera de su alcance.')
    return _excel_de_cifra(request, 'Anexos 17 y 17.1', cifra)


@descarga
@de_unidades
@solo_cierres
def cierre_cifra(request, uo_ids, filtro, pk):
    este, cifra = cifra_pedida(request, pk)
    return entregar(request, cifra_excel(request, pk), 'Cierre: %s' % cifra.titulo,
                    'Cierre de %s' % este.periodo.etiqueta, unidades=este.unidad_descripcion,
                    unidad=este.unidad)


@descarga
@de_unidades
def informe(request, uo_ids, filtro, clave, formato):
    este = informe_pedido(request, clave)
    if formato not in este.exportar:
        raise Http404('Ese formato no existe.')
    return entregar(request, este.exportar[formato].as_view()(request), este.titulo,
                    periodo_del_informe(request, clave) or periodo_elegido(request))


@descarga
@de_unidades
@con_borrador
def inteligente(request, este, formato):
    """El informe que se está viendo. `?modo=`: `recortado` o `resumen`, si es muy grande."""
    if formato not in ROTULOS:
        raise Http404('Ese formato no existe.')
    try:
        datos = calcular(request, este)
    except ConfiguracionInformeInvalida as error:
        return no_se_puede(request, este, str(error), estado=400)
    modo = request.GET.get('modo')
    return entregar(
        request, documento_inteligente(request.user, datos, formato, modo if modo in MODOS else 'completo',
                                       este['nombre']),
        nombre_de(este), 'Cierre de %s' % rotulo_del_mes(este) if mes_de(este) else HOY,
        ', '.join(unidades_de(este)) or (rotulo_de_alcance(request.user) if admite_unidades(este)
                                         else 'Sin filtro de unidad'))


# --------------------------------------------------------------------------
# Documentos de un trabajador
# --------------------------------------------------------------------------

def _del_trabajador(request, respuesta, documento, persona, periodo):
    registro = contrato_de(persona)
    cargo = registro.cargo if registro else None
    unidad = cargo.departamento.unidad_organizativa if cargo and cargo.departamento_id else None
    return entregar(request, respuesta, '%s de %s' % (documento, nombre_de_persona(persona)), periodo,
                    unidades=unidad.descripcion if unidad else 'Sin unidad', persona=persona, unidad=unidad)


@descarga
def historico(request, aspirante_id):
    persona = get_object_or_404(Aspirante, pk=aspirante_id)
    exigir_persona(request, persona.pk)
    request.GET = QueryDict('externos=1')
    return _del_trabajador(request, ExportarHistoricoPDFView.as_view()(request, aspirante_id=persona.pk),
                           'Histórico laboral', persona, 'Todas sus etapas')


@descarga
def movimiento(request, pk):
    este = get_object_or_404(TMovimiento.objects.select_related('contrato'), pk=pk)
    persona = get_object_or_404(Aspirante, pk=_persona_del_registro(este))
    exigir_persona(request, persona.pk)
    return _del_trabajador(
        request, ModeloMovimientoDocxView.as_view()(request, pk=pk, origen='movimiento'),
        este.tipo_movimiento, persona,
        este.fecha_efectiva.strftime('%d/%m/%Y') if este.fecha_efectiva else 'Sin fecha')


@descarga
def contrato(request, pk):
    este = contrato_visible(request, pk)
    datos = datos_guardados(request, pk)
    if not datos:
        return redirect('movil:contrato', pk)
    # La vista del PC espera el formulario enviado: se le entrega el que se guardó. Se lee
    # antes de copiar: si no, al mirar los adjuntos Django lo lee entonces y lo vacía.
    request.POST
    pedido = copy(request)
    pedido.method, pedido.POST = 'POST', QueryDict(mutable=True)
    pedido.POST.update(datos)
    fecha = datos['fecha_efectiva']
    return _del_trabajador(request, ExportarContratoWordView.as_view()(pedido, pk=pk),
                           TITULOS[datos['tipo_documento']], este.aspirante,
                           '/'.join(reversed(fecha.split('-'))) if fecha else 'Sin fecha')
