"""Los siete Informes RRHH en el teléfono: solo mirar y descargar.

Las cifras son las del PC: se pide el mismo contexto que arma cada vista de
`informes.views` y aquí solo se ordena para una pantalla estrecha. Todos usan la misma
plantilla: un gráfico arriba y filas que se abren debajo. Cada cifra es un enlace a la
lista de lo que suma.
"""

from collections import namedtuple
from datetime import date
from urllib.parse import urlencode

from django.http import Http404
from django.urls import reverse
from django.views.decorators.http import require_GET

from bolsa.models import Aspirante
from cierres.servicios import periodos_disponibles
from dashboard import cifras as cifras_dashboard
from informes import views as pc
from nomencladores.models import color_de_categoria

from . import dibujo
from .armazon import de_unidades, pantalla_movil, pintar
from .hojas import hoja
from .inicio import porciento
from .listas import pintar_cifra
from .sesion import con_mes

# `vista`: la del PC. `exportar`: sus tres exportaciones. `personas`: si el documento lleva
# datos de personas. `parametros`: los únicos que se aceptan en la dirección.
Informe = namedtuple('Informe', 'titulo icono tono vista exportar personas parametros')

INFORMES = {
    'consolidado': Informe(
        'Consolidado F. Trabajo', 'tabla', 't-ind', pc.InformeEconomiaView,
        {'pdf': pc.ExportarConsolidadoPDFView, 'word': pc.ExportarConsolidadoWordView,
         'excel': pc.ExportarConsolidadoExcelView}, False, ('categoria',)),
    'trabajadores-ueb': Informe(
        'Trabajadores x UEB', 'gente', 't-cel', pc.InformeTrabajadoresUEBView,
        {'pdf': pc.ExportarResumenUEBPDFView, 'word': pc.ExportarResumenUEBWordView,
         'excel': pc.ExportarResumenUEBExcelView}, False, ('unidad',)),
    'puestos-clave': Informe(
        'Resumen Puestos Clave', 'llave', 't-amb', pc.InformePuestosClaveView,
        {'pdf': pc.ExportarPuestosClavePDFView, 'word': pc.ExportarPuestosClaveWordView,
         'excel': pc.ExportarPuestosClaveExcelView}, False,
        ('tipo_familia', 'agrupar', 'ncargo', 'familia', 'unidad', 'rama')),
    'misiones': Informe(
        'Misiones Internacionales', 'mundo', 't-ver', pc.InformeMisionesView,
        {'pdf': pc.ExportarMisionesPDFView, 'word': pc.ExportarMisionesWordView,
         'excel': pc.ExportarMisionesExcelView}, True, ('unidad', 'cat')),
    'registro-diario': Informe(
        'Registro Diario por Trabajadores', 'reloj', 't-cia', pc.RegistroDiarioView,
        {'pdf': pc.ExportarRegistroDiarioPDFView, 'word': pc.ExportarRegistroDiarioWordView,
         'excel': pc.ExportarRegistroDiarioExcelView}, False, ('grupo',)),
    'motivos': Informe(
        'Contratos Determinados (Motivos)', 'contrato', 't-fuc', pc.InformeMotivosContratoView,
        {'pdf': pc.ExportarMotivosPDFView, 'word': pc.ExportarMotivosWordView,
         'excel': pc.ExportarMotivosExcelView}, True, ('tipo', 'motivo', 'cat')),
    'altas-bajas': Informe(
        'Altas y Bajas del Mes', 'cambio', 't-nar', pc.InformeAltasBajasView,
        {'pdf': pc.ExportarAltasBajasPDFView, 'word': pc.ExportarAltasBajasWordView,
         'excel': pc.ExportarAltasBajasExcelView}, True, ('mes', 'anno', 'tipo', 'cargo')),
}

CATEGORIAS = (('OPE', 'Obreros'), ('TEC', 'Técnicos'), ('ADM', 'Administrativos'),
              ('SER', 'Servicios'), ('CUA', 'Cuadros'))
VENCIMIENTOS = (('critico', 'Vencidos o en 15 días o menos'), ('alerta', 'De 16 a 30 días'),
                ('vigente', 'Más de 30 días'))


