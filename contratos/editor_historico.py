"""Motor del editor del histórico (fase 1, 24-10-2026). Solo LEE: no escribe nada.

El editor del histórico deja al Administrador corregir todo el histórico de una
persona. Este módulo es lo que garantiza que una corrección no rompe nada, y lo
hace sin tocar la base de datos:

1. `cargar(aspirante)` lee el histórico y lo ordena en eventos (Alta Inicial o
   Recontratación, Movimiento de Nómina, Baja) agrupados en ciclos de contrato.
2. `aplicar(historico, cambios)` aplica el BORRADOR del Administrador (editar,
   borrar, insertar) sobre una copia.
3. `comprobar(historico)` vuelve a encadenar los «antes» y comprueba las reglas
   de la cronología. Devuelve los errores en español.
4. `resumen(original, propuesto)` lista lo que cambia: lo que tocó el
   Administrador y lo que se ajustó solo.

El guardado (fase 2, `guardar`) y los meses cerrados (fase 3,
`cierres/correcciones.py`) se apoyan en esto.

QUÉ ES CADA COSA EN LA BASE DE DATOS
------------------------------------
* Cada evento es un `TMovimiento`. Guarda una «foto» de antes y de después con
  TEXTOS (cargo, unidad, tipo…) y no claves: así el histórico se lee igual aunque
  el nomenclador cambie después. Por eso aquí el estado es texto, y solo cuando el
  Administrador elige algo del nomenclador se guarda además su id (`ids`), que es
  lo que hace falta para actualizar el contrato vigente.
* Una recontratación se guarda como otra «Alta Inicial»: es la primera de su
  ciclo, no la de la persona.
* Una baja es un `TMovimiento` «Baja» MÁS su registro `CBaja` (causa, fecha del
  documento). Se enlazan por la fecha.
* Al causar baja, los movimientos pierden el enlace a su contrato (SET_NULL), así
  que los ciclos se reconstruyen por ORDEN: cada «Alta Inicial» abre uno y cada
  «Baja» lo cierra.
"""

import copy
import hashlib
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from django.utils import timezone

ALTA = 'ALTA'
MOV = 'MOV'
BAJA = 'BAJA'

NOMBRE_TIPO = {ALTA: 'Alta Inicial', MOV: 'Movimiento de Nómina', BAJA: 'Baja'}

#: Año mínimo de cualquier fecha (mismo corte que `contratos.cronologia`).
ANO_MINIMO = 1900

#: El estado que deja cada evento: dato -> (columna «antes», columna «después»)
#: de `TMovimiento`. Es lo que encadena un movimiento con el siguiente.
COLUMNAS_ESTADO = {
    'cargo': ('cargo_anterior', 'cargo_nuevo'),
    'departamento': ('departamento_anterior', 'departamento_nuevo'),
    'unidad': ('unidad_anterior', 'unidad_nueva'),
    'grupo_escala': ('grupo_escala_anterior', 'grupo_escala_nuevo'),
    'cat_ocupacional': ('cat_ocupacional_anterior', 'cat_ocupacional_nuevo'),
    'rol': ('rol_anterior', 'rol_nuevo'),
    'tipo_contrato': ('tipo_contrato_anterior', 'tipo_contrato_nuevo'),
    'motivo': ('motivo_anterior', 'motivo_nuevo'),
    'tipo_salario': ('tipo_salario_anterior', 'tipo_salario_nuevo'),
    'tridente': ('tridente_anterior', 'tridente_nuevo'),
    'salario': ('salario_anterior', 'salario_nuevo'),
    'otros': ('otros_anterior', 'otros_nuevo'),
}

#: Cómo se llama cada dato en el resumen.
ETIQUETAS = {
    'fecha': 'Fecha', 'fecha_solicitud': 'Fecha de solicitud', 'observaciones': 'Observaciones',
    'duracion': 'Duración', 'cargo': 'Cargo', 'departamento': 'Departamento', 'unidad': 'Unidad',
    'grupo_escala': 'Grupo escala', 'cat_ocupacional': 'Categoría', 'rol': 'Rol',
    'tipo_contrato': 'Tipo de contrato', 'motivo': 'Motivo', 'tipo_salario': 'Tipo de salario',
    'tridente': 'Tridente', 'salario': 'Salario', 'otros': 'Otros',
    'causa_baja': 'Causa de la baja', 'fecha_documento': 'Fecha del documento',
    'a_mano': 'Escrito a mano', 'unidad_fk': 'Unidad de hoy a la que corresponde',
    'fecha_alta_entidad': 'F. Alta Ininterrumpida', 'tipo': 'Tipo de evento',
    'renueva': 'Renueva el contrato',
}

SIN_DATO = '---'

#: Lo que el borrador puede cambiar en un evento.
CAMPOS_EDITABLES = {
    'fecha', 'fecha_solicitud', 'observaciones', 'duracion', 'cargo_id', 'tipo_id',
    'motivo_id', 'tipo_salario', 'tridente_id', 'salario', 'otros', 'causa_baja_id',
    'fecha_documento',
    # «Escribir a mano» (25-10-2026): plazas de antes que la plantilla de hoy no
    # reconoce y movimientos insertados. Ver `_aplicar_a_mano`.
    'a_mano', 'unidad_texto', 'departamento_texto', 'cargo_texto', 'grupo_escala',
    'cat_ocupacional', 'rol', 'unidad_id',
    # F. Alta Ininterrumpida de cada etapa (08-12-2026): va en el alta de la etapa.
    'fecha_alta_entidad',
    # «Renueva el contrato» de un movimiento de nómina (15-12-2026): de ahí cuenta el vencimiento.
    'renueva',
}

#: Texto libre del modo «a mano» -> dato del estado.
TEXTOS_A_MANO = {'unidad_texto': 'unidad', 'departamento_texto': 'departamento', 'cargo_texto': 'cargo'}
#: Datos del modo «a mano» que se eligen de una lista del nomenclador.
LISTAS_A_MANO = ('grupo_escala', 'cat_ocupacional', 'rol')


class ErrorDeBorrador(Exception):
    """El borrador pide algo imposible (un evento que no existe, un dato que no se
    puede cambiar). El mensaje va al Administrador, en español."""


def estado_vacio():
    """El estado antes de un Alta Inicial: no había nada."""
    estado = {clave: SIN_DATO for clave in COLUMNAS_ESTADO}
    estado['salario'] = Decimal('0.00')
    estado['otros'] = Decimal('0.00')
    return estado


@dataclass
class Evento:
    clave: str                      # 'mov:<pk>', 'baja:<pk>' (baja sin movimiento) o 'nuevo:<n>'
    tipo: str                       # ALTA, MOV o BAJA
    fecha: date
    estado: dict                    # lo que quedó DESPUÉS (vacío en una baja)
    antes: dict
    fecha_solicitud: date = None
    observaciones: str = ''
    duracion: int = None
    causa_baja_id: int = None       # solo bajas
    causa_baja: str = ''
    fecha_documento: date = None
    mov_pk: int = None
    baja_pk: int = None
    ids: dict = field(default_factory=dict)   # ids del nomenclador elegidos en el borrador
    a_mano: bool = False            # unidad, departamento y cargo escritos a mano
    unidad_fk_id: int = None        # unidad de HOY a la que corresponde (filtros y alcance)
    unidad_fk: str = ''
    plaza_reconocida: bool = True   # su cargo·departamento·unidad existe en la plantilla de hoy
    # F. Alta Ininterrumpida de la ETAPA (08-12-2026). Solo en su alta: la de una etapa
    # cerrada vive en su CBaja; la del contrato vigente, en el contrato.
    fecha_alta_entidad: date = None
    era_alta: bool = False          # era un alta y pasa a movimiento (alta anterior / baja quitada)
    # El movimiento renueva el contrato determinado: el vencimiento cuenta desde su
    # fecha (`TMovimiento.renueva_contrato`, 15-12-2026). Solo en movimientos.
    renueva: bool = False
    quitada: bool = False           # baja quitada: su etapa se une con la siguiente
    borrado: bool = False
    nuevo: bool = False
    editado: set = field(default_factory=set)  # datos que tocó el Administrador

    @property
    def nombre(self):
        return '%s del %s' % (NOMBRE_TIPO[self.tipo], self.fecha.strftime('%d/%m/%Y'))


@dataclass
class Historico:
    aspirante_id: int
    eventos: list                   # en orden cronológico (incluidos los borrados del borrador)
    contrato_pk: int = None         # contrato vigente, si lo hay
    version: str = ''
    anomalias: list = field(default_factory=list)  # datos viejos que no cumplen las reglas
    # Fecha de alta guardada en el contrato vigente (puede faltar: CTR-004). Al
    # guardar, el contrato toma la fecha de su Alta Inicial (18-11-2026).
    fecha_contrato: date = None
    # Si el contrato vigente no tiene Alta Inicial en el histórico (MOV-014): con qué
    # se crea el Alta cuando el Administrador pulsa «Crear el Alta Inicial».
    alta_propuesta: dict = None
    # Estado de la ficha hoy. El resumen lo compara con el que dejan los eventos: un
    # contrato sin eventos no es un «Aspirante» aunque el histórico esté vacío.
    estado_persona: str = ''

    def vivos(self):
        return [e for e in self.eventos if not e.borrado]

    def evento(self, clave):
        for e in self.eventos:
            if e.clave == clave:
                return e
        raise ErrorDeBorrador('El evento «%s» ya no existe en el histórico. Recargue el editor.' % clave)


# --------------------------------------------------------------------------
# 1. Leer
# --------------------------------------------------------------------------

def _tipo_de(movimiento):
    texto = (movimiento.tipo_movimiento or '').upper()
    if 'BAJA' in texto:
        return BAJA
    if 'ALTA' in texto or 'RECONTRAT' in texto:
        return ALTA
    return MOV


def _decimal(valor):
    if valor is None:
        return Decimal('0.00')
    try:
        return Decimal(str(valor)).quantize(Decimal('0.01'))
    except (InvalidOperation, ValueError):
        return Decimal('0.00')


