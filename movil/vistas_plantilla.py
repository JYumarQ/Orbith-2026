"""La Plantilla por niveles (unidad → departamento → cargo → ocupantes) y el Resumen.

Las plazas son las de las tarjetas del Dashboard: cargos activos de la plantilla aprobada.
"""

from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.decorators.http import require_GET

from cierres.servicios import periodos_disponibles
from contratos.models import CAlta
from dashboard import cifras
from dashboard.filtros import departamentos_visibles, unidades_visibles
from informes_anexo.views import _datos_del_resumen, cifra_del_resumen
from strorganizativa.models import CargoPlantilla

from . import dibujo
from .armazon import de_unidades, pantalla_movil, pintar, solo_para, ve_resumen
from .hojas import hoja
from .inicio import porciento
from .listas import POR_PAGINA, pintar_cifra, sin_letra
from .sesion import con_mes

# Más puntos que estos no se cuentan de un vistazo: se dice solo con números.
PUNTOS = 30

solo_resumen = solo_para(ve_resumen, 'El Resumen de la plantilla es solo para el Administrador y el Observador.')


def _plazas(aprobadas, cubiertas):
    aprobadas, cubiertas = aprobadas or 0, cubiertas or 0
    return {'aprobadas': aprobadas, 'cubiertas': cubiertas, 'vacantes': max(aprobadas - cubiertas, 0),
            'porciento': porciento(cubiertas, aprobadas)}


def _plazas_por(cargos, campo):
    """`{pk: (aprobadas, cubiertas)}` agrupando por ese campo, en una sola consulta."""
    filas = cargos.order_by().values_list(campo).annotate(Sum('cant_aprobada'), Sum('cant_cubierta'))
    return {pk: (aprobadas or 0, cubiertas or 0) for pk, aprobadas, cubiertas in filas}


@pantalla_movil
@require_GET
@de_unidades
def unidad(request, uo_ids, filtro, pk):
    """Los departamentos de una unidad o, si es principal, sus subunidades."""
    visibles = unidades_visibles(request.user)
    esta = get_object_or_404(visibles, pk=pk)
    subunidades = list(visibles.filter(padre=esta).order_by('orden_informe', 'descripcion'))
    departamentos = list(esta.departamentos.order_by('orden_informe', 'pk'))
    cargos = cifras.cargos_de_plantilla([esta.pk] + [s.pk for s in subunidades])
    por_unidad = _plazas_por(cargos, 'departamento__unidad_organizativa_id')
    por_departamento = _plazas_por(cargos.filter(departamento__in=departamentos), 'departamento_id')
    filas = ([{'ruta': 'movil:unidad', 'pk': s.pk, 'nombre': s.descripcion,
               **_plazas(*por_unidad.get(s.pk, (0, 0)))} for s in subunidades]
             + [{'ruta': 'movil:departamento', 'pk': d.pk, 'nombre': d.descripcion,
                 **_plazas(*por_departamento.get(d.pk, (0, 0)))} for d in departamentos])
    return pintar(request, 'movil/unidad.html', {
        'titulo': 'Subunidades' if subunidades else 'Departamentos', 'hija': True,
        'unidad': esta, 'filas': filas,
        'total': _plazas(sum(a for a, _c in por_unidad.values()), sum(c for _a, c in por_unidad.values())),
    })


