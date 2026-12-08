"""Máquina de estados de los cierres. Único sitio que declara, reabre o recalcula.

Mismo criterio que `solicitudes/servicios.py`: las vistas no escriben estado, solo
llaman aquí. Toda transición es `@transaction.atomic` y bloquea la unidad con
`select_for_update()` — dos moderadores de la misma unidad pulsando «Declarar» a
la vez producirían dos fotografías del mismo período, y la constraint de base de
datos lo rechazaría con un error feo en vez de con un mensaje en español.

El estado de una unidad **se deriva**, no se guarda: lo calcula `calcular_estado()`
a partir de sus cierres y de la fecha. `EstadoCierreUnidad` es solo la
materialización de ese cálculo, para poder listar y filtrar en SQL.
"""

import logging
from datetime import date

from django.db import transaction
from django.utils import timezone

from auditoria.models import AccionAuditoria
from auditoria.servicios import registrar as registrar_auditoria
from strorganizativa.models import UnidadOrganizativa

from . import captura, periodos
from .constantes import DIA_FIN_VENTANA, DIA_INICIO_VENTANA, NOMBRE_CIERRE_AUTOMATICO
from .models import CierreUnidad, EstadoCierreUnidad, EstadoUnidad
from .periodos import Periodo

logger = logging.getLogger(__name__)

MODULO = 'cierres'


class ErrorDeCierre(Exception):
    """Transición no permitida. El mensaje va directo al usuario, en español."""


# --------------------------------------------------------------------------
# Consultas
# --------------------------------------------------------------------------

def ultimo_periodo_cerrado(unidad):
    """El período más reciente que la unidad tiene cerrado, o None si nunca declaró."""
    fila = (CierreUnidad.objects
            .filter(unidad=unidad)
            .order_by('-anno', '-mes')
            .values('anno', 'mes')
            .first())
    return Periodo(fila['anno'], fila['mes']) if fila else None


def calcular_estado(unidad, hoy=None):
    """Deriva el estado de la unidad. **Fuente de verdad del módulo.**

    Desde el 08-12-2026 solo se mira el mes en curso (los anteriores los cierra
    Orbith sola):

    * Actualizada: ya declaró este mes, o todavía no le toca (antes del día 20).
    * Pendiente: del 20 al 25 sin declarar.
    * Desactualizada (atrasada): del 26 al último día sin declarar.

    Las Direcciones Principales y las unidades sin cargos siempre salen
    Actualizadas: no tienen nada que declarar.

    Devuelve un diccionario, no toca la base de datos más allá de leer los
    cierres. `refrescar_estado()` es quien lo materializa.
    """
    from .permisos import es_principal

    hoy = hoy or date.today()
    ultimo = ultimo_periodo_cerrado(unidad)
    pendientes = periodos.periodos_pendientes(ultimo, hoy)
    # Las Principales no declaran y las unidades sin cargos no tienen nada que
    # fotografiar: nunca se les reclama nada.
    if pendientes and (es_principal(unidad) or not tiene_plantilla(unidad)):
        pendientes = []

    if not pendientes:
        estado = EstadoUnidad.ACTUALIZADA
    elif periodos.ventana_vencida(hoy):
        estado = EstadoUnidad.DESACTUALIZADA
    else:
        estado = EstadoUnidad.PENDIENTE

    return {
        'estado': estado,
        'ultimo_cerrado': ultimo,
        'pendientes': pendientes,
        'periodo_pendiente': pendientes[0] if pendientes else None,
        'declarable': periodos.periodo_declarable(ultimo, hoy),
    }


def _cierre_de(unidad, periodo):
    return CierreUnidad.objects.filter(
        unidad=unidad, anno=periodo.anno, mes=periodo.mes).first()


# --------------------------------------------------------------------------
# Materialización del estado
# --------------------------------------------------------------------------

