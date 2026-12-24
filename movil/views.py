"""Pantallas de Orbith en el teléfono. Todas son de consulta."""

from django.contrib.auth import logout
from django.contrib.auth.decorators import login_not_required
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from bolsa.models import Aspirante
from cierres.servicios import periodos_disponibles
from contratos.permisos import puede_ver_persona
from contratos.views import PREFIJOS_CONTRATOS
from core.busqueda import aviso_de_codigos
from dashboard.filtros import unidades_visibles
from dashboard.ventanas import VENTANAS
from usuarios.alcance import ve_toda_la_empresa
from usuarios.views import CustomLoginView

from . import busqueda
from . import inicio as datos
from .armazon import consulta_de, de_unidades, direccion_movil, pantalla_movil, pintar
from .ficha import datos_ficha
from .sesion import CLAVE_BUSCADO, CLAVE_MES, CLAVE_TELEFONO, CLAVE_UNIDADES, es_sesion_de_telefono

# Ventanas del Dashboard que se abren como lista de personas.
LISTAS = ('activos', 'altas', 'bajas', 'mes')
POR_PAGINA = 30


@method_decorator(login_not_required, name='dispatch')
class EntrarMovilView(CustomLoginView):
    """La entrada de siempre (mismo bloqueo, mantenimiento y Auditoría) con otra cara."""

    template_name = 'movil/entrar.html'
    # Una sesión del PC no vale para el teléfono: tiene que poder ver el formulario.
    redirect_authenticated_user = False

    def dispatch(self, request, *args, **kwargs):
        request.es_movil = True
        if request.user.is_authenticated and es_sesion_de_telefono(request):
            return redirect('movil:inicio')
        return super().dispatch(request, *args, **kwargs)

    def get_form(self, form_class=None):
        formulario = super().get_form(form_class)
        # En un teléfono, el foco automático abre el teclado y tapa la pantalla.
        formulario.fields['username'].widget.attrs.pop('autofocus', None)
        return formulario

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        # Después de `login()`, que puede estrenar una sesión vacía.
        self.request.session[CLAVE_TELEFONO] = True
        return respuesta

    def get_default_redirect_url(self):
        return reverse('movil:inicio')

    def get_redirect_url(self):
        """Solo vuelve a pantallas del teléfono."""
        return direccion_movil(super().get_redirect_url())


@login_not_required  # con la sesión ya caducada, «Salir» también lleva a la entrada
@require_POST
def salir(request):
    logout(request)
    return redirect('movil:entrar')


@pantalla_movil
@require_GET
@de_unidades
def inicio(request, uo_ids, filtro):
    return pintar(request, 'movil/inicio.html', datos.datos_inicio(uo_ids, filtro))


@pantalla_movil
@require_GET
@de_unidades
def plantilla(request, uo_ids, filtro):
    return pintar(request, 'movil/plantilla.html',
                  {'titulo': 'Plantilla', **datos.datos_plantilla(uo_ids, filtro)})


@pantalla_movil
@require_GET
@de_unidades
def lista(request, uo_ids, filtro, clave):
    """Las personas que hay detrás de una cifra: la misma ventana que abre el Dashboard."""
    if clave not in LISTAS:
        raise Http404('Lista desconocida.')
    ventana = VENTANAS[clave](request)
    filas = ventana.tablas[0].filas
    return pintar(request, 'movil/lista.html', {
        'titulo': 'Lista', 'hija': True, 'encabezado': ventana.titulo, 'total': len(filas),
        'pagina': Paginator(filas, POR_PAGINA).get_page(request.GET.get('page')),
        'consulta': consulta_de(request),
    })


@pantalla_movil
@require_POST
def unidades(request):
    """Guarda en la sesión las unidades elegidas; solo las que la cuenta puede ver."""
    visibles = {str(pk) for pk in unidades_visibles(request.user).values_list('pk', flat=True)}
    request.session[CLAVE_UNIDADES] = [
        v for v in dict.fromkeys(request.POST.getlist('uo')) if v in visibles]
    return redirect(direccion_movil(request.POST.get('volver')) or 'movil:inicio')


@pantalla_movil
@require_POST
def mes(request):
    """Guarda en la sesión el mes cerrado que se quiere ver; vacío, la información de hoy."""
    pedido = request.POST.get('mes')
    request.session[CLAVE_MES] = pedido if pedido in {p.clave for p in periodos_disponibles()} else ''
    return redirect(direccion_movil(request.POST.get('volver')) or 'movil:inicio')


@pantalla_movil
@require_http_methods(['GET', 'POST'])
@de_unidades
def buscar(request, uo_ids, filtro):
    """Lo buscado llega por POST y se guarda en la sesión: un nombre o un carné nunca
    queda en la dirección, y Atrás vuelve a los mismos resultados. No se cruza con las
    unidades elegidas, para que un filtro olvidado no esconda a nadie."""
    if request.method == 'POST':
        request.session[CLAVE_BUSCADO] = busqueda.limpiar(request.POST.get('q'))
        return redirect('movil:buscar')
    texto = request.session.get(CLAVE_BUSCADO, '')
    contexto = {'titulo': 'Buscar', 'hija': True, 'buscado': texto,
                'aviso_codigos': aviso_de_codigos(texto, PREFIJOS_CONTRATOS, 'aquí')}
    if busqueda.se_puede_buscar(texto):
        contexto['pagina'] = busqueda.buscar_personas(request.user, texto, request.GET.get('page'))
    return pintar(request, 'movil/buscar.html', contexto)


@pantalla_movil
@require_GET
def ficha(request, aspirante_id):
    aspirante = get_object_or_404(
        Aspirante.objects.select_related('municipio', 'provincia', 'especialidad'), pk=aspirante_id)
    if not puede_ver_persona(request.user, aspirante.pk):
        # 404 y no 403: no confirma que esa persona exista.
        raise Http404('Persona ajena.')
    return pintar(request, 'movil/ficha.html',
                  {'titulo': 'Ficha', 'hija': True, **datos_ficha(request, aspirante)})


@pantalla_movil
@require_GET
def perfil(request):
    usuario = request.user
    return pintar(request, 'movil/perfil.html', {
        'titulo': 'Mi perfil',
        've_todo': ve_toda_la_empresa(usuario),
        'mis_unidades': unidades_visibles(usuario).order_by('orden_informe', 'descripcion'),
    })
