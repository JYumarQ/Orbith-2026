"""Iconos del teléfono: trazos sueltos, sin fuente de iconos que descargar."""

from django import template
from django.utils.html import format_html

from movil import dibujo
from movil.armazon import iniciales

register = template.Library()

ICONOS = {
    'menu': 'M4 7h16M4 12h10M4 17h16',
    'atras': 'M15 5l-7 7 7 7',
    'ir': 'M9 5l7 7-7 7',
    'abajo': 'M6 9l6 6 6-6',
    'buscar': 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4',
    'inicio': 'M4 11l8-7 8 7v8a1 1 0 0 1-1 1h-4v-6H9v6H5a1 1 0 0 1-1-1z',
    'plantilla': 'M9.5 3h5v5h-5zM3 16h5v5H3zM16 16h5v5h-5zM12 8v4M5.5 16v-4h13v4',
    'informes': 'M6 3h8l5 5v13H6zM14 3v5h5M9 13h6M9 17h6',
    'int': 'M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8zM19 16v5M16.5 18.5h5',
    'cierres': 'M5 5h14v15H5zM5 10h14M9 3v4M15 3v4M9 15l2 2 4-4',
    'perfil': 'M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM4 21c1-6 15-6 16 0',
    'salir': 'M14 4H5v16h9M10 12h11M17 8l4 4-4 4',
    'bajar': 'M12 4v11M7 11l5 5 5-5M4 20h16',
    'mas': 'M12 5v14M5 12h14',
    'si': 'M5 13l4 4L19 7',
    'no': 'M6 6l12 12M18 6L6 18',
    'gente': 'M9 5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7zM2.5 20c.6-5 12.4-5 13 0M16 5.5a3.5 3.5 0 0 1 0 6.5M18.5 15.2c1.7.8 2.8 2.3 3 4.8',
    'mujer': 'M12 3a5 5 0 1 0 0 10 5 5 0 0 0 0-10zM12 13v8M9 18h6',
    'entra': 'M9 5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7zM2.5 20c.6-5 12.4-5 13 0M19 7v6M16 10h6',
    'sale': 'M9 5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7zM2.5 20c.6-5 12.4-5 13 0M16 10h6',
    'edificio': 'M5 21V4h9v17M14 9h5v12M3 21h18M8 8h3M8 12h3M8 16h3',
    'maletin': 'M4 8h16v11H4zM9 8V5h6v3M4 13h16',
    'carne': 'M3 6h18v13H3zM8 10a2 2 0 1 0 0 4 2 2 0 0 0 0-4zM13 11h5M13 15h5',
    'contrato': 'M6 3h12v18H6zM9 8h6M9 12h6M9 16h3',
    'reloj': 'M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 8v4l3 2',
    'dinero': 'M3 6h18v12H3zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z',
    'ojo': 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z',
    'llave': 'M8 8a4.5 4.5 0 1 0 0 9 4.5 4.5 0 0 0 0-9zM12 12.5h9M18 12.5v4',
    'mundo': 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c5 5 5 13 0 18M12 3c-5 5-5 13 0 18',
    'cambio': 'M7 4L3 8l4 4M3 8h14M17 12l4 4-4 4M21 16H7',
    'resumen': 'M12 3v9h9M12 3a9 9 0 1 0 9 9',
    'tabla': 'M4 5h16v14H4zM4 10h16M10 10v9',
    'filtro': 'M4 5h16l-6 8v6l-4-2v-4z',
    'favorito': 'M12 4l2.5 5.2 5.5.8-4 4 1 5.6-5-2.7-5 2.7 1-5.6-4-4 5.5-.8z',
    'compartir': 'M6 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM18 3a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM18 15a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM8.6 10.6l6.8-3.2M8.6 13.4l6.8 3.2',
    'aviso': 'M12 4l9 16H3zM12 10v4M12 17v.1',
    'mapa': 'M12 21c5-6 7-9 7-12a7 7 0 0 0-14 0c0 3 2 6 7 12zM12 6.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z',
}


@register.simple_tag
def icono(nombre, clase=''):
    """`{% icono 'menu' %}`. Es un adorno: el texto de al lado es el que se lee."""
    return format_html('<svg class="i {}" viewBox="0 0 24 24" aria-hidden="true"><path d="{}"/></svg>',
                       clase, ICONOS[nombre])


@register.inclusion_tag('movil/partials/anillo.html')
def anillo(porciento, color, ancho=84, fondo='#e6e3f8'):
    """Anillo de ocupación. `color` es el de la unidad (0-9) o uno ya escrito."""
    if isinstance(color, int):
        color = dibujo.OSCUROS[color]
    return {'porciento': porciento, 'color': color, 'ancho': ancho, 'fondo': fondo,
            'recorrido': dibujo.recorrido(porciento, 36)}


@register.filter
def oscuro(color):
    return dibujo.OSCUROS[color]


@register.filter
def hasta_cien(porciento):
    return min(porciento, 100)


@register.filter
def coma(numero):
    """`11.4` → `11,4` y `100.0` → `100`, como se escriben en español."""
    return f'{numero:g}'.replace('.', ',')


@register.filter
def espacios(texto):
    """`6.443.721,00` (así lo da el PC) → `6 443 721,00`, como el resto de la app."""
    return str(texto).replace('.', '\u00a0')


@register.filter
def en(lista, puesto):
    """El elemento de `lista` que va en ese puesto, contando desde cero."""
    return lista[puesto]


register.filter(iniciales)
register.filter(dibujo.miles)
register.simple_tag(dibujo.recorrido)


@register.filter
def tono_de(numero):
    """Color del círculo de una persona: siempre el mismo para la misma persona."""
    return TONOS[(numero or 0) % len(TONOS)]


TONOS = ('t-ind', 't-cia', 't-fuc', 't-amb', 't-ver', 't-nar', 't-ros')
