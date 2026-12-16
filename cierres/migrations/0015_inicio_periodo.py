"""Inicio del período del contrato determinado en la foto de cada cierre (15-12-2026,
versión 3.11.1).

Con él sale el vencimiento de un mes cerrado: hasta hoy los informes de un mes cerrado
contaban la duración siempre desde la fecha de alta, aunque el contrato se hubiera
renovado. Desde ahora lo guarda `cierres.captura` el día del cierre
(`CAlta.inicio_periodo`). Para los cierres ya guardados se calcula como habría salido
ese día: el último movimiento de la persona que renovó el contrato
(`TMovimiento.renueva_contrato`, migración contratos 0037) entre el alta de la foto y
el fin de su mes; sin ninguno, la fecha de alta de la foto. Se busca por la persona y
no por el contrato: al causar baja el contrato desaparece y sus movimientos pierden el
enlace. La regla se copia aquí a propósito: una migración tiene que hacer siempre lo
mismo aunque el código cambie después.
"""
import calendar
from datetime import date

from django.db import migrations, models


def rellenar(apps, schema_editor):
    CierreContrato = apps.get_model('cierres', 'CierreContrato')
    TMovimiento = apps.get_model('contratos', 'TMovimiento')
    fotos = list(CierreContrato.objects.filter(inicio_periodo__isnull=True)
                 .exclude(fecha_alta=None).select_related('cierre'))
    personas = {f.aspirante_id_original for f in fotos if f.aspirante_id_original}
    renovaciones = {}
    for m in (TMovimiento.objects.filter(renueva_contrato=True)
              .exclude(tipo_movimiento='Baja').exclude(fecha_efectiva=None)
              .filter(models.Q(aspirante_id__in=personas) | models.Q(contrato__aspirante_id__in=personas))
              .values('aspirante_id', 'contrato__aspirante_id', 'fecha_efectiva')):
        persona = m['aspirante_id'] or m['contrato__aspirante_id']
        renovaciones.setdefault(persona, []).append(m['fecha_efectiva'])

    for foto in fotos:
        anno, mes = foto.cierre.anno, foto.cierre.mes
        fin = date(anno, mes, calendar.monthrange(anno, mes)[1])
        fechas = [f for f in renovaciones.get(foto.aspirante_id_original, ())
                  if foto.fecha_alta < f <= fin]
        foto.inicio_periodo = max(fechas) if fechas else foto.fecha_alta
    CierreContrato.objects.bulk_update(fotos, ['inicio_periodo'], batch_size=500)


class Migration(migrations.Migration):

    dependencies = [
        ('cierres', '0014_fecha_antiguedad'),
        ('contratos', '0037_tmovimiento_renueva_contrato'),
    ]

    operations = [
        migrations.AddField(
            model_name='cierrecontrato',
            name='inicio_periodo',
            field=models.DateField(blank=True, null=True),
        ),
        migrations.RunPython(rellenar, migrations.RunPython.noop),
    ]
