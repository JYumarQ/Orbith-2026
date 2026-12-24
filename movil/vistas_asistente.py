"""El asistente del Informe Inteligente (cuatro pasos), y guardar y compartir.

Cada paso es una página: así el botón Atrás del teléfono retrocede un paso. Todo se guarda en
el borrador de la sesión; en la base de datos solo escriben `guardar` y `compartir`.
"""

from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from informe_inteligente.metadata import REGISTRO_MODELOS, agrupar_campos_por_categoria
from informe_inteligente.motor import ConfiguracionInformeInvalida, construir_queryset
from informe_inteligente.views import compartir_informe, guardar_informe

from . import filtros
from .armazon import de_unidades, pantalla_movil, pintar
from .inteligente import (FILTRO_IMPOSIBLE, FUENTES, UNIDAD, admite_unidades, campos_disponibles, cruce_valido,
                          definicion, desgloses_disponibles, empezar, guardar_borrador, informe_propio, mes_de,
                          orden_valido, otros_filtros, poner_unidades, tarjetas_disponibles, unidades_de, vacia)
from .sesion import CLAVE_DICHO
from .vistas_inteligente import con_borrador, contexto_de

OPCIONES_A_LA_VISTA = 8

PREGUNTAS = {1: '¿Sobre qué quieres informar?', 2: '¿Qué datos quieres ver?', 3: '¿A quién incluimos?',
             4: '¿Cómo lo resumimos?'}

# Los que salen arriba en el paso 2. Los que una fuente no tenga no aparecen.
MAS_USADOS = {
    'CAlta': ('nombre_completo', 'cargo', 'unidad_organizativa', 'edad', 'tipo_contrato'),
    'CBaja': ('nombre_completo', 'cargo', 'unidad_organizativa', 'causa_baja', 'fecha_baja'),
    'CargoPlantilla': ('cargo', 'unidad_organizativa', 'cant_aprobada', 'cant_cubierta', 'vacantes'),
    'Aspirante': ('nombre_completo', 'edad', 'nivel_educ', 'especialidad', 'municipio'),
    'TMovimiento': ('nombre_completo', 'tipo_movimiento', 'fecha_efectiva', 'cargo_anterior', 'cargo_nuevo'),
}

# Cada grupo de datos del PC, con su dibujo.
GRUPOS = {'trabajador': ('perfil', 't-fuc'), 'cargo': ('maletin', 't-ind'), 'contrato': ('contrato', 't-ver'),
          'salariales': ('dinero', 't-nar'), 'baja': ('sale', 't-ros'), 'movimiento': ('cambio', 't-cel')}


@pantalla_movil
@require_GET
@de_unidades
def nuevo(request, uo_ids, filtro):
    empezar(request)
    return redirect('movil:inteligente_paso', 1)


@pantalla_movil
@require_http_methods(['GET', 'POST'])
@de_unidades
@con_borrador
def paso(request, este, numero):
    if numero not in PREGUNTAS:
        raise Http404('Ese paso no existe.')
    error = ''
    if request.method == 'POST':
        error = GUARDAN[numero](request, este)
        guardar_borrador(request, este)
        ir = request.POST.get('ir')
        if ir == 'anterior':
            return redirect('movil:inteligente_paso', max(numero - 1, 1))
        if not error or ir != 'siguiente':
            if ir != 'siguiente':
                return redirect('movil:inteligente_paso', numero)
            if numero == 4:
                return redirect('movil:inteligente_resultado')
            return redirect('movil:inteligente_paso', numero + 1)
    return pintar(request, 'movil/inteligente/paso%d.html' % numero, {
        **contexto_de(request, este), **PINTAN[numero](este), 'titulo': 'Crear informe', 'hija': True,
        'numero': numero, 'pasos': PREGUNTAS, 'pregunta': PREGUNTAS[numero], 'error': error})