@pantalla_movil
@require_GET
@de_unidades
def departamento(request, uo_ids, filtro, pk):
    """Los cargos de un departamento, con sus plazas en puntos. Los de fuera de la
    plantilla aprobada van aparte y no suman; los inactivos, solo si trabaja alguien."""
    este = get_object_or_404(departamentos_visibles(request.user), pk=pk)
    cargos, fuera, inactivos = [], [], []
    consulta = (CargoPlantilla.objects.filter(departamento=este).select_related('ncargo')
                .annotate(gente=Count('calta', filter=Q(calta__aspirante__estado='ACTIVO')))
                .order_by('orden_informe', 'ncargo__descripcion'))
    for c in consulta:
        if not c.activo:
            if c.gente:
                inactivos.append(c)
            continue
        (cargos if c.en_plantilla else fuera).append(c)
        c.vacantes = max(c.cant_aprobada - c.cant_cubierta, 0)
        c.de_mas = max(c.cant_cubierta - c.cant_aprobada, 0)
        plazas = max(c.cant_aprobada, c.cant_cubierta)
        c.puntos = [n < c.cant_cubierta for n in range(plazas)] if plazas <= PUNTOS else []
    return pintar(request, 'movil/departamento.html', {
        'titulo': 'Cargos', 'hija': True, 'departamento': este,
        'cargos': cargos, 'fuera': fuera, 'inactivos': inactivos,
        'total': _plazas(sum(c.cant_aprobada for c in cargos), sum(c.cant_cubierta for c in cargos)),
    })


@pantalla_movil
@require_GET
@de_unidades
def cargo(request, uo_ids, filtro, pk):
    """Quién trabaja en un cargo; primero, quien ocupa plaza."""
    este = get_object_or_404(
        CargoPlantilla.objects.select_related('ncargo', 'departamento__unidad_organizativa')
        .filter(departamento__in=departamentos_visibles(request.user)), pk=pk)
    contratos = (CAlta.objects.filter(cargo=este, aspirante__estado='ACTIVO')
                 .select_related('aspirante', 'tipo')
                 .order_by('-tipo__ocupa_plaza', 'aspirante__nombre', 'aspirante__papellido', 'pk'))
    personas = [{
        'aspirante_id': c.aspirante_id,
        'nombre': ' '.join(p for p in (c.aspirante.nombre, c.aspirante.papellido, c.aspirante.sapellido) if p),
        'detalle': c.tipo.descripcion if c.tipo_id else 'Sin tipo de contrato',
        'ocupa_plaza': bool(c.tipo_id and c.tipo.ocupa_plaza),
    } for c in contratos]
    return pintar(request, 'movil/cargo.html', {
        'titulo': 'Ocupantes', 'hija': True, 'cargo': este, 'total': len(personas),
        'plazas': _plazas(este.cant_aprobada, este.cant_cubierta),
        'pagina': Paginator(personas, POR_PAGINA).get_page(request.GET.get('page')),
    })


@pantalla_movil
@require_GET
@de_unidades
@solo_resumen
def resumen(request, uo_ids, filtro):
    con_mes(request)
    datos = _datos_del_resumen(request)
    # El color va con la unidad: el mismo que en Inicio y en Plantilla.
    colores = {u.pk: n % len(dibujo.OSCUROS) for n, u in enumerate(filtro['filtro_uo_opciones'])}
    for fila in datos['filas']:
        fila.porciento = porciento(fila.cubiertas, fila.aprobadas)
        fila.color = colores.get(int(fila.ambito[1:]), 0)
    nombres = {c['clave']: sin_letra(c['nombre']) for c in datos['categorias']}
    return pintar(request, 'movil/resumen.html', {
        'titulo': 'Resumen', **datos,
        'porciento': porciento(datos['total'].cubiertas, datos['total'].aprobadas),
        'partes': dibujo.dona([{'clave': c['clave'], 'nombre': nombres[c['clave']], 'color': c['color'],
                                'cantidad': c['fila'].aprobadas} for c in datos['categorias']]),
        'escalas': [{**g, 'partes': [{**c, 'nombre': nombres[c['clave']]}
                                     for c in g['casillas'] if c['cantidad']]} for g in datos['grupos']],
        'meses': periodos_disponibles(), 'mes_elegido': datos['fuente_periodo'],
        'rotulo_mes': datos['fuente_etiqueta'] if datos['es_historico'] else 'Información actual',
        'bajar': hoja('Resumen de la plantilla', ('Excel', reverse('movil:bajar_resumen')), personales=False),
    })


@pantalla_movil
@require_GET
@de_unidades
@solo_resumen
def resumen_cifra(request, uo_ids, filtro):
    con_mes(request)
    return pintar_cifra(request, **cifra_del_resumen(request), bajar=('bajar_resumen_cifra',))
