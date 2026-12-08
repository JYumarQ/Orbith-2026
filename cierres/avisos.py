"""Notificaciones del ciclo de cierres.

Sigue el patrón de `notificaciones/avisos.py`: una fila por destinatario,
deduplicada por `(content_type, object_id, destinatario, codigo_regla,
clave_extra)` con `update_or_create()`, y **nunca falla**. Si no hay a quién
avisar se registra un `warning` y se sigue: que una unidad no tenga moderador
asignado no puede impedir que se declare su cierre.

`clave_extra` es siempre el período (`2026-08`), así que el aviso de agosto y el
de septiembre son filas distintas, pero repetir el barrido tres veces el mismo
día no crea tres avisos.
"""

import logging

from django.contrib.contenttypes.models import ContentType
from django.utils import timezone

from notificaciones.destinatarios import destinatarios_de_unidad
from notificaciones.models import Notificacion
from subsanacion.constantes import CRITICIDAD_ALTA, CRITICIDAD_MEDIA

from .constantes import (CODIGO_CIERRE_AUTOMATICO, CODIGO_CIERRE_ESTA_NOCHE,
                         CODIGO_DESACTUALIZADA, CODIGO_HOY_ULTIMO_DIA,
                         CODIGO_ULTIMO_DIA, CODIGO_VENTANA_ABIERTA,
                         DIA_FIN_VENTANA, DIA_LIMITE_ACTUALIZAR)
from .models import EstadoUnidad

logger = logging.getLogger(__name__)


def _content_type_unidad():
    from strorganizativa.models import UnidadOrganizativa
    return ContentType.objects.get_for_model(UnidadOrganizativa)


def _emitir(*, unidad, codigo, clave_extra, titulo, mensaje, severidad,
            tipo=Notificacion.Tipo.RECORDATORIO, fecha_objetivo=None):
    """Crea o actualiza el aviso para cada destinatario de la unidad.

    Se apunta a la Unidad Organizativa y no al cierre porque el aviso existe
    justamente cuando el cierre todavía NO existe.
    """
    destinatarios = list(destinatarios_de_unidad(unidad))
    if not destinatarios:
        logger.warning(
            'Cierre %s de la unidad %s sin destinatarios a los que avisar '
            '(sin moderador asignado ni administradores activos).',
            clave_extra, unidad)
        return 0

    tipo_ct = _content_type_unidad()
    for destinatario in destinatarios:
        existente = Notificacion.objects.filter(
            content_type=tipo_ct, object_id=str(unidad.pk), destinatario=destinatario,
            codigo_regla=codigo, clave_extra=clave_extra,
        ).first()
        if existente and existente.estado == Notificacion.Estado.DESCARTADA:
            continue

        Notificacion.objects.update_or_create(
            content_type=tipo_ct, object_id=str(unidad.pk), destinatario=destinatario,
            codigo_regla=codigo, clave_extra=clave_extra,
            defaults={
                'titulo': titulo,
                'mensaje': mensaje,
                'tipo': tipo,
                'origen': Notificacion.Origen.SISTEMA,
                'estado': Notificacion.Estado.ACTIVA,
                'severidad': severidad,
                'fecha_resolucion': None,
                'fecha_objetivo': fecha_objetivo,
                'unidad': unidad,
            },
        )
    return len(destinatarios)


def _resolver(unidad, codigo, clave_extra):
    """Marca como resuelto un aviso que ya no aplica. No toca `leido`."""
    Notificacion.objects.filter(
        content_type=_content_type_unidad(),
        object_id=str(unidad.pk),
        codigo_regla=codigo,
        clave_extra=clave_extra,
        estado=Notificacion.Estado.ACTIVA,
    ).update(estado=Notificacion.Estado.RESUELTA, fecha_resolucion=timezone.now())


# --------------------------------------------------------------------------
# Puntos de entrada
# --------------------------------------------------------------------------

def avisar_ventana_abierta(unidad, periodo, hoy):
    """Día 20: se abrió el plazo y la unidad todavía no ha declarado."""
    dias = DIA_FIN_VENTANA - hoy.day
    return _emitir(
        unidad=unidad,
        codigo=CODIGO_VENTANA_ABIERTA,
        clave_extra=periodo.clave,
        titulo=f'Declare su plantilla — {periodo.etiqueta}',
        mensaje=(f'Ya puede declarar el cierre de {periodo.etiqueta} de la unidad '
                 f'«{unidad.descripcion}». Está en plazo hasta el día '
                 f'{DIA_FIN_VENTANA} (le quedan {dias} día(s)).'),
        severidad=CRITICIDAD_MEDIA,
        fecha_objetivo=hoy.replace(day=DIA_FIN_VENTANA),
    )


