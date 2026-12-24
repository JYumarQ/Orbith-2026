"""Los filtros del Informe Inteligente en el teléfono: qué condiciones admite cada dato, cómo
se entiende lo que envía la pantalla y cómo se cuenta en español.

El filtro que sale de aquí es igual que el del PC (`obtenerConfiguracion`, en
`static/js/informe_inteligente.js`): mismas claves y mismos valores, como texto.
"""

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from informe_inteligente.exportacion import MESES_ES, OPERADORES, _texto_del_valor
from informe_inteligente.metadata import OPERADORES_POR_TIPO, opciones_visibles

from .inteligente import SIN_VALOR, VARIOS_VALORES

ROTULOS = {
    'igual': 'Es igual a', 'diferente': 'Es diferente de', 'contiene': 'Contiene',
    'mayor': 'Es mayor que', 'menor': 'Es menor que',
    'entre_fechas': 'Entre fechas', 'mes': 'Mes de', 'semana': 'Semana de',
    'en_lista': 'Es alguno de', 'no_en_lista': 'No es ninguno de',
    'es_nulo': 'Está vacío', 'no_es_nulo': 'No está vacío',
}
# En una fecha, «mayor» y «menor» se dicen de otra forma.
DE_FECHA = {'mayor': 'Después de', 'menor': 'Antes de'}
SEMANAS = 52


class FiltroIncompleto(Exception):
    """Lo que falta para poder añadirlo, en español."""


def condiciones(campo):
    propios = DE_FECHA if campo['tipo'] == 'fecha' else {}
    return [(o, propios.get(o, ROTULOS[o])) for o in OPERADORES_POR_TIPO[campo['tipo']]]


def control(campo, operador):
    """Con qué se escribe el valor de esa condición."""
    if operador in SIN_VALOR:
        return None
    if operador == 'entre_fechas':
        return 'rango_anual' if campo.get('recurrente_anual') else 'rango'
    if operador in ('mes', 'semana'):
        return operador
    return {'opcion': 'lista', 'numero': 'numero', 'fecha': 'fecha', 'booleano': 'si_no'}.get(campo['tipo'], 'texto')


def controles(campo):
    """Los controles que necesita un dato y con qué condiciones se ve cada uno."""
    juntos = {}
    for operador, _ in condiciones(campo):
        if control(campo, operador):
            juntos.setdefault(control(campo, operador), []).append(operador)
    return [(tipo, ','.join(operadores)) for tipo, operadores in juntos.items()]


def opciones(campo, guardados=()):
    """Pares (valor, rótulo) como texto. En el PC se puede escribir un valor a mano: si el
    filtro ya lo traía, se conserva."""
    lista = [(str(valor), str(rotulo)) for valor, rotulo in opciones_visibles(campo)]
    conocidos = {valor for valor, _ in lista}
    return lista + [(v, v) for v in guardados if v not in conocidos]


def valores_de(filtro):
    """Lo elegido en un filtro de lista, siempre como lista de textos."""
    valor = filtro.get('valor') if filtro else None
    return [str(v) for v in valor] if isinstance(valor, list) else [] if valor in (None, '') else [str(valor)]


def semanas(elegida=0):
    """Pares (semanas desde la actual, rótulo)."""
    hoy = date.today()
    lunes = hoy - timedelta(days=hoy.weekday())
    numeros = sorted({*range(-SEMANAS, SEMANAS + 1), elegida})
    pares = []
    for n in numeros:
        texto = 'Del %s' % _texto_del_valor('semana', {'offset_semanas': n})
        pares.append((n, '%s de %d%s' % (texto, (lunes + timedelta(weeks=n)).year, ' (esta semana)' if n == 0 else '')))
    return pares


# --------------------------------------------------------------------------
# De la pantalla al filtro
# --------------------------------------------------------------------------

def leer(clave, campo, enviado, guardados=()):
    operador = enviado.get('operador')
    if operador not in OPERADORES_POR_TIPO[campo['tipo']]:
        raise FiltroIncompleto('Elige una condición.')
    lector = LECTORES.get(control(campo, operador))
    valor = lector(enviado, operador, opciones(campo, guardados)) if lector else None
    return {'campo': clave, 'operador': operador, 'valor': valor}


def _lista(enviado, operador, disponibles):
    marcados = set(enviado.getlist('valor'))
    elegidos = [valor for valor, _ in disponibles if valor in marcados]
    if not elegidos:
        raise FiltroIncompleto('Marca al menos un valor.')
    if operador in VARIOS_VALORES:
        return elegidos
    if len(elegidos) > 1:
        raise FiltroIncompleto('Esa condición admite un solo valor. Para varios, usa «Es alguno de» o '
                               '«No es ninguno de».')
    return elegidos[0]


