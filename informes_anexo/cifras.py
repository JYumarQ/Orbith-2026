"""Lo que hay detrás de una cifra del Resumen y de los Anexos 17 y 17.1 (22-12-2026).

Pulsar una cifra abre una ventana con los CARGOS que la suman; pulsar un cargo, su
GENTE (con «← Volver»); y pulsar a una persona, su histórico. Las dos pantallas usan
la misma ventana y el mismo Excel, así que se describen aquí una sola vez.

En los Anexos la lista sale de `anexo17_1.cargos_del_informe()`, la misma consulta que
hace el conteo, con el mismo alcance por rol y los mismos filtros.
"""

from django.db.models import Count, Q
from django.shortcuts import render

from contratos.models import CAlta
from strorganizativa.jerarquia import ordenar_con_jerarquia
from strorganizativa.models import UnidadOrganizativa

from . import anexo17_1

COLUMNAS_CARGOS = [('Unidad', 'unidad', ''), ('Departamento', 'departamento', ''), ('Cargo', 'cargo', ''),
                   ('Cat.', 'categoria', 'cat'), ('Grupo', 'grupo', 'centro'), ('Aprob.', 'aprobadas', 'num'),
                   ('Cub.', 'cubiertas', 'num'), ('Vac.', 'vacantes', 'num')]
COLUMNAS_PERSONAS = [('Exp.', 'expediente', ''), ('Nombre', 'nombre', ''), ('Unidad', 'unidad', ''),
                     ('Departamento', 'departamento', ''), ('Cargo', 'cargo', ''),
                     ('Contrato', 'contrato', ''), ('F. alta', 'fecha_alta', 'fecha')]


#: Filas que se pintan en la ventana. La lista de todos los cargos pasa de mil y haría
#: pesada la pantalla; el total y el Excel cuentan siempre todas.
MAXIMO_EN_PANTALLA = 400


def _plural(n, uno, varios):
    return '%d %s' % (n, uno if n == 1 else varios)


def nota_del_cargo(aprobadas, cubiertas, vacantes, en_plantilla, personas):
    """La línea sobre la gente de un cargo: sus plazas y por qué no todos ocupan una."""
    if not en_plantilla:
        return 'Cargo fuera de la plantilla aprobada: sus plazas no suman en las cifras oficiales.'
    nota = '%s, %s y %s.' % (_plural(aprobadas, 'plaza aprobada', 'plazas aprobadas'),
                             _plural(cubiertas, 'cubierta', 'cubiertas'),
                             _plural(vacantes, 'vacante', 'vacantes'))
    if any(not p['ocupa_plaza'] for p in personas):
        nota += ' Los Determinados y los de Adiestramiento no ocupan plaza.'
    return nota


def responder(request, titulo, tipo, filas, subtitulo='', nota='', periodo='', fuera=False):
    """La ventana o, con `?excel=1`, su Excel. `tipo`: 'cargos' o 'personas'. Los
    cargos `fuera` de plantilla no tienen vacantes: van sin esa columna."""
    columnas = COLUMNAS_CARGOS if tipo == 'cargos' else COLUMNAS_PERSONAS
    if fuera:
        columnas = [c for c in columnas if c[1] != 'vacantes']
    if request.GET.get('excel'):
        return _excel(request, titulo, tipo, columnas, filas, subtitulo, periodo)

    # Un clic en un cargo enseña a su gente, con los mismos filtros de la pantalla.
    base = request.GET.copy()
    for clave in ('ambito', 'cat', 'grupo', 'columna', 'raiz', 'depto', 'sub', 'cargo'):
        base.pop(clave, None)
    visibles = filas[:MAXIMO_EN_PANTALLA]
    for fila in visibles if tipo == 'cargos' else ():
        base['cargo'] = fila['cargo_id']
        fila['url'] = '%s?%s' % (request.path, base.urlencode())
    consulta = request.GET.copy()
    consulta['excel'] = '1'
    return render(request, 'pages/informes_anexo/partials/cifra_plantilla.html', {
        'titulo': titulo, 'subtitulo': subtitulo, 'nota': nota, 'tipo': tipo,
        'columnas': columnas, 'filas': visibles, 'cuantas': len(filas),
        'totales': [sum(f[c] for f in filas) for _r, c, t in columnas if t == 'num'],
        'url_excel': '%s?%s' % (request.path, consulta.urlencode()),
    })


