"""Registro Militar en los meses cerrados (08-12-2026, decisión del usuario).

Un cierre es una foto: guarda lo que había ese día. Desde que el Registro Militar
es un nomenclador, guarda su NOMBRE (que puede cambiar después) en vez de la sigla.
Los cierres ya declarados pasan sus siglas al nombre del valor en el nomenclador
(BPD → «BPD (Población)», IMP → «Imprescindible (BPD Empresa)», NIN → «No Incorporado»).
"""

from django.db import migrations, models


NOMBRES = {'MTT': 'MTT', 'IMP': 'Imprescindible (BPD Empresa)', 'BPD': 'BPD (Población)',
           'NIN': 'No Incorporado'}


def siglas_a_nombre(apps, schema_editor):
    CierreContrato = apps.get_model('cierres', 'CierreContrato')
    for sigla, nombre in NOMBRES.items():
        CierreContrato.objects.filter(reg_militar=sigla).update(reg_militar=nombre)


class Migration(migrations.Migration):

    dependencies = [
        ('cierres', '0010_correcciones_del_historico'),
    ]

    operations = [
        migrations.AlterField(
            model_name='cierrecontrato',
            name='reg_militar',
            field=models.CharField(blank=True, max_length=50),
        ),
        migrations.RunPython(siglas_a_nombre, migrations.RunPython.noop),
    ]
