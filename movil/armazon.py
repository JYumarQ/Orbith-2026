"""Lo que comparten todas las pantallas del teléfono: el menú, el armazón y sus reglas."""

from functools import wraps

from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import Resolver404, resolve
from django.utils.cache import patch_cache_control

from cierres.permisos import tiene_acceso as ve_cierres
from dashboard.filtros import resolver_filtros, unidades_visibles
from usuarios.alcance import es_moderador, rotulo_de_alcance, ve_toda_la_empresa

from .sesion import con_unidades, es_sesion_de_telefono


def ve_resumen(usuario):
    """El Resumen es para el Administrador y el Observador, como en el PC."""
    return not es_moderador(usuario)


# Filas del menú: ruta de `movil`, texto, icono (None: va debajo de la anterior), tono y a
# quién se le enseña (None: a todos). Solo entra lo que ya funciona.
MENU = [
    ('inicio', 'Inicio', 'inicio', 't-ver', None),
    ('plantilla', 'Plantilla', 'plantilla', 't-ind', None),
    ('resumen', 'Resumen', None, None, ve_resumen),
    ('anexo17', 'Anexo 17', None, None, None),
    ('anexo17_1', 'Anexo 17.1', None, None, None),
    ('anexo17_2', 'Anexo 17.2', None, None, None),
    ('cierres', 'Cierres', None, None, ve_cierres),
    ('informes', 'Informes RRHH', 'informes', 't-cia', None),
    ('inteligente', 'Informe Inteligente', 'int', 't-fuc', None),
]

# Direcciones que no son una pantalla: no se puede volver a ellas.
SIN_PANTALLA = ('entrar', 'salir', 'unidades', 'mes', 'inteligente_unidades', 'inteligente_mes',
                'inteligente_quitar', 'inteligente_guardar', 'inteligente_compartir')


def direccion_movil(direccion):
    """La misma dirección si es una pantalla del teléfono; si no, ''."""
    try:
        ruta = resolve((direccion or '').split('?')[0])
    except Resolver404:
        return ''
    es_pantalla = (ruta.namespaces == ['movil'] and ruta.url_name not in SIN_PANTALLA
                   and not ruta.url_name.startswith('bajar_'))
    return direccion if es_pantalla else ''


def pintar(request, plantilla, contexto):
    """`render` con lo que necesita el armazón: menú, iniciales y pantalla abierta."""
    usuario = request.user
    nombre = usuario.nombre_completo or usuario.username
    filtro = getattr(request, 'filtro_movil', None)
    if filtro:
        contexto = {'filtro': filtro, 'rotulo_unidades': rotulo_unidades(usuario, filtro), **contexto}
    return render(request, plantilla, {
        'menu': [fila for fila in MENU if fila[4] is None or fila[4](usuario)],
        'pantalla': request.resolver_match.url_name,
        'yo': nombre,
        'mis_iniciales': iniciales(nombre),
        **contexto,
    })


def iniciales(nombre):
    """«Ana María Pérez» → «AM». Con una sola palabra, sus dos primeras letras."""
    palabras = nombre.split()
    letras = ''.join(p[0] for p in palabras[:2]) if len(palabras) > 1 else nombre.strip()[:2]
    return letras.upper()


def _guardar_ya(sesion):
    """Lo que se apuntó antes de la pantalla (la última actividad) se guarda ahora.

    Django guarda la sesión entera al terminar la página. Si es lenta y mientras tanto se
    toca otra cosa, escribiría encima lo de antes: las unidades, el mes o el informe a medias.
    """
    if sesion.modified:
        sesion.save()
        sesion.modified = False


def pantalla_movil(vista):
    """Decorador de todas las pantallas del teléfono.

    Exige la marca, avisa a `core.context_processors.orbith` de que no cuente nada del PC,
    explica los rechazos con el aspecto de la app y prohíbe guardar la página en el
    teléfono: lleva datos personales.
    """
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        if not es_sesion_de_telefono(request):
            return redirect('movil:entrar')
        request.es_movil = True
        con_unidades(request)
        _guardar_ya(request.session)
        try:
            respuesta = vista(request, *args, **kwargs)
        except PermissionDenied as error:
            respuesta = aviso(request, 403, 'No puedes ver esto',
                               str(error) or 'Tu cuenta no tiene permiso para abrirlo.')
        except Http404:
            respuesta = aviso(request, 404, 'Esa página no existe',
                               'La dirección está mal escrita o lo que buscas ya no está.')
        patch_cache_control(respuesta, no_store=True, private=True)
        return respuesta

    # Lo lee `LoginRequiredMiddleware`: sin sesión se va a la entrada del teléfono.
    envoltura.login_url = 'movil:entrar'
    return envoltura


def de_unidades(vista):
    """Para las pantallas con datos de unidades: `vista(request, uo_ids, filtro, ...)`.

    Una cuenta sin unidades se queda en el aviso. Para las funciones del Dashboard, una
    lista de unidades vacía significa «sin filtrar», y le enseñarían toda la empresa.
    """
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        if not ve_toda_la_empresa(request.user) and not unidades_visibles(request.user).exists():
            return aviso(request, 200, 'Tu cuenta no tiene unidades asignadas',
                          'Pide a un Administrador que te las asigne en Orbith.')
        uo_ids, filtro = resolver_filtros(request)
        request.filtro_movil = filtro
        return vista(request, uo_ids, filtro, *args, **kwargs)
    return envoltura


def solo_para(permiso, motivo):
    """Rechaza con `motivo` a quien no cumpla `permiso(usuario)`."""
    def decorador(vista):
        @wraps(vista)
        def envoltura(request, *args, **kwargs):
            if not permiso(request.user):
                raise PermissionDenied(motivo)
            return vista(request, *args, **kwargs)
        return envoltura
    return decorador


def consulta_de(request):
    """Lo que hay que conservar en la dirección al cambiar de página. Las unidades y el
    mes no van: están en la sesión."""
    consulta = request.GET.copy()
    for sobra in ('uo', 'ueb', 'fuente', 'periodo', 'page'):
        consulta.pop(sobra, None)
    return consulta.urlencode()


def rotulo_unidades(usuario, filtro):
    elegidas = filtro['filtro_uo_seleccionadas_txt']
    if len(elegidas) == 1:
        return next(u.descripcion for u in filtro['filtro_uo_opciones'] if str(u.pk) == elegidas[0])
    return '%d unidades' % len(elegidas) if elegidas else rotulo_de_alcance(usuario)


def aviso(request, estado, titulo, texto):
    """Una pantalla que solo dice algo, con el código de respuesta `estado`."""
    respuesta = pintar(request, 'movil/aviso.html',
                       {'titulo': 'Aviso', 'hija': request.resolver_match.url_name != 'inicio',
                        'aviso': titulo, 'texto': texto})
    respuesta.status_code = estado
    return respuesta