def _grupos(este, campos):
    """Los datos `campos`, repartidos en los grupos del PC."""
    return [{'nombre': g['label'], 'dibujo': GRUPOS.get(g['key'], ('tabla', 't-cia')), 'campos': [
        (c['key'], c['campo']['label']) for c in g['campos']]}
        for g in agrupar_campos_por_categoria({**definicion(este), 'campos': campos})]


# --------------------------------------------------------------------------
# Paso 1: sobre qué
# --------------------------------------------------------------------------

def _guarda_fuente(request, este):
    pedida = request.POST.get('fuente')
    if pedida in REGISTRO_MODELOS and pedida != este['fuente']:
        # Los datos y los filtros de una fuente no sirven en otra, como en el PC.
        unidades = unidades_de(este)
        este.update(fuente=pedida, configuracion=vacia(), nombre='', informe=None, perdidos=[])
        if admite_unidades(este):
            poner_unidades(este, unidades)


def _pinta_fuente(este):
    return {'fuentes': [(clave, d['label'], *FUENTES[clave][:2]) for clave, d in REGISTRO_MODELOS.items()]}


# --------------------------------------------------------------------------
# Paso 2: qué datos
# --------------------------------------------------------------------------

def _guarda_datos(request, este):
    """El orden de las columnas es el orden en que se marcan. Lo lleva `orden`, que rellena el
    JavaScript; sin él, lo que ya estaba conserva su sitio y lo nuevo va al final."""
    campos, c = campos_disponibles(este), este['configuracion']
    marcados = set(request.POST.getlist('campo')) & set(campos)
    orden = [*request.POST.get('orden', '').split(','), *c['campos'], *campos]
    c['campos'] = [clave for clave in dict.fromkeys(orden) if clave in marcados]
    c['ordenar_por'] = orden_valido(campos, c['campos'], c['ordenar_por'])
    return '' if c['campos'] else 'Elige al menos un dato para seguir.'


def _pinta_datos(este):
    campos, elegidos = campos_disponibles(este), este['configuracion']['campos']
    grupos = _grupos(este, campos)
    for grupo in grupos:
        grupo['elegidos'] = sum(clave in elegidos for clave, _ in grupo['campos'])
    return {'grupos': grupos, 'elegidos': [c for c in elegidos if c in campos],
            'mas_usados': [(clave, campos[clave]['label']) for clave in MAS_USADOS[este['fuente']] if clave in campos],
            'no_guardados': len(definicion(este)['campos']) - len(campos)}


# --------------------------------------------------------------------------
# Paso 3: a quién
# --------------------------------------------------------------------------

def _filtrables(este):
    """La unidad se elige en el paso 1, no aquí."""
    return {clave: campo for clave, campo in campos_disponibles(este).items()
            if campo['filtrable'] and clave != UNIDAD}


def _guarda_filtros(request, este):
    """Se guardan al añadirlos o quitarlos: aquí no hay nada que hacer."""


def filtros_descritos(este):
    campos = definicion(este)['campos']
    return [{'campo': f['campo'], 'que': que, 'valor': valor} for f in otros_filtros(este)
            for que, valor in [filtros.describir(campos[f['campo']], f)]]


def _pinta_filtros(este):
    return {'filtros': filtros_descritos(este), 'grupos': _grupos(este, _filtrables(este))}


def _puesto(texto, este):
    """El número de uno de los filtros puestos, o None."""
    return int(texto) if (texto or '').isdecimal() and int(texto) < len(otros_filtros(este)) else None


