"""Los Anexos 17, 17.1 y 17.2 en el teléfono, con los números que calcula el PC.

El PC solo deja elegir unidades principales; aquí también una subunidad. Entonces sale su
unidad principal contando solo lo de esa subunidad, y se dice («Solo Brigada 1»).
"""

from django.core.paginator import Paginator
from django.http import Http404
from django.urls import reverse
from django.views.decorators.http import require_GET

from informes_anexo import anexo17_1 as calculo17_1
from informes_anexo import anexo17_2 as calculo17_2
from informes_anexo import cifras
from informes_anexo.views import (ETIQUETAS_CATEGORIA, _construir_hijas, _raices_del_alcance,
                                  _secciones_por_unidad, _unidades_del_alcance)
from nomencladores.models import color_de_categoria

from . import dibujo
from .armazon import de_unidades, pantalla_movil, pintar
from .hojas import hoja
from .listas import POR_PAGINA, pintar_cifra, sin_letra


def alcance(request, uo_ids, filtro):
    """`(permitidas, raices)`: lo que ve la cuenta en los Anexos, recortado a las unidades
    elegidas. `permitidas` es None si no hay que recortar nada."""
    permitidas, raices = _unidades_del_alcance(request.user), _raices_del_alcance(request.user)
    for raiz in raices:
        raiz.solo = ''
    if not filtro['filtro_uo_seleccionadas_txt']:
        return permitidas, raices
    elegidas = set(uo_ids)
    sueltas = {}
    for u in filtro['filtro_uo_opciones']:
        if u.pk in elegidas and u.padre_id and u.padre_id not in elegidas:
            sueltas.setdefault(u.padre_id, []).append(u.descripcion)
    for raiz in raices:
        if raiz.pk in sueltas:
            raiz.solo = 'Solo ' + ', '.join(sueltas[raiz.pk])
    return elegidas, [r for r in raices if r.pk in elegidas or r.pk in sueltas]


def _raiz(raices, pk):
    for raiz in raices:
        if raiz.pk == pk:
            return raiz
    raise Http404('Unidad ajena o sin elegir.')


def _partes(fila):
    """Las categorías de una fila que tienen plazas: `[{'clave', 'nombre', 'cantidad'}]`."""
    return [{'clave': clave, 'nombre': sin_letra(nombre), 'cantidad': fila[clave]}
            for clave, _letra, nombre, _cats in calculo17_1.COLUMNAS_17_1 if fila[clave]]


def _portada(request, lo_visible, anexo, encabezado, **extra):
    """La pantalla de entrada de cada Anexo: el total y una fila por unidad."""
    permitidas, raices = lo_visible
    datos = calculo17_1.filas_de_empresa(raices, permitidas)
    solo = {r.pk: r.solo for r in raices}
    clave = anexo.replace('.', '-')
    formatos = [('Excel', reverse('movil:bajar_anexo', args=[clave]))]
    if anexo != '17.2':
        formatos.append(('Excel con el 17 y el 17.1', reverse('movil:bajar_anexo', args=['juntos'])))
    enteras = [r.descripcion for r in raices if r.solo]
    nota = ('Los Anexos se bajan por unidad principal, como en el PC: el archivo trae %s.' % ', '.join(
        '%s completa' % n for n in enteras)) if enteras else ''
    return pintar(request, 'movil/anexo.html', {
        'titulo': 'Anexo %s' % anexo, 'encabezado': encabezado, 'total': datos['total'],
        'filas': [{**f, 'solo': solo[f['pk']], 'partes': _partes(f)} for f in datos['filas']],
        'bajar': hoja('Anexo %s' % anexo, *formatos, personales=anexo == '17.2', nota=nota) if datos['filas'] else None,
        'ruta_unidad': 'movil:anexo%s_unidad' % anexo.replace('.', '_'), **extra,
    })


@pantalla_movil
@require_GET
@de_unidades
def anexo17(request, uo_ids, filtro):
    return _portada(request, alcance(request, uo_ids, filtro), '17', 'Estructura y plantilla aprobada')


@pantalla_movil
@require_GET
@de_unidades
def anexo17_1(request, uo_ids, filtro):
    lo_visible = permitidas, raices = alcance(request, uo_ids, filtro)
    total = calculo17_1.filas_de_empresa(raices, permitidas)['total']
    fuera = calculo17_1.filas_de_empresa(raices, permitidas, en_plantilla=False)['total']['total']
    categorias = [{'clave': clave, 'nombre': sin_letra(nombre), 'cantidad': total[clave],
                   'color': color_de_categoria(cats[0])}
                  for clave, _letra, nombre, cats in calculo17_1.COLUMNAS_17_1]
    return _portada(request, lo_visible, '17.1', 'Plazas por categoría ocupacional',
                    partes=dibujo.dona(categorias), fuera=fuera)


@pantalla_movil
@require_GET
@de_unidades
def anexo17_2(request, uo_ids, filtro):
    return _portada(request, alcance(request, uo_ids, filtro), '17.2', 'Plazas y quién ocupa cada una')