def _estado_de(movimiento, lado):
    """El estado de un `TMovimiento` antes (lado 0) o después (lado 1)."""
    estado = {}
    for clave, columnas in COLUMNAS_ESTADO.items():
        valor = getattr(movimiento, columnas[lado])
        if clave in ('salario', 'otros'):
            estado[clave] = _decimal(valor)
        else:
            estado[clave] = (valor or SIN_DATO).strip() or SIN_DATO
    return estado


def clave_de_plaza(estado):
    return (estado.get('cargo'), estado.get('departamento'), estado.get('unidad'))


def plazas_de_hoy():
    """Las plazas (cargo, departamento, unidad) de la plantilla de hoy, por sus
    NOMBRES: así se sabe si el editor reconoce la plaza guardada en un evento."""
    from strorganizativa.models import CargoPlantilla
    return set(CargoPlantilla.objects.values_list(
        'ncargo__descripcion', 'departamento__descripcion', 'departamento__unidad_organizativa__descripcion'))


def cargar(aspirante):
    """El histórico de la persona, ordenado y agrupable en ciclos."""
    from django.db.models import Q

    from bolsa.models import Aspirante

    from .models import CAlta, CBaja, TMovimiento

    aspirante_id = getattr(aspirante, 'pk', aspirante)
    movimientos = list(
        TMovimiento.objects.filter(Q(aspirante_id=aspirante_id) | Q(contrato__aspirante_id=aspirante_id))
        .select_related('unidad_nueva_fk').order_by('fecha_efectiva', 'pk'))
    plazas = plazas_de_hoy()
    bajas = list(CBaja.objects.filter(aspirante_id=aspirante_id).select_related('causa_baja'))
    bajas_por_fecha = {b.fecha_baja: b for b in bajas if b.fecha_baja}
    usadas = set()

    eventos = []
    for m in movimientos:
        tipo = _tipo_de(m)
        evento = Evento(
            clave='mov:%d' % m.pk, tipo=tipo, fecha=m.fecha_efectiva,
            estado={} if tipo == BAJA else _estado_de(m, 1), antes=_estado_de(m, 0),
            fecha_solicitud=m.fecha_solicitud, observaciones=m.observaciones or '',
            # Duración (decisión del usuario, 25-10-2026): vacía en el Indeterminado,
            # como en el contrato; en los demás, 0 o más y por defecto 0 (los movimientos
            # antiguos sin ella se leen como 0).
            duracion=(m.duracion_nueva if tipo == BAJA or es_indeterminado(m.tipo_contrato_nuevo)
                      else (m.duracion_nueva or 0)),
            mov_pk=m.pk, a_mano=m.escrito_a_mano, renueva=bool(m.renueva_contrato),
            unidad_fk_id=m.unidad_nueva_fk_id,
            unidad_fk=m.unidad_nueva_fk.descripcion if m.unidad_nueva_fk_id else '')
        if tipo != BAJA:
            evento.plaza_reconocida = clave_de_plaza(evento.estado) in plazas
        if tipo == BAJA:
            baja = bajas_por_fecha.get(m.fecha_efectiva)
            if baja is not None:
                usadas.add(baja.pk)
                evento.baja_pk = baja.pk
                evento.causa_baja_id = baja.causa_baja_id
                evento.causa_baja = baja.causa_baja.descripcion if baja.causa_baja_id else ''
                evento.fecha_documento = baja.fecha_documento
        eventos.append(evento)

    anomalias = []
    # Bajas antiguas sin su movimiento: se muestran para que el histórico esté
    # completo, aunque no tengan «foto».
    for baja in bajas:
        if baja.pk in usadas or not baja.fecha_baja:
            continue
        eventos.append(Evento(
            clave='baja:%d' % baja.pk, tipo=BAJA, fecha=baja.fecha_baja, estado={},
            antes=estado_vacio(), baja_pk=baja.pk, causa_baja_id=baja.causa_baja_id,
            causa_baja=baja.causa_baja.descripcion if baja.causa_baja_id else '',
            fecha_documento=baja.fecha_documento))
        anomalias.append('La baja del %s no tiene su movimiento en el histórico.'
                         % baja.fecha_baja.strftime('%d/%m/%Y'))

    eventos.sort(key=lambda e: (e.fecha, {ALTA: 0, MOV: 1, BAJA: 2}[e.tipo]))
    contrato = CAlta.objects.filter(aspirante_id=aspirante_id).order_by('-fecha_alta').first()
    historico = Historico(aspirante_id=aspirante_id, eventos=eventos,
                          contrato_pk=contrato.pk if contrato else None,
                          fecha_contrato=contrato.fecha_alta if contrato else None,
                          estado_persona=Aspirante.objects.filter(pk=aspirante_id)
                          .values_list('estado', flat=True).first() or '')
    # La F. Alta Ininterrumpida de cada etapa (08-12-2026) se pone en su alta: la de una
    # etapa cerrada está en su CBaja; la del contrato vigente, en el contrato.
    fae_de_baja = {b.pk: b.fecha_alta_entidad for b in bajas}
    grupos = ciclos(historico)
    for numero, grupo in enumerate(grupos, start=1):
        if grupo[0].tipo != ALTA:
            continue
        if grupo[-1].tipo == BAJA:
            grupo[0].fecha_alta_entidad = fae_de_baja.get(grupo[-1].baja_pk)
        elif contrato is not None and numero == len(grupos):
            grupo[0].fecha_alta_entidad = contrato.fecha_alta_entidad
    if contrato is not None and alta_del_vigente(historico) is None:
        historico.alta_propuesta = _alta_propuesta(historico, contrato, plazas)
    # El último evento del contrato vigente sin duración guardada toma la del
    # contrato: si no, al corregirlo se le pondría 0 al contrato de hoy.
    ultimo = ultimo_del_vigente(historico)
    sin_duracion = {m.pk for m in movimientos if m.duracion_nueva is None}
    if (contrato is not None and contrato.duracion is not None and ultimo is not None
            and ultimo.mov_pk in sin_duracion):
        ultimo.duracion = contrato.duracion
    historico.anomalias = anomalias + [e for e in _errores_de_orden(historico)]
    historico.version = huella(historico)
    return historico


def alta_del_vigente(historico):
    """El Alta (o recontratación) con que empieza el contrato vigente, o None si la
    persona no tiene contrato vigente o su histórico no tiene esa Alta (MOV-014)."""
    grupos = ciclos(historico)
    if (historico.contrato_pk and grupos and grupos[-1][-1].tipo != BAJA
            and grupos[-1][0].tipo == ALTA):
        return grupos[-1][0]
    return None


def _estado_del_contrato(contrato):
    """El estado (y las claves del nomenclador) que tiene hoy el contrato vigente."""
    cargo = contrato.cargo if contrato.cargo_id else None
    ncargo = cargo.ncargo if cargo is not None and cargo.ncargo_id else None
    departamento = cargo.departamento if cargo is not None and cargo.departamento_id else None
    unidad = departamento.unidad_organizativa if departamento is not None else None
    estado = {
        'cargo': ncargo.descripcion if ncargo else SIN_DATO,
        'departamento': departamento.descripcion if departamento else SIN_DATO,
        'unidad': unidad.descripcion if unidad else SIN_DATO,
        'grupo_escala': ncargo.grupo_escala.nivel if ncargo and ncargo.grupo_escala_id else SIN_DATO,
        'cat_ocupacional': (ncargo.get_cat_ocupacional_display() or SIN_DATO) if ncargo else SIN_DATO,
        'rol': cargo.rol.tipo if cargo is not None and cargo.rol_id else SIN_DATO,
        'tipo_contrato': contrato.tipo.descripcion if contrato.tipo_id else SIN_DATO,
        'motivo': contrato.motivo.descripcion if contrato.motivo_id else SIN_DATO,
        'tipo_salario': 'Fijo' if contrato.tipo_salario == 'FIJ' else 'Dinámico',
        'tridente': str(contrato.tridente) if contrato.tridente_id else SIN_DATO,
        'salario': _decimal(contrato.salario_actual or contrato.calcular_salario_escala()),
        'otros': _decimal(contrato.importe_otros),
    }
    ids = {'cargo_id': contrato.cargo_id, 'unidad_id': unidad.pk if unidad else None,
           'tipo_id': contrato.tipo_id, 'motivo_id': contrato.motivo_id,
           'tridente_id': contrato.tridente_id, 'tipo_salario': contrato.tipo_salario}
    return estado, ids, unidad


def _alta_propuesta(historico, contrato, plazas):
    """Con qué nace el Alta Inicial que le falta al contrato vigente (MOV-014).

    * Fecha: la fecha de alta del contrato.
    * Datos: si el contrato ya tiene movimientos, el «antes» del primero (así empezó);
      si no tiene ninguno, lo que dice hoy el contrato (no ha cambiado desde el alta).
    * Si el primer movimiento cae el MISMO día que la fecha de alta, ese movimiento
      era el alta registrada como movimiento: el Alta toma sus datos de DESPUÉS, su
      fecha de solicitud y sus observaciones, y lo sustituye (`sustituye`: la pantalla
      lo marca para borrar; el Administrador puede deshacerlo). Decidido el 18-11-2026.

    El Administrador lo revisa en el editor antes de guardar.
    """
    from strorganizativa.models import UnidadOrganizativa

    grupos = ciclos(historico)
    abierto = grupos[-1] if grupos and grupos[-1][-1].tipo != BAJA else []
    primero = abierto[0] if abierto else None
    sustituye = primero if primero is not None and primero.fecha == contrato.fecha_alta else None
    if sustituye is not None:
        estado, ids = dict(sustituye.estado), dict(sustituye.ids)
        unidad = (UnidadOrganizativa.objects.filter(pk=sustituye.unidad_fk_id).first()
                  if sustituye.unidad_fk_id else None)
        duracion = sustituye.duracion
        if sustituye is abierto[-1] and not ids:
            # Será el último del contrato vigente: si es la misma plaza que la del contrato,
            # las claves del nomenclador salen de él (sin tener que deducirlas del texto).
            del_contrato, ids_contrato, _ = _estado_del_contrato(contrato)
            if clave_de_plaza(del_contrato) == clave_de_plaza(estado):
                ids = ids_contrato
    elif primero is not None:
        estado, ids = dict(primero.antes), {}
        unidad = UnidadOrganizativa.objects.filter(descripcion=estado.get('unidad')).first()
        duracion = 0
    else:
        estado, ids, unidad = _estado_del_contrato(contrato)
        duracion = contrato.duracion or 0
    return {
        'fecha': contrato.fecha_alta,
        'estado': estado,
        'ids': ids,
        'duracion': None if es_indeterminado(estado.get('tipo_contrato')) else (duracion or 0),
        'unidad_fk_id': unidad.pk if unidad else None,
        'unidad_fk': unidad.descripcion if unidad else '',
        'plaza_reconocida': clave_de_plaza(estado) in plazas,
        'sustituye': sustituye.clave if sustituye is not None else None,
        'fecha_solicitud': sustituye.fecha_solicitud if sustituye is not None else None,
        'observaciones': sustituye.observaciones if sustituye is not None else '',
    }


