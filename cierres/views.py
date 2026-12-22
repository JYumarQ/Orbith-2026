"""Capa HTTP del módulo Cierres. Solo HTTP.

Ninguna vista de aquí escribe estado: declarar, reabrir y procesar pasan siempre
por `servicios.py`. Lo único que hacen estas funciones es traducir la petición,
capturar `ErrorDeCierre` y devolver la respuesta que toque.

Reparto de responsabilidades entre pantallas:

* **Declarar y reabrir viven en el Gestor de Plantilla**, integradas en la
  toolbar de Unidades Organizativas: es donde el moderador está trabajando
  cuando termina de cuadrar su plantilla, y por tanto donde tiene sentido
  declararla al día. Por eso estas dos vistas responden `JsonResponse` con la
  forma `{status, message}`, que es la que ya consume `procesarRespuestaEliminar`
  en `gestor_plantilla.html`. No se inventa un mecanismo nuevo.
* **Esta app es la pantalla de consulta**: estados, historial y fotografías. No
  declara nada. Los estados y los avisos se recalculan solos cada día
  (`servicios.barrido_si_toca`); el antiguo botón «Procesar cierres» se quitó el
  08-12-2026.
"""

from datetime import date

from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import cifras, filtros, servicios
from .constantes import DIA_FIN_VENTANA, DIA_INICIO_VENTANA
from .models import CierreUnidad, EstadoUnidad
from .periodos import en_plazo_ordinario, en_ventana, periodo_de, ultimo_dia_del_mes
from .permisos import acceso_cierres, es_administrador


def _ok(mensaje, **extra):
    return JsonResponse({'status': 'ok', 'message': mensaje, **extra})


def _error(mensaje, codigo=400):
    return JsonResponse({'status': 'error', 'message': mensaje}, status=codigo)


# --------------------------------------------------------------------------
# Acciones invocadas desde el Gestor de Plantilla
# --------------------------------------------------------------------------

@login_required
@acceso_cierres
@require_POST
def declarar(request, unidad_id):
    """Declara la unidad actualizada y congela su fotografía.

    El alcance se aplica en el queryset (`unidades_visibles`), no en un `if`: un
    moderador que fuerce la URL de una unidad ajena recibe 404, no un 200 con el
    trabajo hecho.
    """
    unidad = get_object_or_404(filtros.unidades_visibles(request.user), pk=unidad_id)
    try:
        cierre = servicios.declarar_actualizada(unidad, request.user)
    except servicios.ErrorDeCierre as error:
        return _error(str(error))

    from progreso.servicios import completar_tarea
    completar_tarea(request.user, 'primer_cierre_declarado')
    if cierre.automatico:
        return _ok(
            f'Cierre automático de {cierre.periodo.etiqueta} de «{unidad.descripcion}» '
            'actualizado con la situación actual.',
            periodo=cierre.periodo.etiqueta,
            en_plazo=False)
    if cierre.en_plazo:
        from ranking.models import Actividad
        from ranking.servicios import registrar_actividad
        registrar_actividad(request.user, Actividad.CIERRE_EN_PLAZO, detalle=unidad.descripcion)

    return _ok(
        f'«{unidad.descripcion}» declarada actualizada para el cierre de '
        f'{cierre.periodo.etiqueta} ({cierre.estado_plazo.lower()}).',
        periodo=cierre.periodo.etiqueta,
        en_plazo=cierre.en_plazo)


@login_required
@acceso_cierres
@require_POST
def reabrir(request, unidad_id):
    """Devuelve la unidad a Pendiente para corregir datos y volver a declarar."""
    unidad = get_object_or_404(filtros.unidades_visibles(request.user), pk=unidad_id)
    try:
        servicios.reabrir(unidad, request.user)
    except servicios.ErrorDeCierre as error:
        return _error(str(error))

    return _ok(
        f'«{unidad.descripcion}» vuelve a Pendiente. Corrija la información y '
        'vuelva a declarar antes de que termine el mes.')


# --------------------------------------------------------------------------
# Pantalla de consulta
# --------------------------------------------------------------------------

def _resumen_de(filas):
    """Las cuatro cifras que encabezan la pantalla.

    Se cuentan sobre `filas`, que ya está en memoria y ya viene filtrada: así el
    resumen dice siempre lo mismo que la tabla de debajo.
    """
    resumen = {'total': len(filas), 'actualizadas': 0, 'pendientes': 0,
               'desactualizadas': 0}

    for fila in filas:
        # Principales y unidades sin cargos no declaran: no suman en ninguna cifra.
        unidad = fila['unidad']
        if (unidad.tipo and unidad.tipo.es_principal) or not fila['tiene_cargos']:
            continue
        estado = fila['estado']
        if not estado or estado.estado == EstadoUnidad.ACTUALIZADA:
            resumen['actualizadas'] += 1
        elif estado.estado == EstadoUnidad.DESACTUALIZADA:
            resumen['desactualizadas'] += 1
        else:
            resumen['pendientes'] += 1
    return resumen


