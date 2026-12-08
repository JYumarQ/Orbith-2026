"""Parámetros del ciclo de cierres mensuales.

Están aquí y no en `Configuracion` a propósito: son reglas de negocio, no
preferencias del usuario. Si algún día la entidad necesita moverlas por pantalla,
este es el único sitio del que hay que tirar.
"""

# Ciclo del mes (decidido el 08-12-2026 con el jefe de RRHH):
#
# * Del día 20 al 25: se declara EN PLAZO.
# * Del 26 al último día: se puede declarar, pero queda FUERA DE PLAZO.
# * Fin de mes: Orbith cierra AUTOMÁTICAMENTE las unidades que no declararon (lo
#   hace con el primer uso del día 1; la fotografía lleva la hora 23:59 del último
#   día).
# * Del 1 al 3 del mes siguiente: el cierre automático se puede ACTUALIZAR con la
#   situación de ese momento. Desde el día 4 queda fijo.
DIA_INICIO_VENTANA = 20
DIA_FIN_VENTANA = 25           # último día EN PLAZO (y para «Reabrir»)
DIA_LIMITE_ACTUALIZAR = 3      # hasta este día se actualiza el cierre automático

# Primer mes que Orbith cierra sola. Los anteriores (noviembre de 2026 incluido)
# quedan como estaban: no se rellenan con datos de otro momento.
PRIMER_PERIODO_AUTOMATICO = (2026, 12)

# Quién figura como autor de un cierre automático.
NOMBRE_CIERRE_AUTOMATICO = 'Orbith (cierre automático)'

# Códigos de las notificaciones del módulo. Se usan como `codigo_regla` para
# deduplicar (ver `notificaciones/avisos.py`), así que no deben repetirse con los
# de Subsanación ni con los de Recordatorios.
CODIGO_VENTANA_ABIERTA = 'CIE-VENTANA'          # día 20: se abre el plazo
CODIGO_ULTIMO_DIA = 'CIE-ULTIMO-DIA'            # día 24: mañana es el último día en plazo
CODIGO_HOY_ULTIMO_DIA = 'CIE-HOY-PLAZO'         # día 25: hoy es el último día en plazo
CODIGO_CIERRE_ESTA_NOCHE = 'CIE-ESTA-NOCHE'     # último día: esta noche cierra Orbith
CODIGO_CIERRE_AUTOMATICO = 'CIE-AUTOMATICO'     # día 1: Orbith cerró por la unidad
CODIGO_DESACTUALIZADA = 'CIE-DESACTUALIZADA'    # recordatorio manual (Estadísticas de uso)

MESES = (
    'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
    'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre',
)

# --- Indicador visual del Gestor de Plantilla ---
# Puramente de presentación: no se persisten ni sustituyen a `EstadoUnidad`
# (P/A/D), que sigue siendo la única fuente de verdad para habilitar botones.
# Son cuatro colores porque el requisito distingue "ya declaró este mes" de
# "está al día pero aún no le toca" — algo que el enum P/A/D no separa.
COLOR_VERDE = 'verde'      # declaró el cierre del mes en curso
COLOR_AZUL = 'azul'        # la ventana del mes en curso aún no ha abierto (antes del 20)
COLOR_NARANJA = 'naranja'  # en plazo (20-25) y aún sin declarar
COLOR_ROJO = 'rojo'        # dejó pasar el día 25 sin declarar (atrasada)
COLOR_SIN_HIJAS = 'gris'   # unidad principal sin ninguna subunidad todavía
