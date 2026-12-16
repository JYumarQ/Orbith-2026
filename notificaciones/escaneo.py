"""Escaneo bajo demanda de las reglas evaluables en caliente, FUERA del flujo de
auditoría de Subsanación: nunca importa `subsanacion.servicios`, `subsanacion.models`
ni `subsanacion.signals` — no crea `EjecucionAnalisis`, no escribe `Hallazgo`, no
dispara `analisis_finalizado`. Solo reutiliza las reglas y sus funciones puras de
detección (`ejecutar()`), igual que `subsanacion/en_caliente.py` hace con
`evaluar_instancia()` para el guardado en caliente.

Es el único módulo que conoce a la vez `subsanacion.reglas`/`ContextoAnalisis` y las
funciones de `notificaciones/avisos.py`, del mismo modo que `avisos.py` ya es el único
puente para el flujo en caliente.

La detección SIEMPRE es global (`regla.ejecutar()` recorre toda la empresa, como ya
documenta `subsanacion/reglas/base.py`). El alcance (unidad del moderador, o global
para el admin) decide A QUIÉN se notifica un hallazgo, nunca si el hallazgo existe —
por eso `escanear_para_usuario()` resuelve siempre contra el resultado GLOBAL, no
contra el subconjunto filtrado: un moderador que pierde una unidad no debe dejar
notificaciones "colgadas" en ACTIVA para siempre.
"""

from collections import defaultdict

from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from subsanacion.contexto import ContextoAnalisis
from subsanacion.reglas import obtener_reglas

from .avisos import _registrar_notificacion_de_hallazgo, _resolver_notificaciones_obsoletas
from .destinatarios import destinatarios_de_unidad


def evaluar_reglas_en_caliente(reglas=None):
    """Ejecuta `ejecutar()` de cada regla evaluable en caliente (o de `reglas`),
    con un `ContextoAnalisis()` nuevo y desechable. Devuelve
    `[(regla, [HallazgoDetectado, ...]), ...]`, solo pares con al menos un hallazgo.
    """
    contexto = ContextoAnalisis()
    if reglas is None:
        reglas = [r for r in obtener_reglas() if r.evaluable_en_caliente]

    resultados = []
    for regla in reglas:
        detectados = list(regla.ejecutar(contexto))
        if detectados:
            resultados.append((regla, detectados))
    return resultados


def filtrar_por_unidades(resultados, unidades):
    """`unidades=None` -> alcance global, no filtra. En otro caso, `unidades` es un
    iterable de ids de `UnidadOrganizativa`: solo pasan los hallazgos cuyo
    `unidad_organizativa_id` esté en ese conjunto. Un hallazgo sin unidad
    (`unidad_organizativa_id=None`) queda excluido salvo alcance global.
    """
    if unidades is None:
        return resultados

    unidades = set(unidades)
    filtrados = []
    for regla, detectados in resultados:
        seleccion = [h for h in detectados if h.unidad_organizativa_id in unidades]
        if seleccion:
            filtrados.append((regla, seleccion))
    return filtrados


def _claves_vigentes_de(resultados):
    """`{(content_type_id, object_id, codigo_regla, clave_extra), ...}` de `resultados`."""
    claves = set()
    for regla, detectados in resultados:
        tipo_ct = ContentType.objects.get_for_model(regla.obtener_modelo())
        for hallazgo in detectados:
            claves.add((tipo_ct.id, hallazgo.object_id, regla.codigo, hallazgo.clave_extra or ''))
    return claves


