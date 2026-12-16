"""Modo de mantenimiento con aviso previo (16-12-2026, versión 3.12.0).

Antes, al activarlo, cada usuario normal salía de Orbith en su siguiente clic, sin
aviso y perdiendo lo que estuviera escribiendo. Ahora (decisiones del usuario):

* El Administrador lo **avisa**: Orbith sigue funcionando 5 minutos y a todos les sale
  una ventana encima de todo, que no se cierra y se puede arrastrar, con la cuenta atrás
  hasta la hora de entrada. También puede entrar **ahora** o **cancelar** el aviso.
* La ventana llega SIN preguntas periódicas al servidor (el usuario no quiso esa carga):
  al cargar o cambiar de página y en las respuestas de lo que ya se hace (guardar, abrir
  una ventana…), por la cabecera `CABECERA`. Quien no haga nada, no la ve.
* A la hora, el aviso pasa a mantenimiento de verdad la primera vez que alguien pregunta
  (`estado()`): no hace falta ningún proceso vigilando el reloj.
* Los Administradores siguen sin ser expulsados y lo reabren desde Usuarios, como antes.
"""

from datetime import timedelta

from django.utils import timezone

from configuracion.models import Configuracion

#: Tiempo de aviso antes de entrar en mantenimiento.
AVISO = timedelta(minutes=5)

#: Cabecera de respuesta con la que la página se entera del aviso sin preguntar:
#: «<segundos que faltan>;<hora HH:MM>» o «ninguno».
CABECERA = 'X-Orbith-Mantenimiento'


def estado():
    """`{'activo': bool, 'desde': datetime | None}` con una sola consulta pequeña.

    `desde` es la hora del aviso mientras aún no ha llegado. Si ya llegó, se pasa a
    mantenimiento en ese momento (una sola vez aunque pregunten varios a la vez: el
    `filter` por la misma hora hace que solo uno lo escriba).
    """
    fila = (Configuracion.objects
            .values('pk', 'modo_mantenimiento', 'mantenimiento_desde')
            .order_by('pk').first())
    if not fila:
        return {'activo': False, 'desde': None}
    desde = fila['mantenimiento_desde']
    if fila['modo_mantenimiento']:
        return {'activo': True, 'desde': None}
    if desde and timezone.now() >= desde:
        Configuracion.objects.filter(pk=fila['pk'], mantenimiento_desde=desde).update(
            modo_mantenimiento=True, mantenimiento_desde=None)
        return {'activo': True, 'desde': None}
    return {'activo': False, 'desde': desde}


def en_mantenimiento():
    return estado()['activo']


def segundos_que_faltan(desde):
    return max(0, int((desde - timezone.now()).total_seconds()))


def valor_de_cabecera(datos):
    """Lo que viaja en `CABECERA` para el estado `datos` (de `estado()`)."""
    desde = datos.get('desde') if datos else None
    if not desde:
        return 'ninguno'
    return '%d;%s' % (segundos_que_faltan(desde), timezone.localtime(desde).strftime('%H:%M'))


def _config():
    config = Configuracion.objects.order_by('pk').first()
    if config is None:
        raise ValueError('No existe una Configuración global.')
    return config


def avisar(espera=AVISO):
    """Avisa a todos y entra en mantenimiento dentro de `espera`. Devuelve la hora."""
    config = _config()
    config.modo_mantenimiento = False
    config.mantenimiento_desde = timezone.now() + espera
    config.save()
    return config.mantenimiento_desde


def activar_ya():
    config = _config()
    config.modo_mantenimiento = True
    config.mantenimiento_desde = None
    config.save()


def cancelar_aviso():
    config = _config()
    config.mantenimiento_desde = None
    config.save()


def desactivar():
    config = _config()
    config.modo_mantenimiento = False
    config.mantenimiento_desde = None
    config.save()
