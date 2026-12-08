"""Registro Militar como nomenclador (08-12-2026, decisiones del usuario).

Hasta ahora era una lista fija en el código del contrato (MTT, Imprescindible, BPD y
No Incorporado). Se crean aquí los seis valores que confirmó la empresa, en su orden:
dos nuevos (Unidades Militares y Formación Especial) y dos renombrados (BPD pasa a
«BPD (Población)» e Imprescindible a «Imprescindible (BPD Empresa)»). La migración
`contratos.0032` pasa a ellos cada contrato y cada baja.
"""

import django.db.models.deletion
import nomencladores.models
from django.conf import settings
from django.db import migrations, models


#: Los valores, en el orden que pidió la empresa (08-12-2026). `contratos.0032` y
#: `cierres.0011` repiten, a propósito, los nombres que les tocan a las siglas viejas:
#: una migración no importa nada que pueda cambiar después.
VALORES = ('Unidades Militares', 'MTT', 'Formación Especial', 'BPD (Población)',
           'Imprescindible (BPD Empresa)', 'No Incorporado')


def crear_valores(apps, schema_editor):
    # `bulk_create` y no `save()`: el modelo de la migración no trae la comprobación de
    # repetidos (`SinRepetidos`) y, además, aquí no puede haber ninguno.
    NRegistroMilitar = apps.get_model('nomencladores', 'NRegistroMilitar')
    if not NRegistroMilitar.objects.exists():
        NRegistroMilitar.objects.bulk_create([
            NRegistroMilitar(descripcion=nombre, orden=orden)
            for orden, nombre in enumerate(VALORES, start=1)])


class Migration(migrations.Migration):

    dependencies = [
        ('nomencladores', '0015_orden_inicial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='NRegistroMilitar',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('orden', models.PositiveIntegerField(db_index=True, default=0, editable=False, verbose_name='Orden')),
                ('descripcion', models.CharField(max_length=50, verbose_name='Registro Militar')),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='%(class)s_created', to=settings.AUTH_USER_MODEL)),
                ('updated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='%(class)s_updated', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Registro Militar',
                'verbose_name_plural': 'Registros Militares',
                'ordering': ['orden', 'descripcion'],
            },
            bases=(nomencladores.models.SinRepetidos, models.Model),
        ),
        migrations.RunPython(crear_valores, migrations.RunPython.noop),
    ]
