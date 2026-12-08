"""Lo que dice el carnet de identidad cubano: fecha de nacimiento y si el dígito del
siglo cuadra (23-11-2026, decisiones de RRHH).

Los seis primeros dígitos son AAMMDD y el 7º dice el siglo: 9 → XIX, 0-5 → XX,
6-8 → XXI. Hay carnés que no cumplen la regla (un dígito mal tecleado o un carné
físico irregular): con un 7º dígito de 6-8 y nacidos en los años 60-80, la regla da
una fecha FUTURA (2070) y una edad negativa.

Decisión: el carnet NO se toca (es el número del documento oficial). Si el siglo que
marca el 7º dígito da una fecha imposible —futura, o del siglo XIX, que nadie que
trabaje hoy puede tener—, Orbith toma el siglo XX, avisa en rojo en los formularios y
la regla ASP-011 de Subsanación lo lista para que RRHH compruebe el carné físico.

Es la ÚNICA lectura del carnet: la usan el modelo al guardar, los formularios, las
reglas de Subsanación y el Word del contrato.
"""

from dataclasses import dataclass
from datetime import date
from typing import Optional

#: Aviso naranja (no bloquea) al teclear el carnet si la edad sale fuera de estos
#: límites: suele delatar un dígito mal tecleado en la fecha. Solo en el formulario.
EDAD_RARA_MENOR = 18
EDAD_RARA_MAYOR = 75

SIGLOS = {1800: 'XIX', 1900: 'XX', 2000: 'XXI'}


@dataclass(frozen=True)
class LecturaCarnet:
    fecha_nacimiento: Optional[date] = None
    #: True si el siglo del 7º dígito daba una fecha imposible y se tomó el XX.
    siglo_no_cuadra: bool = False
    digito_siglo: str = ''
    #: La fecha que daría el 7º dígito (la imposible), solo si no cuadra.
    fecha_segun_digito: Optional[date] = None


def _siglo_del_digito(digito):
    if digito == 9:
        return 1800
    return 1900 if digito <= 5 else 2000


def _fecha(anno, mes, dia):
    try:
        return date(anno, mes, dia)
    except ValueError:
        return None


def leer_carnet(doc_identidad, hoy=None):
    """`LecturaCarnet` del carnet. Sin fecha si no empieza por 7 dígitos o si los seis
    primeros no forman una fecha real (eso lo avisa ASP-001)."""
    ci = (doc_identidad or '').strip()
    if len(ci) < 7 or not ci[:7].isdigit():
        return LecturaCarnet()

    yy, mm, dd = int(ci[0:2]), int(ci[2:4]), int(ci[4:6])
    digito = int(ci[6])
    siglo = _siglo_del_digito(digito)
    segun_digito = _fecha(siglo + yy, mm, dd)

    if siglo == 1900:
        return LecturaCarnet(segun_digito, digito_siglo=str(digito))
    if siglo == 2000 and (segun_digito is None or segun_digito <= (hoy or date.today())):
        return LecturaCarnet(segun_digito, digito_siglo=str(digito))

    # Siglo XIX, o siglo XXI con fecha futura: se toma el XX y se avisa.
    tomada = _fecha(1900 + yy, mm, dd)
    if tomada is None or segun_digito is None:
        return LecturaCarnet(digito_siglo=str(digito))
    return LecturaCarnet(tomada, True, str(digito), segun_digito)


def edad_en(fecha_nacimiento, hoy=None):
    hoy = hoy or date.today()
    return hoy.year - fecha_nacimiento.year - (
        (hoy.month, hoy.day) < (fecha_nacimiento.month, fecha_nacimiento.day))


def texto_siglo_no_cuadra(lectura, comprobado=False):
    """El aviso de los formularios (rojo; gris si RRHH ya comprobó el carné físico)."""
    if not lectura.siglo_no_cuadra:
        return ''
    siglo = SIGLOS[_siglo_del_digito(int(lectura.digito_siglo))]
    tomada = lectura.fecha_nacimiento.strftime('%d/%m/%Y')
    if comprobado:
        return (f'Carné comprobado: el 7º dígito ({lectura.digito_siglo}) no cuadra con el año, '
                f'pero el documento físico es así. Nacimiento: {tomada}.')
    imposible = ('una fecha futura' if lectura.fecha_segun_digito.year >= 2000
                 else 'una fecha imposible')
    return (f'El 7º dígito del carné ({lectura.digito_siglo}) indica nacido en el siglo {siglo}, '
            f'pero eso da {imposible} ({lectura.fecha_segun_digito.strftime("%d/%m/%Y")}). '
            f'Orbith toma el {tomada}. Compruebe el carné físico: si es un error, corríjalo; '
            f'si el documento es así, márquelo como comprobado en Subsanación (ASP-011).')


def texto_edad_rara(edad):
    """Aviso naranja si la edad sale fuera de los límites habituales; vacío si no."""
    if edad is None or EDAD_RARA_MENOR <= edad <= EDAD_RARA_MAYOR:
        return ''
    return f'¿Está bien el carné? La edad sale de {edad} años.'


def carne_comprobado(aspirante_id, doc_identidad):
    """True si el aviso ASP-011 de esa persona está silenciado (Falso positivo o
    Ignorado) y es del carnet que tiene ahora: si se cambia el carnet ya no vale."""
    if not aspirante_id:
        return False
    from django.contrib.contenttypes.models import ContentType

    from subsanacion.models import Hallazgo

    from .models import Aspirante

    return Hallazgo.objects.filter(
        codigo_regla='ASP-011', vigente=True, estado__in=Hallazgo.ESTADOS_SILENCIADOS,
        content_type=ContentType.objects.get_for_model(Aspirante), object_id=str(aspirante_id),
        datos__carnet_registrado=doc_identidad,
    ).exists()
