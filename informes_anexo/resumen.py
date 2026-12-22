"""Resumen de la plantilla: el panel del Gestor de Plantilla (22-12-2026).

Decisiones del usuario: no repite la hoja oficial (esa es la pestaña «Resumen» del
Anexo 17.1), enseña lo que faltaba:

* cuántas plazas hay aprobadas, cubiertas y vacantes, en total y POR UNIDAD, con su
  porcentaje de ocupación;
* qué parte de la plantilla es cada categoría ocupacional;
* la matriz grupo de escala × categoría (estaba prevista, vacía, en el Excel de 2022).

Los cargos FUERA de la plantilla aprobada (parques solares…) van aparte, con su
propio total, y nunca suman en las cifras de arriba: igual que en los Anexos.

Las cifras salen de `informes.fuentes`, la misma fuente que los Informes RRHH, así que
el panel sirve igual con los datos de hoy que con un mes cerrado, y las reglas son las
del Consolidado: cargos activos, y «cubierta» es quien ocupa plaza.
"""

from dataclasses import dataclass, field

from nomencladores.models import COLORES_CAT_OCUPACIONAL, NGrupoEscala
from strorganizativa.models import UnidadOrganizativa

from .anexo17_1 import COLUMNAS_17_1

CLAVE_DE_CATEGORIA = {cat: clave for clave, _r, _n, cats in COLUMNAS_17_1 for cat in cats}
NOMBRE_DE_CLAVE = {clave: nombre for clave, _r, nombre, _c in COLUMNAS_17_1}

#: Orden de los trozos del círculo. No es por tamaño: el color de Servicio y el de
#: Administrativos se confunden, y así nunca quedan uno al lado del otro.
ORDEN_CIRCULO = ('tecnicos', 'obreros', 'servicio', 'cuadros', 'administrativos')


def porcentaje(parte, total):
    return round(parte * 100 / total, 1) if total else 0.0


@dataclass
class FilaOcupacion:
    nombre: str
    aprobadas: int = 0
    cubiertas: int = 0
    vacantes: int = 0
    # Toda la gente del cargo, ocupe plaza o no. Es lo que se enseña fuera de plantilla:
    # casi todos son Determinados, y «0 cubiertas» parecería que no hay nadie.
    personas: int = 0
    # Lo que viaja al pulsar una cifra: 'u12' es la unidad 12 y 'r12' la unidad 12 con
    # todas sus subunidades.
    ambito: str = ''
    hijas: list = field(default_factory=list)
    parcial: bool = False     # una Dirección de la que solo se ven algunas subunidades

    def sumar(self, cargo):
        self.aprobadas += cargo.cant_aprobada
        self.cubiertas += cargo.cant_cubierta
        self.vacantes += cargo.vacantes

    @property
    def ocupacion(self):
        return porcentaje(self.cubiertas, self.aprobadas)

    @property
    def barra(self):
        """Ancho de la barra, con punto decimal (es CSS) y sin pasar de 100."""
        return '%.1f' % min(self.ocupacion, 100)


def _cargos(fuente, en_plantilla=True):
    return [c for c in fuente.cargos if c.activo and c.en_plantilla == en_plantilla]


def _padres(fuente):
    """`{unidad: padre}` de las unidades del informe. En un cierre, el padre congelado."""
    return {u.id: u.padre_id for u in fuente.unidades.values() if u.padre_id}