@pantalla_movil
@require_http_methods(['GET', 'POST'])
@de_unidades
@con_borrador
def filtro(request, este, campo):
    """Añadir un filtro sobre ese dato o, con `?n=`, cambiar uno de los puestos. Los valores
    para elegir (hay 500 cargos) se piden solo aquí, y solo los de este dato."""
    clave, campo = campo, _filtrables(este).get(campo)
    if campo is None:
        raise Http404('Ese dato no se puede filtrar.')
    puestos, puesto = otros_filtros(este), _puesto(request.GET.get('n'), este)
    antes = puestos[puesto] if puesto is not None and puestos[puesto]['campo'] == clave else None
    guardados = filtros.valores_de(antes) if campo['tipo'] == 'opcion' else []
    error = ''
    if request.method == 'POST':
        try:
            esta = filtros.leer(clave, campo, request.POST, guardados)
            _comprobar(request, este, esta)
        except (filtros.FiltroIncompleto, ConfiguracionInformeInvalida) as fallo:
            error = str(fallo)
        else:
            if antes:
                puestos[puesto] = esta
            else:
                puestos.append(esta)
            unidades = unidades_de(este)
            este['configuracion']['filtros'] = puestos
            poner_unidades(este, unidades)
            guardar_borrador(request, este)
            return redirect('movil:inteligente_paso', 3)
    enviado = request.POST if request.method == 'POST' else None
    # Con varias opciones, lo normal es querer «es alguno de»: sirve también para una sola.
    de_entrada = 'en_lista' if campo['tipo'] == 'opcion' else filtros.condiciones(campo)[0][0]
    datos = filtros.iniciales_de(campo, antes)
    if enviado:
        datos.update({k: enviado[k] for k in datos if k in enviado})
        datos['suelto'] = enviado.get('texto') or enviado.get('numero') or enviado.get('fecha') \
            or enviado.get('mes') or enviado.get('si_no') or ''
    marcados = enviado.getlist('valor') if enviado else guardados
    return pintar(request, 'movil/inteligente/filtro.html', {
        'titulo': 'Filtro', 'hija': True, 'campo': campo, 'error': error, 'cambia': antes is not None,
        'condiciones': filtros.condiciones(campo), 'controles': filtros.controles(campo),
        'operador': (enviado or antes or {}).get('operador') or de_entrada, 'datos': datos,
        # Lo ya marcado, arriba: hay datos con 500 valores.
        'opciones': sorted(filtros.opciones(campo, guardados), key=lambda o: o[0] not in marcados)
        if campo['tipo'] == 'opcion' else [], 'marcados': marcados,
        'si_no': [('true', 'Sí'), ('false', 'No')], 'meses_del_anno': filtros.nombres_de_los_meses(), 'dias': range(1, 32),
        'semanas': filtros.semanas(filtros._entero(datos['semana'], -2600, 2600) or 0)
        if campo['tipo'] == 'fecha' else [],
    })


def _comprobar(request, este, esta):
    """Que la base de datos admite ese valor: mejor decirlo aquí que al ver el informe."""
    try:
        with transaction.atomic():
            construir_queryset(este['fuente'], {'campos': [esta['campo']], 'filtros': [esta]},
                               request.user, mes_de(este) or None).exists()
    except FILTRO_IMPOSIBLE as fallo:
        raise filtros.FiltroIncompleto('Este dato no admite ese valor.') from fallo


@pantalla_movil
@require_POST
@de_unidades
@con_borrador
def quitar(request, este):
    puesto = _puesto(request.POST.get('n'), este)
    if puesto is not None:
        puestos, unidades = otros_filtros(este), unidades_de(este)
        del puestos[puesto]
        este['configuracion']['filtros'] = puestos
        poner_unidades(este, unidades)
        guardar_borrador(request, este)
    return redirect('movil:inteligente_paso', 3)


# --------------------------------------------------------------------------
# Paso 4: el resumen
# --------------------------------------------------------------------------