@pantalla_movil
@require_GET
@de_unidades
def anexo17_unidad(request, uo_ids, filtro, pk):
    """Los cargos de la unidad, por departamento, con su categoría, su grupo y su rol."""
    permitidas, raices = alcance(request, uo_ids, filtro)
    raiz = _raiz(raices, pk)
    secciones = _secciones_por_unidad(
        _construir_hijas(raiz, {}, permitidas=permitidas),
        _construir_hijas(raiz, {}, en_plantilla=False, permitidas=permitidas))
    for seccion in secciones:
        for d in seccion['departamentos'] + seccion['departamentos_fuera']:
            d.plazas = sum(c.cant_aprobada or 0 for c in d.cargos_filtrados)
            for c in d.cargos_filtrados:
                c.datos = ', '.join(t for t in (
                    ETIQUETAS_CATEGORIA.get(c.ncargo.cat_ocupacional, ''),
                    'grupo %s' % c.ncargo.grupo_escala.nivel if c.ncargo.grupo_escala_id else '',
                    'rol %s' % c.rol.tipo if c.rol_id else '',
                    str(c.nivel_preparacion) if c.nivel_preparacion_id else '') if t)
    return pintar(request, 'movil/anexo17_unidad.html', {
        'titulo': 'Anexo 17', 'hija': True, 'unidad': raiz, 'secciones': secciones,
        'total': sum(s['total'] for s in secciones),
    })


@pantalla_movil
@require_GET
@de_unidades
def anexo17_1_unidad(request, uo_ids, filtro, pk):
    """El conteo de la unidad: sus bloques (las subunidades) y sus departamentos."""
    permitidas, raices = alcance(request, uo_ids, filtro)
    raiz = _raiz(raices, pk)
    datos = calculo17_1.filas_de_unidad(raiz, permitidas)
    bloques = []
    for fila in datos['filas']:
        if fila['nivel'] == calculo17_1.NIVEL_BLOQUE or not bloques:
            bloques.append({'nombre': '', 'filas': [], 'subtotal': None})
        if fila['nivel'] == calculo17_1.NIVEL_BLOQUE:
            bloques[-1]['nombre'] = fila['denominacion']
        elif fila['nivel'] == calculo17_1.NIVEL_SUBTOTAL:
            bloques[-1]['subtotal'] = fila
        else:
            bloques[-1]['filas'].append({**fila, 'partes': _partes(fila)})
    return pintar(request, 'movil/anexo17_1_unidad.html', {
        'titulo': 'Anexo 17.1', 'hija': True, 'unidad': raiz, 'bloques': bloques,
        'total': datos['total'], 'partes_total': _partes(datos['total']),
        'fuera': calculo17_1.filas_de_unidad(raiz, permitidas, en_plantilla=False)['total']['total'],
    })


def _hojas(raiz, permitidas):
    """Las hojas del 17.2 con lo que necesita la pantalla: su clave, sus vacantes y a qué
    subunidad pertenecen."""
    hojas = calculo17_2.hojas_de_unidad(raiz, permitidas)
    for hoja in hojas:
        d = hoja['departamento']
        hoja['clave'] = str(d.pk) if d else hoja['nombre'].lower()
        hoja['vacantes'] = sum(1 for f in hoja['filas'] if not f['aspirante_id'])
        hoja['subunidad'] = d.unidad_organizativa.descripcion if d and d.unidad_organizativa_id != raiz.pk else ''
    return hojas


@pantalla_movil
@require_GET
@de_unidades
def anexo17_2_unidad(request, uo_ids, filtro, pk):
    permitidas, raices = alcance(request, uo_ids, filtro)
    raiz = _raiz(raices, pk)
    hojas = _hojas(raiz, permitidas)
    return pintar(request, 'movil/anexo17_2_unidad.html', {
        'titulo': 'Anexo 17.2', 'hija': True, 'unidad': raiz, 'hojas': hojas,
        'plazas': sum(len(h['filas']) for h in hojas if h['departamento']),
        'vacantes': sum(h['vacantes'] for h in hojas),
    })


@pantalla_movil
@require_GET
@de_unidades
def anexo17_2_hoja(request, uo_ids, filtro, pk, clave):
    """El registro de un departamento: una fila por plaza, también las vacantes."""
    permitidas, raices = alcance(request, uo_ids, filtro)
    raiz = _raiz(raices, pk)
    hoja = next((h for h in _hojas(raiz, permitidas) if h['clave'] == clave), None)
    if hoja is None:
        raise Http404('La unidad no tiene esa hoja.')
    return pintar(request, 'movil/anexo17_2_hoja.html', {
        'titulo': 'Anexo 17.2', 'hija': True, 'unidad': raiz, 'hoja': hoja, 'total': len(hoja['filas']),
        'pagina': Paginator(hoja['filas'], POR_PAGINA).get_page(request.GET.get('page')),
    })


@pantalla_movil
@require_GET
@de_unidades
def anexo_cifra(request, uo_ids, filtro):
    permitidas, raices = alcance(request, uo_ids, filtro)
    cifra = cifras.describir_cifra_de_anexo(request, permitidas, raices, {})
    if cifra is None:
        raise Http404('La cifra no existe o está fuera de su alcance.')
    return pintar_cifra(request, **cifra, bajar=('bajar_anexo_cifra',))
