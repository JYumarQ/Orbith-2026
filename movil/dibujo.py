"""Geometría de los dibujos del teléfono, con las medidas de la maqueta.

Salen hechos del servidor: no hay librería de gráficos que descargar. Los decimales van
como texto con punto, porque Django los escribiría con coma y el SVG no lo entiende.
"""

from math import cos, pi, sin, sqrt

# Diez parejas de colores: el claro para fondo oscuro y el oscuro para fondo claro.
CLAROS = ('#fbbf24', '#67e8f9', '#f0abfc', '#86efac', '#fda4af',
          '#93c5fd', '#fdba74', '#c4b5fd', '#5eead4', '#fde68a')
OSCUROS = ('#b45309', '#0891b2', '#c026d3', '#059669', '#e11d48',
           '#2563eb', '#ea580c', '#7c3aed', '#0d9488', '#a16207')

CENTRO_X, CENTRO_Y, ORBITA = 170, 118, 104
RADIO_MINIMO = 11
ALTO_BARRA = 50


def numero(valor):
    return f'{valor:.1f}'


def miles(valor):
    """`1839` → `1 839`, con un espacio que no parte la línea. Un texto se queda como está."""
    return valor if isinstance(valor, str) else f'{valor:,}'.replace(',', '\u00a0')


def recorrido(porciento, radio):
    """`stroke-dasharray` de un anillo. Nunca pasa de la vuelta entera: lo sobregirado se
    ve en el número, que sí pasa de 100."""
    vuelta = 2 * pi * radio
    return f'{vuelta * min(porciento, 100) / 100:.1f} {vuelta:.1f}'


def planetas(unidades):
    """Añade a cada unidad su sitio en la órbita, su número y su tamaño, que crece con sus
    plazas sin bajar del que necesita el número para leerse."""
    mayor = max((u['aprobadas'] for u in unidades), default=0) or 1
    for puesto, unidad in enumerate(unidades):
        angulo = (-125 + puesto * 360 / len(unidades)) * pi / 180
        radio = max(RADIO_MINIMO, 6 + 8 * sqrt(unidad['aprobadas'] / mayor))
        alto = CENTRO_Y + ORBITA * sin(angulo)
        unidad.update(
            numero=puesto + 1, y_numero=numero(alto + 5),
            x=numero(CENTRO_X + ORBITA * cos(angulo)), y=numero(alto),
            r=numero(radio), r_luz=numero(radio + 5),
            claro=CLAROS[unidad['color']], arco=recorrido(unidad['porciento'], 72))
    return unidades


def barras(meses):
    """Alto en píxeles de las altas y las bajas de cada mes, todas con la misma escala."""
    mayor = max((max(m['altas'], m['bajas']) for m in meses), default=0) or 1
    for mes in meses:
        for campo in ('altas', 'bajas'):
            alto = round(mes[campo] * ALTO_BARRA / mayor)
            mes['alto_' + campo] = max(alto, 3) if mes[campo] else 0
    return meses


def dona(partes, radio=46, hueco=3):
    """Tramo de cada parte en la dona. Una parte sola la llena entera, sin hueco."""
    vuelta = 2 * pi * radio
    total = sum(p['cantidad'] for p in partes)
    llenas = sum(1 for p in partes if p['cantidad'])
    inicio = 0
    for parte in partes:
        largo = vuelta * parte['cantidad'] / total if total else 0
        visible = max(largo - (hueco if llenas > 1 else 0), 1) if largo else 0
        parte['tramo'] = f'{visible:.1f} {vuelta:.1f}'
        parte['desde'] = numero(-inicio)
        inicio += largo
    return partes