def informe_pedido(request, clave):
    """El informe de la dirección, con las unidades y el mes elegidos ya puestos donde los
    lee el PC. De lo escrito en la dirección solo queda lo que ese informe entiende."""
    if clave not in INFORMES:
        raise Http404('Ese informe no existe.')
    este = INFORMES[clave]
    escrito = request.GET
    request.GET = escrito.copy()
    request.GET.clear()
    for nombre in este.parametros + ('columna', 'page'):
        if escrito.get(nombre):
            request.GET[nombre] = escrito[nombre]
    con_mes(request)
    if clave == 'altas-bajas':
        # Tiene su propio mes, el de los movimientos: no es la foto de un cierre.
        request.GET['fuente'], request.GET['periodo'] = 'actual', ''
    if 'tipo_familia' in request.GET and not request.GET['tipo_familia'].isdecimal():
        del request.GET['tipo_familia']
    return este


def _contexto(request, vista):
    del_pc = vista()
    del_pc.setup(request)
    return del_pc.get_context_data()


def periodo_del_informe(request, clave):
    """El período que se apunta en Auditoría y se lee bajo el título."""
    if clave == 'altas-bajas':
        vista = pc.InformeAltasBajasView()
        vista.setup(request)
        anno, mes = vista._periodo(pc.fuentes.resolver_fuente(request)[0])
        return '%s %d' % (pc.MESES_ES[mes - 1], anno)
    return ''


# --------------------------------------------------------------------------
# Piezas de la pantalla
# --------------------------------------------------------------------------

class Enlaces:
    """Direcciones de las listas de un informe: `a(columna='cub', …)`."""

    def __init__(self, clave, **fijos):
        self.base, self.fijos = reverse('movil:informe_cifra', args=[clave]), fijos

    def __call__(self, **datos):
        return self.base + '?' + urlencode({**self.fijos, **{k: v for k, v in datos.items() if v not in (None, '')}})


def _campo(rotulo, valor, enlace=''):
    return {'rotulo': rotulo, 'valor': valor, 'enlace': enlace}


def _pista(nombre, parte, todo, color, enlace, texto=''):
    return {'nombre': nombre, 'parte': parte, 'texto': texto, 'porciento': porciento(parte, todo),
            'color': color, 'enlace': enlace}


def _dona(cantidades, a):
    """`cantidades`: por código de `CATEGORIAS`."""
    return dibujo.dona([{'nombre': nombre, 'cantidad': cantidades.get(codigo, 0),
                         'color': color_de_categoria('CDI' if codigo == 'CUA' else codigo),
                         'enlace': a(columna='categoria', cat=codigo)} for codigo, nombre in CATEGORIAS])


# --------------------------------------------------------------------------
# Un constructor por informe: contexto del PC → pantalla
# --------------------------------------------------------------------------

def _consolidado(request, datos):
    a = Enlaces('consolidado')
    colores = dict(zip(('Obreros', 'Técnico', 'Cuadro', 'Servicio', 'Administrativo'),
                       map(color_de_categoria, ('OPE', 'TEC', 'CDI', 'SER', 'ADM'))))
    columnas = (('Total de trabajadores', 't_tot'), ('Mujeres', 't_muj'), ('Plantilla aprobada', 'aprob'),
                ('Plantilla cubierta', 'cub'), ('Vacantes', 'vac'), ('Mujeres en plantilla', 'p_muj'),
                ('Determinados', 'd_tot'), ('Mujeres con determinado', 'd_muj'),
                ('En adiestramiento', 'a_tot'), ('Mujeres en adiestramiento', 'a_muj'))

    def grupo(nombre, categoria, valores):
        return {'nombre': nombre, 'color': colores.get(categoria),
                'sub': '%s de %s plazas cubiertas' % (dibujo.miles(valores['cub']), dibujo.miles(valores['aprob'])),
                'campos': [_campo(rotulo, valores[c], a(categoria=categoria, columna=c)) for rotulo, c in columnas]}

    total = datos['totales']
    return {
        'cifra': total['t_tot'], 'rotulo': 'Trabajadores',
        'pie': 'La plantilla cubierta más los contratos determinados y en adiestramiento',
        'vacio': not total['t_tot'] and not total['aprob'],
        'titulo_pistas': 'Plazas cubiertas por categoría',
        'pistas': [_pista(nombre, v['cub'], v['aprob'], colores[nombre], a(categoria=nombre, columna='cub'),
                          'de %s' % dibujo.miles(v['aprob'])) for nombre, v in datos['datos_tabla'].items()],
        'secciones': [{'titulo': 'Detalle', 'grupos': [grupo('Todas las categorías', 'TOTAL', total)] + [
            grupo(nombre, nombre, v) for nombre, v in datos['datos_tabla'].items()]}],
    }


