"""El Informe Inteligente que se está viendo o montando en el teléfono.

Es un borrador en la sesión: la fuente, la configuración (con la misma forma que envía el
PC), el mes, el nombre y el número del informe guardado si es de quien lo abre. Al ir en la
sesión, un nombre o un carné escrito en un filtro nunca queda en la dirección.

Aquí no se calcula nada: eso lo hacen las funciones de `informe_inteligente.views`.
"""

import logging

from django.core.exceptions import ValidationError
from django.db import DataError, transaction

from informe_inteligente.exportacion import OPERADORES
from informe_inteligente.metadata import (DESGLOSES_ESPECIALES_POR_MODELO, FUENTES_HISTORICAS,
                                          OPERADORES_POR_TIPO, REGISTRO_MODELOS,
                                          _opciones_periodos_cerrados, campos_sin_historico,
                                          definicion_viva)
from informe_inteligente.models import InformePersonalizado
from informe_inteligente.motor import ConfiguracionInformeInvalida, indicadores_disponibles
from informe_inteligente.views import _normalizar_lista, preparar_datos
from strorganizativa.jerarquia import ordenar_con_jerarquia
from strorganizativa.models import UnidadOrganizativa

from .sesion import CLAVE_INTELIGENTE, CLAVE_MES

logger = logging.getLogger(__name__)

UNIDAD = 'unidad_organizativa'
SIN_VALOR = ('es_nulo', 'no_es_nulo')
VARIOS_VALORES = ('en_lista', 'no_en_lista')

# De cada fuente: icono, tono y cómo se cuentan sus filas.
FUENTES = {
    'CAlta': ('gente', 't-ind', 'trabajador,trabajadores'),
    'CBaja': ('sale', 't-ros', 'baja,bajas'),
    'CargoPlantilla': ('plantilla', 't-ver', 'cargo,cargos'),
    'Aspirante': ('carne', 't-amb', 'aspirante,aspirantes'),
    'TMovimiento': ('cambio', 't-cel', 'movimiento,movimientos'),
}
FUENTE_INICIAL = 'CAlta'

# Lo que falla cuando un filtro guardado lleva algo que su dato no admite. El PC no deja
# escribirlo en la pantalla; un informe guardado hace tiempo sí puede traerlo.
FILTRO_IMPOSIBLE = (AttributeError, DataError, KeyError, OverflowError, TypeError, ValidationError, ValueError)


def vacia():
    return {'campos': [], 'filtros': [], 'desglosar_por': [], 'tarjetas': [], 'cruce': None,
            'ordenar_por': '', 'orden_direccion': 'asc'}


# --------------------------------------------------------------------------
# El borrador
# --------------------------------------------------------------------------

def borrador(request):
    return request.session.get(CLAVE_INTELIGENTE)


def guardar_borrador(request, este):
    request.session[CLAVE_INTELIGENTE] = este


def empezar(request):
    """Uno nuevo, con las unidades y el mes que ya se estaban viendo en la app."""
    filtro = request.filtro_movil
    elegidas = set(filtro['filtro_uo_seleccionadas_txt'])
    este = {'fuente': FUENTE_INICIAL, 'configuracion': vacia(), 'mes': request.session.get(CLAVE_MES) or '',
            'nombre': '', 'informe': None, 'perdidos': []}
    poner_unidades(este, [u.descripcion for u in filtro['filtro_uo_opciones'] if str(u.pk) in elegidas])
    guardar_borrador(request, este)


def abrir(request, fuente, configuracion, nombre, informe=None):
    """Uno ya hecho. Abre con las unidades que lleva guardadas y la información actual,
    para que dé lo mismo que en el PC. `informe`: su número, solo si es de quien lo abre."""
    configuracion, perdidos = normalizar(fuente, configuracion)
    guardar_borrador(request, {'fuente': fuente, 'configuracion': configuracion, 'mes': '',
                               'nombre': nombre, 'informe': informe, 'perdidos': perdidos})


def informe_propio(request, este):
    """El informe guardado que se está viendo, si es suyo y sigue existiendo."""
    return InformePersonalizado.objects.filter(
        pk=este['informe'], usuario=request.user).first() if este['informe'] else None


def tiene_cambios(este, informe):
    """¿Lo que se ve es distinto de lo que tiene guardado `informe`?"""
    return (este['fuente'], este['configuracion']) != (
        informe.modelo_raiz, normalizar(informe.modelo_raiz, informe.configuracion)[0])


# --------------------------------------------------------------------------
# Qué admite cada fuente
# --------------------------------------------------------------------------

def definicion(este):
    return definicion_viva(este['fuente']) or {'label': este['fuente'], 'campos': {}}


def campos_disponibles(este):
    """Los datos que se pueden pedir: los de la fuente menos los que el mes no guarda."""
    fuera = campos_sin_historico(este['fuente']) if mes_de(este) else ()
    return {clave: campo for clave, campo in definicion(este)['campos'].items() if clave not in fuera}


def admite_unidades(este):
    return UNIDAD in definicion(este)['campos']


def meses_de(este):
    """Los meses cerrados que se pueden mirar; vacío si la fuente no se guarda en los cierres."""
    if este['fuente'] not in FUENTES_HISTORICAS:
        return []
    return [{'clave': clave, 'etiqueta': etiqueta} for clave, etiqueta in _opciones_periodos_cerrados()]


def mes_de(este):
    """El mes que se está mirando, o '' si es la información actual."""
    return este['mes'] if este['fuente'] in FUENTES_HISTORICAS else ''