def huella(historico):
    """Resumen de lo leído. Si al guardar no coincide con el de la base, otro
    Administrador cambió el histórico mientras tanto."""
    partes = []
    for e in historico.eventos:
        partes.append(repr((e.clave, e.tipo, e.fecha, sorted(e.estado.items()), sorted(e.antes.items()),
                            e.fecha_solicitud, e.observaciones, e.duracion, e.causa_baja_id,
                            e.fecha_documento, e.a_mano, e.unidad_fk_id, e.fecha_alta_entidad)))
    partes.append(repr(historico.contrato_pk))
    return hashlib.sha1('\n'.join(partes).encode('utf-8')).hexdigest()


def ciclos(historico, incluir_borrados=False):
    """Los eventos agrupados por contrato: cada Alta abre un ciclo y cada Baja lo
    cierra. Un ciclo abierto al final es el contrato vigente."""
    grupos, actual = [], []
    for e in historico.eventos:
        if e.borrado and not incluir_borrados:
            continue
        if e.tipo == ALTA and actual and not e.borrado:
            grupos.append(actual)
            actual = []
        actual.append(e)
        if e.tipo == BAJA and not e.borrado:
            grupos.append(actual)
            actual = []
    if actual:
        grupos.append(actual)
    return grupos


# --------------------------------------------------------------------------
# 2. Aplicar el borrador
# --------------------------------------------------------------------------

def _fecha(valor, etiqueta):
    if valor in (None, ''):
        return None
    if isinstance(valor, date):
        return valor
    try:
        return date.fromisoformat(str(valor))
    except ValueError:
        raise ErrorDeBorrador('%s no es una fecha válida.' % etiqueta)


def _aplicar_campos(evento, campos):
    from nomencladores.models import NCausaAltaBaja, NMotivoContrato, NTipoContrato, NTridente
    from strorganizativa.models import CargoPlantilla

    desconocidos = set(campos) - CAMPOS_EDITABLES
    if desconocidos:
        raise ErrorDeBorrador('No se puede cambiar: %s.' % ', '.join(sorted(desconocidos)))
    if evento.tipo == BAJA and set(campos) - {'fecha', 'causa_baja_id', 'fecha_documento', 'observaciones'}:
        raise ErrorDeBorrador('De una baja solo se corrigen la fecha, la causa y la fecha del documento.')

    def marcar(clave, valor):
        evento.editado.add(clave)
        return valor

    if 'fecha' in campos:
        evento.fecha = marcar('fecha', _fecha(campos['fecha'], 'La fecha'))
    if 'fecha_solicitud' in campos:
        evento.fecha_solicitud = marcar('fecha_solicitud', _fecha(campos['fecha_solicitud'], 'La fecha de solicitud'))
    if 'fecha_documento' in campos:
        evento.fecha_documento = marcar('fecha_documento', _fecha(campos['fecha_documento'], 'La fecha del documento'))
    if 'observaciones' in campos:
        evento.observaciones = marcar('observaciones', (campos['observaciones'] or '').strip())
    if 'duracion' in campos:
        valor = campos['duracion']
        try:
            numero = int(valor) if valor not in (None, '') else 0
        except (TypeError, ValueError):
            raise ErrorDeBorrador('La duración tiene que ser un número entero de días.')
        if numero < 0:
            raise ErrorDeBorrador('La duración no puede ser negativa (0 o más días).')
        evento.duracion = marcar('duracion', numero)
    if 'causa_baja_id' in campos:
        causa = NCausaAltaBaja.objects.filter(pk=campos['causa_baja_id']).first()
        if causa is None:
            raise ErrorDeBorrador('La causa de baja elegida no existe.')
        evento.causa_baja_id = causa.pk
        evento.causa_baja = marcar('causa_baja', causa.descripcion)
    if 'renueva' in campos:
        if evento.tipo != MOV:
            raise ErrorDeBorrador('Solo un movimiento de nómina puede renovar el contrato.')
        evento.renueva = marcar('renueva', campos['renueva'] in (True, 1, '1', 'true', 'True', 'si', 'sí'))
    if 'fecha_alta_entidad' in campos:
        if evento.tipo != ALTA:
            raise ErrorDeBorrador('La F. Alta Ininterrumpida se pone en el alta de cada etapa.')
        evento.fecha_alta_entidad = marcar(
            'fecha_alta_entidad', _fecha(campos['fecha_alta_entidad'], 'La F. Alta Ininterrumpida'))

    estado = evento.estado
    if any(k in campos for k in ('a_mano', 'unidad_id') + tuple(TEXTOS_A_MANO) + LISTAS_A_MANO):
        _aplicar_a_mano(evento, campos, marcar)
    elif 'cargo_id' in campos and evento.a_mano:
        # Elegir una plaza de la plantilla de hoy deja de ser «a mano».
        evento.a_mano = marcar('a_mano', False)
    if 'cargo_id' in campos:
        cargo = (CargoPlantilla.objects.select_related(
            'ncargo__grupo_escala', 'departamento__unidad_organizativa', 'rol')
            .filter(pk=campos['cargo_id']).first())
        if cargo is None:
            raise ErrorDeBorrador('El cargo elegido no existe.')
        evento.ids['cargo_id'] = cargo.pk
        departamento = cargo.departamento
        unidad = departamento.unidad_organizativa if departamento else None
        evento.ids['unidad_id'] = unidad.pk if unidad else None
        nuevos = {
            'cargo': cargo.ncargo.descripcion,
            'departamento': departamento.descripcion if departamento else SIN_DATO,
            'unidad': unidad.descripcion if unidad else SIN_DATO,
            'grupo_escala': cargo.ncargo.grupo_escala.nivel if cargo.ncargo.grupo_escala_id else SIN_DATO,
            'cat_ocupacional': cargo.ncargo.get_cat_ocupacional_display() or SIN_DATO,
            'rol': cargo.rol.tipo if cargo.rol_id else SIN_DATO,
        }
        for clave, valor in nuevos.items():
            if estado.get(clave) != valor:
                estado[clave] = marcar(clave, valor)
        if evento.unidad_fk_id != evento.ids['unidad_id']:
            evento.unidad_fk_id = evento.ids['unidad_id']
            evento.unidad_fk = unidad.descripcion if unidad else ''
    if 'tipo_id' in campos:
        tipo = NTipoContrato.objects.filter(pk=campos['tipo_id']).first()
        if tipo is None:
            raise ErrorDeBorrador('El tipo de contrato elegido no existe.')
        evento.ids['tipo_id'] = tipo.pk
        estado['tipo_contrato'] = marcar('tipo_contrato', tipo.descripcion)
        if not tipo.requiere_motivo and 'motivo_id' not in campos:
            # Un tipo que no lleva motivo no conserva el del tipo anterior.
            evento.ids['motivo_id'] = None
            if estado.get('motivo') != SIN_DATO:
                estado['motivo'] = marcar('motivo', SIN_DATO)
    if 'motivo_id' in campos:
        if campos['motivo_id'] in (None, ''):
            evento.ids['motivo_id'] = None
            estado['motivo'] = marcar('motivo', SIN_DATO)
        else:
            motivo = NMotivoContrato.objects.filter(pk=campos['motivo_id']).first()
            if motivo is None:
                raise ErrorDeBorrador('El motivo elegido no existe.')
            evento.ids['motivo_id'] = motivo.pk
            estado['motivo'] = marcar('motivo', motivo.descripcion)
    if 'tipo_salario' in campos:
        codigo = campos['tipo_salario']
        if codigo not in ('FIJ', 'DIN'):
            raise ErrorDeBorrador('El tipo de salario tiene que ser Fijo o Dinámico.')
        evento.ids['tipo_salario'] = codigo
        estado['tipo_salario'] = marcar('tipo_salario', 'Fijo' if codigo == 'FIJ' else 'Dinámico')
        if codigo == 'FIJ' and 'tridente_id' not in campos:
            evento.ids['tridente_id'] = None
            if estado.get('tridente') != SIN_DATO:
                estado['tridente'] = marcar('tridente', SIN_DATO)
    if 'tridente_id' in campos:
        if campos['tridente_id'] in (None, ''):
            evento.ids['tridente_id'] = None
            estado['tridente'] = marcar('tridente', SIN_DATO)
        else:
            tridente = NTridente.objects.filter(pk=campos['tridente_id']).first()
            if tridente is None:
                raise ErrorDeBorrador('El tridente elegido no existe.')
            evento.ids['tridente_id'] = tridente.pk
            estado['tridente'] = marcar('tridente', str(tridente))
    if es_cuadro(estado) and not vacio(estado.get('tridente')) and (
            'cargo_id' in campos or 'cat_ocupacional' in campos):
        # Igual que el contrato: al pasar a un cargo de cuadro, el tridente se vacía solo.
        evento.ids['tridente_id'] = None
        estado['tridente'] = marcar('tridente', SIN_DATO)
    if evento.tipo != BAJA:
        # Igual que el contrato: el Indeterminado no lleva duración (se queda vacía);
        # los demás tipos, 0 o más, nunca vacía.
        if es_indeterminado(estado.get('tipo_contrato')):
            if evento.duracion is not None and not ('duracion' in campos and evento.duracion):
                evento.duracion = marcar('duracion', None)
            if evento.renueva:
                # El Indeterminado no vence: no hay período que renovar (15-12-2026).
                evento.renueva = marcar('renueva', False)
        elif evento.duracion is None:
            evento.duracion = marcar('duracion', 0)
    for clave in ('salario', 'otros'):
        if clave in campos:
            try:
                valor = Decimal(str(campos[clave])).quantize(Decimal('0.01'))
            except (InvalidOperation, ValueError):
                raise ErrorDeBorrador('%s tiene que ser una cifra.' % ETIQUETAS[clave])
            if valor < 0:
                raise ErrorDeBorrador('%s no puede ser negativo.' % ETIQUETAS[clave])
            estado[clave] = marcar(clave, valor)


