# «F. Alta Entidad» pasa a llamarse «F. Alta Ininterrumpida» en todo Orbith
# (decisión del usuario, 08-12-2026). La Guía guarda sus instrucciones en la base,
# así que el texto de la tarea de la primera contratación se cambia aquí.
from django.db import migrations

CODIGO = 'primera_contratacion'
ANTES = 'F. Alta Entidad'
AHORA = 'F. Alta Ininterrumpida'


def _cambiar(apps, de, a):
    TareaGuia = apps.get_model('progreso', 'TareaGuia')
    tarea = TareaGuia.objects.filter(codigo=CODIGO).first()
    if tarea and de in tarea.instrucciones:
        tarea.instrucciones = tarea.instrucciones.replace(de, a)
        tarea.save(update_fields=['instrucciones'])


def aplicar(apps, schema_editor):
    _cambiar(apps, ANTES, AHORA)


def deshacer(apps, schema_editor):
    _cambiar(apps, AHORA, ANTES)


class Migration(migrations.Migration):

    dependencies = [
        ('progreso', '0041_guia_cierre_automatico'),
    ]

    operations = [
        migrations.RunPython(aplicar, deshacer),
    ]