def _excel(request, titulo, tipo, columnas, filas, subtitulo, periodo):
    from core.nombres_descarga import nombre_de_informe
    from informes.excel import LibroDeInforme, respuesta
    from informes.views import _cabecera_documento

    contexto = _cabecera_documento(request)
    unidades = sorted({f['unidad'] for f in filas})
    contexto['cab_unidades'] = unidades
    contexto['cab_unidades_resumen'] = (unidades[0] if len(unidades) == 1
                                        else '%d unidades' % len(unidades))
    contexto['periodo_texto'] = periodo or contexto['fecha_generacion']
    libro = LibroDeInforme(contexto, titulo)
    resumen = [('Cargos' if tipo == 'cargos' else 'Personas', len(filas))]
    cifras = [c for _r, c, t in columnas if t == 'num']
    nombres = {'aprobadas': 'Plazas', 'cubiertas': 'Cubiertas', 'vacantes': 'Vacantes'}
    resumen += [(nombres[c], sum(f[c] for f in filas)) for c in cifras]
    libro.portada(cifras=([('Detalle', subtitulo)] if subtitulo else []) + resumen)
    datos = [[f[clave] if f[clave] is not None else '' for _r, clave, _t in columnas] for f in filas]
    anchos = [min(60, max([len(r) + 4] + [len(str(d[i])) + 2 for d in datos]))
              for i, (r, _c, _t) in enumerate(columnas)]
    total = ['Total', '', '', '', ''] + [sum(f[c] for f in filas) for c in cifras] if cifras and filas else None
    libro.datos('Cargos' if tipo == 'cargos' else 'Trabajadores', [r for r, _c, _t in columnas], datos,
                anchos=anchos, centradas=[i for i, (_r, _c, t) in enumerate(columnas, start=1) if t], total=total)
    return respuesta(libro.libro, nombre_de_informe('Plantilla', titulo, extension='xlsx'))


# --------------------------------------------------------------------------
# Anexos 17 y 17.1
# --------------------------------------------------------------------------

def _entero(valor):
    return int(valor) if valor and str(valor).isdigit() else None


def _filas_de_cargos(consulta):
    consulta = (consulta.select_related('ncargo__grupo_escala', 'departamento__unidad_organizativa')
                .annotate(count_cubiertas=Count('calta', filter=Q(calta__aspirante__estado='ACTIVO',
                                                                  calta__tipo__ocupa_plaza=True)))
                .order_by('departamento__orden_informe', 'departamento_id', 'orden_informe', 'pk'))
    # Cada unidad principal seguida de sus subunidades, como en el resto del Anexo. El
    # `sorted` respeta, dentro de cada unidad, el orden de la consulta.
    lugar = {u.pk: i for i, u in enumerate(ordenar_con_jerarquia(UnidadOrganizativa.objects.all()))}
    filas = []
    for c in sorted(consulta, key=lambda c: lugar[c.departamento.unidad_organizativa_id]):
        cubiertas = c.cant_cubierta_real
        filas.append({'cargo_id': c.pk, 'unidad': c.departamento.unidad_organizativa.descripcion,
                      'departamento': c.departamento.descripcion, 'cargo': c.ncargo.descripcion,
                      'categoria': c.ncargo.cat_ocupacional,
                      'grupo': c.ncargo.grupo_escala.nivel if c.ncargo.grupo_escala_id else '',
                      'aprobadas': c.cant_aprobada or 0, 'cubiertas': cubiertas,
                      'vacantes': max((c.cant_aprobada or 0) - cubiertas, 0), 'en_plantilla': c.en_plantilla})
    return filas