def notificar_resultados(resultados_creacion, destinatario, *, resultados_globales=None,
                         codigos_relevantes=None, alcance_de_todos=None, resolver=True):
    """Traduce `resultados_creacion` (ya filtrado por alcance) en `Notificacion` para
    `destinatario`, reutilizando el helper de `avisos.py`. Resuelve comparando contra
    `resultados_globales` (por defecto, los mismos `resultados_creacion`).

    `alcance_de_todos` (15-12-2026): un `Q` con lo que esta búsqueda revisó entero
    (`Q()` = toda la empresa). Dentro de él, lo que ya no se detecta se resuelve
    también en las copias de los DEMÁS destinatarios, no solo en las de quien buscó.
    `resolver=False` solo crea: el escaneo automático resuelve una sola vez al final.

    `codigos_relevantes` para la resolución se calcula sobre TODAS las reglas
    evaluables en caliente (`obtener_reglas()`), no sobre las que aparecen en
    `resultados_globales`: una regla que ya no detecta NADA (el problema se corrigió
    en todas partes) desaparece de `resultados_globales` por completo, y aun así hay
    que poder resolver sus notificaciones activas. Derivarlo solo de los hallazgos
    encontrados dejaría esas notificaciones «colgadas» en ACTIVA para siempre.
    """
    resultados_globales = (
        resultados_globales if resultados_globales is not None else resultados_creacion)

    # Las fichas de quien causó baja no reciben alertas: nadie las va a completar
    # (decisión de RRHH del 13-10-2026; ver `receptores.borrar_avisos_del_contrato`).
    from bolsa.models import Aspirante
    de_baja = {str(pk) for pk in Aspirante.objects.filter(estado='BAJA').values_list('pk', flat=True)}

    for regla, detectados in resultados_creacion:
        modelo = regla.obtener_modelo()
        tipo_ct = ContentType.objects.get_for_model(modelo)
        for hallazgo in detectados:
            if modelo is Aspirante and hallazgo.object_id in de_baja:
                continue
            _registrar_notificacion_de_hallazgo(
                tipo_ct=tipo_ct, object_id=hallazgo.object_id,
                destinatario=destinatario, regla=regla, hallazgo=hallazgo)

    if not resolver:
        return
    if codigos_relevantes is None:
        codigos_relevantes = {r.codigo for r in obtener_reglas() if r.evaluable_en_caliente}
    claves_vigentes = _claves_vigentes_de(resultados_globales)
    _resolver_notificaciones_obsoletas(
        destinatario=destinatario, codigos_relevantes=codigos_relevantes,
        claves_vigentes=claves_vigentes)
    if alcance_de_todos is not None:
        _resolver_notificaciones_obsoletas(
            destinatario=None, codigos_relevantes=codigos_relevantes,
            claves_vigentes=claves_vigentes, alcance=alcance_de_todos)


def reglas_de_la_busqueda():
    """Las reglas en caliente más las Críticas y Altas de la revisión por registro
    (Fase 2, 23-10-2026): así la búsqueda pone al día en la campana todo lo
    importante del alcance del usuario, no solo los datos de ficha."""
    from subsanacion.por_registro import reglas_por_registro
    revisadas = {r.codigo for r in reglas_por_registro()}
    return [r for r in obtener_reglas()
            if r.evaluable_en_caliente or r.codigo in revisadas]


def partes_de_la_busqueda():
    """Los módulos de reglas en los que se parte la búsqueda (24-10-2026), en el
    orden de Subsanación. Hacerla de una vez podía superar el tiempo máximo de una
    petición en el servidor (gunicorn corta a los 30 s) y el usuario veía «Error al
    buscar incidencias»; por trozos, cada petición hace un módulo."""
    from subsanacion.constantes import CLAVES_MODULOS
    presentes = {r.modulo for r in reglas_de_la_busqueda()}
    return [clave for clave in CLAVES_MODULOS if clave in presentes]


def _registros_de_unidades(unidades):
    """Ids de los contratos, fichas y cargos de esas unidades, para `solo_registros`.

    Las fichas son las de quien tiene contrato en ellas: la persona no guarda unidad
    propia (campo eliminado el 26-10-2026)."""
    from contratos.models import CAlta
    from strorganizativa.models import CargoPlantilla

    contratos = list(CAlta.objects.filter(
        cargo__departamento__unidad_organizativa__in=unidades).values_list('pk', 'aspirante_id'))
    fichas = {a for _, a in contratos}
    cargos = CargoPlantilla.objects.filter(
        departamento__unidad_organizativa__in=unidades).values_list('pk', flat=True)
    return {
        'contratos.calta': [pk for pk, _ in contratos],
        'bolsa.aspirante': list(fichas),
        'strorganizativa.cargoplantilla': list(cargos),
    }


