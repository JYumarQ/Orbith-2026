"""La lista que hay detrás de una cifra (cargos o personas) en Resumen, Anexos y Cierres."""

from django.core.paginator import Paginator

from .armazon import consulta_de, pintar
from .hojas import hoja_de_lista

POR_PAGINA = 30
TOCA_UN_CARGO = 'Toca un cargo para ver quién trabaja en él.'


def sin_letra(nombre):
    """«Técnicos (T)» → «Técnicos»: la letra es del modelo en papel y aquí parte la línea."""
    return nombre.split(' (')[0]


def pintar_cifra(request, titulo, tipo, filas, subtitulo='', nota='', periodo='', fuera=False, se_abren=True,
                 bajar=None):
    """Recibe lo mismo que la ventana del PC (`informes_anexo.cifras.responder`).
    `se_abren`: tocar un cargo enseña a su gente. En la fotografía de un cierre, no.
    `bajar`: la ruta (y sus números) que da el Excel de esta lista, si lo hay."""
    if tipo == 'cargos' and nota.startswith('Pulse'):
        nota = TOCA_UN_CARGO
    if tipo == 'personas':
        # Con un solo cargo, repetirlo en cada persona no dice nada: va su contrato.
        un_cargo = len({(f.get('unidad'), f['departamento'], f['cargo']) for f in filas}) == 1
        for fila in filas:
            fila['detalle'] = fila['contrato'] if un_cargo else '%s, %s' % (
                fila['cargo'], fila.get('unidad') or fila['departamento'])
    return pintar(request, 'movil/cifra.html', {
        'titulo': 'Lista', 'hija': True, 'encabezado': titulo, 'subtitulo': subtitulo, 'nota': nota,
        'periodo': periodo, 'tipo': tipo, 'filas': filas, 'total': len(filas), 'fuera': fuera,
        'se_abren': se_abren, 'pagina': Paginator(filas, POR_PAGINA).get_page(request.GET.get('page')),
        'consulta': consulta_de(request),
        'bajar': hoja_de_lista(request, titulo, *bajar, personales=tipo == 'personas') if bajar and filas else None,
    })