def vacio(valor):
    return valor in (None, '', SIN_DATO)


def es_cuadro(estado):
    """Cuadro Directivo o Ejecutivo (CDI/CEJ), por el texto de la categoría que
    guarda el evento (`get_cat_ocupacional_display`)."""
    return 'CUADRO' in (estado.get('cat_ocupacional') or '').upper()


def es_indeterminado(tipo_contrato):
    """Mismo criterio que el formulario del contrato: el Indeterminado no lleva duración."""
    return 'INDETERMINADO' in (tipo_contrato or '').upper()


def _aplicar_a_mano(evento, campos, marcar):
    """«Escribir a mano»: unidad, departamento y cargo con su nombre de entonces;
    grupo, categoría y rol de las listas del nomenclador; y la unidad de HOY a la
    que corresponde, que es lo que usan los filtros y el alcance del Moderador."""
    from nomencladores.models import NCargo, NGrupoEscala, NRol
    from strorganizativa.models import UnidadOrganizativa

    estado = evento.estado
    if 'a_mano' in campos:
        valor = campos['a_mano'] in (True, 'true', '1', 1)
        if valor != evento.a_mano:
            evento.a_mano = marcar('a_mano', valor)
    if not evento.a_mano and any(k in campos for k in tuple(TEXTOS_A_MANO) + LISTAS_A_MANO):
        raise ErrorDeBorrador('Para escribir la plaza a mano, marque antes «Escribir a mano» en el %s.'
                              % evento.nombre.lower())
    for clave_campo, dato in TEXTOS_A_MANO.items():
        if clave_campo in campos:
            valor = ' '.join(str(campos[clave_campo] or '').split())[:255] or SIN_DATO
            if estado.get(dato) != valor:
                estado[dato] = marcar(dato, valor)
    if any(k in campos for k in LISTAS_A_MANO):
        listas = {
            'grupo_escala': set(NGrupoEscala.objects.values_list('nivel', flat=True)),
            'cat_ocupacional': {etiqueta for _, etiqueta in NCargo._meta.get_field('cat_ocupacional').choices},
            'rol': set(NRol.objects.values_list('tipo', flat=True)),
        }
        for dato, validos in listas.items():
            if dato not in campos:
                continue
            valor = (campos[dato] or '').strip() or SIN_DATO
            if valor != SIN_DATO and valor not in validos:
                raise ErrorDeBorrador('%s «%s» no está en el nomenclador.' % (ETIQUETAS[dato], valor))
            if estado.get(dato) != valor:
                estado[dato] = marcar(dato, valor)
    if 'unidad_id' in campos:
        valor = campos['unidad_id']
        unidad = UnidadOrganizativa.objects.filter(pk=valor).first() if str(valor or '').isdigit() else None
        if valor not in (None, '') and unidad is None:
            raise ErrorDeBorrador('La unidad de hoy elegida no existe.')
        nuevo_id = unidad.pk if unidad else None
        if evento.unidad_fk_id != nuevo_id:
            evento.unidad_fk_id = nuevo_id
            evento.unidad_fk = marcar('unidad_fk', unidad.descripcion if unidad else '')


def aplicar(historico, cambios):
    """Copia del histórico con el borrador aplicado. `cambios` es una lista de:

    * `{'op': 'editar', 'evento': clave, 'campos': {...}}`
    * `{'op': 'borrar', 'evento': clave}`
    * `{'op': 'insertar', 'tras': clave, 'campos': {'fecha': ..., ...}}` — un
      Movimiento de Nómina nuevo detrás de ese evento, que parte de lo que había.
    * `{'op': 'insertar', 'tipo': 'ALTA', 'campos': {'fecha': ..., ...}}` — el Alta
      Inicial que le falta al contrato vigente (MOV-014), con `alta_propuesta`.
    * `{'op': 'fecha_contrato'}` — solo pasar al contrato la fecha de su Alta Inicial
      (CTR-004). No cambia ningún evento: lo hace `guardar` y lo enseña `resumen`.

    No comprueba las reglas: eso lo hace `comprobar()`, para poder enseñarlas todas
    juntas.
    """
    propuesto = copy.deepcopy(historico)
    nuevos = 0
    # «Renueva el contrato» se aplica al FINAL (15-12-2026): un alta que pasa a
    # movimiento (alta anterior, baja quitada) solo es movimiento tras su operación.
    renovaciones = []
    for cambio in cambios:
        op = cambio.get('op')
        if op == 'fecha_contrato':
            continue
        if op == 'insertar' and cambio.get('tipo') == ALTA:
            propuesta = propuesto.alta_propuesta
            if not propuesta:
                raise ErrorDeBorrador('El contrato vigente ya tiene su Alta Inicial: no se puede crear otra.')
            if any(e.nuevo and e.tipo == ALTA for e in propuesto.eventos):
                raise ErrorDeBorrador('El Alta Inicial se añadió dos veces al borrador: pulse «Descartar '
                                      'todo» y créela una sola vez.')
            nuevos += 1
            campos = dict(cambio.get('campos') or {})
            if not campos.get('fecha'):
                raise ErrorDeBorrador('Indique la fecha del Alta Inicial.')
            evento = Evento(clave='nuevo:%d' % nuevos, tipo=ALTA, duracion=propuesta['duracion'],
                            fecha=_fecha(campos.pop('fecha'), 'La fecha'),
                            estado=dict(propuesta['estado']), antes=estado_vacio(), nuevo=True,
                            fecha_solicitud=propuesta['fecha_solicitud'],
                            observaciones=propuesta['observaciones'])
            evento.ids = dict(propuesta['ids'])
            evento.unidad_fk_id, evento.unidad_fk = propuesta['unidad_fk_id'], propuesta['unidad_fk']
            evento.plaza_reconocida = propuesta['plaza_reconocida']
            _aplicar_campos(evento, campos)
            propuesto.eventos.append(evento)
            continue
        if op == 'editar':
            evento = propuesto.evento(cambio.get('evento'))
            if evento.borrado:
                raise ErrorDeBorrador('No se puede corregir %s: está marcado para borrar.' % evento.nombre)
            campos = dict(cambio.get('campos') or {})
            if 'renueva' in campos:
                renovaciones.append((evento.clave, {'renueva': campos.pop('renueva')}))
            _aplicar_campos(evento, campos)
        elif op == 'borrar':
            propuesto.evento(cambio.get('evento')).borrado = True
        elif op == 'insertar':
            anterior = propuesto.evento(cambio.get('tras'))
            if anterior.tipo == BAJA:
                raise ErrorDeBorrador('Después de una baja solo puede venir una recontratación, '
                                      'no un movimiento de nómina.')
            nuevos += 1
            campos = dict(cambio.get('campos') or {})
            if not campos.get('fecha'):
                raise ErrorDeBorrador('Indique la fecha del movimiento que va a insertar.')
            evento = Evento(clave='nuevo:%d' % nuevos, tipo=MOV, duracion=0,
                            fecha=_fecha(campos.pop('fecha'), 'La fecha'),
                            estado=dict(anterior.estado), antes=dict(anterior.estado), nuevo=True)
            evento.ids = dict(anterior.ids)
            evento.unidad_fk_id, evento.unidad_fk = anterior.unidad_fk_id, anterior.unidad_fk
            evento.plaza_reconocida = anterior.plaza_reconocida
            _aplicar_campos(evento, campos)
            propuesto.eventos.insert(propuesto.eventos.index(anterior) + 1, evento)
        elif op == 'etapa':
            nuevos += 1
            _etapa_nueva(propuesto, 'nuevo:%d' % nuevos, cambio)
        elif op == 'alta_anterior':
            nuevos += 1
            _alta_anterior(propuesto, 'nuevo:%d' % nuevos, cambio)
        elif op == 'quitar_baja':
            _quitar_baja(propuesto, cambio.get('evento'))
        else:
            raise ErrorDeBorrador('Operación desconocida: %s.' % op)
    for clave, campos in renovaciones:
        _aplicar_campos(propuesto.evento(clave), campos)
    propuesto.eventos.sort(key=lambda e: (e.fecha, {ALTA: 0, MOV: 1, BAJA: 2}[e.tipo]))
    return propuesto


# --------------------------------------------------------------------------
# 2.b Etapas antiguas, altas anteriores y bajas quitadas (08-12-2026)
# --------------------------------------------------------------------------
# Decisiones del usuario: el editor añade etapas que ya TERMINARON (con su baja;
# la vigente se contrata como siempre), un alta anterior al alta que se cargó (la que
# había pasa a movimiento de nómina) y quita una baja que no debió existir solo si
# detrás hay una recontratación: las dos etapas se unen.

def _orden(e):
    return (e.fecha, {ALTA: 0, MOV: 1, BAJA: 2}[e.tipo])


def _etapa_nueva(propuesto, clave, cambio):
    """Una etapa ya terminada: su alta (`clave`) y su baja (`clave:baja`). Los datos
    obligatorios los comprueba `_errores_de_etapas`."""
    campos = dict(cambio.get('campos') or {})
    de_la_baja = dict(cambio.get('baja') or {})
    fecha_alta = _fecha(campos.pop('fecha', None), 'La fecha de alta de la etapa')
    fecha_baja = _fecha(de_la_baja.pop('fecha', None), 'La fecha de baja de la etapa')
    if not fecha_alta or not fecha_baja:
        raise ErrorDeBorrador('Indique la fecha de alta y la de baja de la etapa antigua.')
    alta = Evento(clave=clave, tipo=ALTA, fecha=fecha_alta, estado=estado_vacio(), antes=estado_vacio(),
                  duracion=0, nuevo=True, plaza_reconocida=False)
    _aplicar_campos(alta, campos)
    baja = Evento(clave=clave + ':baja', tipo=BAJA, fecha=fecha_baja, estado={}, antes=estado_vacio(),
                  nuevo=True)
    _aplicar_campos(baja, de_la_baja)
    propuesto.eventos.extend([alta, baja])