def escanear_para_usuario(usuario, modulo=None):
    """Escaneo del usuario: el botón «Buscar incidencias» y la búsqueda automática
    al iniciar sesión (Administrador cada 2 h, Moderador cada 30 min, ver
    `subsanacion.automatico`).

    Admin -> alcance global (sin filtro). Moderador -> sus unidades asignadas
    (`usuario.unidades`); si no tiene ninguna, el alcance es un conjunto VACÍO (no
    global) y el escaneo no encuentra nada en su nombre. Devuelve el total de
    incidencias notificadas.

    Con `modulo`, solo las reglas de ese módulo: es un trozo de la búsqueda (ver
    `partes_de_la_busqueda`). Cada trozo crea y resuelve SOLO las notificaciones de
    sus reglas (`codigos_relevantes`), así que los trozos no se pisan entre sí.
    """
    reglas = reglas_de_la_busqueda()
    if modulo is not None:
        reglas = [r for r in reglas if r.modulo == modulo]
    unidades = None if usuario.es_admin else list(
        usuario.unidades.values_list('pk', flat=True))
    if unidades is None:
        resultados_globales = evaluar_reglas_en_caliente(reglas)
        alcance_de_todos = Q()   # el Administrador revisa toda la empresa
    else:
        # Moderador: las reglas solo recorren SUS contratos, fichas y cargos (24-10-2026),
        # no los ~2.000 de la empresa para luego descartar casi todo. Mismas reglas,
        # limitadas con `solo_registros` (ver `subsanacion.reglas.base`).
        from subsanacion.reglas.base import solo_registros
        registros = _registros_de_unidades(unidades)
        with solo_registros(registros):
            resultados_globales = evaluar_reglas_en_caliente(reglas)
        alcance_de_todos = _alcance_de_registros(registros)
    resultados_creacion = filtrar_por_unidades(resultados_globales, unidades)
    notificar_resultados(resultados_creacion, usuario, resultados_globales=resultados_globales,
                         codigos_relevantes={r.codigo for r in reglas},
                         alcance_de_todos=alcance_de_todos)
    return sum(len(detectados) for _, detectados in resultados_creacion)


def _alcance_de_registros(registros):
    """`Q` con las notificaciones de esos registros (`_registros_de_unidades`): lo que
    la búsqueda de un Moderador revisó entero. Fuera de él no puede dar nada por
    corregido para los demás."""
    from django.apps import apps

    alcance = Q(pk__in=[])
    for etiqueta, ids in registros.items():
        if ids:
            tipo = ContentType.objects.get_for_model(apps.get_model(etiqueta))
            alcance |= Q(content_type=tipo, object_id__in=[str(i) for i in ids])
    return alcance


def escanear_globalmente_y_notificar_por_unidad():
    """Escaneo AUTOMÁTICO (comando de gestión `escanear_incidencias`).

    Recorre toda la empresa UNA sola vez y reparte cada hallazgo a
    `destinatarios_de_unidad()` de su unidad. Los hallazgos sin unidad se notifican a
    todos los administradores activos (el admin es el único rol de alcance global; un
    moderador no puede "adoptar" un hallazgo sin unidad con la que emparejarlo).
    Devuelve `{'notificados': N, 'sin_unidad': M}`.
    """
    from usuarios.models import CustomUser

    resultados_globales = evaluar_reglas_en_caliente()

    por_unidad = defaultdict(list)   # unidad_id -> [(regla, hallazgo), ...]
    sin_unidad = []
    for regla, detectados in resultados_globales:
        for hallazgo in detectados:
            if hallazgo.unidad_organizativa_id is None:
                sin_unidad.append((regla, hallazgo))
            else:
                por_unidad[hallazgo.unidad_organizativa_id].append((regla, hallazgo))

    hallazgos_por_destinatario = defaultdict(list)
    for unidad_id, pares in por_unidad.items():
        for destinatario in destinatarios_de_unidad(unidad_id):
            hallazgos_por_destinatario[destinatario].extend(pares)

    if sin_unidad:
        for admin in CustomUser.objects.filter(es_admin=True, is_active=True):
            hallazgos_por_destinatario[admin].extend(sin_unidad)

    notificados = 0
    for destinatario, pares in hallazgos_por_destinatario.items():
        agrupado = defaultdict(list)
        for regla, hallazgo in pares:
            agrupado[regla].append(hallazgo)
        resultados_creacion = list(agrupado.items())
        notificar_resultados(
            resultados_creacion, destinatario, resultados_globales=resultados_globales,
            resolver=False)
        notificados += sum(len(detectados) for _, detectados in resultados_creacion)

    # Lo que ya no se detecta se resuelve UNA vez y para TODOS los destinatarios
    # (15-12-2026): este escaneo recorre toda la empresa. Antes se repetía por cada
    # destinatario con avisos activos, y cada pasada solo cerraba los suyos.
    codigos_relevantes = {r.codigo for r in obtener_reglas() if r.evaluable_en_caliente}
    _resolver_notificaciones_obsoletas(
        destinatario=None, codigos_relevantes=codigos_relevantes,
        claves_vigentes=_claves_vigentes_de(resultados_globales))

    return {'notificados': notificados, 'sin_unidad': len(sin_unidad)}
