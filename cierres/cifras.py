"""Qué hay detrás de cada cifra de una fotografía de cierre (22-12-2026).

Decisiones del usuario: en la fotografía, pulsar una cifra de un cargo o una de las
tarjetas de arriba enseña de quién se trata, en la misma ventana y con «← Volver».

* **Cub.**: las personas que ocupaban plaza ESE día.
* **DET.** y **ADIE.**: los Determinados y los de Adiestramiento. No ocupan plaza,
  así que nunca están en «Cub.».
* **Aprob.** de un cargo: toda su gente, y cuántas plazas quedaban vacías.
* **Vac.** de un cargo no abre nada. La tarjeta Vacantes sí: los cargos con plazas
  sin cubrir.
* Las tarjetas Aprobadas, Cubiertas y Vacantes no cuentan los cargos fuera de la
  plantilla aprobada, y sus listas tampoco: la lista suma siempre lo que se pulsó.

Todo sale de las filas congeladas del cierre (`CierreCargo` y `CierreContrato`), nunca
de los datos vivos: la lista es la de aquel día aunque la persona se haya ido. La
pantalla y el Excel usan la misma descripción (`Cifra`), así que dicen lo mismo.
"""

from dataclasses import dataclass, field

from django.db.models import Count, Q

# Los tipos de contrato de las columnas DET. y ADIE. (21-12-2026). Se cuentan con el
# tipo que guardó cada trabajador en el cierre, así que valen también para los cierres
# antiguos y no cambian aunque el contrato cambie después.
TIPO_DETERMINADO = 'Determinado'
TIPO_ADIESTRAMIENTO = 'Adiestramiento'


def con_det_y_adie(consulta, ruta='contratos'):
    """Añade `det`, `adie` y `personas` (todos los contratos) a cierres o cargos."""
    campo = ruta + '__tipo_descripcion__iexact'
    return consulta.annotate(
        det=Count(ruta, filter=Q(**{campo: TIPO_DETERMINADO}), distinct=True),
        adie=Count(ruta, filter=Q(**{campo: TIPO_ADIESTRAMIENTO}), distinct=True),
        personas=Count(ruta, distinct=True))


def por_departamento(cierre):
    """`([(departamento, cargos)], cuántos están fuera de plantilla)` de una fotografía."""
    departamentos, fuera = {}, 0
    for fila in con_det_y_adie(cierre.cargos.all()):
        departamentos.setdefault(fila.departamento_descripcion or 'Sin departamento', []).append(fila)
        fuera += not fila.en_plantilla
    return sorted(departamentos.items()), fuera


@dataclass
class Cifra:
    """La lista detrás de una cifra. `columnas`: `[(rótulo, clave, tipo)]`, con tipo
    '' (texto), 'num' o 'fecha'."""
    titulo: str
    tipo: str                 # 'personas' o 'cargos'
    columnas: list
    filas: list
    nota: str = ''
    resumen: list = field(default_factory=list)   # [(rótulo, valor)], para el Excel


COLUMNAS_PERSONAS = [('Exp.', 'expediente', ''), ('Nombre', 'nombre', ''),
                     ('Departamento', 'departamento', ''), ('Cargo', 'cargo', ''),
                     ('Contrato', 'contrato', ''), ('F. alta', 'fecha_alta', 'fecha')]
# De un solo cargo: el cargo y el departamento ya van en el título.
COLUMNAS_DE_UN_CARGO = [c for c in COLUMNAS_PERSONAS if c[1] not in ('departamento', 'cargo')]
COLUMNAS_CARGOS = [('Departamento', 'departamento', ''), ('Cargo', 'cargo', ''),
                   ('Categoría', 'categoria', ''), ('Grupo', 'grupo', ''),
                   ('Aprob.', 'aprobadas', 'num'), ('Cub.', 'cubiertas', 'num'),
                   ('Vac.', 'vacantes', 'num')]

#: cifra -> (nombre, qué contratos entran). Las de personas.
DE_PERSONAS = {
    'trabajadores': ('Trabajadores', Q()),
    'cubiertas': ('Plazas cubiertas', Q(ocupa_plaza=True)),
    'determinados': ('Determinados', Q(tipo_descripcion__iexact=TIPO_DETERMINADO)),
    'adiestramiento': ('Adiestramiento', Q(tipo_descripcion__iexact=TIPO_ADIESTRAMIENTO)),
}
#: Las de cargos, solo desde las tarjetas.
DE_CARGOS = {'aprobadas': 'Plazas aprobadas', 'vacantes': 'Plazas vacantes'}