def _alta_anterior(propuesto, clave, cambio):
    """Un alta anterior al alta de una etapa (caso Ana: entró en 2010 y se cargó con el
    alta de 2022). Parte de los datos del alta que había, que pasa a movimiento."""
    vieja = propuesto.evento(cambio.get('evento'))
    if vieja.tipo != ALTA or vieja.borrado or vieja.nuevo:
        raise ErrorDeBorrador('El alta anterior se pone delante de un Alta Inicial o de una recontratación.')
    if any(e.nuevo and e.tipo == ALTA and getattr(e, 'sustituye_a', None) == vieja.clave
           for e in propuesto.eventos):
        raise ErrorDeBorrador('%s ya tiene un alta anterior en el borrador.' % vieja.nombre)
    campos = dict(cambio.get('campos') or {})
    fecha = _fecha(campos.pop('fecha', None), 'La fecha del alta anterior')
    if not fecha:
        raise ErrorDeBorrador('Indique la fecha del alta anterior.')
    if fecha >= vieja.fecha:
        raise ErrorDeBorrador('El alta anterior tiene que ser antes del %s.' % vieja.fecha.strftime('%d/%m/%Y'))
    nueva = Evento(clave=clave, tipo=ALTA, fecha=fecha, estado=dict(vieja.estado), antes=estado_vacio(),
                   duracion=vieja.duracion, nuevo=True, a_mano=vieja.a_mano, unidad_fk_id=vieja.unidad_fk_id,
                   unidad_fk=vieja.unidad_fk, plaza_reconocida=vieja.plaza_reconocida,
                   fecha_alta_entidad=vieja.fecha_alta_entidad)
    nueva.ids = dict(vieja.ids)
    nueva.sustituye_a = vieja.clave
    _aplicar_campos(nueva, campos)
    # El alta que había pasa a movimiento de nómina, y la F. Alta Ininterrumpida de la
    # etapa, al alta nueva.
    vieja.tipo = MOV
    vieja.era_alta = True
    vieja.editado.add('tipo')
    vieja.fecha_alta_entidad = None
    _renueva_donde_empezaba(vieja)
    propuesto.eventos.append(nueva)


def _quitar_baja(propuesto, clave):
    """Quita una baja que no debió existir: la recontratación que viene detrás pasa a
    movimiento de nómina y las dos etapas se unen. La etapa unida conserva la F. Alta
    Ininterrumpida de la primera: si la baja no existió, la persona nunca paró."""
    baja = propuesto.evento(clave)
    if baja.tipo != BAJA or baja.borrado:
        raise ErrorDeBorrador('Solo se puede quitar una baja.')
    vivos = sorted((e for e in propuesto.eventos if not e.borrado), key=_orden)
    detras = vivos[vivos.index(baja) + 1:] if baja in vivos else []
    siguiente = detras[0] if detras else None
    if siguiente is None or siguiente.tipo != ALTA:
        raise ErrorDeBorrador('Solo se quita una baja si después hay una recontratación: así las dos '
                              'etapas se unen. Una baja que cierra el último contrato no se quita aquí.')
    # La etapa unida empieza en la primera. Su F. Alta Ininterrumpida es la más antigua
    # de las dos (la primera etapa, o su alta si no la tenía guardada): si la baja no
    # existió, el tiempo de la primera etapa sigue contando.
    anteriores = vivos[:vivos.index(baja)]
    primera = next((e for e in reversed(anteriores) if e.tipo == ALTA), None)
    if primera is not None:
        candidatas = [f for f in (primera.fecha_alta_entidad or primera.fecha,
                                  siguiente.fecha_alta_entidad) if f]
        unida = min(candidatas) if candidatas else None
        if unida != primera.fecha_alta_entidad:
            primera.fecha_alta_entidad = unida
            primera.editado.add('fecha_alta_entidad')
    baja.borrado = True
    baja.quitada = True
    siguiente.tipo = MOV
    siguiente.era_alta = True
    siguiente.editado.add('tipo')
    siguiente.fecha_alta_entidad = None
    _renueva_donde_empezaba(siguiente)


def _renueva_donde_empezaba(evento):
    """Un alta que pasa a movimiento era donde empezaba aquel contrato: si es
    determinado, ese movimiento renueva (los días cuentan desde él, 15-12-2026)."""
    renueva = bool(evento.duracion) and not es_indeterminado(evento.estado.get('tipo_contrato'))
    if renueva != evento.renueva:
        evento.renueva = renueva
        evento.editado.add('renueva')


# --------------------------------------------------------------------------
# 3. Comprobar y encadenar
# --------------------------------------------------------------------------

def _tocado(evento):
    """El Administrador lo insertó o le cambió la fecha en este borrador."""
    return evento.nuevo or 'fecha' in evento.editado


def mismo_dia(historico):
    """Eventos antiguos que caen el mismo día (18-11-2026). No impiden guardar: se avisan
    con dos arreglos rápidos que decide el Administrador.

    * `duplicado`: el segundo es un movimiento que deja exactamente lo mismo que el
      primero (mismos datos y misma duración): se puede quitar sin perder nada.
    * `siguiente`: el día siguiente, si está libre (y no pasa del tope de fechas), para
      pasar allí el segundo.
    """
    from datetime import timedelta

    from .cronologia import fecha_maxima

    vivos = historico.vivos()
    fechas = {e.fecha for e in vivos}
    tope = fecha_maxima()
    avisos = []
    for anterior, e in zip(vivos, vivos[1:]):
        if e.fecha != anterior.fecha or _tocado(e) or _tocado(anterior):
            continue
        siguiente = e.fecha + timedelta(days=1)
        avisos.append({
            'texto': '%s y %s caen el mismo día.' % (anterior.nombre, e.nombre),
            'primero': anterior.clave,
            'segundo': e.clave,
            'duplicado': (e.tipo == MOV and e.estado == anterior.estado
                          and e.duracion == anterior.duracion),
            'siguiente': siguiente.isoformat() if siguiente not in fechas and siguiente <= tope else None,
        })
    return avisos


def _errores_de_orden(historico):
    """Las reglas de la cronología sobre los eventos vivos (sin encadenar).

    «Nunca dos eventos el mismo día» (23-10-2026) solo bloquea si el Administrador
    insertó uno de los dos o le cambió la fecha: los datos antiguos que ya caían el
    mismo día se avisan aparte (`mismo_dia`) y no impiden guardar (18-11-2026).
    """
    errores = []
    from .cronologia import DIAS_FUTUROS, fecha_maxima
    tope = fecha_maxima()
    vivos = historico.vivos()
    anterior = None
    for e in vivos:
        if e.fecha.year < ANO_MINIMO:
            errores.append('%s: el año debe ser %d o posterior.' % (e.nombre, ANO_MINIMO))
        if e.fecha > tope:
            errores.append('%s: no puede ser más de %d días posterior a hoy.' % (e.nombre, DIAS_FUTUROS))
        if anterior is not None:
            if e.fecha == anterior.fecha and (_tocado(e) or _tocado(anterior)):
                errores.append('%s y %s caen el mismo día: cada evento tiene que ser '
                               'posterior al anterior.' % (anterior.nombre, e.nombre))
            if anterior.tipo == BAJA and e.tipo != ALTA:
                errores.append('%s va después de una baja: tras una baja solo puede venir una '
                               'recontratación.' % e.nombre)
            if anterior.tipo != BAJA and e.tipo == ALTA:
                errores.append('%s: para recontratar, antes tiene que haber una baja.' % e.nombre)
        elif e.tipo != ALTA:
            errores.append('El histórico tiene que empezar por el Alta Inicial; empieza por %s.' % e.nombre)
        anterior = e
    return errores


def _errores_de_borrado(historico):
    """Un Alta solo se borra si es lo único que queda de su contrato. Una baja no se
    borra: se corrige (fecha, causa, documento)."""
    errores = []
    for grupo in ciclos(historico, incluir_borrados=True):
        alta = grupo[0] if grupo and grupo[0].tipo == ALTA else None
        if alta is not None and alta.borrado and any(not e.borrado for e in grupo[1:]):
            errores.append('El %s no se puede borrar mientras su contrato tenga otros eventos: '
                           'borre antes los demás.' % alta.nombre.replace('Alta Inicial', 'alta'))
        for e in grupo:
            if e.tipo == BAJA and e.borrado and not e.quitada:
                errores.append('La %s no se puede borrar: corrija su fecha o su causa. Si nunca '
                               'debió causar baja, consulte con el desarrollador.' % e.nombre.lower())
    return errores


def encadenar(historico):
    """Rehace los «antes»: el de cada evento es el estado que dejó el anterior de su
    ciclo (y el vacío para un Alta). Devuelve los eventos cuyo «antes» cambió."""
    ajustados = []
    previo = None
    for e in historico.vivos():
        if e.tipo == ALTA:
            nuevo_antes = estado_vacio()
        elif previo is not None:
            nuevo_antes = dict(previo.estado) if previo.tipo != BAJA else estado_vacio()
        else:
            nuevo_antes = dict(e.antes)
        if nuevo_antes != e.antes:
            ajustados.append(e)
            e.antes = nuevo_antes
        previo = e
    return ajustados


