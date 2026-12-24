"""Informe Inteligente en el teléfono: abrir uno, verlo y bajarlo.

El borrador está en `movil.inteligente` y los cálculos, en `informe_inteligente.views`.
"""

from datetime import date
from functools import wraps

from django.contrib.contenttypes.models import ContentType
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from bolsa.models import Aspirante
from cierres.models import CierreContrato
from contratos.models import TMovimiento
from contratos.views import _persona_del_registro
from informe_inteligente import exportacion
from informe_inteligente.metadata import PLANTILLAS_RAPIDAS
from informe_inteligente.models import InformeFavorito, InformePersonalizado
from informe_inteligente.motor import ConfiguracionInformeInvalida
from informe_inteligente.views import _construir_filas
from notificaciones.models import Notificacion
from usuarios.alcance import rotulo_de_alcance
from usuarios.models import CustomUser

from . import dibujo
from .armazon import de_unidades, direccion_movil, pantalla_movil, pintar
from .inteligente import (FUENTES, abrir, admite_unidades, borrador, calcular, definicion, faltan_en_el_mes,
                          guardar_borrador, informe_propio, mes_de, meses_de, poner_unidades, tiene_cambios,
                          unidades_de)
from .sesion import CLAVE_DICHO

POR_PAGINA = 30
# De cada resumen se ven los primeros grupos; el resto va plegado.
GRUPOS_A_LA_VISTA = 8

ICONOS_DE_PLANTILLA = {
    'listado_general': ('gente', 't-ind'), 'cuadros': ('maletin', 't-cel'), 'personal_mayor_60': ('reloj', 't-nar'),
    'altas_recientes': ('entra', 't-ver'), 'escala_salarial': ('dinero', 't-amb'),
    'composicion_plantilla': ('resumen', 't-fuc'),
}


def con_borrador(vista):
    """`vista(request, este, ...)` con el informe que se está viendo; sin él, a la entrada."""
    @wraps(vista)
    def envoltura(request, uo_ids, filtro, *args, **kwargs):
        este = borrador(request)
        if este is None:
            return redirect('movil:inteligente')
        return vista(request, este, *args, **kwargs)
    return envoltura


# --------------------------------------------------------------------------
# Entrada: los míos, los compartidos y las plantillas
# --------------------------------------------------------------------------

def compartidos_con(usuario):
    """Los informes que le compartieron, el último primero. El aviso es también el permiso
    (`informe_inteligente.views.ver_informe_compartido`), y Orbith lo borra a los 60 días."""
    avisos = Notificacion.objects.filter(
        destinatario=usuario, content_type=ContentType.objects.get_for_model(InformePersonalizado))
    numeros = list(dict.fromkeys(avisos.order_by('-fecha_creado').values_list('object_id', flat=True)))
    informes = {str(i.pk): i for i in InformePersonalizado.objects.filter(pk__in=numeros).select_related('usuario')}
    return [informes[n] for n in numeros if n in informes]


@pantalla_movil
@require_GET
@de_unidades
def entrada(request, uo_ids, filtro):
    return pintar(request, 'movil/inteligente/entrada.html', {
        'titulo': 'Informe Inteligente',
        'favoritos': [f.informe for f in InformeFavorito.objects.filter(
            usuario=request.user).select_related('informe')],
        'compartidos': compartidos_con(request.user),
        'plantillas': [(p, *ICONOS_DE_PLANTILLA.get(p['key'], ('int', 't-fuc'))) for p in PLANTILLAS_RAPIDAS['CAlta']],
    })


@pantalla_movil
@require_GET
@de_unidades
def guardado(request, uo_ids, filtro, pk):
    informe = get_object_or_404(InformePersonalizado, pk=pk, usuario=request.user)
    abrir(request, informe.modelo_raiz, informe.configuracion, informe.nombre, informe.pk)
    return redirect('movil:inteligente_resultado')


@pantalla_movil
@require_GET
@de_unidades
def compartido(request, uo_ids, filtro, pk):
    informe = next((i for i in compartidos_con(request.user) if i.pk == pk), None)
    if informe is None:
        raise Http404('Ese informe no está compartido con esta cuenta.')
    abrir(request, informe.modelo_raiz, informe.configuracion, informe.nombre)
    return redirect('movil:inteligente_resultado')