def refrescar_estado(unidad, hoy=None):
    """Recalcula y guarda `EstadoCierreUnidad`. Idempotente."""
    calculo = calcular_estado(unidad, hoy)
    pendiente = calculo['periodo_pendiente']

    primero = (CierreUnidad.objects.filter(unidad=unidad)
               .order_by('anno', 'mes').first())
    ultimo = (CierreUnidad.objects.filter(unidad=unidad)
              .order_by('-anno', '-mes').first())

    fila, _ = EstadoCierreUnidad.objects.update_or_create(
        unidad=unidad,
        defaults={
            'estado': calculo['estado'],
            'primer_cierre': primero,
            'ultimo_cierre': ultimo,
            'periodo_pendiente_anno': pendiente.anno if pendiente else None,
            'periodo_pendiente_mes': pendiente.mes if pendiente else None,
            'meses_pendientes': len(calculo['pendientes']),
            'fecha_calculo': timezone.now(),
        },
    )
    return fila


def refrescar_todos(hoy=None):
    """Recalcula el estado de todas las unidades.

    Devuelve el reparto por estado para que quien lo invoque pueda resumirlo.
    """
    resumen = {'actualizadas': 0, 'pendientes': 0, 'desactualizadas': 0}
    etiquetas = {
        EstadoUnidad.ACTUALIZADA: 'actualizadas',
        EstadoUnidad.PENDIENTE: 'pendientes',
        EstadoUnidad.DESACTUALIZADA: 'desactualizadas',
    }
    for unidad in UnidadOrganizativa.objects.select_related('tipo').iterator():
        fila = refrescar_estado(unidad, hoy)
        resumen[etiquetas[fila.estado]] += 1
    return resumen


def tiene_plantilla(unidad):
    """¿Tiene la unidad algo que fotografiar? (algún cargo en sus departamentos).
    Las unidades vacías no se cierran solas ni reciben avisos."""
    from strorganizativa.models import CargoPlantilla
    return CargoPlantilla.objects.filter(departamento__unidad_organizativa=unidad).exists()


def _unidades_obligadas():
    """Unidades que deben cerrar cada mes: no Principales y con cargos."""
    from strorganizativa.models import CargoPlantilla
    con_cargos = (CargoPlantilla.objects
                  .values_list('departamento__unidad_organizativa_id', flat=True))
    return (UnidadOrganizativa.objects
            .select_related('tipo')
            .filter(pk__in=con_cargos)
            .exclude(tipo__es_principal=True))


def _avisar_del_dia(unidad, periodo, hoy):
    """El aviso que toca hoy a una unidad que aún no declaró el mes en curso.

    Día 20 a 23: se abrió el plazo · 24: mañana es el último día en plazo ·
    25: hoy es el último día en plazo · último día del mes: esta noche cierra
    Orbith. Cada aviso sale una sola vez por mes (se deduplica por período).
    Devuelve la clave del resumen y cuántos destinatarios lo recibieron, o
    `(None, 0)` si hoy no toca ninguno.
    """
    from . import avisos

    if periodos.es_ultimo_dia_del_mes(hoy):
        return 'esta_noche', avisos.avisar_cierre_esta_noche(unidad, periodo, hoy)
    if hoy.day == DIA_FIN_VENTANA:
        return 'hoy_ultimo_dia', avisos.avisar_hoy_ultimo_dia(unidad, periodo, hoy)
    if hoy.day == DIA_FIN_VENTANA - 1:
        return 'ultimo_dia', avisos.avisar_ultimo_dia(unidad, periodo, hoy)
    if DIA_INICIO_VENTANA <= hoy.day < DIA_FIN_VENTANA - 1:
        return 'plazo', avisos.avisar_ventana_abierta(unidad, periodo, hoy)
    return None, 0