def _trabajadores_ueb(request, datos):
    a = Enlaces('trabajadores-ueb')
    filas, mayor = datos['datos_uebs'], max((f['total'] for f in datos['datos_uebs']), default=0)
    return {
        'cifra': datos['total_general'], 'rotulo': 'Trabajadores',
        'pie': '%s %% son mujeres' % str(datos['porciento_mujeres']).replace('.', ','),
        'vacio': not filas,
        'resumen': [_campo('Trabajadores', datos['total_general'], a(columna='total')),
                    _campo('Mujeres', datos['total_mujeres'], a(columna='mujeres')),
                    _campo('Unidades con personal', datos['unidades_con_personal'])],
        'titulo_pistas': 'Trabajadores de cada unidad',
        'pistas': [_pista(f['nombre'], f['total'], mayor, dibujo.OSCUROS[n % len(dibujo.OSCUROS)],
                          a(unidad=f['id'], columna='total')) for n, f in enumerate(filas)],
        'secciones': [{'titulo': 'Detalle', 'grupos': [
            {'nombre': f['nombre'], 'sub': '%s %% de los trabajadores' % str(f['porciento']).replace('.', ','),
             'campos': [_campo('Trabajadores', f['total'], a(unidad=f['id'], columna='total')),
                        _campo('Mujeres', f['mujeres'], a(unidad=f['id'], columna='mujeres'))]}
            for f in filas]}],
    }


def _puestos_clave(request, datos):
    a = Enlaces('puestos-clave')
    columnas = (('Plazas aprobadas', 'aprob'), ('Plazas cubiertas', 'cub'), ('Vacantes', 'vac'),
                ('Mujeres', 'muj'), ('Determinados', 'det'), ('En adiestramiento', 'adiest'))
    desglosado = datos['agrupacion'] == 'desglosado'

    def campos(valores, **de_quien):
        return [_campo(rotulo, valores[c], a(columna=c, **de_quien)) for rotulo, c in columnas]

    def sub(valores):
        return '%s de %s plazas cubiertas' % (dibujo.miles(valores['cub']), dibujo.miles(valores['aprob']))

    def de_unidad(nodo, familia):
        """La unidad con sus cargos; una principal, además, con sus subunidades detrás."""
        total = nodo['subtotales']
        salida = [{'nombre': nodo['nombre'], 'sub': sub(total),
                   'campos': campos(total, familia=familia, unidad=nodo['id'], rama='1' if nodo['es_padre'] else ''),
                   'mas': [_campo(p['nombre'], p['cub'], a(columna='cub', ncargo=p['codigo'], unidad=nodo['id']))
                           for p in nodo['puestos']]}]
        for hija in nodo['subunidades']:
            salida += de_unidad(hija, familia)
        return salida

    secciones, pistas = [], []
    for familia in datos['datos_familias']:
        nombre, total = familia['nombre'].replace('⭐ ', ''), familia['subtotales']
        grupos = [{'nombre': 'Total', 'sub': sub(total), 'campos': campos(total, familia=familia['clave'])}]
        for nodo in familia['unidades']:
            if desglosado:
                grupos += de_unidad(nodo, familia['clave'])
            else:
                grupos += [{'nombre': p['nombre'], 'sub': sub(p), 'campos': campos(p, ncargo=p['codigo'])}
                           for p in nodo['puestos']]
        secciones.append({'titulo': nombre, 'grupos': grupos})
        color = dibujo.OSCUROS[len(pistas) % len(dibujo.OSCUROS)]
        pistas.append(_pista(nombre, total['cub'], total['aprob'], color, a(columna='cub', familia=familia['clave']),
                             'de %s' % dibujo.miles(total['aprob'])))
    total, tipo = datos['stats'], datos['tipo_actual']
    # Un tipo de familia puede llamarse casi igual que el informe («Puestos Claves»): el
    # botón dice cómo se ven los cargos y solo lleva el nombre del tipo si hay varios.
    tipos = list(datos['tipos_familia'])

    def opcion(texto, puesta, **cambio):
        elegido = {'tipo_familia': '' if tipo == 'puestos_clave' else tipo, 'agrupar': datos['agrupacion'], **cambio}
        return {'texto': texto, 'puesta': puesta,
                'enlace': '?' + urlencode({k: v for k, v in elegido.items() if v})}

    return {
        'cifra': total['cubierta'], 'rotulo': 'Plazas cubiertas',
        'pie': 'de %s aprobadas' % dibujo.miles(total['aprobada']),
        'anillo': porciento(total['cubierta'], total['aprobada']), 'vacio': not secciones,
        'opciones': [
            [opcion('Lista de cargos', tipo == 'puestos_clave', tipo_familia='')]
            + [opcion('Por familias' if len(tipos) == 1 else 'Por familias: %s' % t.nombre,
                      str(t.pk) == tipo, tipo_familia=t.pk) for t in tipos],
            [opcion('Todo junto', not desglosado, agrupar='consolidado'),
             opcion('Por unidad', desglosado, agrupar='desglosado')]],
        'titulo_pistas': 'Plazas cubiertas', 'pistas': pistas, 'secciones': secciones,
    }