@pantalla_movil
@require_GET
@de_unidades
def plantilla(request, uo_ids, filtro, clave):
    esta = next((p for p in PLANTILLAS_RAPIDAS['CAlta'] if p['key'] == clave), None)
    if esta is None:
        raise Http404('Esa plantilla no existe.')
    abrir(request, 'CAlta', esta['configuracion'], esta['nombre'])
    return redirect('movil:inteligente_resultado')


# --------------------------------------------------------------------------
# Unidades y mes del informe: solo de este, no del resto de la app
# --------------------------------------------------------------------------

def _vuelve(request):
    return redirect(direccion_movil(request.POST.get('volver')) or 'movil:inteligente_resultado')


@pantalla_movil
@require_POST
@de_unidades
@con_borrador
def unidades(request, este):
    elegidas = set(request.POST.getlist('uo'))
    poner_unidades(este, [u.descripcion for u in request.filtro_movil['filtro_uo_opciones'] if str(u.pk) in elegidas])
    guardar_borrador(request, este)
    return _vuelve(request)


@pantalla_movil
@require_POST
@de_unidades
@con_borrador
def mes(request, este):
    pedido = request.POST.get('mes')
    este['mes'] = pedido if pedido in {m['clave'] for m in meses_de(este)} else ''
    guardar_borrador(request, este)
    return _vuelve(request)


def rotulo_del_mes(este):
    return next((m['etiqueta'] for m in meses_de(este) if m['clave'] == mes_de(este)), 'Información actual')


def contexto_de(request, este):
    """Lo que necesitan las fichas y las hojas de unidades y de mes, con lo de este informe."""
    nombres, meses = unidades_de(este), meses_de(este)
    opciones = request.filtro_movil['filtro_uo_opciones'] if admite_unidades(este) else []
    return {
        'este': este, 'fuente': definicion(este)['label'],
        'filtro': {**request.filtro_movil, 'filtro_uo_opciones': opciones,
                   'filtro_uo_seleccionadas_txt': [str(u.pk) for u in opciones if u.descripcion in nombres]},
        'rotulo_unidades': (nombres[0] if len(nombres) == 1 else '%d unidades' % len(nombres)) if nombres
        else rotulo_de_alcance(request.user),
        'accion_unidades': reverse('movil:inteligente_unidades'),
        'meses': meses, 'mes_elegido': mes_de(este), 'rotulo_mes': rotulo_del_mes(este) if meses else '',
        'accion_mes': reverse('movil:inteligente_mes'),
    }


# --------------------------------------------------------------------------
# El resultado
# --------------------------------------------------------------------------

def _persona(objeto):
    """El número de la persona de una fila, para abrir su ficha. Un cargo no la tiene."""
    if isinstance(objeto, Aspirante):
        return objeto.pk
    if isinstance(objeto, CierreContrato):
        return objeto.aspirante_id_original
    return _persona_del_registro(objeto) if hasattr(objeto, 'aspirante_id') else None


def como_se_lee(valor):
    if valor in (None, ''):
        return '—'
    return valor.strftime('%d/%m/%Y') if isinstance(valor, date) else valor


def _filas(datos, objetos):
    """Las filas del PC, repartidas en título, línea de abajo y lo que se ve al abrirlas."""
    if datos['queryset'].model is TMovimiento:
        objetos = objetos.select_related('contrato')
    objetos, columnas = list(objetos), datos['campos_elegidos']
    # Arriba, el nombre de la persona si se pidió; si no, el primer dato.
    titulo = next((c for c in columnas if c['key'] == 'nombre_completo'), columnas[0])
    otras = [c for c in columnas if c is not titulo]
    filas = []
    for objeto, valores in zip(objetos, _construir_filas(datos['definicion_modelo'], datos['keys_campos'], objetos)):
        campos = [{'rotulo': c['label'], 'valor': como_se_lee(valores[c['key']])} for c in otras]
        filas.append({'valores': valores, 'titulo': como_se_lee(valores[titulo['key']]),
                      'sub': campos[0] if campos else None, 'campos': campos, 'persona': _persona(objeto)})
    return filas


