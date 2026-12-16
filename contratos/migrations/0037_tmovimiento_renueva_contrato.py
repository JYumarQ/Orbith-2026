"""Renovación EXPLÍCITA del contrato determinado (15-12-2026, versión 3.11.1).

Cada movimiento de nómina dice si renueva el contrato («Se mantiene / Se renueva»):
el vencimiento cuenta desde el último que renovó (`CAlta.inicio_periodo`). Hasta hoy
contaba desde el último movimiento, fuera cual fuera, y uno que solo cambiaba el
salario alargaba el contrato.

Los movimientos que ya existen se marcan con la regla que el formulario propone
(`contratos.models.renueva_por_defecto`), copiada aquí a propósito —una migración
tiene que hacer siempre lo mismo aunque el código cambie después—: renueva si es de
un contrato determinado y cambian los días, el tipo o el motivo respecto al evento
anterior, si cambia la plaza (cargo, departamento o unidad) o si el contrato ya había
vencido. Con la copia de la empresa del 14-12 da los mismos vencimientos que la regla
anterior en los 282 contratos determinados activos.

Se recorre por PERSONA y no por contrato: al causar baja el contrato se borra y sus
movimientos pierden el enlace (`contrato_id` vacío), pero sus etapas terminadas también
tienen que quedar marcadas (las usan los cierres de mes, migración cierres 0015). Cada
alta y cada baja empiezan de cero.
"""
from datetime import timedelta

from django.db import migrations, models

PLAZA = (('cargo_anterior', 'cargo_nuevo'), ('departamento_anterior', 'departamento_nuevo'),
         ('unidad_anterior', 'unidad_nueva'))


def _texto(valor):
    return (valor or '').strip().lower()


def _es_movimiento_de_nomina(tipo):
    return _texto(tipo) == 'movimiento de nómina'


def marcar_renovaciones(apps, schema_editor):
    TMovimiento = apps.get_model('contratos', 'TMovimiento')
    columnas = ['id', 'aspirante_id', 'contrato__aspirante_id', 'fecha_efectiva', 'tipo_movimiento',
                'duracion_nueva', 'tipo_contrato_nuevo', 'motivo_nuevo'] + [c for par in PLAZA for c in par]
    por_persona = {}
    for m in TMovimiento.objects.exclude(fecha_efectiva=None).values(*columnas).iterator():
        persona = m['aspirante_id'] or m['contrato__aspirante_id']
        if persona:
            por_persona.setdefault(persona, []).append(m)

    renuevan = []
    for movimientos in por_persona.values():
        # El mismo día: alta antes que movimiento y movimiento antes que baja.
        movimientos.sort(key=lambda m: (m['fecha_efectiva'], _orden(m['tipo_movimiento']), m['id']))
        renuevan += _renovaciones_de(movimientos)

    for desde in range(0, len(renuevan), 1000):
        TMovimiento.objects.filter(pk__in=renuevan[desde:desde + 1000]).update(renueva_contrato=True)


def _orden(tipo):
    if _es_movimiento_de_nomina(tipo):
        return 1
    return 2 if _texto(tipo) == 'baja' else 0


def _renovaciones_de(movimientos):
    renuevan = []
    previo = inicio = None
    for m in movimientos:
        if _texto(m['tipo_movimiento']) == 'baja':
            previo = inicio = None      # termina la etapa
            continue
        dias = m['duracion_nueva'] or 0
        estado = (dias, _texto(m['tipo_contrato_nuevo']), _texto(m['motivo_nuevo']))
        if not _es_movimiento_de_nomina(m['tipo_movimiento']):
            # Alta Inicial (o recontratación): ahí empieza el período.
            previo, inicio = estado, m['fecha_efectiva']
            continue
        determinado = dias > 0 and 'INDETERMINADO' not in (m['tipo_contrato_nuevo'] or '').upper()
        if determinado:
            if previo is None:
                renueva = True   # histórico sin alta: se queda como hasta hoy
            else:
                cambia_condiciones = estado != previo
                cambia_plaza = any(_texto(m[antes]) != _texto(m[despues]) for antes, despues in PLAZA)
                vencido = bool(inicio and previo[0] and m['fecha_efectiva'] >= inicio + timedelta(days=previo[0]))
                renueva = cambia_condiciones or cambia_plaza or vencido
            if renueva:
                renuevan.append(m['id'])
                inicio = m['fecha_efectiva']
        previo = estado
    return renuevan


class Migration(migrations.Migration):

    dependencies = [
        ('contratos', '0036_rellenar_fecha_antiguedad'),
    ]

    operations = [
        migrations.AddField(
            model_name='tmovimiento',
            name='renueva_contrato',
            field=models.BooleanField(default=False, verbose_name='Renueva el contrato'),
        ),
        migrations.RunPython(marcar_renovaciones, migrations.RunPython.noop),
    ]