def _guarda_resumen(request, este):
    c = este['configuracion']
    for clave, nombre, disponibles in (('desglosar_por', 'desglose', desgloses_disponibles(este)),
                                       ('tarjetas', 'tarjeta', tarjetas_disponibles(este))):
        marcados = request.POST.getlist(nombre)
        c[clave] = [d for d, _ in disponibles if d in marcados]
    c['cruce'] = cruce_valido(este, {'filas': request.POST.get('filas'), 'columnas': request.POST.get('columnas')})
    c['ordenar_por'] = orden_valido(campos_disponibles(este), c['campos'], request.POST.get('ordenar_por'))
    c['orden_direccion'] = 'desc' if request.POST.get('direccion') == 'desc' else 'asc'
    este['perdidos'] = []
    if c['cruce'] and (not all(c['cruce'].values()) or c['cruce']['filas'] == c['cruce']['columnas']):
        return 'Para cruzar dos datos, elige uno para las filas y otro distinto para las columnas.'
    return '' if c['campos'] else 'Vuelve al paso 2 y elige al menos un dato.'


def _repartidas(disponibles, marcadas):
    """Lo que se ve de entrada (lo primero y lo marcado) y lo que va plegado."""
    vistas = [d for n, d in enumerate(disponibles) if n < OPCIONES_A_LA_VISTA or d[0] in marcadas]
    return vistas, [d for d in disponibles if d not in vistas]


def _pinta_resumen(este):
    c, campos = este['configuracion'], campos_disponibles(este)
    return {
        'listas': [(titulo, nombre, c[clave], *_repartidas(disponibles, c[clave])) for titulo, nombre, clave, disponibles in (
            ('Agrupar el resumen por', 'desglose', 'desglosar_por', desgloses_disponibles(este)),
            ('Cifras', 'tarjeta', 'tarjetas', tarjetas_disponibles(este))) if disponibles],
        'cruzables': [(clave, campo['label']) for clave, campo in campos.items() if campo['agrupable']],
        'ordenables': [(clave, campos[clave]['label']) for clave in c['campos']
                       if clave in campos and campos[clave]['ordenable']],
        'cruce': c['cruce'] or {}, 'mas_opciones': bool(c['cruce'] or c['ordenar_por']),
        'datos': ', '.join(definicion(este)['campos'][clave]['label'] for clave in c['campos']),
        'filtros': filtros_descritos(este),
    }


GUARDAN = {1: _guarda_fuente, 2: _guarda_datos, 3: _guarda_filtros, 4: _guarda_resumen}
PINTAN = {1: _pinta_fuente, 2: _pinta_datos, 3: _pinta_filtros, 4: _pinta_resumen}


# --------------------------------------------------------------------------
# Guardar y compartir: lo único que se escribe, y solo informes propios
# --------------------------------------------------------------------------

def _decir(request, texto):
    """Sale una vez, al volver al informe."""
    request.session[CLAVE_DICHO] = texto
    return redirect('movil:inteligente_resultado')


@pantalla_movil
@require_POST
@de_unidades
@con_borrador
def guardar(request, este):
    """No completa tareas de la Guía ni suma puntos: eso es del PC."""
    propio = informe_propio(request, este) if request.POST.get('como') == 'cambios' else None
    nombre = propio.nombre if propio else request.POST.get('nombre')
    try:
        informe = guardar_informe(request.user, nombre, este['fuente'], este['configuracion'],
                                  propio.descripcion if propio else '', informe=propio)
    except ConfiguracionInformeInvalida as error:
        return _decir(request, str(error))
    este.update(nombre=informe.nombre, informe=informe.pk, perdidos=[])
    guardar_borrador(request, este)
    return _decir(request, 'Cambios guardados.' if propio else 'Guardado en tus favoritos.')


@pantalla_movil
@require_POST
@de_unidades
@con_borrador
def compartir(request, este):
    propio = informe_propio(request, este)
    if propio is None:
        return _decir(request, 'Guárdalo primero en tus favoritos para poder compartirlo.')
    try:
        enviados = compartir_informe(request.user, propio, request.POST.getlist('destinatarios'))
    except ConfiguracionInformeInvalida as error:
        return _decir(request, str(error))
    return _decir(request, 'Compartido con %d %s.' % (enviados, 'persona' if enviados == 1 else 'personas'))