def _texto(enviado, operador, disponibles):
    texto = (enviado.get('texto') or '').strip()
    if not texto:
        raise FiltroIncompleto('Escribe el texto que se busca.')
    return texto


def _numero(enviado, operador, disponibles):
    texto = (enviado.get('numero') or '').strip().replace(',', '.')
    try:
        if Decimal(texto).is_finite():
            return texto
    except InvalidOperation:
        pass
    raise FiltroIncompleto('Escribe un número.')


def _es_fecha(texto):
    try:
        return bool(date.fromisoformat(texto or ''))
    except ValueError:
        return False


def _fecha(enviado, operador, disponibles):
    if not _es_fecha(enviado.get('fecha')):
        raise FiltroIncompleto('Pon la fecha.')
    return enviado['fecha']


def _rango(enviado, operador, disponibles):
    desde, hasta = enviado.get('desde'), enviado.get('hasta')
    if not (_es_fecha(desde) and _es_fecha(hasta)):
        raise FiltroIncompleto('Pon las dos fechas.')
    if desde > hasta:
        raise FiltroIncompleto('La primera fecha va antes que la segunda.')
    return {'desde': desde, 'hasta': hasta}


def _entero(texto, menor, mayor):
    try:
        numero = int(texto)
    except (TypeError, ValueError):
        return None
    return numero if menor <= numero <= mayor else None


def _rango_anual(enviado, operador, disponibles):
    """Día y mes, sin año: «del 20 de diciembre al 5 de enero» también vale."""
    valor = {}
    for extremo in ('desde', 'hasta'):
        mes, dia = _entero(enviado.get(extremo + '_mes'), 1, 12), _entero(enviado.get(extremo + '_dia'), 1, 31)
        if not mes or not dia:
            raise FiltroIncompleto('Pon las dos fechas.')
        valor[extremo] = '%d-%d' % (mes, dia)
    return valor


def _mes(enviado, operador, disponibles):
    mes = _entero(enviado.get('mes'), 1, 12)
    if not mes:
        raise FiltroIncompleto('Elige un mes.')
    return str(mes)


def _semana(enviado, operador, disponibles):
    # El PC deja ir tan lejos como se quiera; 50 años sobran para cualquier fecha.
    semana = _entero(enviado.get('semana'), -2600, 2600)
    if semana is None:
        raise FiltroIncompleto('Elige una semana.')
    return {'offset_semanas': semana}


def _si_no(enviado, operador, disponibles):
    if enviado.get('si_no') not in ('true', 'false'):
        raise FiltroIncompleto('Elige Sí o No.')
    return enviado['si_no']


LECTORES = {'lista': _lista, 'texto': _texto, 'numero': _numero, 'fecha': _fecha, 'rango': _rango,
            'rango_anual': _rango_anual, 'mes': _mes, 'semana': _semana, 'si_no': _si_no}


# --------------------------------------------------------------------------
# Del filtro a la pantalla
# --------------------------------------------------------------------------

def iniciales_de(campo, filtro):
    """Lo que ya lleva el filtro, para rellenar cada control."""
    valor = filtro.get('valor') if filtro else None
    partes = valor if isinstance(valor, dict) else {}
    suelto = '' if valor is None or isinstance(valor, (dict, list)) else str(valor)
    datos = {'suelto': suelto, 'desde': partes.get('desde', ''), 'hasta': partes.get('hasta', ''),
             'semana': _entero(partes.get('offset_semanas'), -2600, 2600) or 0,
             'desde_mes': '', 'desde_dia': '', 'hasta_mes': '', 'hasta_dia': ''}
    if campo.get('recurrente_anual'):
        for extremo in ('desde', 'hasta'):
            trozos = str(datos[extremo]).split('-')
            if len(trozos) == 2:
                datos[extremo + '_mes'], datos[extremo + '_dia'] = (t.lstrip('0') for t in trozos)
    return datos


def describir(campo, filtro):
    """(«Sexo es alguno de», «Femenino, Masculino»)."""
    operador = filtro['operador']
    condicion = DE_FECHA[operador].lower() if campo['tipo'] == 'fecha' and operador in DE_FECHA \
        else OPERADORES.get(operador, operador)
    tipo = control(campo, operador)
    if tipo == 'lista':
        rotulos = dict(opciones(campo))
        valor = ', '.join(rotulos.get(v, v) for v in valores_de(filtro))
    elif tipo == 'si_no':
        valor = 'Sí' if filtro.get('valor') == 'true' else 'No'
    elif tipo == 'fecha':
        valor = '/'.join(reversed(str(filtro.get('valor')).split('-')))
    else:
        valor = _texto_del_valor(operador, filtro.get('valor'))
    return '%s %s' % (campo['label'], condicion), valor


def nombres_de_los_meses():
    return list(enumerate(MESES_ES, 1))