def _codigo(contrato):
    codigo = contrato.cat_ocupacional or ''
    return 'CUA' if codigo in ('CDI', 'CEJ') else codigo


def _contar(filas, clave):
    cuenta = {}
    for fila in filas:
        cuenta[clave(fila)] = cuenta.get(clave(fila), 0) + 1
    return cuenta


def _dinero(valor):
    return '$%.2f' % (valor or 0)


def _misiones(request, datos):
    a = Enlaces('misiones')
    fuente = datos['fuente_datos']
    en_mision = [c for c in fuente.contratos if c.mision]
    por_unidad = _contar(en_mision, lambda c: c.unidad_id)
    ordenadas = sorted(por_unidad, key=lambda u: (fuente.unidad(u).orden if fuente.unidad(u) else 999))
    return {
        'cifra': datos['total_misiones'], 'rotulo': 'Trabajadores en misión',
        'pie': '%d %s' % (datos['paises'], 'país' if datos['paises'] == 1 else 'países'),
        'vacio': not en_mision, 'texto_vacio': 'Con las unidades y el mes elegidos no hay nadie en misión.',
        'resumen': [_campo('Trabajadores', datos['total_misiones'], a(columna='total')),
                    _campo('Países', datos['paises']), _campo('Importe total', _dinero(datos['importe_total']))],
        'titulo_dona': 'Categoría ocupacional', 'dona': _dona(_contar(en_mision, _codigo), a),
        'titulo_filas': 'Por unidad',
        'filas': [_campo(fuente.nombre_unidad(u) or 'Sin unidad', por_unidad[u], a(columna='unidad', unidad=u))
                  for u in ordenadas],
    }


def _registro_diario(request, datos):
    a = Enlaces('registro-diario')
    codigos = {'Obreros': 'OPE', 'Técnicos': 'TEC', 'Administrativos': 'ADM', 'Servicios': 'SER', 'Cuadros': 'CDI'}
    grupos = datos['datos']
    return {
        'cifra': datos['plan_real'], 'rotulo': 'Trabajadores físicos',
        'pie': 'de %s en el plan' % dibujo.miles(datos['plan_editable']),
        'anillo': porciento(datos['plan_real'], datos['plan_editable']),
        'vacio': not datos['plan_real'] and not datos['plan_editable'],
        'resumen': [_campo('Plan mensual', datos['plan_editable']),
                    _campo('Trabajadores físicos', datos['plan_real'], a(grupo='TOTAL', columna='tot')),
                    _campo('Diferencia', '%+d' % datos['plan_diferencia'] if datos['plan_diferencia'] else '0'),
                    _campo('Cumplimiento', '%s %%' % str(datos['plan_cumplimiento']).replace('.', ',')),
                    _campo('Mujeres', datos['total_mujeres'], a(grupo='TOTAL', columna='muj')),
                    _campo('En misión internacional', grupos['Misiones']['tot'], a(grupo='Misiones', columna='tot')),
                    _campo('Mujeres en misión', grupos['Misiones']['muj'], a(grupo='Misiones', columna='muj'))],
        'nota': 'El plan se cambia en el PC.',
        'titulo_dona': 'Categoría ocupacional',
        'dona': dibujo.dona([{'nombre': n, 'cantidad': grupos[n]['tot'], 'color': color_de_categoria(c),
                              'enlace': a(grupo=n, columna='tot')} for n, c in codigos.items()]),
        'titulo_filas': 'Mujeres por categoría',
        'filas': [_campo(n, grupos[n]['muj'], a(grupo=n, columna='muj')) for n in codigos],
    }