def _errores_de_tipo(historico):
    """Todo Alta y Movimiento tiene un tipo de contrato del nomenclador (25-10-2026).
    Antes el editor ofrecía «Sin tipo» como si fuera uno más y dejaba guardar así."""
    from nomencladores.models import NTipoContrato

    from nomencladores.models import NMotivoContrato

    tipos = {t.descripcion: t for t in NTipoContrato.objects.all()}
    motivos = set(NMotivoContrato.objects.values_list('tipo_contrato__descripcion', 'descripcion'))
    errores = []
    for e in historico.vivos():
        if e.tipo == BAJA:
            continue
        tipo = (e.estado.get('tipo_contrato') or SIN_DATO).strip()
        if tipo == SIN_DATO:
            errores.append('%s: falta el tipo de contrato. Elíjalo en el evento.' % e.nombre)
        elif tipo not in tipos:
            errores.append('%s: el tipo de contrato «%s» ya no existe en el nomenclador. Elija otro.'
                           % (e.nombre, tipo))
        elif tipos[tipo].requiere_motivo:
            # Mismo criterio para el motivo cuando el tipo lo pide (25-10-2026).
            motivo = (e.estado.get('motivo') or SIN_DATO).strip()
            if motivo == SIN_DATO:
                errores.append('%s: el tipo «%s» pide motivo y no lo tiene. Elíjalo en el evento.'
                               % (e.nombre, tipo))
            elif (tipo, motivo) not in motivos:
                errores.append('%s: el motivo «%s» no existe para el tipo «%s». Elija otro.'
                               % (e.nombre, motivo, tipo))
    return errores


def ultimo_del_vigente(historico):
    """El último evento vivo del contrato vigente (None si la persona está de baja)."""
    grupos = ciclos(historico)
    if grupos and grupos[-1][-1].tipo != BAJA:
        return grupos[-1][-1]
    return None


def _errores_de_reglas(historico):
    """Las reglas del formulario del contrato, en los eventos que se tocan (25-10-2026).

    Solo en los corregidos o insertados: un evento antiguo que nadie toca se guarda
    como estaba, aunque entonces se registrara sin alguna de estas reglas.

    * Tridente: obligatorio con salario Dinámico en un cargo que no es cuadro; un
      cuadro o un salario Fijo no lo llevan.
    * Duración: vacía en el Indeterminado; en los demás, 0 o más (por defecto 0).
    * Plazas libres: solo en el último evento del contrato vigente (es el que manda
      en el contrato de hoy) y solo si cambia de cargo.
    * «Escribir a mano»: solo si la plantilla de hoy no reconoce la plaza o en un
      movimiento insertado, nunca en el último del contrato vigente, y siempre con
      la unidad de hoy a la que corresponde.
    """
    from nomencladores.models import NTipoContrato
    from strorganizativa.models import CargoPlantilla

    from .models import CAlta

    errores = []
    ultimo = ultimo_del_vigente(historico)
    tipos = {t.descripcion: t for t in NTipoContrato.objects.all()}
    for e in historico.vivos():
        if e.tipo == BAJA or not (e.nuevo or e.editado):
            continue
        s = e.estado
        if e.a_mano:
            if ultimo is not None and e.clave == ultimo.clave:
                errores.append('%s: es el último del contrato vigente y manda en el contrato de hoy; elija '
                               'la plaza en las listas (no se puede escribir a mano).' % e.nombre)
            elif 'a_mano' in e.editado and not e.nuevo and e.plaza_reconocida:
                errores.append('%s: su plaza existe en la plantilla de hoy; elíjala en las listas en vez '
                               'de escribirla a mano.' % e.nombre)
            faltan = [ETIQUETAS[d].lower() for d in ('unidad', 'departamento', 'cargo') if vacio(s.get(d))]
            if faltan:
                errores.append('%s: escriba %s.' % (e.nombre, ', '.join(faltan)))
            if not e.unidad_fk_id:
                errores.append('%s: elija a qué unidad de hoy corresponde (la usan los filtros y el '
                               'alcance del Moderador).' % e.nombre)
        elif 'a_mano' in e.editado and 'cargo_id' not in e.ids:
            errores.append('%s: elija el cargo en las listas o deje marcado «Escribir a mano».' % e.nombre)

        cuadro = es_cuadro(s)
        if s.get('tipo_salario') == 'Dinámico' and not cuadro and vacio(s.get('tridente')):
            errores.append('%s: falta el tridente (es obligatorio con salario Dinámico en un cargo que no '
                           'es cuadro).' % e.nombre)
        elif (cuadro or s.get('tipo_salario') == 'Fijo') and not vacio(s.get('tridente')):
            errores.append('%s: %s no lleva tridente.' % (e.nombre, 'un cuadro' if cuadro else 'el salario Fijo'))

        # Duración: el Indeterminado no la lleva (vacía, como en el contrato); los
        # demás, 0 o más (decisión del usuario, 25-10-2026).
        tipo = (s.get('tipo_contrato') or '').strip()
        if tipo in tipos and es_indeterminado(tipo) and e.duracion:
            errores.append('%s: el contrato Indeterminado no lleva duración.' % e.nombre)

        if (ultimo is not None and e.clave == ultimo.clave and e.ids.get('cargo_id')
                and tipo in tipos and tipos[tipo].ocupa_plaza):
            contrato = CAlta.objects.filter(pk=historico.contrato_pk).values('cargo_id').first()
            if contrato is None or contrato['cargo_id'] != e.ids['cargo_id']:
                cargo = CargoPlantilla.objects.filter(pk=e.ids['cargo_id']).first()
                if cargo is not None and not cargo.en_plantilla:
                    errores.append('%s: el cargo «%s» está fuera de la plantilla aprobada y no admite '
                                   'contratos que ocupen plaza.' % (e.nombre, cargo))
                elif cargo is not None and cargo.cant_cubierta_real >= cargo.cant_aprobada:
                    errores.append('%s: el cargo «%s» no tiene plazas disponibles (%s/%s).'
                                   % (e.nombre, cargo, cargo.cant_cubierta_real, cargo.cant_aprobada))
    return errores


def _errores_de_etapas(historico):
    """Etapas antiguas, altas anteriores y F. Alta Ininterrumpida (08-12-2026).

    * La F. Alta Ininterrumpida de una etapa no puede ser posterior a su alta, ni más
      de 30 días posterior a hoy. Solo se mira en las altas que se tocan: un dato
      antiguo que nadie toca se guarda como estaba.
    * Una etapa antigua lleva lo básico (decisión del usuario): cargo y unidad (a mano
      si ya no existen), tipo de contrato, causa de la baja y su F. Alta Ininterrumpida.
    """
    from .cronologia import fecha_maxima

    tope = fecha_maxima()
    errores = []
    for grupo in ciclos(historico):
        alta = grupo[0] if grupo[0].tipo == ALTA else None
        if alta is None:
            continue
        tocada = alta.nuevo or alta.editado & {'fecha', 'fecha_alta_entidad'}
        fae = alta.fecha_alta_entidad
        if tocada and fae and fae > alta.fecha:
            errores.append('%s: la F. Alta Ininterrumpida (%s) no puede ser posterior al alta.'
                           % (alta.nombre, fae.strftime('%d/%m/%Y')))
        if fae and fae > tope and 'fecha_alta_entidad' in alta.editado:
            errores.append('%s: la F. Alta Ininterrumpida no puede ser posterior a hoy.' % alta.nombre)
        baja = grupo[-1] if grupo[-1].tipo == BAJA else None
        if alta.nuevo and baja is not None and baja.nuevo:
            if not fae:
                errores.append('%s: indique la F. Alta Ininterrumpida de la etapa (desde cuándo trabajaba '
                               'sin interrupción en la Unión Eléctrica).' % alta.nombre)
            if not alta.a_mano and 'cargo_id' not in alta.ids and vacio(alta.estado.get('cargo')):
                errores.append('%s: elija el cargo en las listas o, si ya no existe, márquelo «Escribir a '
                               'mano».' % alta.nombre)
            if not baja.causa_baja_id:
                errores.append('%s: elija la causa de la baja.' % baja.nombre)
    return errores


def comprobar(historico):
    """Errores del histórico propuesto (lista vacía si todo está bien)."""
    return (_errores_de_borrado(historico) + _errores_de_orden(historico) + _errores_de_tipo(historico)
            + _errores_de_reglas(historico) + _errores_de_etapas(historico))


# --------------------------------------------------------------------------
# 4. Resumen de cambios
# --------------------------------------------------------------------------

def _texto(valor):
    if valor is None or valor == '':
        return SIN_DATO
    if isinstance(valor, date):
        return valor.strftime('%d/%m/%Y')
    if isinstance(valor, bool):
        return 'Sí' if valor else 'No'
    if isinstance(valor, Decimal):
        return '{:,.2f}'.format(valor).replace(',', ' ').replace('.', ',')
    return str(valor)


def estado_final(historico):
    """Cómo queda la persona: 'ACTIVO' (último ciclo abierto), 'BAJA' (todos
    cerrados) o 'ASPIRANTE' (sin ningún evento)."""
    vivos = historico.vivos()
    if not vivos:
        return 'ASPIRANTE'
    return 'BAJA' if vivos[-1].tipo == BAJA else 'ACTIVO'


