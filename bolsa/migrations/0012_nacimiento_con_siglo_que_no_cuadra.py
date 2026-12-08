"""Fechas de nacimiento de los carnés cuyo 7º dígito (el siglo) no cuadra (23-11-2026).

Con la regla del 7º dígito, cinco personas de la empresa salían nacidas en 2068-2084
(edad negativa). Desde la 3.10.1, si el siglo que marca el dígito da una fecha
imposible (futura, o del siglo XIX con el 9), Orbith toma el siglo XX
(`bolsa.carnet.leer_carnet`). Aquí se recalculan las ya guardadas. El carnet NO se
toca; la regla ASP-011 de Subsanación los lista para comprobar el carné físico.

La lógica se copia (no se importa `bolsa.carnet`): una migración debe hacer siempre
lo mismo aunque el código cambie después.
"""

from datetime import date

from django.db import migrations


def _fecha(anno, mes, dia):
    try:
        return date(anno, mes, dia)
    except ValueError:
        return None


def adelante(apps, schema_editor):
    Aspirante = apps.get_model('bolsa', 'Aspirante')
    hoy = date.today()
    candidatos = (Aspirante.objects.filter(doc_identidad__regex=r'^\d{6}[6-9]')
                  .values_list('pk', 'doc_identidad', 'fecha_nacimiento'))
    for pk, carnet, guardada in candidatos:
        yy, mm, dd = int(carnet[0:2]), int(carnet[2:4]), int(carnet[4:6])
        digito = int(carnet[6])
        segun_digito = _fecha((1800 if digito == 9 else 2000) + yy, mm, dd)
        if segun_digito is None or (digito != 9 and segun_digito <= hoy):
            continue
        tomada = _fecha(1900 + yy, mm, dd)
        if tomada and tomada != guardada:
            Aspirante.objects.filter(pk=pk).update(fecha_nacimiento=tomada)


def sin_operacion(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('bolsa', '0011_nombres_de_40'),
    ]

    operations = [
        migrations.RunPython(adelante, sin_operacion),
    ]
