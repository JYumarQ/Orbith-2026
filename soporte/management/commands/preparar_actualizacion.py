"""Fase 1 de la actualización desde la web, en un proceso aparte (lo lanza el admin, ver
`core.actualizacion_real.lanzar_preparacion`). Prepara la versión nueva en una carpeta
aparte; no toca el Orbith en uso ni su base."""

from django.core.management.base import BaseCommand

from core.actualizacion_real import preparar


class Command(BaseCommand):
    help = 'Prepara un paquete de Orbith para actualizar desde la web (sin tocar la versión en uso).'

    def add_arguments(self, parser):
        parser.add_argument('paquete', help='Ruta del paquete orbith.tar.gz subido.')
        parser.add_argument('registro', help='Nombre del fichero de registro (actualizacion-<fecha>.log).')

    def handle(self, *args, **options):
        preparar(options['paquete'], options['registro'])
