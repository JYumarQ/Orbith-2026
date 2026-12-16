"""Pone al día la campana: resuelve las advertencias ya corregidas y recalcula los
recordatorios (15-12-2026, versión 3.11.1).

Lo ejecuta `despliegue/actualizar.sh` después de las migraciones. En la empresa, la
copia del 14-12 tenía 6052 advertencias activas y 4957 eran de problemas ya
corregidos (sobre todo del histórico sin tipo, que la propia instalación arregló):
cada copia solo se cerraba cuando SU destinatario buscaba incidencias.

Se puede repetir sin miedo: solo resuelve lo que ya no es cierto y los recordatorios
se recalculan desde cero. No borra nada ni toca datos de trabajadores.

    python manage.py poner_avisos_al_dia
"""

from django.core.management.base import BaseCommand

from notificaciones.limpieza import resolver_avisos_ya_corregidos
from notificaciones.recordatorios import generar_recordatorios


class Command(BaseCommand):
    help = 'Resuelve las advertencias ya corregidas y recalcula los recordatorios.'

    def handle(self, *args, **opciones):
        resueltas = resolver_avisos_ya_corregidos()
        self.stdout.write(f'Advertencias ya corregidas que se cerraron: {resueltas}')

        resumen = generar_recordatorios()
        self.stdout.write(f"Recordatorios recalculados: {resumen['generados']}")