def resumen(original, propuesto):
    """Lo que cambia, para la ventana «Revisar los cambios»:

    * `cambios`: `[(evento, dato, antes, después)]` de lo que tocó el Administrador,
      incluidos los eventos nuevos y los borrados.
    * `ajustes`: los «antes» que se rehicieron solos al encadenar.
    * `estado_persona`: `(antes, después)` si la ficha cambia de estado.
    * `ultimo`: el estado que deja el último evento vivo (lo que pasará al
      contrato vigente si se corrigió).

    `preparar` y `guardar` añaden `meses`: los cierres ya declarados que cambian
    (ver `cierres/correcciones.py`).
    """
    originales = {e.clave: e for e in original.eventos}
    cambios = []
    for e in propuesto.eventos:
        if e.nuevo:
            if e.tipo == BAJA:
                cambios.append((e.nombre, 'Nueva baja', SIN_DATO, 'Causa: %s' % (e.causa_baja or SIN_DATO)))
            else:
                cambios.append((e.nombre, 'Nueva alta' if e.tipo == ALTA else 'Nuevo movimiento', SIN_DATO,
                                '%s · %s' % (e.estado.get('cargo', SIN_DATO), _texto(e.estado.get('salario')))))
                if e.tipo == ALTA and e.fecha_alta_entidad:
                    cambios.append((e.nombre, ETIQUETAS['fecha_alta_entidad'], SIN_DATO,
                                    _texto(e.fecha_alta_entidad)))
            continue
        if e.borrado:
            if e.quitada:
                cambios.append((originales[e.clave].nombre, 'Baja quitada', 'existía',
                                'las dos etapas se unen'))
            else:
                cambios.append((originales[e.clave].nombre, 'Borrado', 'existía', 'se borra'))
            continue
        antes_ev = originales.get(e.clave)
        if antes_ev is None:
            continue
        for dato in sorted(e.editado):
            if dato == 'fecha':
                viejo, nuevo = antes_ev.fecha, e.fecha
            elif dato == 'tipo':
                viejo, nuevo = NOMBRE_TIPO[antes_ev.tipo], NOMBRE_TIPO[e.tipo]
            elif dato in COLUMNAS_ESTADO:
                viejo, nuevo = antes_ev.estado.get(dato), e.estado.get(dato)
            elif dato == 'causa_baja':
                viejo, nuevo = antes_ev.causa_baja, e.causa_baja
            else:
                viejo, nuevo = getattr(antes_ev, dato), getattr(e, dato)
            if viejo != nuevo:
                cambios.append((antes_ev.nombre, ETIQUETAS.get(dato, dato), _texto(viejo), _texto(nuevo)))

    # La fecha de alta del contrato es la de su Alta Inicial (18-11-2026): si no coinciden
    # (o el contrato no la tiene, CTR-004), al guardar el contrato toma la del Alta.
    alta = alta_del_vigente(propuesto)
    if alta is not None and alta.fecha != propuesto.fecha_contrato:
        cambios.append(('Contrato vigente', 'Fecha de alta',
                        _texto(propuesto.fecha_contrato), _texto(alta.fecha)))

    ajustes = []
    for e in propuesto.vivos():
        antes_ev = originales.get(e.clave)
        if antes_ev is None or e.tipo == ALTA:
            continue
        diferencias = [ETIQUETAS[d] for d in COLUMNAS_ESTADO if antes_ev.antes.get(d) != e.antes.get(d)]
        if diferencias:
            ajustes.append('%s: su «antes» se ajusta (%s).' % (e.nombre, ', '.join(diferencias).lower()))

    antes_persona = original.estado_persona or estado_final(original)
    despues_persona = estado_final(propuesto)
    vivos = propuesto.vivos()
    return {
        'cambios': cambios,
        'ajustes': ajustes,
        'estado_persona': (antes_persona, despues_persona) if antes_persona != despues_persona else None,
        'ultimo': vivos[-1] if vivos else None,
    }


def preparar(aspirante, cambios):
    """Todo de una vez: lee, aplica el borrador, encadena y comprueba.
    Devuelve `(original, propuesto, errores, resumen)`."""
    original = cargar(aspirante)
    propuesto = aplicar(original, cambios)
    encadenar(propuesto)
    errores = comprobar(propuesto)
    res = resumen(original, propuesto)
    if not errores:
        from cierres.correcciones import cierres_afectados, describir
        res['meses'] = describir(cierres_afectados(original, propuesto))
    return original, propuesto, errores, res


# --------------------------------------------------------------------------
# 5. Guardar (fase 2): todo o nada
# --------------------------------------------------------------------------

def _texto_de(estado, clave):
    """Valor de una columna de texto de TMovimiento (nunca vacío)."""
    valor = estado.get(clave)
    return SIN_DATO if valor in (None, '') else valor


def _volcar_estado(movimiento, antes, despues):
    """Escribe el «antes» y, si se da, el «después» en las columnas del movimiento."""
    for clave, (col_antes, col_despues) in COLUMNAS_ESTADO.items():
        if clave in ('salario', 'otros'):
            setattr(movimiento, col_antes, antes.get(clave, Decimal('0.00')))
            if despues:
                setattr(movimiento, col_despues, despues.get(clave, Decimal('0.00')))
        else:
            setattr(movimiento, col_antes, _texto_de(antes, clave))
            if despues:
                setattr(movimiento, col_despues, _texto_de(despues, clave))


def _ids_para_el_contrato(evento):
    """Las claves del nomenclador que necesita el contrato vigente para quedar como
    el último evento. Las elegidas en el borrador se usan tal cual; las demás se
    deducen del texto guardado en el histórico, que tiene que ser inequívoco."""
    from nomencladores.models import NMotivoContrato, NTipoContrato, NTridente
    from strorganizativa.models import CargoPlantilla

    ids, estado = dict(evento.ids), evento.estado
    if 'cargo_id' not in ids:
        cargos = list(CargoPlantilla.objects.filter(
            ncargo__descripcion=estado.get('cargo'), departamento__descripcion=estado.get('departamento'),
            departamento__unidad_organizativa__descripcion=estado.get('unidad'),
        ).values_list('pk', flat=True)[:2])
        if len(cargos) != 1:
            raise ErrorDeBorrador(
                'No se puede saber qué cargo de la plantilla es «%s» (%s, %s): elija el cargo en '
                'el %s para que el contrato vigente quede bien.'
                % (estado.get('cargo'), estado.get('departamento'), estado.get('unidad'),
                   evento.nombre.lower()))
        ids['cargo_id'] = cargos[0]
    if 'tipo_id' not in ids:
        tipos = list(NTipoContrato.objects.filter(
            descripcion=estado.get('tipo_contrato')).values_list('pk', flat=True)[:2])
        if len(tipos) != 1:
            raise ErrorDeBorrador('Elija el tipo de contrato en el %s: «%s» no está en el nomenclador.'
                                  % (evento.nombre.lower(), estado.get('tipo_contrato')))
        ids['tipo_id'] = tipos[0]
    if 'motivo_id' not in ids:
        texto = estado.get('motivo')
        ids['motivo_id'] = None if texto in (None, '', SIN_DATO) else (
            NMotivoContrato.objects.filter(descripcion=texto, tipo_contrato_id=ids['tipo_id'])
            .values_list('pk', flat=True).first())
    if 'tridente_id' not in ids:
        texto = estado.get('tridente')
        ids['tridente_id'] = None if texto in (None, '', SIN_DATO) else next(
            (t.pk for t in NTridente.objects.all() if str(t) == texto), None)
    if 'tipo_salario' not in ids:
        ids['tipo_salario'] = 'FIJ' if estado.get('tipo_salario') == 'Fijo' else 'DIN'
    return ids


def _expediente_de(historico):
    """El expediente de la persona (es uno solo, aunque tenga varios contratos)."""
    from .models import CAlta, CBaja, TMovimiento
    aspirante_id = historico.aspirante_id
    return (CAlta.objects.filter(aspirante_id=aspirante_id).values_list('no_expediente', flat=True).first()
            or CBaja.objects.filter(aspirante_id=aspirante_id).values_list('no_expediente', flat=True).first()
            or TMovimiento.objects.filter(aspirante_id=aspirante_id).exclude(no_expediente='')
            .values_list('no_expediente', flat=True).first()
            or '')


def _crear_baja(e, grupos, aspirante_id, expediente):
    """El registro de baja (CBaja) de una etapa antigua añadida en el editor, con los
    datos de su último evento y la F. Alta Ininterrumpida de su alta."""
    from nomencladores.models import NTipoContrato

    from .models import CBaja

    grupo = next(g for g in grupos if any(x is e for x in g))
    alta = next((x for x in grupo if x.tipo == ALTA and not x.borrado), None)
    ultimo = next((x for x in reversed(grupo) if x.tipo != BAJA and not x.borrado), None)
    tipo_id = (ultimo.ids.get('tipo_id') if ultimo else None) or (
        NTipoContrato.objects.filter(descripcion=(ultimo.estado.get('tipo_contrato') if ultimo else None))
        .values_list('pk', flat=True).first())
    baja = CBaja.objects.create(
        aspirante_id=aspirante_id, no_expediente=expediente or '', tipo_id=tipo_id,
        cargo_id=ultimo.ids.get('cargo_id') if ultimo else None,
        fecha_alta=alta.fecha if alta else None,
        fecha_alta_entidad=alta.fecha_alta_entidad if alta else None,
        fecha_baja=e.fecha, causa_baja_id=e.causa_baja_id, fecha_documento=e.fecha_documento,
        observaciones=e.observaciones or '')
    e.baja_pk = baja.pk
    return baja