def _con_motivo(fuente):
    """Los contratos del informe de Motivos, con la misma regla que el PC."""
    return [c for c in fuente.contratos if c.aspirante_estado == 'ACTIVO' and c.requiere_motivo]


def _tipo_y_motivo(contrato):
    return (contrato.tipo_descripcion or 'Sin Tipo Asignado', contrato.motivo_descripcion or 'Sin Motivo Asignado')


def _vence(contrato):
    """`critico`, `alerta`, `vigente` o '' si no tiene duración escrita. Reglas del PC."""
    dias = contrato.dias_restantes
    return '' if dias is None else 'critico' if dias <= 15 else 'alerta' if dias <= 30 else 'vigente'


def _motivos(request, datos):
    a = Enlaces('motivos')
    contratos = _con_motivo(datos['fuente_datos'])
    vencen = {'critico': datos['vencen_critico'], 'alerta': datos['vencen_alerta'], 'vigente': datos['vencen_vigente']}
    sin_fecha = datos['total_contratos'] - sum(vencen.values())
    return {
        'cifra': datos['total_contratos'], 'rotulo': 'Contratos determinados',
        'pie': '%s de mujeres' % dibujo.miles(datos['total_mujeres']),
        'vacio': not contratos,
        'texto_vacio': 'Con las unidades y el mes elegidos no hay contratos con motivo.',
        'titulo_resumen': 'Cuándo vencen',
        'resumen': [_campo(rotulo, vencen[c], a(columna=c)) for c, rotulo in VENCIMIENTOS]
        + ([_campo('Sin duración escrita', sin_fecha, a(columna='sin_fecha'))] if sin_fecha else []),
        'titulo_pistas': 'Motivos',
        'pistas': [_pista(m['nombre'], m['count'], datos['total_contratos'], dibujo.OSCUROS[n % len(dibujo.OSCUROS)],
                          a(columna='motivo', motivo=m['nombre'])) for n, m in enumerate(datos['lista_motivos'])],
        'titulo_dona': 'Categoría ocupacional', 'dona': _dona(_contar(contratos, _codigo), a),
        'secciones': [{'titulo': 'Por tipo de contrato', 'grupos': [
            {'nombre': tipo, 'sub': '%s %s' % (dibujo.miles(d['total']), 'contrato' if d['total'] == 1 else 'contratos'),
             'campos': [_campo(motivo, m['total'], a(columna='motivo', tipo=tipo, motivo=motivo))
                        for motivo, m in d['motivos'].items()]}
            for tipo, d in datos['datos_agrupados'].items()]}],
    }


def _altas_bajas(request, datos):
    anno, mes = datos['periodo_anno'], datos['periodo_mes']
    a = Enlaces('altas-bajas', anno=anno, mes=mes)
    secciones = []
    for tipo, titulo in (('altas', 'Altas'), ('bajas', 'Bajas')):
        r = datos['resumen_' + tipo]
        grupos = [{'nombre': nombre, 'sub': '%d %s' % (total, tipo[:-1] if total == 1 else tipo),
                   'campos': [_campo(cargo or 'Sin cargo', n, a(tipo=tipo, columna=columna, cargo=cargo))
                              for cargo, n in cargos]}
                  for nombre, total, cargos, columna in (
                      ('En puestos clave', r['total_claves'], r['desglose'], 'cargo_clave'),
                      ('En puestos no clave', r['total_no_claves'], r['desglose_no_clave'], 'cargo_no_clave')) if total]
        if grupos:
            secciones.append({'titulo': '%s por cargo' % titulo, 'grupos': grupos})
    uo_ids = pc.altas_bajas.unidades_pedidas(request)
    meses = dibujo.barras(cifras_dashboard.evolucion_seis_meses(uo_ids, date.today()))
    for m in meses:
        m['puesto'] = (m['anno'], m['mes']) == (anno, mes)
    return {
        'cifra': datos['saldo_texto'], 'rotulo': 'Saldo de %s' % datos['periodo_texto'],
        'pie': 'Altas menos bajas', 'rotulo_mes_propio': datos['periodo_texto'],
        'anno': anno, 'mes': mes, 'annos': reversed(datos['periodos_annos']), 'nombres_mes': enumerate(pc.MESES_ES, 1),
        'altas': len(datos['altas']), 'bajas': len(datos['bajas']), 'meses_grafico': meses,
        'resumen': [_campo('Altas', len(datos['altas']), a(tipo='altas', columna='total')),
                    _campo('Bajas', len(datos['bajas']), a(tipo='bajas', columna='total'))],
        'secciones': secciones,
    }