def unidades_de(este):
    """Los nombres de las unidades del informe: viajan como un filtro más, igual que en el PC."""
    return [nombre for f in este['configuracion']['filtros'] if f['campo'] == UNIDAD for nombre in f['valor']]


def poner_unidades(este, nombres):
    filtros = otros_filtros(este)
    if nombres:
        filtros.insert(0, {'campo': UNIDAD, 'operador': 'en_lista', 'valor': list(nombres)})
    este['configuracion']['filtros'] = filtros


def otros_filtros(este):
    return [f for f in este['configuracion']['filtros'] if f['campo'] != UNIDAD]


def desgloses_disponibles(este):
    """Pares (clave, rótulo) de «Agrupar el resumen por», en el orden del PC."""
    return [(clave, campo['label']) for clave, campo in campos_disponibles(este).items() if campo['agrupable']] + [
        (d['key'], d['label']) for d in DESGLOSES_ESPECIALES_POR_MODELO.get(este['fuente'], [])]


def tarjetas_disponibles(este):
    return [(t['key'], t['label']) for t in indicadores_disponibles(este['fuente'])]


# --------------------------------------------------------------------------
# De lo guardado a lo que enviaría el PC
# --------------------------------------------------------------------------

def normalizar(fuente, configuracion):
    """La configuración tal como la envía el PC tras cargarla en sus paneles
    (`aplicarConfiguracion` y `obtenerConfiguracion` de `informe_inteligente.js`), y los
    nombres de lo que pedía y ya no existe. El PC eso lo quita sin decir nada."""
    este = {'fuente': fuente, 'mes': ''}
    guardada, campos = configuracion or {}, definicion(este)['campos']
    limpia, perdidos = vacia(), []

    for clave in guardada.get('campos') or []:
        (limpia['campos'] if clave in campos else perdidos).append(clave)

    unidades = []
    for filtro in guardada.get('filtros') or []:
        campo, operador, valor = campos.get(filtro.get('campo')), filtro.get('operador'), filtro.get('valor')
        if campo is None or operador not in OPERADORES_POR_TIPO[campo['tipo']]:
            perdidos.append(filtro.get('campo') or '')
        elif filtro['campo'] == UNIDAD:
            unidades += _normalizar_lista(valor)
        elif operador in SIN_VALOR:
            limpia['filtros'].append({'campo': filtro['campo'], 'operador': operador, 'valor': None})
        elif valor not in (None, '', []):
            limpia['filtros'].append({
                'campo': filtro['campo'], 'operador': operador,
                'valor': valor if isinstance(valor, (dict, list)) else str(valor)})
    if unidades:
        nombres = [u.descripcion for u in ordenar_con_jerarquia(UnidadOrganizativa.objects.all())]
        perdidos += [u for u in dict.fromkeys(unidades) if u not in nombres]
        quedan = [n for n in nombres if n in unidades]
        if quedan:
            limpia['filtros'].insert(0, {'campo': UNIDAD, 'operador': 'en_lista', 'valor': quedan})

    for clave, disponibles in (('desglosar_por', desgloses_disponibles(este)),
                               ('tarjetas', tarjetas_disponibles(este))):
        pedidos = _normalizar_lista(guardada.get(clave))
        limpia[clave] = [d for d, _ in disponibles if d in pedidos]
        perdidos += [p for p in pedidos if p not in limpia[clave]]
    limpia['cruce'] = cruce_valido(este, guardada.get('cruce'))
    limpia['ordenar_por'] = orden_valido(campos, limpia['campos'], guardada.get('ordenar_por'))
    limpia['orden_direccion'] = 'desc' if guardada.get('orden_direccion') == 'desc' else 'asc'
    return limpia, list(dict.fromkeys(perdidos))


def cruce_valido(este, pedido):
    pedido, campos = pedido or {}, campos_disponibles(este)
    lados = {lado: pedido.get(lado) if campos.get(pedido.get(lado), {}).get('agrupable') else ''
             for lado in ('filas', 'columnas')}
    return lados if any(lados.values()) else None


def orden_valido(campos, elegidos, pedido):
    """Solo se ordena por un dato que se ve, como en el PC."""
    return pedido if pedido in elegidos and campos[pedido]['ordenable'] else ''


# --------------------------------------------------------------------------
# Calcular
# --------------------------------------------------------------------------

def faltan_en_el_mes(este):
    """Rótulos de los datos que el informe usa y el mes elegido no guarda."""
    if not mes_de(este):
        return []
    c, fuera = este['configuracion'], campos_sin_historico(este['fuente'])
    usados = [*c['campos'], *(f['campo'] for f in c['filtros']), *c['desglosar_por'],
              *(c['cruce'] or {}).values(), c['ordenar_por']]
    return [definicion(este)['campos'][clave]['label'] for clave in dict.fromkeys(usados) if clave in fuera]


def calcular(request, este):
    """Lo mismo que el PC, o `ConfiguracionInformeInvalida` con el motivo en español."""
    try:
        # Si la base de datos rechaza un valor, que no estropee el resto de la petición.
        with transaction.atomic():
            return preparar_datos(request.user, este['fuente'], este['configuracion'], mes_de(este) or None)
    except FILTRO_IMPOSIBLE as error:
        logger.info('Informe Inteligente del teléfono: un filtro no se puede aplicar (%s)', type(error).__name__)
        raise ConfiguracionInformeInvalida(
            'Uno de los filtros lleva un valor que ese dato no admite. Revísalos en el paso 3.') from error


def nombre_de(este):
    """Cómo se llama en Auditoría."""
    return 'Informe Inteligente: %s' % (este['nombre'] or definicion(este)['label'])
