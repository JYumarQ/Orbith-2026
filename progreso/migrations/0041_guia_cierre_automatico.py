from django.db import migrations

# Cierre de mes automático (08-12-2026): se declara del 20 a fin de mes (en plazo
# hasta el 25) y Orbith cierra sola las unidades que falten.
CODIGO = 'primer_cierre_declarado'
ANTES = 'Se declara del día 20 al 25 de cada mes.'
AHORA = ('Se declara del día 20 a fin de mes (en plazo hasta el 25). Si no declaras, '
         'Orbith cierra la unidad sola a fin de mes y puedes actualizar ese cierre del día 1 al 3.')


def _cambiar(apps, de, a):
    TareaGuia = apps.get_model('progreso', 'TareaGuia')
    tarea = TareaGuia.objects.filter(codigo=CODIGO).first()
    if tarea and de in tarea.instrucciones:
        tarea.instrucciones = tarea.instrucciones.replace(de, a, 1)
        tarea.save(update_fields=['instrucciones'])


def aplicar(apps, schema_editor):
    _cambiar(apps, ANTES, AHORA)


def revertir(apps, schema_editor):
    _cambiar(apps, AHORA, ANTES)


class Migration(migrations.Migration):

    dependencies = [
        ('progreso', '0040_guia_sabana_contratos'),
    ]

    operations = [
        migrations.RunPython(aplicar, revertir),
    ]