def avisar_ultimo_dia(unidad, periodo, hoy):
    """Día 24: mañana es el último día para cerrar en plazo."""
    return _emitir(
        unidad=unidad,
        codigo=CODIGO_ULTIMO_DIA,
        clave_extra=periodo.clave,
        titulo=f'Mañana termina el plazo — cierre de {periodo.etiqueta}',
        mensaje=(f'Mañana, día {DIA_FIN_VENTANA}, es el último día para declarar a '
                 f'tiempo el cierre de {periodo.etiqueta} de la unidad '
                 f'«{unidad.descripcion}». Después quedará fuera de plazo.'),
        severidad=CRITICIDAD_MEDIA,
        fecha_objetivo=hoy.replace(day=DIA_FIN_VENTANA),
    )


def avisar_hoy_ultimo_dia(unidad, periodo, hoy):
    """Día 25: hoy es el último día para cerrar en plazo."""
    return _emitir(
        unidad=unidad,
        codigo=CODIGO_HOY_ULTIMO_DIA,
        clave_extra=periodo.clave,
        titulo=f'Hoy termina el plazo — cierre de {periodo.etiqueta}',
        mensaje=(f'Hoy es el último día para declarar a tiempo el cierre de '
                 f'{periodo.etiqueta} de la unidad «{unidad.descripcion}». Desde '
                 f'mañana quedará fuera de plazo.'),
        severidad=CRITICIDAD_ALTA,
        fecha_objetivo=hoy,
    )


def avisar_cierre_esta_noche(unidad, periodo, hoy):
    """Último día del mes: si no declara, Orbith cerrará la unidad esta noche."""
    return _emitir(
        unidad=unidad,
        codigo=CODIGO_CIERRE_ESTA_NOCHE,
        clave_extra=periodo.clave,
        titulo=f'Esta noche cierra Orbith — {periodo.etiqueta}',
        mensaje=(f'La unidad «{unidad.descripcion}» no ha declarado el cierre de '
                 f'{periodo.etiqueta}. Si no lo hace hoy, Orbith la cerrará '
                 f'automáticamente esta noche con los datos que tenga.'),
        severidad=CRITICIDAD_ALTA,
        tipo=Notificacion.Tipo.ALERTA,
        fecha_objetivo=hoy,
    )


def avisar_cierre_automatico(cierre, hoy):
    """Día 1: Orbith cerró la unidad; puede actualizarlo hasta el día 3."""
    unidad = cierre.unidad
    periodo = cierre.periodo
    for codigo in (CODIGO_VENTANA_ABIERTA, CODIGO_ULTIMO_DIA, CODIGO_HOY_ULTIMO_DIA,
                   CODIGO_CIERRE_ESTA_NOCHE, CODIGO_DESACTUALIZADA):
        _resolver(unidad, codigo, periodo.clave)
    return _emitir(
        unidad=unidad,
        codigo=CODIGO_CIERRE_AUTOMATICO,
        clave_extra=periodo.clave,
        titulo=f'Orbith cerró {periodo.etiqueta} por su unidad',
        mensaje=(f'La unidad «{unidad.descripcion}» no declaró el cierre de '
                 f'{periodo.etiqueta} y Orbith lo cerró automáticamente. Puede '
                 f'actualizarlo con la situación actual hasta el día '
                 f'{DIA_LIMITE_ACTUALIZAR}, desde el Gestor de Plantilla.'),
        severidad=CRITICIDAD_MEDIA,
        fecha_objetivo=hoy.replace(day=DIA_LIMITE_ACTUALIZAR),
    )


def avisar_desactualizada(unidad, periodo, meses_pendientes=1):
    """Recordatorio que el Administrador envía a mano desde Estadísticas de uso a
    una unidad que dejó pasar el día 25 sin declarar el mes en curso.
    (`meses_pendientes` se conserva por compatibilidad: ya no se arrastran meses.)"""
    return _emitir(
        unidad=unidad,
        codigo=CODIGO_DESACTUALIZADA,
        clave_extra=periodo.clave,
        titulo=f'Cierre atrasado — {periodo.etiqueta}',
        mensaje=(f'La unidad «{unidad.descripcion}» no declaró el cierre de '
                 f'{periodo.etiqueta} dentro del plazo. Todavía puede declararlo '
                 f'hasta el último día del mes desde el Gestor de Plantilla; si no, '
                 f'Orbith lo cerrará automáticamente.'),
        severidad=CRITICIDAD_ALTA,
        tipo=Notificacion.Tipo.ALERTA,
    )


def avisar_declaracion(cierre, estado):
    """Tras declarar: se resuelven los avisos de ese período.

    No emite nada nuevo — la declaración no es un problema del que avisar, es la
    desaparición de uno. También al actualizar un cierre automático.
    """
    unidad = cierre.unidad
    clave = cierre.periodo.clave
    for codigo in (CODIGO_VENTANA_ABIERTA, CODIGO_ULTIMO_DIA, CODIGO_HOY_ULTIMO_DIA,
                   CODIGO_CIERRE_ESTA_NOCHE, CODIGO_CIERRE_AUTOMATICO,
                   CODIGO_DESACTUALIZADA):
        _resolver(unidad, codigo, clave)

    if estado.estado == EstadoUnidad.ACTUALIZADA:
        logger.info('Unidad %s al día tras declarar %s.', unidad, clave)
