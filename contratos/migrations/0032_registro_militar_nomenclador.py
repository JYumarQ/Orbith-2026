"""Registro Militar: de lista fija a nomenclador (08-12-2026, decisiones del usuario).

Cada contrato y cada baja guardaban una sigla (MTT, IMP, BPD o NIN). Se pasan al
valor equivalente de `nomencladores.NRegistroMilitar` sin perder ninguno: se añade
la columna nueva y se rellena; `0033` borra la vieja y la nueva toma su nombre (en
dos migraciones: en una sola, PostgreSQL no deja cambiar la tabla tras rellenarla).

Las solicitudes de los Moderadores guardan en JSON lo que se pidió; sus siglas se
cambian por el valor nuevo para que su historial se siga viendo igual.
"""

import django.db.models.deletion
from django.db import migrations, models

#: Sigla que guardaba el contrato → nombre del valor en el nomenclador. Igual que
#: en `nomencladores.0016`, copiado a propósito.
NOMBRES = {'MTT': 'MTT', 'IMP': 'Imprescindible (BPD Empresa)', 'BPD': 'BPD (Población)',
           'NIN': 'No Incorporado'}


def pasar_al_nomenclador(apps, schema_editor):
    NRegistroMilitar = apps.get_model('nomencladores', 'NRegistroMilitar')
    ids = {sigla: NRegistroMilitar.objects.get(descripcion=nombre).pk
           for sigla, nombre in NOMBRES.items()}
    for modelo in ('CAlta', 'CBaja'):
        Modelo = apps.get_model('contratos', modelo)
        for sigla, pk in ids.items():
            Modelo.objects.filter(reg_militar=sigla).update(reg_militar_nuevo=pk)

    Solicitud = apps.get_model('solicitudes', 'Solicitud')
    for solicitud in Solicitud.objects.filter(datos_propuestos__has_key='reg_militar').iterator():
        cambiada = False
        for campo in ('datos_originales', 'datos_propuestos'):
            datos = getattr(solicitud, campo) or {}
            if datos.get('reg_militar') in ids:
                datos['reg_militar'] = ids[datos['reg_militar']]
                cambiada = True
        if cambiada:
            solicitud.save(update_fields=['datos_originales', 'datos_propuestos'])


class Migration(migrations.Migration):

    dependencies = [
        ('contratos', '0031_fecha_contratacion_desde_alta_inicial'),
        ('nomencladores', '0016_registro_militar'),
        ('solicitudes', '0005_solicitud_personalizada'),
    ]

    operations = [
        migrations.AddField(
            model_name='calta', name='reg_militar_nuevo',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name='+', to='nomencladores.nregistromilitar'),
        ),
        migrations.AddField(
            model_name='cbaja', name='reg_militar_nuevo',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name='+', to='nomencladores.nregistromilitar'),
        ),
        migrations.RunPython(pasar_al_nomenclador, migrations.RunPython.noop),
    ]