def barrido_diario(hoy=None):
    """El trabajo diario del módulo, sin que nadie pulse nada (08-12-2026):

    1. Cierra automáticamente el mes anterior de las unidades que no lo
       declararon (`cerrar_automaticamente`).
    2. Recalcula el estado de todas las unidades.
    3. Emite los avisos del día.

    Antes era el botón «Procesar cierres» del Administrador; como nadie lo
    pulsaba a tiempo, en noviembre de 2026 no salió ningún aviso. Es idempotente:
    repetirlo el mismo día no duplica cierres ni avisos.
    """
    hoy = hoy or date.today()
    automaticos = cerrar_automaticamente(hoy)
    estados = refrescar_todos(hoy)
    emitidos = {'plazo': 0, 'ultimo_dia': 0, 'hoy_ultimo_dia': 0, 'esta_noche': 0,
                'sin_destinatario': 0}

    if periodos.en_ventana(hoy):
        actual = periodos.periodo_de(hoy)
        declaradas = set(CierreUnidad.objects
                         .filter(anno=actual.anno, mes=actual.mes)
                         .values_list('unidad_id', flat=True))
        for unidad in _unidades_obligadas().exclude(pk__in=declaradas):
            clave, enviados = _avisar_del_dia(unidad, actual, hoy)
            if clave is None:
                continue
            if enviados:
                emitidos[clave] += 1
            else:
                emitidos['sin_destinatario'] += 1

    return {'estados': estados, 'avisos': emitidos, 'automaticos': automaticos,
            'fecha': hoy}


def barrido_si_toca():
    """Lanza `barrido_diario` la primera vez de cada día que alguien abre Orbith
    (la llama el contador de la campana, igual que la limpieza de avisos).
    `cache.add` solo escribe si la clave no existe, así que el resto de
    peticiones del día no hacen nada. Con varios procesos del servidor puede
    correr una vez por proceso: no pasa nada, es idempotente. Nunca rompe la
    petición que la dispara."""
    from django.core.cache import cache

    hoy = timezone.localdate()
    if not cache.add(f'cierres-barrido-{hoy.isoformat()}', True, 60 * 60 * 26):
        return None
    try:
        return barrido_diario(hoy)
    except Exception:
        logger.exception('No se pudo hacer el barrido diario de Cierres')
        cache.delete(f'cierres-barrido-{hoy.isoformat()}')
        return None


def _fin_del_periodo(periodo):
    """Las 23:59 del último día del período, en la hora local de Orbith."""
    from datetime import datetime, time
    ultimo = date(periodo.anno, periodo.mes, 1)
    ultimo = ultimo.replace(day=periodos.ultimo_dia_del_mes(ultimo))
    return timezone.make_aware(datetime.combine(ultimo, time(23, 59)))


def _fotografiar(cierre, unidad):
    """Rellena la cabecera con los datos de la unidad y rehace su fotografía.
    Si el cierre ya tenía filas (redeclaración o actualización), se sustituyen."""
    if cierre.pk:
        cierre.cargos.all().delete()
        cierre.contratos.all().delete()
    cierre.correcciones = ''
    for campo, valor in captura.datos_de_unidad(unidad).items():
        setattr(cierre, campo, valor)
    cierre.save()

    totales = captura.construir_fotografia(cierre)
    for campo, valor in totales.items():
        setattr(cierre, campo, valor)
    cierre.save(update_fields=list(totales.keys()))
    return totales


