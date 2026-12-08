"""Registro Militar, segunda parte (08-12-2026): ver `0032`. Se borra la columna de la
sigla y la nueva, ya rellena, toma su nombre `reg_militar`."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('contratos', '0032_registro_militar_nomenclador'),
    ]

    operations = [
        migrations.RemoveField(model_name='calta', name='reg_militar'),
        migrations.RemoveField(model_name='cbaja', name='reg_militar'),
        migrations.RenameField(model_name='calta', old_name='reg_militar_nuevo', new_name='reg_militar'),
        migrations.RenameField(model_name='cbaja', old_name='reg_militar_nuevo', new_name='reg_militar'),
        migrations.AlterField(
            model_name='calta', name='reg_militar',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name='+', to='nomencladores.nregistromilitar',
                                    verbose_name='Registro Militar'),
        ),
        migrations.AlterField(
            model_name='cbaja', name='reg_militar',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name='+', to='nomencladores.nregistromilitar',
                                    verbose_name='Registro Militar'),
        ),
    ]
