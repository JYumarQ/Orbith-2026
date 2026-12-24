"""El contrato o su modificación desde la ficha: qué se imprime y quién firma.

Es el asistente del PC (`contratos.views.ExportarContratoWordView`): mismo formulario,
mismas propuestas y mismo Word. No cambia nada del contrato. Lo escrito se guarda en la
sesión para que la descarga sea una dirección normal, que es lo que un teléfono sabe bajar.
"""

from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods

from contratos.models import CAlta
from contratos.views import ExportarContratoWordView
from core.nombres_descarga import nombre_de_persona
from nomencladores.models import NMunicipio

from .armazon import pantalla_movil, pintar
from .ficha import exigir_persona
from .hojas import hoja

CLAVE_CONTRATOS = 'movil_contratos'
SE_RECUERDAN = 5

TITULOS = {'creacion': 'Contrato de trabajo', 'modificacion': 'Modificación al contrato'}

# Lo que casi nunca se toca va plegado.
MAS_DATOS = ('resolucion_salario_escala', 'jornada_texto', 'horario_texto', 'sistema_pago',
             'nocturnidad_texto', 'periodo_pago')
ROTULOS = {'resolucion_salario_escala': 'Resolución del salario escala', 'jornada_texto': 'Jornada',
           'horario_texto': 'Horario', 'sistema_pago': 'Sistema de pago',
           'nocturnidad_texto': 'Nocturnidad', 'periodo_pago': 'Período de pago'}


def contrato_visible(request, pk):
    contrato = get_object_or_404(CAlta.objects.select_related(
        'aspirante', 'cargo__departamento__unidad_organizativa'), pk=pk)
    exigir_persona(request, contrato.aspirante_id)
    return contrato


def datos_guardados(request, pk):
    return request.session.get(CLAVE_CONTRATOS, {}).get(str(pk))


def _guardar(request, pk, datos):
    """Cada contrato guarda lo suyo; solo se recuerdan los últimos."""
    todos = request.session.get(CLAVE_CONTRATOS, {})
    todos.pop(str(pk), None)
    todos[str(pk)] = datos
    request.session[CLAVE_CONTRATOS] = dict(list(todos.items())[-SE_RECUERDAN:])


def _asistente(request, pk):
    vista = ExportarContratoWordView()
    vista.setup(request, pk=pk)
    return vista


def _pantalla(request, contrato, vista, form, municipio_elegido=None, errores=()):
    contexto = vista.get_context_data(form=form)
    config = contexto['config']
    provincia = config.provincia_entidad if config else None
    municipios = NMunicipio.objects.filter(provincia=provincia).order_by('nombre') if provincia else []
    if municipio_elegido is None:
        municipio_elegido = contexto['municipio_unidad_id']
    return pintar(request, 'movil/contrato.html', {
        **contexto, 'titulo': 'Contrato', 'hija': True, 'contrato': contrato,
        'nombre': nombre_de_persona(contrato.aspirante),
        'documentos': TITULOS.items(), 'documento': form['tipo_documento'].value(),
        'firmantes': [(c.pk, nombre_de_persona(c)) for c in form.fields['firma_cuadro'].queryset],
        'mas_datos': [(ROTULOS[campo], form[campo]) for campo in MAS_DATOS],
        'municipios': municipios, 'municipio_elegido': str(municipio_elegido),
        'errores': errores,
    })


@pantalla_movil
@require_GET
def contrato(request, pk):
    este = contrato_visible(request, pk)
    vista = _asistente(request, pk)
    form = vista.get_form()
    guardado = datos_guardados(request, pk) or {}
    form.initial.update({campo: valor for campo, valor in guardado.items() if campo in form.fields})
    return _pantalla(request, este, vista, form, guardado.get('municipio_entidad'))


@pantalla_movil
@require_http_methods(['GET', 'POST'])
def contrato_listo(request, pk):
    este = contrato_visible(request, pk)
    if request.method == 'POST':
        vista = _asistente(request, pk)
        form = vista.get_form()
        errores = [e for lista in form.errors.values() for e in lista]
        if not request.POST.get('firma_cuadro'):
            errores.append('Elige quién firma el documento.')
        numero = request.POST.get('municipio_entidad', '')
        municipio = NMunicipio.objects.filter(pk=numero).first() if numero.isdecimal() else None
        if numero and municipio is None:
            errores.append('Ese municipio no existe.')
        if errores:
            return _pantalla(request, este, vista, form, numero, errores)
        datos = {campo: request.POST.get(campo, '') for campo in form.fields}
        # La provincia es la de Parámetros Generales, como sale propuesta en el PC.
        config = vista.get_context_data(form=form)['config']
        datos.update(municipio_entidad=numero, provincia_entidad=str(
            config.provincia_entidad_id or '') if config else '')
        _guardar(request, pk, datos)
        return redirect('movil:contrato_listo', pk)
    datos = datos_guardados(request, pk)
    if not datos:
        return redirect('movil:contrato', pk)
    return pintar(request, 'movil/contrato_listo.html', {
        'titulo': 'Contrato', 'hija': True, 'contrato': este, 'nombre': nombre_de_persona(este.aspirante),
        'documento': TITULOS[datos['tipo_documento']],
        'bajar': hoja(TITULOS[datos['tipo_documento']], ('Word', reverse('movil:bajar_contrato', args=[pk]))),
    })
