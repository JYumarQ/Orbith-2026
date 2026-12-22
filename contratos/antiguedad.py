"""Antigüedad (años de servicio): UN solo cálculo para todo Orbith.

Decisiones del usuario con RRHH (08-12-2026)
--------------------------------------------
* Cuenta TODO el tiempo trabajado en la Unión Eléctrica (UNE) —la Unión y sus
  empresas—, sumando períodos aunque haya interrupciones.
* Cada período se mide como el Excel de RRHH: ``(fin − inicio) ÷ 365`` redondeado a
  2 decimales (``=REDONDEAR((J8-I8)/365;2)``), y los períodos se SUMAN. La fecha de
  fin no cuenta (del 01/01 al 31/12 son 364 días).
* El aumento de pago llega en el aniversario del CALENDARIO de la «fecha de
  antigüedad»: la F. Alta Ininterrumpida menos los años anteriores, como si la
  persona hubiera entrado sin parar ese día. Para quien nunca paró es su F. Alta
  Ininterrumpida de siempre, así que a ellos no les cambia nada.

Cambio del 21-12-2026 (decisión del usuario con RRHH)
-----------------------------------------------------
* Los años anteriores cuentan SOLO en años ENTEROS: los escritos a mano solo
  admiten enteros (los que tenían decimales se truncaron al instalar, migración
  `contratos.0038`) y los que calcula Orbith con el histórico cuentan su parte entera
  (2,90 → 2). Así el aumento cae SIEMPRE en el aniversario de la F. Alta
  Ininterrumpida, y no el día en que los decimales completan un año.
* El total sigue con 2 decimales (fórmula de RRHH). Como esa fórmula divide entre
  365 y los años bisiestos tienen 366 días, el total llega al año entero unos días
  ANTES del aniversario: esa diferencia se enseña (`Antiguedad.fecha_formula` y
  `dias_diferencia`) en la casilla de años de servicio y en el recordatorio.

Las partes del total
--------------------
1. El período ACTUAL: desde la F. Alta Ininterrumpida del contrato hasta hoy.
2. Los años ANTERIORES a esa fecha. Fuente de la verdad (idea del usuario):
   * Si alguien los escribió a mano (``Aspirante.anos_anteriores``), mandan esos para
     todo lo anterior a ``anos_anteriores_hasta`` (la F. Alta Ininterrumpida de
     cuando se escribieron). Lo posterior que Orbith conozca —las etapas que cerró
     después en Orbith— se suma solo. Una etapa antigua añadida luego al histórico no
     cambia lo escrito: ya estaba dentro.
   * Si nadie los escribió, los calcula Orbith con las etapas cerradas que conoce:
     cada baja, desde su F. Alta Ininterrumpida (o su alta) hasta la fecha de baja.
   Las etapas que se pisan se juntan antes de medirlas: nada cuenta dos veces.

La fecha de antigüedad se guarda en el contrato (``CAlta.fecha_antiguedad``) para
que el Dashboard y el Informe inteligente la usen en SQL. No depende de hoy: solo
cambia cuando cambia algo de lo que sale (la F. Alta Ininterrumpida, los años
anteriores o las etapas cerradas), y entonces se recalcula con ``recalcular()``.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

#: Tope de los años anteriores escritos a mano (decisión del 30-11-2026). Enteros
#: desde el 21-12-2026.
ANNOS_ANTERIORES_MAXIMO = 80

CERO = Decimal('0.00')


# --------------------------------------------------------------------------
# La fórmula de RRHH
# --------------------------------------------------------------------------

def decimal_de_dias(dias):
    """``=REDONDEAR(dias/365;2)`` sin errores de coma flotante.

    Con 365 nunca hay empates exactos en la tercera cifra (365 = 5 × 73 y ningún
    número de días da justo ,xx5), así que da igual cómo redondee Excel los empates.
    """
    if not dias or dias <= 0:
        return CERO
    centesimas = (dias * 200 + 365) // 730
    return (Decimal(centesimas) / 100).quantize(Decimal('0.01'))


def dias_de_anos(anos):
    """Los días que equivalen a unos años en decimal (``años × 365``, redondeado)."""
    anos = Decimal(anos or 0)
    return int((anos * 365).to_integral_value(rounding=ROUND_HALF_UP))


def enteros(anos):
    """La parte entera de unos años (2,90 → 2), como Decimal: lo que cuenta desde el
    21-12-2026."""
    return Decimal(int(Decimal(anos or 0)))


def restar_annos(fecha, annos):
    """La misma fecha `annos` años antes, en el calendario. Un 29 de febrero que cae
    en un año no bisiesto pasa al 1 de marzo (mismo criterio que `aniversario`)."""
    try:
        return fecha.replace(year=fecha.year - annos)
    except ValueError:
        return date(fecha.year - annos, 3, 1)


def fecha_por_formula(fecha_alta_ininterrumpida, annos):
    """El día en que la fórmula de RRHH (días ÷ 365, 2 decimales) llega a `annos`
    años desde la F. Alta Ininterrumpida. Suele ser unos días antes del aniversario
    del calendario: los años bisiestos tienen 366 días."""
    if not fecha_alta_ininterrumpida or annos <= 0:
        return fecha_alta_ininterrumpida
    dias = annos * 365 - 3
    while decimal_de_dias(dias) < annos:
        dias += 1
    return fecha_alta_ininterrumpida + timedelta(days=dias)


# --------------------------------------------------------------------------
# Las etapas cerradas que Orbith conoce
# --------------------------------------------------------------------------

def juntar(periodos):
    """Une los períodos que se pisan o se tocan: ``[(inicio, fin)]`` ordenados y sin
    solaparse. La fecha de fin no cuenta, así que (1, 5) y (5, 9) son seguidos."""
    juntos = []
    for inicio, fin in sorted(p for p in periodos if p[0] and p[1] and p[0] < p[1]):
        if juntos and inicio <= juntos[-1][1]:
            juntos[-1] = (juntos[-1][0], max(juntos[-1][1], fin))
        else:
            juntos.append((inicio, fin))
    return juntos


def periodos_cerrados(aspirante_id):
    """Las etapas cerradas de la persona según sus bajas en Orbith: desde la F. Alta
    Ininterrumpida que tenía la etapa (o, en las bajas antiguas sin ella, desde el
    alta del contrato) hasta la fecha de la baja. Ya juntadas."""
    from .models import CBaja

    filas = CBaja.objects.filter(aspirante_id=aspirante_id).values_list(
        'fecha_alta_entidad', 'fecha_alta', 'fecha_baja')
    return juntar((entidad or alta, baja) for entidad, alta, baja in filas)


def _suma(periodos, desde=None, hasta=None):
    """Años (fórmula de RRHH, período a período) de la parte de cada período que cae
    entre ``desde`` y ``hasta``."""
    total = CERO
    for inicio, fin in periodos:
        if desde and inicio < desde:
            inicio = desde
        if hasta and fin > hasta:
            fin = hasta
        if inicio < fin:
            total += decimal_de_dias((fin - inicio).days)
    return total


# --------------------------------------------------------------------------
# Los años anteriores y su fuente
# --------------------------------------------------------------------------

@dataclass
class Anteriores:
    """Los años anteriores a la F. Alta Ininterrumpida y de dónde salen."""
    valor: Decimal            # los que cuentan: años ENTEROS desde el 21-12-2026
    fuente: str               # 'manual' (escritos a mano) o 'historico' (los calcula Orbith)
    historico: Decimal        # lo que suma el histórico, para compararlo con lo escrito
    manual: Decimal = None    # lo escrito a mano (None si nadie escribió nada)
    sumado_despues: Decimal = CERO   # etapas cerradas después de escribirlo
    por: str = ''
    el: object = None
    motivo: str = ''
    exacto: Decimal = None    # antes de quitar los decimales (lo que «sobra» se enseña)

    @property
    def a_mano(self):
        return self.fuente == 'manual'

    @property
    def sobra(self):
        """Los decimales que no cuentan (2,90 → 0,90). Cero si no sobra nada."""
        if self.exacto is None:
            return CERO
        return (self.exacto - self.valor).quantize(Decimal('0.01'))


def anos_anteriores(aspirante, fecha_alta_ininterrumpida, periodos=None):
    """Los años anteriores a ``fecha_alta_ininterrumpida`` de la persona.

    ``periodos`` permite pasar ya leídas las etapas cerradas (listas grandes).
    """
    if periodos is None:
        periodos = periodos_cerrados(aspirante.pk) if aspirante is not None and aspirante.pk else []
    historico = _suma(periodos, hasta=fecha_alta_ininterrumpida)
    manual = getattr(aspirante, 'anos_anteriores', None)
    if manual is None:
        return Anteriores(valor=enteros(historico), fuente='historico', historico=historico,
                          exacto=historico)

    corte = getattr(aspirante, 'anos_anteriores_hasta', None)
    despues = _suma(periodos, desde=corte, hasta=fecha_alta_ininterrumpida) if corte else CERO
    por = getattr(aspirante, 'anos_anteriores_por', None)
    exacto = (Decimal(manual) + despues).quantize(Decimal('0.01'))
    return Anteriores(
        valor=enteros(exacto), fuente='manual', exacto=exacto,
        historico=historico, manual=Decimal(manual), sumado_despues=despues,
        por=(por.get_full_name() or por.username) if por is not None else '',
        el=getattr(aspirante, 'anos_anteriores_el', None),
        motivo=getattr(aspirante, 'anos_anteriores_motivo', '') or '')


def fecha_de_antiguedad(fecha_alta_ininterrumpida, anteriores):
    """La F. Alta Ininterrumpida menos los años anteriores: «como si hubiera entrado
    sin parar ese día». Sin F. Alta Ininterrumpida no hay antigüedad (None).

    Desde el 21-12-2026 se restan años ENTEROS del calendario, así que el día y el mes
    son los de la F. Alta Ininterrumpida y el aumento cae en su aniversario."""
    if not fecha_alta_ininterrumpida:
        return None
    valor = anteriores.valor if isinstance(anteriores, Anteriores) else (anteriores or CERO)
    return restar_annos(fecha_alta_ininterrumpida, int(enteros(valor)))


# --------------------------------------------------------------------------
# La antigüedad completa de un contrato
# --------------------------------------------------------------------------

@dataclass
class Antiguedad:
    total: Decimal            # años como en el Excel de RRHH (2 decimales)
    actual: Decimal           # los del período actual
    anteriores: Anteriores
    fecha_antiguedad: date
    cumplidos: int            # los que cuentan para el pago (calendario)
    proximo: date             # día en que cumple el siguiente año (sube el pago)
    fecha_formula: date = None    # día en que la fórmula de RRHH llega a ese año
    dias_diferencia: int = 0      # días entre la fórmula y el aumento (+: el aumento después)


def calcular(aspirante, fecha_alta_ininterrumpida, referencia=None, periodos=None):
    """La antigüedad a ``referencia`` (hoy si no se da) con una F. Alta Ininterrumpida
    dada: la del contrato o la que se está escribiendo en el formulario."""
    from prenomina.captura import annos_de_servicio

    from .annos_servicio import aniversario

    referencia = referencia or date.today()
    anteriores = anos_anteriores(aspirante, fecha_alta_ininterrumpida, periodos)
    # El TOTAL sigue como el Excel de RRHH (2 decimales, 21-12-2026): con lo que salen
    # los años anteriores, decimales incluidos. El pago y la fecha, con los enteros.
    exactos = anteriores.exacto if anteriores.exacto is not None else anteriores.valor
    if not fecha_alta_ininterrumpida:
        return Antiguedad(total=exactos, actual=CERO, anteriores=anteriores,
                          fecha_antiguedad=None, cumplidos=0, proximo=None)
    actual = decimal_de_dias((referencia - fecha_alta_ininterrumpida).days)
    fecha = fecha_de_antiguedad(fecha_alta_ininterrumpida, anteriores)
    cumplidos = annos_de_servicio(fecha, referencia)
    proximo = aniversario(fecha, cumplidos + 1)
    formula = fecha_por_formula(fecha_alta_ininterrumpida, cumplidos + 1 - int(anteriores.valor))
    return Antiguedad(
        total=(exactos + actual).quantize(Decimal('0.01')), actual=actual,
        anteriores=anteriores, fecha_antiguedad=fecha, cumplidos=cumplidos,
        proximo=proximo, fecha_formula=formula,
        dias_diferencia=(proximo - formula).days if proximo and formula else 0)


def diferencia_con_la_formula(fecha_alta_ininterrumpida, fecha_antiguedad, annos):
    """`(día de la fórmula, días de diferencia)` para el aniversario de `annos` años
    (recordatorio REC-ANTIGUEDAD). Los años anteriores salen de las dos fechas."""
    from .annos_servicio import aniversario

    if not fecha_alta_ininterrumpida or not fecha_antiguedad:
        return None, 0
    anteriores = fecha_alta_ininterrumpida.year - fecha_antiguedad.year
    if (fecha_alta_ininterrumpida.month, fecha_alta_ininterrumpida.day) < (fecha_antiguedad.month, fecha_antiguedad.day):
        anteriores -= 1
    formula = fecha_por_formula(fecha_alta_ininterrumpida, annos - anteriores)
    return formula, (aniversario(fecha_antiguedad, annos) - formula).days


def de_contrato(contrato, referencia=None):
    """La antigüedad de un contrato a ``referencia`` (hoy si no se da)."""
    return calcular(contrato.aspirante, contrato.fecha_alta_entidad, referencia)


# --------------------------------------------------------------------------
# La fecha guardada en el contrato
# --------------------------------------------------------------------------

def fecha_calculada(contrato):
    """La fecha de antigüedad que le corresponde HOY al contrato según sus datos."""
    if not contrato.fecha_alta_entidad:
        return None
    # Un contrato aún sin guardar puede no tener persona todavía.
    aspirante = contrato.aspirante if contrato.aspirante_id else None
    return fecha_de_antiguedad(contrato.fecha_alta_entidad,
                               anos_anteriores(aspirante, contrato.fecha_alta_entidad))


def recalcular(contrato, hoy=None):
    """Guarda en el contrato su fecha de antigüedad si cambió. Devuelve la nueva.

    No pasa por ``save()``: es un dato derivado y no debe disparar la Auditoría ni las
    reglas del contrato. Desde el 21-12-2026 ya no apunta ``ajuste_antiguedad`` (las
    correcciones a mano no piden movimiento de nómina: CTR-025 solo mira el
    aniversario). ``hoy`` se conserva por compatibilidad con quien lo llama.
    """
    from .models import CAlta

    if not contrato.pk:
        return None
    guardada = (CAlta.objects.filter(pk=contrato.pk)
                .values_list('fecha_antiguedad', flat=True).first())
    nueva = fecha_calculada(contrato)
    if nueva == guardada:
        contrato.fecha_antiguedad = nueva
        return nueva
    cambios = {'fecha_antiguedad': nueva}
    CAlta.objects.filter(pk=contrato.pk).update(**cambios)
    contrato.fecha_antiguedad = nueva
    return nueva


# --------------------------------------------------------------------------
# Escribir a mano los años anteriores (doble clic en «Años Servicio»)
# --------------------------------------------------------------------------

CAMPOS_ANTERIORES = ('anos_anteriores', 'anos_anteriores_hasta', 'anos_anteriores_motivo',
                     'anos_anteriores_por', 'anos_anteriores_el')


def puede_ajustar(usuario, creando=False):
    """Quién escribe a mano los años anteriores (decisión del usuario, 08-12-2026): al
    CREAR el contrato, quien lo crea —también el Moderador: lo más común es gente nueva
    que viene de la Unión—; después, solo el Administrador y quien tenga el permiso
    especial «Ajustar años de servicio»."""
    if creando or getattr(usuario, 'es_admin', False):
        return True
    from usuarios.permisos_especiales import tiene_permiso
    return tiene_permiso(usuario, 'ajustar_annos_servicio')


def leer_cambio(datos):
    """`(accion, valor, motivo)` del formulario del contrato o del borrador del
    asistente. `accion` es '' (sin cambios), 'poner' o 'quitar' (volver al cálculo de
    Orbith)."""
    accion = (datos.get('anos_anteriores_accion') or '').strip()
    if accion not in ('poner', 'quitar'):
        return '', None, ''
    valor = datos.get('anos_anteriores')
    try:
        valor = Decimal(str(valor).strip().replace(',', '.')) if valor not in (None, '') else None
    except ArithmeticError:
        valor = None
    # Solo años ENTEROS desde el 21-12-2026: «5» o «5.00» valen; «5.40» no.
    if valor is not None and valor != valor.to_integral_value():
        valor = None
    if valor is not None:
        valor = int(valor)
    if accion == 'poner' and (valor is None or valor < 0 or valor > ANNOS_ANTERIORES_MAXIMO):
        return '', None, ''
    return accion, valor, (datos.get('anos_anteriores_motivo') or '').strip()[:255]


def aplicar_cambio(aspirante, datos, usuario, fecha_alta_ininterrumpida, guardar=True):
    """Escribe (o quita) a mano los años anteriores de la persona según `datos`.

    Lo escrito cubre todo lo anterior a `fecha_alta_ininterrumpida` (el corte). Con
    `guardar=False` solo los pone en memoria: el asistente los usa para enseñar bien
    «Otros» antes de crear el contrato. Devuelve True si había un cambio. Al guardar
    pasa por `save()`, así que la Auditoría lo registra."""
    from django.utils import timezone

    accion, valor, motivo = leer_cambio(datos)
    if not accion or aspirante is None:
        return False
    if accion == 'poner':
        aspirante.anos_anteriores = valor
        aspirante.anos_anteriores_hasta = fecha_alta_ininterrumpida
        aspirante.anos_anteriores_motivo = motivo
        aspirante.anos_anteriores_por = usuario if getattr(usuario, 'pk', None) else None
        aspirante.anos_anteriores_el = timezone.now()
    else:
        aspirante.anos_anteriores = None
        aspirante.anos_anteriores_hasta = None
        aspirante.anos_anteriores_motivo = ''
        aspirante.anos_anteriores_por = None
        aspirante.anos_anteriores_el = None
    if guardar:
        aspirante.save(update_fields=list(CAMPOS_ANTERIORES))
    return True


def recalcular_persona(aspirante_id, hoy=None):
    """Recalcula los contratos vigentes de una persona (cambió algo suyo)."""
    from .models import CAlta

    for contrato in CAlta.objects.filter(aspirante_id=aspirante_id).select_related('aspirante'):
        recalcular(contrato, hoy)
