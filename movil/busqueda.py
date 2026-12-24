"""El buscador del teléfono: activos y bajas juntos, con las reglas de Contratos en el PC."""

from django.core.paginator import Paginator
from django.db.models import F, Q

from contratos.filtros import contratos_visibles
from contratos.models import CAlta, CBaja
from contratos.views import _aplicar_busqueda_contratos
from core.busqueda import interpretar, solo_digitos_sin_ceros
from usuarios.alcance import tiene_alcance_acotado

MINIMO = 2
LARGO_MAXIMO = 100
POR_PAGINA = 30

ORDEN = ('aspirante__nombre', 'aspirante__papellido', 'aspirante__sapellido', 'aspirante_id')
RELACIONES = ('aspirante', 'cargo__ncargo', 'cargo__departamento__unidad_organizativa')


def limpiar(texto):
    # PostgreSQL no admite el carácter nulo.
    return (texto or '').replace('\x00', '').strip()[:LARGO_MAXIMO]


def se_puede_buscar(texto):
    """Con menos de dos letras, o con un prefijo sin nada detrás («E:»), saldría todo."""
    return len(texto) >= MINIMO and bool(interpretar(texto))


def _bajas_visibles(usuario):
    """Las bajas causadas en las unidades de la cuenta, de quien hoy no tiene contrato."""
    bajas = CBaja.objects.exclude(aspirante_id__in=CAlta.objects.values('aspirante_id'))
    if tiene_alcance_acotado(usuario):
        bajas = bajas.filter(cargo__departamento__unidad_organizativa__in=usuario.unidades.all())
    return bajas


def _encontrar(registros, texto):
    """La búsqueda de Contratos. Un número escrito con ceros («00158») encuentra también
    el expediente guardado sin ellos."""
    encontrados = _aplicar_busqueda_contratos(registros, texto)
    numero = solo_digitos_sin_ceros(texto)
    if numero and numero != texto:
        return registros.filter(Q(pk__in=encontrados.values('pk'))
                                | Q(no_expediente__regex=r'^0*%s$' % numero))
    return encontrados


def _una_por_persona(registros, campo_fecha):
    """El registro más reciente de cada persona."""
    return registros.model.objects.filter(pk__in=(
        registros.order_by('aspirante_id', F(campo_fecha).desc(nulls_last=True), '-pk')
        .distinct('aspirante_id').values('pk')))


def buscar_personas(usuario, texto, pagina):
    """Página de filas `{'aspirante_id', 'nombre', 'cargo', 'unidad', 'es_baja',
    'fecha_baja'}`: los activos por nombre y detrás las bajas por nombre."""
    activos = _una_por_persona(_encontrar(contratos_visibles(usuario), texto), 'fecha_alta')
    de_baja = _bajas_visibles(usuario)
    bajas = _una_por_persona(
        de_baja.filter(aspirante_id__in=_encontrar(de_baja, texto).values('aspirante_id')), 'fecha_baja')
    # Primero solo los números, y luego los datos de las 30 personas que se ven.
    claves = ([(CAlta, pk) for pk in activos.order_by(*ORDEN).values_list('pk', flat=True)]
              + [(CBaja, pk) for pk in bajas.order_by(*ORDEN).values_list('pk', flat=True)])
    hoja = Paginator(claves, POR_PAGINA).get_page(pagina)
    leidos = {}
    for modelo in (CAlta, CBaja):
        numeros = [pk for m, pk in hoja.object_list if m is modelo]
        if numeros:
            leidos[modelo] = modelo.objects.select_related(*RELACIONES).in_bulk(numeros)
    # Quien causó baja en este mismo instante ya no está en `leidos`.
    hoja.object_list = [_fila(leidos[m][pk]) for m, pk in hoja.object_list if pk in leidos[m]]
    return hoja


def _fila(registro):
    from dashboard.ventanas import _persona
    es_baja = isinstance(registro, CBaja)
    return _persona(registro, es_baja=es_baja, fecha_baja=registro.fecha_baja if es_baja else None)
