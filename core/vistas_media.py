"""Orbith entrega él mismo los ficheros subidos (fotos de perfil, logo, imágenes de
«Reportar problema»), solo a quien ha iniciado sesión (decisión del usuario, 16-12-2026).

Por qué: hasta la 3.10.1 el servidor funcionaba con DEBUG=True y Django los entregaba
de paso (`static()` de `core/urls.py`, que solo funciona con DEBUG). Nuestro INSTALAR
pidió poner DEBUG=False y Nginx no tiene una sección `/media/`, así que desde la 3.11.0
nadie los entregaba: estaban guardados en el servidor pero no se veían (el logo, las
fotos de perfil «perdidas»).

La pantalla de entrada no los necesita (su logo es fijo, de `static`), y los PDF y
Word leen el logo del disco, no por internet: por eso se puede exigir la sesión.
"""

from django.conf import settings
from django.http import Http404
from django.views.static import serve


def servir_media(request, ruta):
    """Un fichero de MEDIA_ROOT. `serve` ya impide salir de la carpeta («../»)."""
    if not request.user.is_authenticated:
        raise Http404
    respuesta = serve(request, ruta, document_root=settings.MEDIA_ROOT)
    # Solo el navegador de esa persona lo guarda en caché, y poco tiempo: una foto de
    # perfil cambiada se ve enseguida (las pantallas añaden «?v=» al cambiarla).
    respuesta['Cache-Control'] = 'private, max-age=3600'
    return respuesta
