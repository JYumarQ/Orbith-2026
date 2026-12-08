"""Fecha de antigüedad de cada contrato (08-12-2026, decisiones del usuario).

Es la F. Alta Ininterrumpida menos los años anteriores que Orbith conoce por las
bajas de la persona: cada etapa, de su F. Alta Ininterrumpida (o su alta) a la baja,
medida como el Excel de RRHH (días ÷ 365 con 2 decimales). Todavía nadie ha escrito
años anteriores a mano, así que para casi todos es su F. Alta Ininterrumpida de
siempre y no cambia nada. Si a alguno le cambian los años cumplidos (recontratados
con una etapa anterior en Orbith), queda apuntado para que Subsanación (CTR-025)
pida el movimiento de nómina, como en un aniversario.

La lógica se copia a propósito (ver `contratos/antiguedad.py`): una migración tiene
que hacer siempre lo mismo aunque el código cambie después.
"""
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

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


def _annos(desde, hasta):
    return max(hasta.year - desde.year - ((hasta.month, hasta.day) < (desde.month, desde.day)), 0)


def rellenar(apps, schema_editor):
    CAlta = apps.get_model('contratos', 'CAlta')
    CBaja = apps.get_model('contratos', 'CBaja')
    hoy = date.today()
    etapas = {}
    for aspirante_id, entidad, alta, baja in CBaja.objects.values_list(
            'aspirante_id', 'fecha_alta_entidad', 'fecha_alta', 'fecha_baja'):
        etapas.setdefault(aspirante_id, []).append((entidad or alta, baja))
    contratos = list(CAlta.objects.exclude(fecha_alta_entidad=None)
                     .only('id', 'aspirante_id', 'fecha_alta_entidad', 'fecha_antiguedad', 'ajuste_antiguedad'))
    for contrato in contratos:
        tope = contrato.fecha_alta_entidad
        anteriores = Decimal('0.00')
        for inicio, fin in _juntar(etapas.get(contrato.aspirante_id, [])):
            fin = min(fin, tope)
            if inicio < fin:
                anteriores += _decimal((fin - inicio).days)
        dias = int((anteriores * 365).to_integral_value(rounding=ROUND_HALF_UP))
        contrato.fecha_antiguedad = tope - timedelta(days=dias)
        if dias:
            antes, despues = _annos(tope, hoy), _annos(contrato.fecha_antiguedad, hoy)
            if antes != despues:
                contrato.ajuste_antiguedad = {'fecha': hoy.isoformat(), 'antes': antes, 'despues': despues}
    CAlta.objects.bulk_update(contratos, ['fecha_antiguedad', 'ajuste_antiguedad'], batch_size=500)


class Migration(migrations.Migration):

    dependencies = [
        ('contratos', '0035_fecha_antiguedad'),
    ]

    operations = [
        migrations.RunPython(rellenar, migrations.RunPython.noop),
    ]