def cerrar_automaticamente(hoy=None):
    """Cierra el mes anterior de cada unidad obligada que no lo declaró.

    La fotografía sale de los datos del momento en que corre (el primer uso del
    día 1, o del siguiente día que alguien entre) y lleva la hora 23:59 del
    último día del mes. Se marca `automatico=True` y fuera de plazo. Cada unidad
    va en su propia transacción y bloqueada: si dos procesos del servidor corren
    a la vez, el segundo ve el cierre del primero y no hace nada.

    Devuelve cuántas unidades cerró.
    """
    from . import avisos

    hoy = hoy or date.today()
    periodo = periodos.periodo_a_cerrar_automaticamente(hoy)
    if periodo is None:
        return 0

    cerradas = (CierreUnidad.objects.filter(anno=periodo.anno, mes=periodo.mes)
                .values_list('unidad_id', flat=True))
    candidatas = list(_unidades_obligadas().exclude(pk__in=cerradas)
                      .values_list('pk', flat=True))

    total = 0
    for unidad_id in candidatas:
        with transaction.atomic():
            unidad = (UnidadOrganizativa.objects.select_for_update()
                      .select_related('tipo').get(pk=unidad_id))
            if _cierre_de(unidad, periodo) is not None:
                continue
            cierre = CierreUnidad(
                unidad=unidad, anno=periodo.anno, mes=periodo.mes,
                declarado_por=None,
                declarado_por_nombre=NOMBRE_CIERRE_AUTOMATICO,
                fecha_declaracion=_fin_del_periodo(periodo),
                en_plazo=False,
                automatico=True,
            )
            totales = _fotografiar(cierre, unidad)
            refrescar_estado(unidad, hoy)

            registrar_auditoria(
                usuario=None,
                usuario_nombre=NOMBRE_CIERRE_AUTOMATICO,
                accion=AccionAuditoria.CREAR,
                instancia=cierre,
                unidad=unidad,
                modulo=MODULO,
                descriptor=(f'Cierre automático de {periodo.etiqueta} — '
                            f'{unidad.descripcion}'),
                datos_despues={'periodo': periodo.clave, 'automatico': True, **totales},
            )
            avisos.avisar_cierre_automatico(cierre, hoy)
            total += 1

    if total:
        logger.info('Cierre automático de %s: %s unidad(es).', periodo.etiqueta, total)
    return total


# --------------------------------------------------------------------------
# Transiciones
# --------------------------------------------------------------------------

def cierre_actualizable(unidad, hoy=None):
    """El cierre automático del mes anterior, si hoy (días 1 a 3) se puede
    actualizar. None en cualquier otro caso: solo se actualizan los cierres que
    hizo Orbith, nunca los que declaró la unidad."""
    periodo = periodos.periodo_actualizable(hoy)
    if periodo is None:
        return None
    cierre = _cierre_de(unidad, periodo)
    if cierre is None or not cierre.automatico:
        return None
    return cierre


@transaction.atomic
def declarar_actualizada(unidad, usuario, hoy=None):
    """Declara la unidad actualizada y congela su fotografía.

    Dos casos:

    * Del día 20 al último día del mes: cierra el mes en curso (en plazo hasta
      el 25, fuera de plazo después).
    * Del día 1 al 3: si Orbith cerró automáticamente el mes anterior, lo
      ACTUALIZA con la situación de ahora. Sigue siendo un cierre automático;
      queda anotado cuándo y quién lo actualizó.
    """
    hoy = hoy or date.today()
    unidad = UnidadOrganizativa.objects.select_for_update().select_related('tipo').get(pk=unidad.pk)

    from . import permisos
    if permisos.es_principal(unidad):
        raise ErrorDeCierre(permisos.MENSAJE_ES_PRINCIPAL)
    if not permisos.puede_declarar(usuario, unidad):
        raise ErrorDeCierre(
            'Solo puede declarar Unidades Organizativas que tenga asignadas.')

    nombre = ''
    if usuario is not None:
        nombre = usuario.get_full_name() or usuario.username

    actualizable = cierre_actualizable(unidad, hoy)
    if actualizable is not None:
        return _actualizar_automatico(actualizable, unidad, usuario, nombre, hoy)

    ultimo = ultimo_periodo_cerrado(unidad)
    periodo = periodos.periodo_declarable(ultimo, hoy)

    if periodo is None:
        if ultimo is not None and ultimo >= periodos.periodo_de(hoy):
            raise ErrorDeCierre(
                f'La unidad ya declaró el cierre de {ultimo.etiqueta}. '
                'El próximo ciclo comienza el mes que viene.')
        raise ErrorDeCierre(
            f'La declaración solo puede realizarse a partir del día '
            f'{DIA_INICIO_VENTANA} de cada mes.')

    # Redeclaración tras reabrir: se reemplaza la fotografía anterior (regla 11).
    # La cabecera se conserva para no perder el id, pero sus filas se rehacen.
    cierre = _cierre_de(unidad, periodo)
    es_redeclaracion = cierre is not None
    if not es_redeclaracion:
        cierre = CierreUnidad(unidad=unidad, anno=periodo.anno, mes=periodo.mes)

    cierre.declarado_por = usuario
    cierre.declarado_por_nombre = nombre
    cierre.fecha_declaracion = timezone.now()
    cierre.en_plazo = periodos.fue_en_plazo(periodo, hoy)
    cierre.automatico = False
    cierre.fecha_actualizacion = None
    totales = _fotografiar(cierre, unidad)

    estado = refrescar_estado(unidad, hoy)

    registrar_auditoria(
        usuario=usuario,
        accion=AccionAuditoria.MODIFICAR if es_redeclaracion else AccionAuditoria.CREAR,
        instancia=cierre,
        unidad=unidad,
        modulo=MODULO,
        descriptor=(f'Cierre de {periodo.etiqueta} — {unidad.descripcion} '
                    f'({cierre.estado_plazo})'),
        datos_despues={
            'periodo': periodo.clave,
            'en_plazo': cierre.en_plazo,
            'redeclaracion': es_redeclaracion,
            'estado_resultante': estado.get_estado_display(),
            **totales,
        },
    )

    from . import avisos
    avisos.avisar_declaracion(cierre, estado)

    return cierre