CONSTRUCTORES = {'consolidado': _consolidado, 'trabajadores-ueb': _trabajadores_ueb,
                 'puestos-clave': _puestos_clave, 'misiones': _misiones, 'registro-diario': _registro_diario,
                 'motivos': _motivos, 'altas-bajas': _altas_bajas}


# --------------------------------------------------------------------------
# Las tres pantallas
# --------------------------------------------------------------------------

@pantalla_movil
@require_GET
@de_unidades
def informes(request, uo_ids, filtro):
    return pintar(request, 'movil/informes.html', {'titulo': 'Informes RRHH', 'informes': INFORMES.items()})


@pantalla_movil
@require_GET
@de_unidades
def informe(request, uo_ids, filtro, clave):
    este = informe_pedido(request, clave)
    datos = _contexto(request, este.vista)
    pantalla = CONSTRUCTORES[clave](request, datos)
    propios = {n: request.GET[n] for n in ('tipo_familia', 'agrupar', 'mes', 'anno') if request.GET.get(n)}
    cola = '?' + urlencode(propios) if propios else ''
    formatos = [(rotulo, reverse('movil:bajar_informe', args=[clave, f]) + cola)
                for f, rotulo in (('pdf', 'PDF'), ('word', 'Word'), ('excel', 'Excel'))]
    contexto = {'titulo': 'Informe', 'hija': True, 'informe': este,
                'bajar': None if pantalla.get('vacio') else hoja(este.titulo, *formatos, personales=este.personas)}
    if clave != 'altas-bajas':
        contexto.update(
            meses=periodos_disponibles(), mes_elegido=datos['fuente_periodo'],
            rotulo_mes=datos['fuente_etiqueta'] if datos['es_historico'] else 'Información actual',
            unidades_sin_cierre=datos['unidades_sin_cierre'])
    return pintar(request, 'movil/informe.html', {**contexto, **pantalla})


def _cifra_de_misiones(request):
    fuente, _ctx = pc.fuentes.resolver_fuente(request)
    columna, filas = request.GET.get('columna'), [c for c in fuente.contratos if c.mision]
    if columna == 'total':
        return fuente, 'En misión internacional', 'personas', filas, ''
    return _por_categoria(request, fuente, filas) if columna == 'categoria' else (
        _de_una_unidad(request, fuente, filas) if columna == 'unidad' else None)


def _por_categoria(request, fuente, filas):
    codigo = request.GET.get('cat')
    nombre = dict(CATEGORIAS).get(codigo)
    return nombre and (fuente, nombre, 'personas', [c for c in filas if _codigo(c) == codigo], '')


def _de_una_unidad(request, fuente, filas):
    unidad = request.GET.get('unidad', '')
    unidad = int(unidad) if unidad.isdecimal() else None
    return (fuente, 'En misión internacional', 'personas', [c for c in filas if c.unidad_id == unidad],
            fuente.nombre_unidad(unidad) if unidad else 'Sin unidad')


def _cifra_de_motivos(request):
    fuente, _ctx = pc.fuentes.resolver_fuente(request)
    columna, filas = request.GET.get('columna'), _con_motivo(fuente)
    if columna == 'categoria':
        return _por_categoria(request, fuente, filas)
    if columna == 'motivo':
        tipo, motivo = request.GET.get('tipo'), request.GET.get('motivo', '')
        filas = [c for c in filas if _tipo_y_motivo(c)[1] == motivo and tipo in (None, _tipo_y_motivo(c)[0])]
        return fuente, motivo, 'personas', filas, tipo or ''
    vencimiento = {**dict(VENCIMIENTOS), 'sin_fecha': 'Sin duración escrita'}.get(columna)
    if vencimiento is None:
        return None
    filas = [c for c in filas if _vence(c) == ('' if columna == 'sin_fecha' else columna)]
    filas.sort(key=lambda c: (c.dias_restantes is None, c.dias_restantes))
    return fuente, vencimiento, 'personas', filas, ''


DETALLES = {'consolidado': pc.ConsolidadoDetalleView, 'trabajadores-ueb': pc.TrabajadoresUEBDetalleView,
            'puestos-clave': pc.PuestosClaveDetalleView, 'registro-diario': pc.RegistroDiarioDetalleView,
            'altas-bajas': pc.AltasBajasDetalleView}