def guardar(aspirante, cambios, motivo, version=None, usuario=None):
    """Aplica el borrador a la base de datos. Todo o nada.

    * `version` es la `huella` con la que se abrió el editor: si el histórico
      cambió desde entonces, no se guarda nada y hay que recargar.
    * `motivo` es opcional (3.9.0; antes obligatorio): si lo hay, queda en Auditoría y
      en los cambios externos.

    Devuelve el resumen de lo guardado. Lanza `ErrorDeBorrador` (sin escribir nada)
    si las reglas no se cumplen o si el histórico cambió.
    """
    import uuid

    from django.contrib.contenttypes.models import ContentType
    from django.db import transaction

    from auditoria import registro_automatico
    from auditoria.models import AccionAuditoria
    from bolsa.models import Aspirante

    from .models import CAlta, CBaja, CambioExterno, TMovimiento, correccion_de_historico

    motivo = (motivo or '').strip()
    aspirante_id = getattr(aspirante, 'pk', aspirante)

    with transaction.atomic():
        persona = Aspirante.objects.select_for_update().get(pk=aspirante_id)
        original = cargar(persona)
        if version and original.version != version:
            raise ErrorDeBorrador(
                'El histórico de esta persona cambió mientras lo editaba (otro administrador o '
                'una operación nueva). Recargue el editor y vuelva a hacer los cambios.')
        propuesto = aplicar(original, cambios)
        encadenar(propuesto)
        errores = comprobar(propuesto)
        if errores:
            raise ErrorDeBorrador(' '.join(errores))
        res = resumen(original, propuesto)
        if not res['cambios'] and not res['ajustes']:
            raise ErrorDeBorrador('No hay ningún cambio que guardar.')

        originales = {e.clave: e for e in original.eventos}
        expediente = _expediente_de(original)
        nombre_usuario = (getattr(usuario, 'username', '') or '')[:100]
        descripcion = ('Corrección del histórico (%s)' % motivo[:120]) if motivo else 'Corrección del histórico'
        contrato = CAlta.objects.filter(pk=original.contrato_pk).first()
        grupos = ciclos(propuesto, incluir_borrados=True)
        ciclo_abierto = grupos[-1] if grupos and grupos[-1][-1].tipo != BAJA else []
        en_ciclo_abierto = {e.clave for e in ciclo_abierto}
        grupos_originales = ciclos(original)
        ultimo_original_clave = (grupos_originales[-1][-1].clave if grupos_originales
                                 and grupos_originales[-1][-1].tipo != BAJA else None)

        def auditar(objeto, accion, antes=None, despues=None, object_id=None):
            registro_automatico.registrar(objeto, accion, antes=antes, despues=despues,
                                          descripcion=descripcion, object_id=object_id)

        with registro_automatico.sin_auditoria_automatica(), correccion_de_historico():
            # --- Movimientos y bajas ---
            for e in propuesto.eventos:
                previo = originales.get(e.clave)
                if e.nuevo:
                    mov = TMovimiento(
                        aspirante_id=aspirante_id, no_expediente=expediente,
                        contrato=contrato if e.clave in en_ciclo_abierto else None,
                        fecha_efectiva=e.fecha, fecha_solicitud=e.fecha_solicitud,
                        observaciones=e.observaciones, duracion_nueva=e.duracion,
                        # Un movimiento insertado, o el Alta Inicial que faltaba (MOV-014).
                        tipo_movimiento=NOMBRE_TIPO[e.tipo], usuario=nombre_usuario,
                        unidad_nueva_fk_id=e.unidad_fk_id, escrito_a_mano=e.a_mano,
                        renueva_contrato=e.tipo == MOV and e.renueva)
                    # Una baja nueva (etapa antigua) deja «---» y 0, como todas las bajas.
                    _volcar_estado(mov, e.antes, e.estado or estado_vacio())
                    mov.save()
                    auditar(mov, AccionAuditoria.CREAR, despues=registro_automatico.fotografia(mov))
                    if e.tipo == BAJA:
                        # La baja de una etapa antigua lleva también su registro de baja.
                        baja = _crear_baja(e, grupos, aspirante_id, expediente)
                        auditar(baja, AccionAuditoria.CREAR, despues=registro_automatico.fotografia(baja))
                    continue
                if e.borrado:
                    if e.mov_pk:
                        mov = TMovimiento.objects.get(pk=e.mov_pk)
                        antes_foto = registro_automatico.fotografia(mov)
                        mov.delete()
                        auditar(mov, AccionAuditoria.ELIMINAR, antes=antes_foto, object_id=e.mov_pk)
                    if e.tipo == BAJA and e.quitada and e.baja_pk:
                        # Baja quitada (08-12-2026): también su registro de baja.
                        baja = CBaja.objects.get(pk=e.baja_pk)
                        antes_foto = registro_automatico.fotografia(baja)
                        baja.delete()
                        auditar(baja, AccionAuditoria.ELIMINAR, antes=antes_foto, object_id=e.baja_pk)
                    continue
                if not (e.editado or (previo is not None and previo.antes != e.antes)):
                    continue
                if e.mov_pk:
                    mov = TMovimiento.objects.get(pk=e.mov_pk)
                    antes_foto = registro_automatico.fotografia(mov)
                    mov.fecha_efectiva = e.fecha
                    mov.observaciones = e.observaciones
                    if e.tipo == BAJA:
                        # En una baja, la «fecha de solicitud» del movimiento es la del documento.
                        mov.fecha_solicitud = e.fecha_documento
                    else:
                        mov.fecha_solicitud = e.fecha_solicitud
                        mov.duracion_nueva = e.duracion
                        mov.unidad_nueva_fk_id = e.unidad_fk_id
                        mov.escrito_a_mano = e.a_mano
                        mov.renueva_contrato = e.tipo == MOV and e.renueva
                    if 'tipo' in e.editado:
                        # Era un alta y pasa a movimiento (alta anterior o baja quitada).
                        mov.tipo_movimiento = NOMBRE_TIPO[e.tipo]
                    _volcar_estado(mov, e.antes, e.estado if e.tipo != BAJA else None)
                    mov.save()
                    auditar(mov, AccionAuditoria.MODIFICAR, antes_foto, registro_automatico.fotografia(mov))
                if e.tipo == BAJA and e.baja_pk and e.editado:
                    baja = CBaja.objects.get(pk=e.baja_pk)
                    antes_foto = registro_automatico.fotografia(baja)
                    baja.fecha_baja = e.fecha
                    baja.fecha_documento = e.fecha_documento
                    baja.causa_baja_id = e.causa_baja_id
                    baja.save()
                    auditar(baja, AccionAuditoria.MODIFICAR, antes_foto, registro_automatico.fotografia(baja))

            # --- La fecha de alta y la F. Alta Ininterrumpida de un contrato cerrado viven
            # en su CBaja (08-12-2026: también tras un alta anterior o una baja quitada) ---
            for grupo in ciclos(propuesto):
                alta = grupo[0] if grupo[0].tipo == ALTA else None
                cierre = grupo[-1] if grupo[-1].tipo == BAJA else None
                if alta and cierre and cierre.baja_pk:
                    guardada = CBaja.objects.filter(pk=cierre.baja_pk).values(
                        'fecha_alta', 'fecha_alta_entidad').first() or {}
                    cambios_baja = {}
                    if guardada.get('fecha_alta') != alta.fecha:
                        cambios_baja['fecha_alta'] = alta.fecha
                    if guardada.get('fecha_alta_entidad') != alta.fecha_alta_entidad:
                        cambios_baja['fecha_alta_entidad'] = alta.fecha_alta_entidad
                    if cambios_baja:
                        CBaja.objects.filter(pk=cierre.baja_pk).update(**cambios_baja)

            # --- Los movimientos del contrato vigente, enlazados a él (los de la etapa
            # que se une al quitar una baja estaban sueltos) ---
            if contrato is not None:
                del_vigente = [x.mov_pk for x in ciclo_abierto if x.mov_pk and not x.borrado]
                TMovimiento.objects.filter(pk__in=del_vigente).exclude(contrato=contrato).update(contrato=contrato)

            # --- Contrato vigente ---
            vivos_abiertos = [e for e in ciclo_abierto if not e.borrado]
            if contrato is not None and ciclo_abierto and not vivos_abiertos:
                # Se borró el contrato entero: nunca debió existir.
                antes_foto = registro_automatico.fotografia(contrato)
                pk_contrato = contrato.pk
                contrato.delete()
                auditar(contrato, AccionAuditoria.ELIMINAR, antes=antes_foto, object_id=pk_contrato)
                contrato = None
            elif contrato is not None and vivos_abiertos:
                ultimo = vivos_abiertos[-1]
                ultimo_original = originales.get(ultimo.clave)
                # Cambia el contrato si cambia CUÁL es el último movimiento (se borró o
                # se insertó uno) o lo que ese último dice.
                cambia_ultimo = (
                    ultimo.clave != ultimo_original_clave or ultimo_original is None
                    or ultimo.estado != ultimo_original.estado
                    or ultimo.duracion != ultimo_original.duracion)
                alta = vivos_abiertos[0]
                # La fecha de alta del contrato es la del Alta: también si el contrato no
                # la tenía (CTR-004) o no coincidía con ella (MOV-014), 18-11-2026.
                cambia_alta = alta.tipo == ALTA and contrato.fecha_alta != alta.fecha
                # La F. Alta Ininterrumpida de la etapa vigente vive en el contrato.
                cambia_fae = (alta.tipo == ALTA and alta.fecha_alta_entidad is not None
                              and contrato.fecha_alta_entidad != alta.fecha_alta_entidad)
                if cambia_ultimo or cambia_alta or cambia_fae:
                    antes_foto = registro_automatico.fotografia(contrato)
                    if cambia_ultimo:
                        ids = _ids_para_el_contrato(ultimo)
                        contrato.cargo_id = ids['cargo_id']
                        contrato.tipo_id = ids['tipo_id']
                        contrato.motivo_id = ids['motivo_id']
                        contrato.tridente_id = ids['tridente_id']
                        contrato.tipo_salario = ids['tipo_salario']
                        contrato.duracion = ultimo.duracion
                    if cambia_alta:
                        contrato.fecha_alta = alta.fecha
                    if cambia_fae:
                        contrato.fecha_alta_entidad = alta.fecha_alta_entidad
                    contrato.save()
                    auditar(contrato, AccionAuditoria.MODIFICAR, antes_foto,
                            registro_automatico.fotografia(contrato))

            # --- Estado de la ficha ---
            final = estado_final(propuesto)
            if persona.estado != final:
                Aspirante.objects.filter(pk=persona.pk).update(estado=final)

            # --- Antigüedad (08-12-2026): las etapas cambiaron; su contrato vigente
            # recalcula la fecha de antigüedad antes de corregir los meses cerrados ---
            from .antiguedad import recalcular_persona
            recalcular_persona(aspirante_id)

            # --- Meses cerrados (fase 3): sus fotografías, plazas y totales ---
            from cierres.correcciones import corregir_cierres
            res['meses'] = corregir_cierres(original, propuesto, motivo, usuario=usuario,
                                            expediente=expediente)

        # --- Cambios externos: lo que se ve en el histórico, con su motivo ---
        lote = uuid.uuid4().hex
        tipo_ct = ContentType.objects.get_for_model(Aspirante)
        CambioExterno.objects.bulk_create([
            CambioExterno(
                contrato=contrato, aspirante_id=aspirante_id, no_expediente=expediente,
                origen=CambioExterno.Origen.HISTORICO, origen_content_type=tipo_ct,
                origen_object_id=str(aspirante_id), lote=lote,
                descripcion='%s · %s' % (evento, dato), valor_anterior=str(antes)[:150],
                valor_nuevo=str(despues)[:150], motivo=motivo, usuario=usuario,
                usuario_nombre=(usuario.get_full_name() or usuario.username) if usuario else 'Sistema')
            for evento, dato, antes, despues in res['cambios']])

    # Subsanación revisa a la persona (y su contrato, si lo tiene): así el aviso de
    # MOV-015 se cierra en cuanto el histórico queda bien, también si está de baja.
    from subsanacion.por_registro import revisar_registros
    revisar_registros(contratos=[contrato.pk] if contrato is not None else [],
                      aspirantes=[aspirante_id])
    return res