def ocupacion_por_unidad(fuente, en_plantilla=True):
    """`(filas, total)`. Una fila por unidad raíz; las subunidades de una Dirección van
    dentro de ella (`hijas`). Las unidades sin plazas no salen: aquí se mira la
    ocupación, y la relación oficial de todas las unidades es la del Anexo 17.1."""
    padres = _padres(fuente)
    por_unidad = {}
    for cargo in _cargos(fuente, en_plantilla):
        por_unidad.setdefault(cargo.unidad_id, []).append(cargo)

    # Los padres no declaran cierre: su nombre y su orden salen de los datos vivos.
    gente = {}
    for c in fuente.contratos:
        if c.aspirante_estado == 'ACTIVO':
            gente[c.cargo_id] = gente.get(c.cargo_id, 0) + 1
    vivas = {u.pk: u for u in UnidadOrganizativa.objects.filter(pk__in=set(padres.values()))}
    raices, orden = {}, {}
    for unidad_id, cargos in por_unidad.items():
        fila = FilaOcupacion(fuente.nombre_unidad(unidad_id), ambito='u%s' % unidad_id)
        for cargo in cargos:
            fila.sumar(cargo)
            fila.personas += gente.get(cargo.cargo_id, 0)
        datos = fuente.unidad(unidad_id)
        propio = (datos.orden if datos else 999, fila.nombre)
        padre = vivas.get(padres.get(unidad_id))
        if padre is None:
            raices[('u', unidad_id)], orden[('u', unidad_id)] = fila, propio
            continue
        clave = ('r', padre.pk)
        if clave not in raices:
            raices[clave] = FilaOcupacion(padre.descripcion, ambito='r%s' % padre.pk)
            orden[clave] = (padre.orden_informe or 999, padre.descripcion)
        raices[clave].hijas.append((propio, fila))

    total = FilaOcupacion('Total', ambito='')
    for fila in raices.values():
        if fila.hijas:
            fila.hijas = [h for _o, h in sorted(fila.hijas, key=lambda par: par[0])]
            for hija in fila.hijas:
                fila.aprobadas += hija.aprobadas
                fila.cubiertas += hija.cubiertas
                fila.vacantes += hija.vacantes
                fila.personas += hija.personas
        total.aprobadas += fila.aprobadas
        total.cubiertas += fila.cubiertas
        total.vacantes += fila.vacantes
        total.personas += fila.personas
    return [raices[c] for c in sorted(raices, key=lambda c: orden[c])], total


def por_categoria(fuente):
    """Plazas, ocupación y % de la plantilla de cada categoría, en el orden del modelo
    oficial (C, T, A, S, O)."""
    filas = {clave: FilaOcupacion(nombre) for clave, _r, nombre, _c in COLUMNAS_17_1}
    for cargo in _cargos(fuente):
        clave = CLAVE_DE_CATEGORIA.get(cargo.cat_ocupacional)
        if clave:
            filas[clave].sumar(cargo)
    total = sum(f.aprobadas for f in filas.values())
    colores = {clave: COLORES_CAT_OCUPACIONAL.get(cats[0]) for clave, _r, _n, cats in COLUMNAS_17_1}
    return [{'clave': clave, 'nombre': f.nombre, 'fila': f, 'color': colores[clave],
             'porcentaje': porcentaje(f.aprobadas, total)} for clave, f in filas.items()]


def circulo(categorias):
    """Los trozos del círculo de categorías, para `stroke-dasharray` de un SVG con
    `pathLength=100`: `inicio` y `largo` en tanto por ciento, con punto decimal."""
    por_clave = {c['clave']: c for c in categorias}
    trozos, inicio = [], 0.0
    for clave in ORDEN_CIRCULO:
        c = por_clave[clave]
        if c['fila'].aprobadas:
            # 0,6 de separación entre trozos (no en los muy pequeños: desaparecerían).
            hueco = 0.6 if c['porcentaje'] > 2 else 0.0
            trozos.append({**c, 'largo': '%.2f' % (c['porcentaje'] - hueco), 'inicio': '%.2f' % -inicio})
        inicio += c['porcentaje']
    return trozos


