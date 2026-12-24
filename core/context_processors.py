"""Context processors globales de Orbith."""
from nomencladores.models import COLORES_CAT_OCUPACIONAL, COLORES_SEXO
from usuarios.mixins import puede_editar as _puede_editar

from .changelog import ORBITH_INFO, ORBITH_VERSION, obtener_changelog


def orbith(request):
    """Expone la versión, la ficha del sistema y las preferencias del usuario.

    El navbar se pinta en todas las páginas autenticadas, así que estos datos
    tienen que estar disponibles sin que cada vista los inyecte a mano.

    Las preferencias se leen, NUNCA se crean aquí: un context processor se
    ejecuta en cada petición (incluidas las de solo lectura) y no debe escribir
    en base de datos. La fila se crea cuando el usuario guarda una preferencia.
    """
    if getattr(request, 'es_movil', False):
        # El teléfono no tiene barra lateral ni campana: sin contadores que calcular.
        return {'orbith_version': ORBITH_VERSION,
                'colores_categoria': COLORES_CAT_OCUPACIONAL,
                'colores_sexo': COLORES_SEXO}

    contexto = {
        # `puede_editar`: Administrador y Moderador sí, Observador no. Es la MISMA
        # función que usan `RequiereEdicionMixin`/`requiere_edicion` en el backend
        # (usuarios/mixins.py), así que lo que se ve en pantalla y lo que el
        # servidor permite no pueden quedar desalineados. Se expone aquí y no en
        # cada vista porque lo consumen los listados de Aspirantes, Bajas y
        # Contratos para pintar los botones de acción inactivos al Observador.
        'puede_editar': _puede_editar(getattr(request, 'user', None)),
        'orbith_version': ORBITH_VERSION,
        'orbith_info': ORBITH_INFO,
        'orbith_changelog': obtener_changelog(),
        # Color de cada categoría ocupacional. Se expone globalmente porque lo
        # consumen pantallas de tres módulos distintos —Dashboard, Informes y
        # los listados— y varios de ellos por JavaScript, en gráficos que no
        # pueden leer el CSS. La fuente es `nomencladores.models`.
        'colores_categoria': COLORES_CAT_OCUPACIONAL,
        # Color del sexo, por el mismo motivo: lo pintan el Dashboard, los
        # listados, los informes y sus exportables, y algunos por JavaScript.
        'colores_sexo': COLORES_SEXO,
        # Valores por defecto: coinciden con los del modelo PreferenciasUsuario.
        'pref_sidebar_colapsada': False,
        'pref_animaciones_activas': True,
        'pref_filas_por_pagina': 25,
    }

    usuario = getattr(request, 'user', None)
    if usuario is not None and usuario.is_authenticated:
        preferencias = getattr(usuario, 'preferencias', None)
        if preferencias is not None:
            contexto['pref_sidebar_colapsada'] = preferencias.sidebar_colapsada
            contexto['pref_animaciones_activas'] = preferencias.animaciones_activas
            contexto['pref_filas_por_pagina'] = preferencias.filas_por_pagina
        contexto.update(_distincion_ranking(usuario, preferencias))
        contexto['advertencias_pendientes'] = _contar_advertencias_pendientes(usuario)
        contexto['solicitudes_pendientes'] = _contar_solicitudes_pendientes(usuario)
        contexto['reportes_pendientes'] = _contar_reportes_pendientes(usuario)
        contexto.update(_progreso_guia(usuario))
        # Permisos especiales (25-10-2026): `permisos.nomencladores`, etc. Verdadero
        # para el Administrador y para el Moderador cuyo perfil lo lleva.
        from usuarios.permisos_especiales import perfil_vigente, permisos_de
        contexto['permisos'] = permisos_de(usuario)
        contexto['perfil_especial'] = perfil_vigente(usuario)
        # Ventana del mantenimiento avisado (16-12-2026): el estado ya lo leyó
        # `usuarios.middleware.ControlAccesoMiddleware`, aquí no se consulta nada.
        contexto['aviso_mantenimiento'] = _aviso_mantenimiento(request)

    return contexto


def _aviso_mantenimiento(request):
    """`{'segundos', 'hora'}` si hay un mantenimiento avisado que aún no ha llegado."""
    from django.utils import timezone

    from usuarios.mantenimiento import segundos_que_faltan

    desde = (getattr(request, 'orbith_mantenimiento', None) or {}).get('desde')
    if not desde:
        return None
    return {'segundos': segundos_que_faltan(desde),
            'hora': timezone.localtime(desde).strftime('%H:%M')}


