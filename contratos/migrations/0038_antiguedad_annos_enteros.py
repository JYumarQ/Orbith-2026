"""Fecha de antigüedad con años anteriores ENTEROS (21-12-2026, decisión del usuario).

Los años anteriores (escritos a mano o calculados con las etapas cerradas) cuentan
solo su parte entera y se restan como años del CALENDARIO a la F. Alta
Ininterrumpida: el aumento de pago cae en su aniversario. Para quien no tiene años
anteriores la fecha no cambia. No apunta ningún ajuste: desde hoy las correcciones
no piden movimiento de nómina (CTR-025 solo mira el aniversario).

La lógica se copia a propósito (ver `contratos/antiguedad.py`): una migración tiene
que hacer siempre lo mismo aunque el código cambie después.
"""
from datetime import date
from decimal import Decimal

from django.db import migrations


def _decimal(dias):
    if dias <= 0:
        return Decimal('0.00')
    return Decimal((dias * 200 + 365) // 730) / 100


def _juntar(periodos):
    juntos = []
    for inicio, fin in sorted(p for p in periodos if p[0] and p[1] and p[0] < p[1]):
        if juntos and inicio <= juntos[-1][1]:
            juntos[-1] = (juntos[-1][0], max(juntos[-1][1], fin))
        else:
            juntos.append((inicio, fin))
    return juntos


def _suma(periodos, desde=None, hasta=None):
    total = Decimal('0.00')
    for inicio, fin in periodos:
        if desde and inicio < desde:
            inicio = desde
        if hasta and fin > hasta:
            fin = hasta
        if inicio < fin:
            total += _decimal((fin - inicio).days)
    return total


def _restar_annos(fecha, annos):
    try:
        return fecha.replace(year=fecha.year - annos)
    except ValueError:
        return date(fecha.year - annos, 3, 1)


def recalcular(apps, schema_editor):
    Aspirante = apps.get_model('bolsa', 'Aspirante')
    CAlta = apps.get_model('contratos', 'CAlta')
    CBaja = apps.get_model('contratos', 'CBaja')
    etapas = {}
    for aspirante_id, entidad, alta, baja in CBaja.objects.values_list(
            'aspirante_id', 'fecha_alta_entidad', 'fecha_alta', 'fecha_baja'):
        etapas.setdefault(aspirante_id, []).append((entidad or alta, baja))
    a_mano = {pk: (manual, hasta) for pk, manual, hasta in Aspirante.objects.exclude(
        anos_anteriores=None).values_list('pk', 'anos_anteriores', 'anos_anteriores_hasta')}
    contratos = list(CAlta.objects.exclude(fecha_alta_entidad=None)
                     .only('id', 'aspirante_id', 'fecha_alta_entidad', 'fecha_antiguedad'))
    cambiados = []
    for contrato in contratos:
        tope = contrato.fecha_alta_entidad
        periodos = _juntar(etapas.get(contrato.aspirante_id, []))
        if contrato.aspirante_id in a_mano:
            manual, corte = a_mano[contrato.aspirante_id]
            exacto = Decimal(manual) + (_suma(periodos, desde=corte, hasta=tope) if corte else Decimal('0'))
        else:
            exacto = _suma(periodos, hasta=tope)
        nueva = _restar_annos(tope, int(exacto))
        if nueva != contrato.fecha_antiguedad:
            contrato.fecha_antiguedad = nueva
            cambiados.append(contrato)
    CAlta.objects.bulk_update(cambiados, ['fecha_antiguedad'], batch_size=500)


class Migration(migrations.Migration):

    dependencies = [
        ('contratos', '0037_tmovimiento_renueva_contrato'),
        ('bolsa', '0014_anos_anteriores_enteros'),
    ]

    operations = [
        migrations.RunPython(recalcular, migrations.RunPython.noop),
    ]
