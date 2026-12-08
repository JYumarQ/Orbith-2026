"""«Fecha Cargo Actual» en la foto de cada cierre (08-12-2026, decisión del usuario).

Desde ahora la guarda `cierres.captura` el día del cierre, como el resto de datos
del contrato: así el Informe inteligente la ofrece igual en vivo que en un mes
cerrado. Para los cierres ya guardados se calcula como habría salido ese día: la
fecha del último movimiento de nómina del contrato que cambió el cargo, el
departamento o la unidad hasta el fin de su mes; sin ninguno, la del alta que
guardó la foto. La regla se copia aquí a propósito (ver
`contratos.models.movimientos_con_cambio_de_plaza`): una migración tiene que hacer
siempre lo mismo aunque el código cambie después.
"""
import calendar
from datetime import date

from django.db import migrations, models

PARES = (('cargo_anterior', 'cargo_nuevo'), ('departamento_anterior', 'departamento_nuevo'),
         ('unidad_anterior', 'unidad_nueva'))


def _texto(valor):
    return (valor or '').strip().lower()


def rellenar(apps, schema_editor):
    CierreContrato = apps.get_model('cierres', 'CierreContrato')
    TMovimiento = apps.get_model('contratos', 'TMovimiento')
    fotos = list(CierreContrato.objects.filter(fecha_cargo_actual__isnull=True).select_related('cierre'))
    ids = {f.contrato_id_original for f in fotos if f.contrato_id_original}
    cambios = {}
    columnas = ['contrato_id', 'fecha_efectiva', 'tipo_movimiento'] + [c for par in PARES for c in par]
    for m in TMovimiento.objects.filter(contrato_id__in=ids).values(*columnas):
        tipo = (m['tipo_movimiento'] or '').lower()
        if not m['fecha_efectiva'] or 'alta' in tipo or 'baja' in tipo or 'recontrat' in tipo:
            continue
        if any(_texto(m[antes]) != _texto(m[despues]) for antes, despues in PARES):
            cambios.setdefault(m['contrato_id'], []).append(m['fecha_efectiva'])
    for foto in fotos:
        anno, mes = foto.cierre.anno, foto.cierre.mes
        fin = date(anno, mes, calendar.monthrange(anno, mes)[1])
        hasta_el_cierre = [f for f in cambios.get(foto.contrato_id_original, []) if f <= fin]
        cambio = max(hasta_el_cierre) if hasta_el_cierre else None
        foto.fecha_cargo_actual = (cambio if cambio and (not foto.fecha_alta or cambio > foto.fecha_alta)
                                   else foto.fecha_alta)
    CierreContrato.objects.bulk_update(fotos, ['fecha_cargo_actual'], batch_size=500)


class Migration(migrations.Migration):

    dependencies = [
        ('cierres', '0012_cierre_automatico'),
        ('contratos', '0034_nombre_f_alta_ininterrumpida'),
    ]

    operations = [
        migrations.AddField(
            model_name='cierrecontrato',
            name='fecha_cargo_actual',
            field=models.DateField(blank=True, null=True),
        ),
        migrations.RunPython(rellenar, migrations.RunPython.noop),
    ]