def _contexto_lista(request, hoy=None):
    hoy = hoy or date.today()
    unidades, contexto = filtros.filtrar_unidades(request)

    from strorganizativa.models import CargoPlantilla

    unidades = list(unidades)
    con_cargos = set(CargoPlantilla.objects
                     .filter(departamento__unidad_organizativa__in=unidades)
                     .values_list('departamento__unidad_organizativa_id', flat=True))

    filas = []
    for unidad in unidades:
        estado = getattr(unidad, 'estado_cierre', None)
        filas.append({
            'unidad': unidad,
            'estado': estado,
            'ultimo_cierre': estado.ultimo_cierre if estado else None,
            'tiene_cargos': unidad.pk in con_cargos,
        })

    contexto.update({
        'filas': filas,
        'resumen': _resumen_de(filas),
        'hoy': hoy,
        'ventana_abierta': en_ventana(hoy),
        'en_plazo_hoy': en_plazo_ordinario(hoy),
        'dia_inicio': DIA_INICIO_VENTANA,
        'dia_fin': DIA_FIN_VENTANA,
        'dia_ultimo': ultimo_dia_del_mes(hoy),
        'periodo_actual': periodo_de(hoy),
        'es_admin': es_administrador(request.user),
    })
    return contexto


@login_required
@acceso_cierres
def index(request):
    return render(request, 'pages/cierres/list_cierres.html', _contexto_lista(request))


@login_required
@acceso_cierres
def buscar(request):
    """Fragmento HTMX del listado, para la búsqueda y los filtros."""
    return render(request, 'pages/cierres/partials/lista_unidades.html',
                  _contexto_lista(request))


@login_required
@acceso_cierres
def historial(request, unidad_id):
    """Historial de cierres de una unidad. Fragmento para modal."""
    unidad = get_object_or_404(filtros.unidades_visibles(request.user), pk=unidad_id)
    return render(request, 'pages/cierres/partials/historial.html', {
        'unidad': unidad,
        'cierres': cifras.con_det_y_adie(filtros.historial_visible(request.user, unidad)),
    })


@login_required
@acceso_cierres
def detalle(request, cierre_id):
    """Contenido de una fotografía concreta, agrupado por departamento."""
    cierre = get_object_or_404(
        filtros.historial_visible(request.user), pk=cierre_id)

    por_departamento, fuera = {}, 0
    for fila in cifras.con_det_y_adie(cierre.cargos.all()):
        clave = fila.departamento_descripcion or 'Sin departamento'
        por_departamento.setdefault(clave, []).append(fila)
        fuera += not fila.en_plantilla

    return render(request, 'pages/cierres/partials/detalle_cierre.html', {
        'cierre': cierre,
        'departamentos': sorted(por_departamento.items()),
        'total_contratos': cierre.contratos.count(),
        # Sus plazas no suman en las tarjetas: se marcan y se explica (22-12-2026).
        'cargos_fuera': fuera,
    })


def _cifra_pedida(request, cierre_id):
    """`(cierre, Cifra)` de la dirección, dentro de lo que el usuario puede ver."""
    cierre = get_object_or_404(filtros.historial_visible(request.user), pk=cierre_id)
    cifra = cifras.obtener(cierre, (request.GET.get('cifra') or '').strip(), request.GET.get('cargo'))
    if cifra is None:
        raise Http404('Cifra no válida.')
    return cierre, cifra


@login_required
@acceso_cierres
def detalle_cifra(request, cierre_id):
    """Quiénes (o qué cargos) hay detrás de una cifra de la fotografía. Fragmento
    para el mismo modal: `list_cierres.html` le pone el «← Volver»."""
    cierre, cifra = _cifra_pedida(request, cierre_id)
    return render(request, 'pages/cierres/partials/cifra_cierre.html', {
        'cierre': cierre, 'cifra': cifra,
        'url_excel': '%s?%s' % (reverse('cifra_cierre_excel', args=[cierre.pk]), request.GET.urlencode()),
    })


@login_required
@acceso_cierres
def cifra_excel(request, cierre_id):
    """El Excel de lo que se ve en `detalle_cifra`, con portada y logo."""
    from core.nombres_descarga import nombre_de_informe
    from informes.excel import LibroDeInforme, respuesta
    from informes.views import _cabecera_documento

    cierre, cifra = _cifra_pedida(request, cierre_id)
    contexto = _cabecera_documento(request)
    contexto['cab_unidades'] = [cierre.unidad_descripcion]
    contexto['cab_unidades_resumen'] = cierre.unidad_descripcion
    contexto['periodo_texto'] = 'Cierre de %s' % cierre.periodo.etiqueta

    filas = [[(f[clave].strftime('%d/%m/%Y') if tipo == 'fecha' and f[clave] else f[clave])
              for _r, clave, tipo in cifra.columnas] for f in cifra.filas]
    anchos = [min(60, max([len(rotulo) + 4] + [len(str(f[i] or '')) + 2 for f in filas]))
              for i, (rotulo, _c, _t) in enumerate(cifra.columnas)]
    libro = LibroDeInforme(contexto, cifra.titulo)
    libro.portada(cifras=cifra.resumen)
    libro.datos('Trabajadores' if cifra.tipo == 'personas' else 'Cargos',
                [r for r, _c, _t in cifra.columnas], filas, anchos=anchos,
                centradas=[i for i, (_r, _c, t) in enumerate(cifra.columnas, start=1) if t])
    nombre = nombre_de_informe('Cierre', cierre.periodo.etiqueta, cierre.unidad_descripcion,
                               cifra.titulo, extension='xlsx', fecha=False)
    return respuesta(libro.libro, nombre)