def _actualizar_automatico(cierre, unidad, usuario, nombre, hoy):
    """Rehace la fotografía de un cierre automático con los datos de ahora."""
    antes = {
        'total_cargos': cierre.total_cargos,
        'total_plazas_aprobadas': cierre.total_plazas_aprobadas,
        'total_plazas_cubiertas': cierre.total_plazas_cubiertas,
        'total_contratos': cierre.total_contratos,
    }
    cierre.declarado_por = usuario
    cierre.declarado_por_nombre = nombre
    cierre.fecha_actualizacion = timezone.now()
    totales = _fotografiar(cierre, unidad)
    estado = refrescar_estado(unidad, hoy)

    registrar_auditoria(
        usuario=usuario,
        accion=AccionAuditoria.MODIFICAR,
        instancia=cierre,
        unidad=unidad,
        modulo=MODULO,
        descriptor=(f'Actualización del cierre automático de '
                    f'{cierre.periodo.etiqueta} — {unidad.descripcion}'),
        datos_antes=antes,
        datos_despues={'periodo': cierre.periodo.clave, 'automatico': True, **totales},
    )

    from . import avisos
    avisos.avisar_declaracion(cierre, estado)
    return cierre


@transaction.atomic
def reabrir(unidad, usuario, hoy=None):
    """Devuelve la unidad a Pendiente para corregir datos y volver a declarar.

    Solo el cierre del mes en curso y solo dentro de la ventana: pasado el día 25
    el cierre es definitivo y los cambios pertenecen ya al mes siguiente
    (regla 10). Borra la fotografía —el requisito acepta explícitamente perderla
    al ser reemplazada— pero deja el hecho registrado en Auditoría con sus
    totales, para que se pueda demostrar qué se descartó.
    """
    hoy = hoy or date.today()
    unidad = UnidadOrganizativa.objects.select_for_update().select_related('tipo').get(pk=unidad.pk)

    from . import permisos
    if permisos.es_principal(unidad):
        raise ErrorDeCierre(permisos.MENSAJE_ES_PRINCIPAL)
    if not permisos.puede_declarar(usuario, unidad):
        raise ErrorDeCierre(
            'Solo puede modificar Unidades Organizativas que tenga asignadas.')

    actual = periodos.periodo_de(hoy)
    cierre = _cierre_de(unidad, actual)
    if cierre is None:
        raise ErrorDeCierre(
            f'La unidad no tiene declarado el cierre de {actual.etiqueta}.')

    if not periodos.puede_reabrirse(actual, hoy):
        raise ErrorDeCierre(
            f'El cierre de {actual.etiqueta} ya no puede reabrirse: solo se '
            f'reabre del día {DIA_INICIO_VENTANA} al {DIA_FIN_VENTANA}. Cualquier '
            'cambio que haga ahora pertenece al mes siguiente.')

    datos_antes = {
        'periodo': actual.clave,
        'declarado_por': cierre.declarado_por_nombre,
        'fecha_declaracion': cierre.fecha_declaracion.isoformat() if cierre.fecha_declaracion else None,
        'total_cargos': cierre.total_cargos,
        'total_plazas_aprobadas': cierre.total_plazas_aprobadas,
        'total_plazas_cubiertas': cierre.total_plazas_cubiertas,
        'total_contratos': cierre.total_contratos,
    }
    cierre_id = cierre.pk
    cierre.delete()

    estado = refrescar_estado(unidad, hoy)

    registrar_auditoria(
        usuario=usuario,
        accion=AccionAuditoria.DEVOLVER_A_ESPERA,
        content_type=_content_type_cierre(),
        object_id=cierre_id,
        unidad=unidad,
        modulo=MODULO,
        descriptor=(f'Reapertura del cierre de {actual.etiqueta} — '
                    f'{unidad.descripcion}'),
        datos_antes=datos_antes,
        datos_despues={'estado_resultante': estado.get_estado_display()},
    )

    return estado


