"""Fases 2 a 4 de la actualización desde la web, en un proceso aparte (lo lanza el
admin al pulsar «Actualizar», ver `core.actualizacion_real.programar`): espera la
cuenta atrás, actualiza, prueba y reinicia Orbith; si algo falla, lo deshace."""

from django.core.management.base import BaseCommand

from core.actualizacion_real import aplicar


class Command(BaseCommand):
    help = 'Aplica la actualización de Orbith ya preparada (lo lanza el admin).'

    def handle(self, *args, **options):
        aplicar()