def cifra_de_anexo(request, permitidas, elegidas, filtros):
    """La respuesta para una cifra de los Anexos 17 y 17.1, o None si no es válida."""
    cifra = describir_cifra_de_anexo(request, permitidas, elegidas, filtros)
    return cifra and responder(request, **cifra)


def describir_cifra_de_anexo(request, permitidas, elegidas, filtros):
    """Lo que hay detrás de una cifra (los argumentos de `responder`), o None si no es
    válida. Lo usan la ventana del PC y el teléfono.

    `raiz`, `sub` y `depto` dicen la fila; `cat`, la columna (vacía = Total); `fuera=1`,
    la tabla de los cargos fuera de plantilla; `cargo`, la gente de un cargo."""
    fuera = request.GET.get('fuera') == '1'
    ids_raices = [u.pk for u in elegidas]
    del_alcance = Q(departamento__unidad_organizativa_id__in=ids_raices) | Q(
        departamento__unidad_organizativa__padre_id__in=ids_raices)

    if request.GET.get('cargo'):
        consulta = anexo17_1.cargos_del_informe(None, permitidas).filter(
            del_alcance, pk=_entero(request.GET['cargo']) or 0)
        cargo = next(iter(_filas_de_cargos(consulta)), None)
        if cargo is None:
            return None
        personas = [{
            'aspirante_id': c.aspirante_id, 'expediente': c.no_expediente or '—',
            'nombre': ' '.join(p for p in (c.aspirante.nombre, c.aspirante.papellido, c.aspirante.sapellido) if p),
            'unidad': cargo['unidad'], 'departamento': cargo['departamento'], 'cargo': cargo['cargo'],
            'contrato': c.tipo.descripcion if c.tipo_id else '—',
            'ocupa_plaza': bool(c.tipo_id and c.tipo.ocupa_plaza), 'fecha_alta': c.fecha_alta,
        } for c in CAlta.objects.filter(cargo_id=cargo['cargo_id'], aspirante__estado='ACTIVO')
            .select_related('aspirante', 'tipo').order_by('-tipo__ocupa_plaza', 'aspirante__nombre',
                                                          'aspirante__papellido')]
        return dict(titulo=cargo['cargo'], tipo='personas', filas=personas,
                    subtitulo='%s · %s' % (cargo['unidad'], cargo['departamento']),
                    nota=nota_del_cargo(cargo['aprobadas'], cargo['cubiertas'], cargo['vacantes'],
                                        cargo['en_plantilla'], personas))

    consulta = anexo17_1.cargos_del_informe(not fuera, permitidas, filtros=filtros).filter(del_alcance)
    titulo, subtitulo = 'Toda la plantilla del informe', ''
    raiz, sub, depto = (_entero(request.GET.get(c)) for c in ('raiz', 'sub', 'depto'))
    if depto:
        consulta = consulta.filter(departamento_id=depto)
    elif sub or raiz:
        # Una raíz suma lo suyo y lo de sus subunidades; una subunidad, solo lo suyo.
        filtro = Q(departamento__unidad_organizativa_id=sub or raiz)
        if not sub:
            filtro |= Q(departamento__unidad_organizativa__padre_id=raiz)
        consulta = consulta.filter(filtro)
        titulo = UnidadOrganizativa.objects.filter(pk=sub or raiz).values_list('descripcion', flat=True).first() or titulo

    categoria = request.GET.get('cat') or ''
    if categoria:
        columna = next((c for c in anexo17_1.COLUMNAS_17_1 if c[0] == categoria), None)
        if columna is None:
            return None
        consulta = consulta.filter(ncargo__cat_ocupacional__in=columna[3])
        subtitulo = columna[2]
    filas = _filas_de_cargos(consulta)
    if depto and filas:
        titulo = '%s · %s' % (filas[0]['unidad'], filas[0]['departamento'])
    if fuera:
        subtitulo = ' · '.join(t for t in (subtitulo, 'Fuera de la plantilla aprobada') if t)
    return dict(titulo=titulo, tipo='cargos', filas=filas, subtitulo=subtitulo or 'Plazas aprobadas',
                nota='Pulse un cargo para ver quién trabaja en él.' if filas else '', fuera=fuera)