def _cifra_del_pc(request, clave):
    vista = DETALLES[clave]()
    vista.setup(request)
    return vista.cifra(request)


def _siguen_en_orbith(filas):
    """Los números de las personas que tienen ficha: un cierre guarda también a quien ya no está."""
    return set(Aspirante.objects.filter(pk__in={f.aspirante_id for f in filas if f.aspirante_id})
               .values_list('pk', flat=True))


def _etiqueta(clave, c):
    """La nota de color de cada persona, si ese informe la tiene: `(texto, tono)`."""
    if clave == 'misiones':
        partes = [c.pais] if c.pais else []
        if c.mision_dias is None and c.mision_importe is None:
            partes.append('Sin días ni importe')
        else:
            partes.append('%d días, %s' % (c.mision_dias or 0, _dinero(c.mision_importe)))
        return ', '.join(partes), 't-ver'
    if clave == 'motivos':
        fecha = c.fecha_vencimiento
        if not fecha or c.dias_restantes is None:
            return 'Sin duración escrita', 't-amb'
        return ('%s el %s' % ('Venció' if c.dias_restantes < 0 else 'Vence', fecha.strftime('%d/%m/%Y')),
                {'critico': 't-ros', 'alerta': 't-nar', 'vigente': 't-ver'}[_vence(c)])
    return '', ''


@pantalla_movil
@require_GET
@de_unidades
def informe_cifra(request, uo_ids, filtro, clave):
    """La lista de lo que suma una cifra: cargos, personas o movimientos."""
    este = informe_pedido(request, clave)
    if clave == 'altas-bajas':
        return _movimientos(request)
    cifra = (_cifra_de_misiones(request) if clave == 'misiones' else
             _cifra_de_motivos(request) if clave == 'motivos' else _cifra_del_pc(request, clave))
    if not cifra:
        raise Http404('Cifra no válida.')
    fuente, titulo, tipo, filas, de_que = cifra
    if tipo == 'cargos':
        filas = [{'cargo_id': c.cargo_id, 'cargo': c.ncargo_descripcion, 'departamento': c.departamento_descripcion,
                  'unidad': fuente.nombre_unidad(c.unidad_id), 'aprobadas': c.cant_aprobada,
                  'cubiertas': c.cant_cubierta, 'vacantes': c.vacantes} for c in filas]
    else:
        estan = _siguen_en_orbith(filas)
        personas = []
        for c in filas:
            texto, tono = _etiqueta(clave, c)
            personas.append({
                'aspirante_id': c.aspirante_id if c.aspirante_id in estan else None, 'nombre': c.aspirante_nombre,
                'cargo': c.ncargo_descripcion or 'Sin cargo', 'unidad': fuente.nombre_unidad(c.unidad_id),
                'departamento': c.departamento_descripcion, 'contrato': c.tipo_descripcion,
                'etiqueta': texto, 'tono': tono})
        filas = personas
    return pintar_cifra(request, titulo, tipo, filas, subtitulo=', '.join(t for t in (este.titulo, de_que) if t),
                        periodo=fuente.etiqueta if fuente.es_historica else '', se_abren=False)


def _movimientos(request):
    cifra = _cifra_del_pc(request, 'altas-bajas')
    if not cifra:
        raise Http404('Cifra no válida.')
    es_alta, estan = cifra['tipo'] == 'altas', _siguen_en_orbith(cifra['filas'])
    filas = [{
        'aspirante_id': f.aspirante_id if f.aspirante_id in estan else None, 'nombre': f.nombre,
        'cargo': f.cargo or 'Sin cargo', 'unidad': f.unidad, 'departamento': f.area, 'contrato': '',
        'etiqueta': '%s el %s' % ('Alta' if es_alta else 'Baja', f.fecha.strftime('%d/%m/%Y')),
        'tono': 't-ver' if es_alta else 't-ros',
        'nota': '' if es_alta else ', '.join(t for t in (f.causa, f.antiguedad) if t),
    } for f in cifra['filas']]
    titulo = {'Total': 'Altas' if es_alta else 'Bajas'}.get(cifra['titulo'], cifra['titulo'] or 'Sin cargo')
    return pintar_cifra(request, titulo, 'personas', filas, periodo=cifra['periodo'], se_abren=False,
                        subtitulo=INFORMES['altas-bajas'].titulo)