def _content_type_cierre():
    from django.contrib.contenttypes.models import ContentType
    return ContentType.objects.get_for_model(CierreUnidad)


# --------------------------------------------------------------------------
# Consultas para informes
# --------------------------------------------------------------------------

def periodos_disponibles():
    """Períodos que tienen al menos un cierre. Ordenados del más reciente al más
    antiguo, para que el selector de los informes no ofrezca meses inexistentes
    (regla 18)."""
    filas = (CierreUnidad.objects
             .values('anno', 'mes')
             .distinct()
             .order_by('-anno', '-mes'))
    return [Periodo(f['anno'], f['mes']) for f in filas]


def unidades_sin_cierre(periodo, unidades_ids=None):
    """Nombres de las unidades que deberían tener cierre en ese período y no lo
    tienen, en orden alfabético. Ver `unidades_sin_cierre_objetos`."""
    return sorted(u.descripcion for u in unidades_sin_cierre_objetos(periodo, unidades_ids))


def unidades_sin_cierre_objetos(periodo, unidades_ids=None):
    """Unidades que deberían tener cierre en ese período y no lo tienen.

    «Deberían» (08-12-2026): toda unidad que no sea Principal, que ya existiera
    en ese mes y que tenga cargos o hubiera declarado alguna vez hasta entonces.
    Antes solo contaban las que ya habían declarado alguna vez, y el informe de
    noviembre de 2026 decía que faltaban 3 unidades cuando faltaban 28.
    """
    from strorganizativa.models import CargoPlantilla

    con_cierre = set(CierreUnidad.objects
                     .filter(anno=periodo.anno, mes=periodo.mes)
                     .values_list('unidad_id', flat=True))
    con_cargos = set(CargoPlantilla.objects
                     .values_list('departamento__unidad_organizativa_id', flat=True))
    primeros = {}
    for fila in CierreUnidad.objects.values('unidad_id', 'anno', 'mes').order_by('anno', 'mes'):
        primeros.setdefault(fila['unidad_id'], Periodo(fila['anno'], fila['mes']))

    fin = _fin_del_periodo(periodo)
    candidatas = (UnidadOrganizativa.objects
                  .exclude(tipo__es_principal=True)
                  .exclude(pk__in=con_cierre)
                  .exclude(created_at__gt=fin))
    if unidades_ids:
        candidatas = candidatas.filter(pk__in=unidades_ids)

    faltantes = []
    for unidad in candidatas.order_by('descripcion'):
        primero = primeros.get(unidad.pk)
        if unidad.pk in con_cargos or (primero and primero <= periodo):
            faltantes.append(unidad)
    return faltantes
