"""La marca de la sesión del teléfono.

Quien entra por `/movil/entrar/` la lleva. Con ella solo puede abrir las pantallas de
consulta (lo aplica `movil.middleware.SesionTelefonoMiddleware`); sin ella, `/movil/` le
pide entrar aunque tenga Orbith abierto en ese mismo navegador.
"""

CLAVE_TELEFONO = 'es_telefono'
CLAVE_UNIDADES = 'movil_unidades'
CLAVE_BUSCADO = 'movil_buscado'
CLAVE_MES = 'movil_mes'
CLAVE_INTELIGENTE = 'movil_inteligente'
CLAVE_DICHO = 'movil_dicho'


def es_sesion_de_telefono(request):
    sesion = getattr(request, 'session', None)
    return bool(sesion is not None and sesion.get(CLAVE_TELEFONO))


def unidades_elegidas(request):
    """Los números de las unidades elegidas en el teléfono, como texto."""
    return request.session.get(CLAVE_UNIDADES) or []


def con_unidades(request):
    """Pone las unidades elegidas donde las leen las funciones del Dashboard (`?uo=`), y
    descarta las que vengan escritas en la dirección."""
    request.GET = request.GET.copy()
    request.GET.setlist('uo', unidades_elegidas(request))


def con_mes(request):
    """Lo mismo para las pantallas que también se ven con un mes cerrado: pone las
    unidades y el mes donde los lee `informes.fuentes.resolver_fuente`."""
    mes = request.session.get(CLAVE_MES)
    request.GET.setlist('ueb', unidades_elegidas(request))
    request.GET['fuente'] = 'cierre' if mes else 'actual'
    request.GET['periodo'] = mes or ''
