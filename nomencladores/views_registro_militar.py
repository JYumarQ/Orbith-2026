"""Tarjeta del nomenclador Registro Militar (08-12-2026, decisiones del usuario).

Era una lista fija en el código del contrato. Ahora la empresa crea, renombra,
ordena (arrastrando) y borra sus valores aquí. Sigue el patrón de tarjeta + modal
de `views_importes.py`: la tarjeta se trae por HTMX y el modal responde
`204 + HX-Trigger`.

Un valor que usen contratos o bajas NO se borra: se avisa de cuántos lo usan
(`PROTECT` en `reg_militar` lo garantiza también fuera de esta pantalla). Así
ningún contrato se queda sin Registro Militar. Renombrar sí se puede: lo ven al
momento todos los contratos que lo tienen; los meses cerrados guardan el nombre de
su día.
"""

from django.shortcuts import get_object_or_404, render

from contratos.models import CAlta, CBaja

from .forms import NRegistroMilitarForm
from .models import NRegistroMilitar
from .views_importes import _respuesta_htmx, admin_required

EVENTO = 'registroMilitarActualizado'
PARCIAL_TARJETA = 'pages/config/nomencladores/partials/tarjeta_registro_militar.html'
PARCIAL_MODAL = 'pages/config/nomencladores/partials/modal_registro_militar.html'


@admin_required
def tarjeta(request):
    return render(request, PARCIAL_TARJETA, {'valores': NRegistroMilitar.objects.all()})


@admin_required
def guardar(request, pk=None):
    """Modal de alta y edición. `GET` pinta el formulario, `POST` lo valida."""
    instancia = get_object_or_404(NRegistroMilitar, pk=pk) if pk else None
    formulario = NRegistroMilitarForm(request.POST or None, instance=instancia)
    if request.method == 'POST' and formulario.is_valid():
        objeto = formulario.save()
        verbo = 'actualizado' if instancia else 'creado'
        return _respuesta_htmx(f'Registro Militar «{objeto}» {verbo}.', EVENTO)
    return render(request, PARCIAL_MODAL, {'form': formulario, 'objeto': instancia})


@admin_required
def eliminar(request, pk):
    objeto = get_object_or_404(NRegistroMilitar, pk=pk)
    contratos = CAlta.objects.filter(reg_militar=objeto).count()
    bajas = CBaja.objects.filter(reg_militar=objeto).count()
    if contratos or bajas:
        partes = []
        if contratos:
            partes.append('1 contrato' if contratos == 1 else f'{contratos} contratos')
        if bajas:
            partes.append('1 baja' if bajas == 1 else f'{bajas} bajas')
        return _respuesta_htmx(
            f'No se puede eliminar «{objeto}»: lo usan {" y ".join(partes)}. Todo contrato '
            f'debe tener Registro Militar; si solo quiere cambiarle el nombre, edítelo.',
            EVENTO, icono='warning')
    nombre = str(objeto)
    objeto.delete()
    return _respuesta_htmx(f'Registro Militar «{nombre}» eliminado.', EVENTO)