def grupos_por_categoria(fuente):
    """La matriz grupo de escala × categoría (plazas aprobadas): `(filas, totales)`.
    `fuerza` (0 a 5) es lo oscuro del sombreado de cada casilla."""
    matriz = {}
    for cargo in _cargos(fuente):
        clave = CLAVE_DE_CATEGORIA.get(cargo.cat_ocupacional)
        if clave:
            fila = matriz.setdefault(cargo.grupo_escala_nivel or '', {})
            fila[clave] = fila.get(clave, 0) + cargo.cant_aprobada
    claves = [clave for clave, _r, _n, _c in COLUMNAS_17_1]
    mayor = max((n for fila in matriz.values() for n in fila.values()), default=0)

    def fuerza(n):
        return min(5, 1 + int(n * 5 / (mayor + 1))) if n else 0

    orden = {nivel: NGrupoEscala(nivel=nivel).valor_numerico for nivel in matriz if nivel}
    filas = [{'grupo': nivel or 'Sin grupo', 'valor': nivel or '-', 'total': sum(matriz[nivel].values()),
              'casillas': [{'clave': c, 'cantidad': matriz[nivel].get(c, 0),
                            'fuerza': fuerza(matriz[nivel].get(c, 0))} for c in claves]}
             for nivel in sorted(matriz, key=lambda n: (orden.get(n, 999), n))]
    totales = [{'clave': c, 'cantidad': sum(f['casillas'][i]['cantidad'] for f in filas)}
               for i, c in enumerate(claves)]
    return filas, totales


# --------------------------------------------------------------------------
# Lo que hay detrás de cada cifra
# --------------------------------------------------------------------------

def cargos_de_cifra(fuente, ambito='', categoria='', grupo='', fuera=False, columna='aprobadas'):
    """Los cargos que suman la cifra pulsada, con las mismas reglas que las tablas.
    `columna`: 'aprobadas', 'cubiertas' o 'vacantes' (solo los que aportan algo)."""
    padres = _padres(fuente)

    def entra(cargo):
        if ambito and ambito != 'u%s' % cargo.unidad_id and ambito != 'r%s' % padres.get(cargo.unidad_id):
            return False
        if categoria and CLAVE_DE_CATEGORIA.get(cargo.cat_ocupacional) != categoria:
            return False
        if grupo and (cargo.grupo_escala_nivel or '-') != grupo:
            return False
        return bool({'cubiertas': cargo.cant_cubierta, 'vacantes': cargo.vacantes}.get(columna, True))

    return [{'cargo_id': c.cargo_id, 'unidad': fuente.nombre_unidad(c.unidad_id),
             'departamento': c.departamento_descripcion, 'cargo': c.ncargo_descripcion,
             'categoria': c.cat_ocupacional, 'grupo': c.grupo_escala_nivel,
             'aprobadas': c.cant_aprobada, 'cubiertas': c.cant_cubierta, 'vacantes': c.vacantes}
            # Por unidad y, dentro, por departamento y cargo (el orden que ya traen).
            for c in sorted(_cargos(fuente, not fuera), key=lambda c: _orden_de_unidad(fuente, c.unidad_id))
            if entra(c)]


def _orden_de_unidad(fuente, unidad_id):
    unidad = fuente.unidad(unidad_id)
    return (unidad.orden, unidad.descripcion) if unidad else (999, '')


def personas_de_cargos(fuente, cargos_ids, solo_plaza=False):
    """La gente de esos cargos. `solo_plaza`: solo quien ocupa plaza («Cubiertas»)."""
    return [{'aspirante_id': c.aspirante_id, 'expediente': c.no_expediente, 'nombre': c.aspirante_nombre,
             'unidad': fuente.nombre_unidad(c.unidad_id), 'departamento': c.departamento_descripcion,
             'cargo': c.ncargo_descripcion, 'contrato': c.tipo_descripcion, 'ocupa_plaza': c.ocupa_plaza,
             'fecha_alta': c.fecha_alta}
            for c in sorted(fuente.contratos, key=lambda c: _orden_de_unidad(fuente, c.unidad_id))
            if c.cargo_id in cargos_ids and c.aspirante_estado == 'ACTIVO' and (c.ocupa_plaza or not solo_plaza)]
