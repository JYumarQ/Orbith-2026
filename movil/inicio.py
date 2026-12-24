"""Lo que enseñan el Inicio y la Plantilla del teléfono. Los números son los del Dashboard."""

from datetime import date

from django.db.models import Count, Sum

from contratos.models import CAlta
from dashboard import cifras
from dashboard.filtros import _filtrar_por_uo
from nomencladores.models import color_de_categoria

from . import dibujo

MAYORES = 8

CATEGORIAS = (('OPE', 'Obreros'), ('TEC', 'Técnicos'), ('ADM', 'Administrativos'),
              ('SER', 'Servicios'), ('CUA', 'Cuadros'))


def porciento(parte, todo):
    """Entero. Con plazas sobregiradas pasa de 100, igual que en el PC. El 100 es solo
    para lo que está lleno y el 0 para lo que está vacío: 999 de 1.000 son 99."""
    if not todo or not parte:
        return 0
    redondo = round(parte * 100 / todo)
    return min(max(redondo, 1), 99) if parte < todo else redondo


def ocupacion_por_unidad(uo_ids, filtro):
    """Plazas de cada unidad, de la mayor a la menor. `filtro` es el contexto de
    `resolver_filtros`.

    Las subunidades se suman en su principal, porque una principal no tiene cargos
    propios. No se suman si la cuenta no ve la principal o si se eligieron ellas solas.
    """
    visibles = filtro['filtro_uo_opciones']
    elegidas = {int(v) for v in filtro['filtro_uo_seleccionadas_txt']}
    base = elegidas or {u.pk for u in visibles}
    grupos, grupo_de = {}, {}
    for orden, unidad in enumerate(visibles):
        if uo_ids and unidad.pk not in uo_ids:
            continue
        clave = unidad.padre_id if unidad.padre_id in base else unidad.pk
        grupo_de[unidad.pk] = clave
        if clave == unidad.pk:
            # El color va con la unidad, no con su puesto: al filtrar no cambia.
            grupos[clave] = {'pk': clave, 'nombre': unidad.descripcion, 'aprobadas': 0,
                             'cubiertas': 0, 'color': orden % len(dibujo.CLAROS)}
    filas = (cifras.cargos_de_plantilla(uo_ids).order_by()
             .values_list('departamento__unidad_organizativa_id')
             .annotate(Sum('cant_aprobada'), Sum('cant_cubierta')))
    for unidad_id, aprobadas, cubiertas in filas:
        grupo = grupos.get(grupo_de.get(unidad_id))
        if grupo:
            grupo['aprobadas'] += aprobadas or 0
            grupo['cubiertas'] += cubiertas or 0
    for grupo in grupos.values():
        grupo['vacantes'] = max(grupo['aprobadas'] - grupo['cubiertas'], 0)
        grupo['porciento'] = porciento(grupo['cubiertas'], grupo['aprobadas'])
    return sorted(grupos.values(), key=lambda g: (-g['aprobadas'], g['nombre']))


def _activos_por_categoria_y_sexo(uo_ids):
    """Una sola consulta para trabajadores, mujeres y categorías ocupacionales."""
    activos = _filtrar_por_uo(CAlta.objects.filter(aspirante__estado='ACTIVO'),
                              'cargo__departamento', uo_ids)
    filas = activos.order_by().values_list(
        'cargo__ncargo__cat_ocupacional', 'aspirante__sexo').annotate(n=Count('pk'))
    trabajadores = mujeres = 0
    por_categoria = dict.fromkeys(dict(CATEGORIAS), 0)
    for codigo, sexo, cuantos in filas:
        trabajadores += cuantos
        if sexo == 'F':
            mujeres += cuantos
        codigo = 'CUA' if codigo in ('CDI', 'CEJ') else codigo
        if codigo in por_categoria:
            por_categoria[codigo] += cuantos
    categorias = [{'codigo': codigo, 'nombre': nombre, 'cantidad': por_categoria[codigo],
                   'color': color_de_categoria('CDI' if codigo == 'CUA' else codigo)}
                  for codigo, nombre in CATEGORIAS]
    return trabajadores, mujeres, categorias


def datos_plantilla(uo_ids, filtro):
    unidades = ocupacion_por_unidad(uo_ids, filtro)
    aprobadas = sum(u['aprobadas'] for u in unidades)
    cubiertas = sum(u['cubiertas'] for u in unidades)
    return {'unidades': unidades, 'aprobadas': aprobadas, 'cubiertas': cubiertas,
            'porciento': porciento(cubiertas, aprobadas)}


def datos_inicio(uo_ids, filtro):
    hoy = date.today()
    datos = datos_plantilla(uo_ids, filtro)
    mayores = [u for u in datos['unidades'] if u['aprobadas'] or u['cubiertas']][:MAYORES]
    trabajadores, mujeres, categorias = _activos_por_categoria_y_sexo(uo_ids)
    altas, bajas = cifras.altas_y_bajas_30_dias(uo_ids, hoy)
    return {
        **datos,
        'mayores': dibujo.planetas(mayores),
        'hay_mas': len(datos['unidades']) > MAYORES,
        'trabajadores': trabajadores, 'mujeres': mujeres, 'altas': altas, 'bajas': bajas,
        'meses': dibujo.barras(cifras.evolucion_seis_meses(uo_ids, hoy)),
        'categorias': dibujo.dona(categorias),
        'total_categorias': sum(c['cantidad'] for c in categorias),
    }
