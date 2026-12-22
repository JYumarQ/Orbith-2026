"""Años de servicio anteriores escritos a mano: solo enteros (21-12-2026).

Decisión del usuario con RRHH: los que tenían decimales se TRUNCAN (5,40 → 5) sin
revisión y la columna pasa a número entero. Primero se truncan, para que el cambio
de tipo de PostgreSQL (que redondearía 5,60 a 6) no tenga nada que redondear.
La fecha de antigüedad de los contratos se recalcula en `contratos.0038`.
"""
import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('bolsa', '0013_anos_anteriores'),
    ]

    operations = [
        migrations.RunSQL(
            'UPDATE bolsa_aspirante SET anos_anteriores = TRUNC(anos_anteriores) '
            'WHERE anos_anteriores IS NOT NULL AND anos_anteriores <> TRUNC(anos_anteriores);',
            migrations.RunSQL.noop),
        migrations.AlterField(
            model_name='aspirante',
            name='anos_anteriores',
            field=models.PositiveSmallIntegerField(blank=True, null=True, validators=[django.core.validators.MinValueValidator(0), django.core.validators.MaxValueValidator(80)], verbose_name='Años de servicio anteriores (a mano)'),
        ),
    ]
