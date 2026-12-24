"""Cifras del Dashboard que también usa el teléfono (`movil/inicio.py`).

Se sacaron de `DashboardView` el 23-12-2026 para que las dos pantallas den siempre el
mismo número. `uo_ids` es lo que devuelve `resolver_filtros`: vacío significa «sin
filtrar» y nunca «ninguna unidad» (ver `_filtrar_por_uo`).
"""

from datetime import date, timedelta

from django.db.models import Count

from contratos.models import CAlta, CBaja
from strorganizativa.models import CargoPlantilla

from .filtros import _filtrar_por_uo

MESES_CORTOS = ('Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic')


def _de(modelo, uo_ids, **filtro):
    return _filtrar_por_uo(modelo.objects.filter(**filtro), 'cargo__departamento', uo_ids)


def cargos_de_plantilla(uo_ids=None):
    """Los cargos que cuentan. `en_plantilla=True`: las plazas fuera de la plantilla
    aprobada existen y tienen gente, pero no son plantilla y no deben inflar las tarjetas."""
    return _filtrar_por_uo(CargoPlantilla.objects.filter(activo=True, en_plantilla=True),
                           'departamento', uo_ids)


def plazas(uo_ids=None):
    cargos = list(cargos_de_plantilla(uo_ids))
    t_cubiertas = sum(c.cant_cubierta or 0 for c in cargos)
    t_aprobadas = sum(c.cant_aprobada or 0 for c in cargos)
    t_vacantes = max(t_aprobadas - t_cubiertas, 0)
    # "totales" es la plantilla APROBADA (el template la muestra como "Aprob"),
    # no cubiertas+vacantes: con sobrecupo (cant_cubierta > cant_aprobada) esa
    # suma se colaba silenciosamente igual a cubiertas, inflando el badge
    # "Aprob" y forzando porc_cubiertas a un 100% falso que escondía el
    # sobrecupo. Con totales=aprobadas, porc_cubiertas puede superar el 100%
    # cuando hay sobrecupo, que es la cifra matemáticamente correcta.
    totales = t_aprobadas

    return {
        'totales': totales, 'cubiertas': t_cubiertas, 'vacantes': t_vacantes,
        'porc_cubiertas': round((t_cubiertas / totales) * 100, 2) if totales else 0,
        'porc_vacantes': round((t_vacantes / totales) * 100, 2) if totales else 0
    }


def altas_y_bajas_30_dias(uo_ids, hoy):
    """`(altas, bajas)` de los últimos 30 días.

    Las altas se combinan con `CBaja.fecha_alta` porque `CAlta` se borra al causar baja:
    sin esto, quien fue contratado y ya se fue desaparecería del conteo. Se cuentan
    PERSONAS (decisión de RRHH del 13-10-2026): quien entró, se fue y volvió es una
    persona dada de alta, no dos. Así la cifra coincide con la lista a la que lleva.
    """
    rango = (hoy - timedelta(days=30), hoy)
    altas = set(_de(CAlta, uo_ids, fecha_alta__range=rango).values_list('aspirante_id', flat=True))
    altas |= set(_de(CBaja, uo_ids, fecha_alta__range=rango).values_list('aspirante_id', flat=True))
    bajas = _de(CBaja, uo_ids, fecha_baja__range=rango).values('aspirante_id').distinct().count()
    return len(altas), bajas


def evolucion_seis_meses(uo_ids, hoy):
    """Altas y bajas de los seis últimos meses, el actual incluido, del más viejo al más
    nuevo: `[{'anno', 'mes', 'etiqueta', 'altas', 'bajas'}]`.

    Las altas son `CAlta.fecha_alta` (activos) más `CBaja.fecha_alta` (quienes ya se
    fueron). No hay doble conteo: cada contrato vive en una sola de las dos tablas.
    """
    meses = []
    for atras in range(5, -1, -1):
        anno, mes = divmod(hoy.year * 12 + hoy.month - 1 - atras, 12)
        meses.append((anno, mes + 1))
    anno, mes = divmod(hoy.year * 12 + hoy.month, 12)
    desde, hasta = date(*meses[0], 1), date(anno, mes + 1, 1)

    def por_mes(modelo, campo):
        filas = (_de(modelo, uo_ids, **{campo + '__gte': desde, campo + '__lt': hasta})
                 .order_by().values_list(campo + '__year', campo + '__month').annotate(n=Count('pk')))
        return {(a, m): n for a, m, n in filas}

    vigentes, idos = por_mes(CAlta, 'fecha_alta'), por_mes(CBaja, 'fecha_alta')
    bajas = por_mes(CBaja, 'fecha_baja')
    return [{'anno': a, 'mes': m, 'etiqueta': MESES_CORTOS[m - 1],
             'altas': vigentes.get((a, m), 0) + idos.get((a, m), 0), 'bajas': bajas.get((a, m), 0)}
            for a, m in meses]
