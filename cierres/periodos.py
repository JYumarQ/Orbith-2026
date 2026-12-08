"""Aritmética de períodos y ventanas. Sin base de datos, a propósito.

Todas las reglas de calendario del módulo viven aquí y no dependen de ningún
modelo, así que se pueden probar con fechas inventadas sin tocar PostgreSQL.
`servicios.py` es quien las combina con los datos reales.

Un **período** es un mes concreto: (año, mes). El cierre del mes M se declara
en el propio mes M, del día 20 al último (en plazo hasta el 25). Si nadie lo
declara, Orbith lo cierra automáticamente al terminar el mes, y ese cierre
automático se puede actualizar del día 1 al 3 del mes siguiente (decidido el
08-12-2026). Ya no existe la regularización de meses atrasados.
"""

import calendar
from dataclasses import dataclass
from datetime import date

from .constantes import (COLOR_AZUL, COLOR_NARANJA, COLOR_ROJO, COLOR_VERDE,
                         DIA_FIN_VENTANA, DIA_INICIO_VENTANA, DIA_LIMITE_ACTUALIZAR,
                         MESES, PRIMER_PERIODO_AUTOMATICO)


@dataclass(frozen=True, order=True)
class Periodo:
    """Un mes concreto. `order=True` permite compararlos y ordenarlos."""

    anno: int
    mes: int

    def __post_init__(self):
        if not 1 <= self.mes <= 12:
            raise ValueError(f'Mes fuera de rango: {self.mes}')

    @property
    def etiqueta(self):
        return f'{MESES[self.mes - 1]} {self.anno}'

    @property
    def clave(self):
        """Identificador estable para URLs y `clave_extra` de notificaciones."""
        return f'{self.anno}-{self.mes:02d}'

    def siguiente(self):
        if self.mes == 12:
            return Periodo(self.anno + 1, 1)
        return Periodo(self.anno, self.mes + 1)

    def anterior(self):
        if self.mes == 1:
            return Periodo(self.anno - 1, 12)
        return Periodo(self.anno, self.mes - 1)

    def __str__(self):
        return self.etiqueta


def periodo_de(fecha):
    """El período al que pertenece una fecha."""
    return Periodo(fecha.year, fecha.month)


def desde_clave(clave):
    """Inverso de `Periodo.clave`. Devuelve None si el texto no es válido.

    No lanza: lo alimentan parámetros de URL, que pueden traer cualquier cosa.
    """
    try:
        anno, mes = str(clave).split('-')
        return Periodo(int(anno), int(mes))
    except (ValueError, AttributeError, TypeError):
        return None


def ultimo_dia_del_mes(fecha):
    """El último día del mes de esa fecha (28, 29, 30 o 31)."""
    return calendar.monthrange(fecha.year, fecha.month)[1]


def es_ultimo_dia_del_mes(fecha):
    return fecha.day == ultimo_dia_del_mes(fecha)


def en_ventana(fecha):
    """¿Se puede declarar el mes en curso ese día? Del 20 al último día del mes."""
    return fecha.day >= DIA_INICIO_VENTANA


def en_plazo_ordinario(fecha):
    """¿Esa fecha cae dentro del plazo (días 20 a 25)? Lo que se declara aquí es
    «En plazo», y solo aquí se puede reabrir un cierre."""
    return DIA_INICIO_VENTANA <= fecha.day <= DIA_FIN_VENTANA


def ventana_vencida(fecha):
    """¿Ya pasó el plazo de ese mes? El día 25 todavía es válido."""
    return fecha.day > DIA_FIN_VENTANA


def periodo_declarable(ultimo_cerrado, hoy=None):
    """El período que se cerraría si la unidad declarase AHORA, o None si no puede.

    Solo existe uno: el mes en curso, desde el día 20 hasta el último día, y
    siempre que no lo haya declarado ya. Los meses pasados no se regularizan:
    los cierra Orbith automáticamente (`ultimo_cerrado` es None si nunca declaró).
    """
    hoy = hoy or date.today()
    actual = periodo_de(hoy)
    if not en_ventana(hoy):
        return None
    if ultimo_cerrado is not None and ultimo_cerrado >= actual:
        return None
    return actual


def periodo_actualizable(hoy=None):
    """El mes anterior, si hoy todavía se puede actualizar su cierre automático
    (días 1 a 3). None el resto del mes. Quién puede hacerlo lo decide
    `servicios` según el cierre sea automático o no."""
    hoy = hoy or date.today()
    if hoy.day > DIA_LIMITE_ACTUALIZAR:
        return None
    return periodo_de(hoy).anterior()


def periodo_a_cerrar_automaticamente(hoy=None):
    """El mes que Orbith debe cerrar sola: el anterior al de hoy. None si es
    anterior al primer mes automático (`PRIMER_PERIODO_AUTOMATICO`)."""
    hoy = hoy or date.today()
    anterior = periodo_de(hoy).anterior()
    if anterior < Periodo(*PRIMER_PERIODO_AUTOMATICO):
        return None
    return anterior


def fue_en_plazo(periodo, fecha):
    """Solo cuenta como «en plazo» declarar el mes en curso entre el 20 y el 25."""
    return periodo == periodo_de(fecha) and en_plazo_ordinario(fecha)


def puede_reabrirse(periodo_cerrado, hoy=None):
    """¿Se puede volver a Pendiente un cierre ya declarado?

    Solo el del mes en curso y solo del 20 al 25 (decidido el 08-12-2026: del 26
    en adelante lo declarado queda fijo).
    """
    hoy = hoy or date.today()
    return periodo_cerrado == periodo_de(hoy) and en_plazo_ordinario(hoy)


def periodos_pendientes(ultimo_cerrado, hoy=None):
    """Lo que la unidad tiene por declarar: el mes en curso desde el día 20 si
    aún no lo declaró; nada el resto del tiempo. Como Orbith cierra sola cada
    mes, nunca se arrastran meses."""
    declarable = periodo_declarable(ultimo_cerrado, hoy)
    return [declarable] if declarable else []


def color_por_calendario(ultimo_cerrado, hoy=None):
    """El color del indicador visual, derivado de fechas — nada de base de datos.

    * Declaró el mes en curso → verde.
    * Antes del día 20 → azul: aún no le toca (el mes anterior lo cerró ella o
      Orbith).
    * Del 20 al 25 sin declarar → naranja.
    * Del 26 al último día sin declarar → rojo: va atrasada.
    """
    hoy = hoy or date.today()
    actual = periodo_de(hoy)
    if ultimo_cerrado is not None and ultimo_cerrado >= actual:
        return COLOR_VERDE
    if hoy.day < DIA_INICIO_VENTANA:
        return COLOR_AZUL
    if hoy.day <= DIA_FIN_VENTANA:
        return COLOR_NARANJA
    return COLOR_ROJO
