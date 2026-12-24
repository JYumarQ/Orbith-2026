"""Los meses cerrados en el teléfono: solo mirar. Declarar un cierre se hace en el PC."""

from django.db.models import Count, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET

from cierres import cifras
from cierres.filtros import historial_visible
from cierres.periodos import Periodo, desde_clave
from cierres.servicios import unidades_sin_cierre

from .armazon import de_unidades, pantalla_movil, pintar, solo_para, ve_cierres
from .inicio import porciento
from .listas import pintar_cifra

solo_cierres = solo_para(ve_cierres, 'Los Cierres son solo para el Administrador y el Moderador.')


def cifra_pedida(request, pk):
    """`(cierre, cifra)` de la dirección, dentro de lo que ve la cuenta."""
    este = get_object_or_404(historial_visible(request.user), pk=pk)
    cifra = cifras.obtener(este, request.GET.get('cifra') or '', request.GET.get('cargo'))
    if cifra is None:
        raise Http404('Cifra no válida.')
    return este, cifra


def _historial(request, uo_ids, filtro):
    """Los cierres que ve la cuenta, de las unidades elegidas."""
    historial = historial_visible(request.user)
    return historial.filter(unidad_id__in=uo_ids) if filtro['filtro_uo_seleccionadas_txt'] else historial


@pantalla_movil
@require_GET
@de_unidades
@solo_cierres
def cierres(request, uo_ids, filtro):
    filas = (_historial(request, uo_ids, filtro).order_by('-anno', '-mes').values_list('anno', 'mes')
             .annotate(Count('pk'), Sum('total_plazas_aprobadas'), Sum('total_plazas_cubiertas')))
    return pintar(request, 'movil/cierres.html', {'titulo': 'Cierres', 'meses': [
        {'periodo': Periodo(anno, mes), 'unidades': unidades, 'aprobadas': aprobadas, 'cubiertas': cubiertas}
        for anno, mes, unidades, aprobadas, cubiertas in filas]})


@pantalla_movil
@require_GET
@de_unidades
@solo_cierres
def cierre_mes(request, uo_ids, filtro, clave):
    periodo = desde_clave(clave)
    if periodo is None:
        raise Http404('Ese mes no existe.')
    del_periodo = {'anno': periodo.anno, 'mes': periodo.mes}
    if not historial_visible(request.user).filter(**del_periodo).exists():
        raise Http404('Ese mes no tiene cierres.')
    del_mes = list(_historial(request, uo_ids, filtro).filter(**del_periodo)
                   .order_by('unidad_orden_informe', 'unidad_descripcion'))
    for c in del_mes:
        c.porciento = porciento(c.total_plazas_cubiertas, c.total_plazas_aprobadas)
    aprobadas = sum(c.total_plazas_aprobadas for c in del_mes)
    cubiertas = sum(c.total_plazas_cubiertas for c in del_mes)
    return pintar(request, 'movil/cierre_mes.html', {
        'titulo': 'Cierre', 'hija': True, 'periodo': periodo, 'cierres': del_mes,
        'aprobadas': aprobadas, 'cubiertas': cubiertas, 'porciento': porciento(cubiertas, aprobadas),
        'faltan': unidades_sin_cierre(periodo, uo_ids),
    })


@pantalla_movil
@require_GET
@de_unidades
@solo_cierres
def cierre(request, uo_ids, filtro, pk):
    """La fotografía de una unidad: sus cifras y sus cargos por departamento."""
    este = get_object_or_404(cifras.con_det_y_adie(historial_visible(request.user)), pk=pk)
    departamentos, fuera = cifras.por_departamento(este)
    return pintar(request, 'movil/cierre.html', {
        'titulo': 'Cierre', 'hija': True, 'cierre': este, 'cargos_fuera': fuera,
        'porciento': porciento(este.total_plazas_cubiertas, este.total_plazas_aprobadas),
        'departamentos': [{'nombre': nombre, 'cargos': cargos,
                           'aprobadas': sum(c.cant_aprobada for c in cargos if c.en_plantilla),
                           'cubiertas': sum(c.cant_cubierta for c in cargos if c.en_plantilla)}
                          for nombre, cargos in departamentos],
    })


@pantalla_movil
@require_GET
@de_unidades
@solo_cierres
def cierre_cifra(request, uo_ids, filtro, pk):
    este, cifra = cifra_pedida(request, pk)
    return pintar_cifra(request, cifra.titulo, cifra.tipo, cifra.filas, subtitulo=este.unidad_descripcion,
                        nota=cifra.nota, periodo='Cierre de %s' % este.periodo.etiqueta, se_abren=False,
                        bajar=('bajar_cierre_cifra', este.pk))