def _graficos(desgloses):
    """Un gráfico por cada resumen: las barras se comparan con la mayor."""
    graficos = []
    for numero, desglose in enumerate(desgloses):
        mayor = max((f['cantidad'] for f in desglose['filas']), default=0) or 1
        pistas = [{'nombre': 'Sin definir' if f['valor'] in (None, '') else f['valor'], 'cantidad': f['cantidad'],
                   'porcentaje': f['porcentaje'], 'ancho': round(f['cantidad'] * 100 / mayor),
                   'color': f.get('color') or dibujo.OSCUROS[(numero + 5) % len(dibujo.OSCUROS)]}
                  for f in desglose['filas']]
        # Plegar uno solo ocupa lo mismo que enseñarlo.
        corte = GRUPOS_A_LA_VISTA if len(pistas) > GRUPOS_A_LA_VISTA + 1 else len(pistas)
        graficos.append({'etiqueta': desglose['etiqueta'], 'pistas': pistas[:corte], 'resto': pistas[corte:]})
    return graficos


def _para_guardar(request, este):
    """Las hojas de guardar y compartir, y lo que haya que decir una vez."""
    propio = informe_propio(request, este)
    return {
        'propio': propio, 'cambiado': propio is not None and tiene_cambios(este, propio),
        # Cualquiera puede recibirlo: al abrirlo, cada uno ve solo los datos de sus unidades.
        'usuarios': [(u, u.nombre_completo or u.username) for u in CustomUser.objects.filter(
            is_active=True).exclude(pk=request.user.pk).order_by('username')] if propio else [],
        'dicho': request.session.pop(CLAVE_DICHO, ''),
    }


def no_se_puede(request, este, motivo, estado=200):
    respuesta = pintar(request, 'movil/inteligente/no_se_puede.html', {
        **contexto_de(request, este), 'titulo': 'Informe', 'hija': True, 'motivo': motivo,
        'faltan': faltan_en_el_mes(este)})
    respuesta.status_code = estado
    return respuesta


@pantalla_movil
@require_GET
@de_unidades
@con_borrador
def resultado(request, este):
    faltan = faltan_en_el_mes(este)
    if faltan:
        return no_se_puede(request, este, 'El cierre de %s no guarda estos datos.' % rotulo_del_mes(este))
    try:
        datos = calcular(request, este)
    except ConfiguracionInformeInvalida as error:
        return no_se_puede(request, este, str(error))
    pagina = Paginator(datos['queryset'], POR_PAGINA).get_page(request.GET.get('page'))
    contexto = contexto_de(request, este)
    visibles = contexto['filtro']['filtro_uo_seleccionadas_txt']
    return pintar(request, 'movil/inteligente/resultado.html', {
        **contexto, **{clave: datos[clave] for clave in (
            'indicadores', 'desgloses', 'cruce', 'campos_elegidos', 'total_registros')},
        'titulo': 'Informe' if este['nombre'] else 'Informe nuevo', 'hija': True,
        'cuenta': FUENTES[este['fuente']][2], 'graficos': _graficos(datos['desgloses']),
        'pagina': pagina, 'filas': _filas(datos, pagina.object_list),
        'ajenas': bool(unidades_de(este)) and not visibles, **_para_guardar(request, este),
    })


@pantalla_movil
@require_GET
@de_unidades
@con_borrador
def descargar(request, este):
    """Qué formato bajar. Es una pantalla y no una hoja porque saber si las columnas caben en el
    papel obliga a leer hasta 500 filas: solo se hace si de verdad se va a descargar."""
    try:
        datos = calcular(request, este)
    except ConfiguracionInformeInvalida as error:
        return no_se_puede(request, este, str(error))
    filas = _construir_filas(datos['definicion_modelo'], datos['keys_campos'],
                             datos['queryset'][:exportacion.LIMITE_DE_FILAS])
    columnas = datos['campos_elegidos']
    return pintar(request, 'movil/inteligente/descargar.html', {
        **contexto_de(request, este), 'titulo': 'Descargar', 'hija': True,
        'cuenta': FUENTES[este['fuente']][2], 'personales': este['fuente'] != 'CargoPlantilla',
        'tamano': exportacion.diagnostico(
            columnas, [[fila.get(c['key']) for c in columnas] for fila in filas], datos['total_registros']),
    })
