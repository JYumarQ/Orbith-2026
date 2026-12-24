from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect

from .sesion import CLAVE_TELEFONO, es_sesion_de_telefono

MENSAJE_SOLO_TELEFONO = 'Esta sesión es del teléfono y solo permite consultar.'


class SesionTelefonoMiddleware:
    """Con la sesión del teléfono solo se abre lo que está en `movil/urls.py`.

    Es una lista cerrada: una pantalla nueva del PC queda fuera sin acordarse de nada. Se
    decide por la ruta ya resuelta y no por el texto de la dirección. Abrir una pantalla
    del PC lleva al Inicio del teléfono; guardar o pedir datos por detrás se rechaza.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if es_sesion_de_telefono(request) and not request.user.is_authenticated:
            # La cuenta ya no vale (desactivada o borrada): sin esto, la marca dejaría ese
            # navegador sin poder llegar ni a la entrada del PC.
            del request.session[CLAVE_TELEFONO]
        if not es_sesion_de_telefono(request) or request.resolver_match.namespaces[:1] == ['movil']:
            return None
        if bool(getattr(request, 'htmx', False)) \
                or request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({'mensaje': MENSAJE_SOLO_TELEFONO}, status=403)
        if request.method in ('GET', 'HEAD'):
            return redirect('movil:inicio')
        return HttpResponseForbidden(MENSAJE_SOLO_TELEFONO)