def _plural(n, uno, varios):
    return '%d %s' % (n, uno if n == 1 else varios)


def _personas(contratos):
    return [{'expediente': c.no_expediente or '—', 'nombre': c.aspirante_nombre,
             'departamento': c.departamento_descripcion or '—', 'cargo': c.ncargo_descripcion or '—',
             'contrato': c.tipo_descripcion or '—', 'fecha_alta': c.fecha_alta,
             # Solo si la persona sigue existiendo: es para abrir su histórico.
             'aspirante_id': c.aspirante_vivo_id}
            for c in contratos.order_by('departamento_descripcion', 'ncargo_descripcion',
                                        '-ocupa_plaza', 'aspirante_nombre')]


def _de_un_cargo(cierre, cifra, cargo):
    nota = ''
    if cifra == 'aprobadas':
        nombre, filtro = 'Todos los trabajadores del cargo', Q()
        nota = '%s, %s y %s.' % (
            _plural(cargo.cant_aprobada, 'plaza aprobada', 'plazas aprobadas'),
            _plural(cargo.cant_cubierta, 'cubierta', 'cubiertas'),
            _plural(cargo.vacantes, 'vacante', 'vacantes'))
        if not cargo.en_plantilla:
            nota = 'Cargo fuera de la plantilla aprobada: sus plazas no cuentan en el cierre.'
        elif cargo.contratos.filter(ocupa_plaza=False).exists():
            nota += ' Los Determinados y los de Adiestramiento no ocupan plaza.'
    else:
        nombre, filtro = DE_PERSONAS[cifra]
    filas = _personas(cargo.contratos.filter(filtro))
    return Cifra(titulo='%s · %s' % (cargo.ncargo_descripcion, nombre), tipo='personas',
                 columnas=COLUMNAS_DE_UN_CARGO, filas=filas, nota=nota,
                 resumen=[('Departamento', cargo.departamento_descripcion or '—'),
                          ('Cargo', cargo.ncargo_descripcion), ('Personas', len(filas))])


def _de_la_unidad(cierre, cifra):
    if cifra in DE_PERSONAS:
        nombre, filtro = DE_PERSONAS[cifra]
        contratos = cierre.contratos.filter(filtro)
        if cifra == 'cubiertas':
            contratos = contratos.exclude(cierre_cargo__en_plantilla=False)
        filas = _personas(contratos)
        return Cifra(titulo=nombre, tipo='personas', columnas=COLUMNAS_PERSONAS, filas=filas,
                     resumen=[('Personas', len(filas))])

    cargos = [c for c in cierre.cargos.filter(en_plantilla=True)
              if (c.vacantes if cifra == 'vacantes' else c.cant_aprobada)]
    filas = [{'departamento': c.departamento_descripcion or 'Sin departamento',
              'cargo': c.ncargo_descripcion, 'categoria': c.cat_ocupacional or '—',
              'grupo': c.grupo_escala_nivel or '—', 'aprobadas': c.cant_aprobada,
              'cubiertas': c.cant_cubierta, 'vacantes': c.vacantes} for c in cargos]
    filas.sort(key=lambda f: f['departamento'])
    clave = 'vacantes' if cifra == 'vacantes' else 'aprobadas'
    suma = sum(f[clave] for f in filas)
    nota = ''
    if cifra == 'vacantes' and suma != cierre.plazas_vacantes:
        # Un cargo con más gente que plazas resta en la tarjeta, no en las filas.
        nota = ('La tarjeta dice %d porque hay cargos con más ocupantes que plazas aprobadas.'
                % cierre.plazas_vacantes)
    return Cifra(titulo=DE_CARGOS[cifra], tipo='cargos', columnas=COLUMNAS_CARGOS, filas=filas, nota=nota,
                 resumen=[('Cargos', len(filas)), (DE_CARGOS[cifra], suma)])


def obtener(cierre, cifra, cargo_id=None):
    """La `Cifra` pedida, o None si no existe. `cargo_id`: la fila `CierreCargo`."""
    if not cargo_id:
        return _de_la_unidad(cierre, cifra) if cifra in DE_PERSONAS or cifra in DE_CARGOS else None
    if (cifra not in DE_PERSONAS and cifra != 'aprobadas') or not str(cargo_id).isdigit():
        return None
    # El cargo tiene que ser de ESTE cierre: así nadie ve por aquí otra unidad.
    cargo = cierre.cargos.filter(pk=cargo_id).first()
    return _de_un_cargo(cierre, cifra, cargo) if cargo else None