def _distincion_ranking(usuario, preferencias):
    """Distinción del Ranking Mensual (oro, plata o bronce) que el usuario luce
    este mes, para pintar los iconos de la barra lateral, la campana y su foto.

    - `distincion_ranking`: la que tiene, se muestre o no (Configuración la usa
      para decir "Este mes no tienes distinción").
    - `distincion`: la que se pinta; None si no la tiene o la apagó.

    Una sola consulta indexada (ver `ranking.servicios.distincion_de`). Nunca
    rompe la página: si falla, simplemente no hay distinción.
    """
    try:
        from ranking.servicios import distincion_de
        distincion = distincion_de(usuario)
    except Exception:
        distincion = None
    mostrar = preferencias.mostrar_distincion if preferencias is not None else True
    return {
        'distincion_ranking': distincion,
        'distincion': distincion if mostrar else None,
        'pref_mostrar_distincion': mostrar,
    }


def _progreso_guia(usuario):
    """Progreso del usuario en la Guía de Orbith, para el badge/resumen del
    navbar y del modal de perfil. Cuatro consultas por petición autenticada,
    todas baratas: `TareaGuia` es una tabla de una veintena de filas y el
    filtro por `usuario` en `TareaGuiaUsuario` está indexado (es la columna
    líder de su UniqueConstraint). No se cachea: el proyecto no tiene CACHES
    configurado (ver subsanacion/models.py, que por eso usa una restricción
    de base de datos en vez de un lock de aplicación) y estas tablas son
    demasiado pequeñas para justificar esa complejidad.

    Los números salen de `progreso.servicios.resumen_progreso`, la misma
    función que usa el panel de la Guía, para que solo cuenten las tareas
    del rol del usuario.
    """
    from progreso.servicios import resumen_progreso

    resumen = resumen_progreso(usuario)
    return {
        'progreso_total': resumen['total'],
        'progreso_completadas': resumen['completadas'],
        'progreso_sin_ver': resumen['sin_ver'],
        'progreso_porcentaje': resumen['porcentaje'],
    }


def _contar_advertencias_pendientes(usuario):
    """El número del badge de «Notificaciones» en `sidebar.html`, visible en TODA la
    app: lo mismo que el número rojo de la campana (18-11-2026), es decir, solo lo
    que hay que hacer de la bandeja personal (`notificaciones/campana.py`). Antes
    contaba todas las advertencias sin leer, Medias y Bajas incluidas (miles en un
    Administrador).

    `leido=False` es imprescindible (lo aplica `accionables`): sin él, el contador
    nunca baja aunque el usuario lea todas sus advertencias, porque "leído" y
    "resuelto" son ejes independientes en el modelo (ver `Notificacion.leido`).
    """
    # El Observador ya no ve «Notificaciones» en la barra lateral (el panel es de
    # Administrador y Moderador, ver `notificaciones/views.py::lista_notificaciones`),
    # así que este contador no se pinta en ninguna parte para él. Se corta antes de
    # consultar: es una consulta por CADA petición autenticada, y la más cara de este
    # context processor. Sus avisos personales le siguen llegando por la campana del
    # pie, que tiene su propio contador (`notificaciones_json`).
    if not (usuario.es_admin or usuario.es_moderador):
        return 0

    from notificaciones.campana import accionables
    return accionables(usuario).count()


def _contar_reportes_pendientes(usuario):
    """Reportes de Problemas sin atender ni descartar, para su contador dentro de
    «Administración» en `sidebar.html` (08-12-2026). Solo el Administrador ve ese
    menú, así que solo para él se cuenta."""
    if not getattr(usuario, 'es_admin', False):
        return 0

    from soporte.models import ReporteProblema

    return ReporteProblema.objects.filter(estado=ReporteProblema.ESTADO_PENDIENTE).count()


def _contar_solicitudes_pendientes(usuario):
    """Solicitudes pendientes que `usuario` puede gestionar, para el badge de
    "Solicitudes" en `sidebar.html`.

    A diferencia de `_contar_advertencias_pendientes`, aquí SÍ se importa el criterio de
    alcance en vez de reescribirlo: `solicitudes.filtros.solicitudes_visibles` no es un
    helper privado de una vista, es la función pública que el propio módulo documenta
    como "el único punto donde se decide el alcance" — duplicarla aquí sería la manera
    segura de que las dos copias diverjan con el tiempo.

    Sin acceso al módulo (el Observador) no hay nada que contar: ni siquiera puede ver
    "Solicitudes" en la sidebar.
    """
    if not (getattr(usuario, 'es_admin', False) or getattr(usuario, 'es_moderador', False)):
        return 0

    from solicitudes.filtros import contar_pendientes

    return contar_pendientes(usuario)
