"""Recordatorios en bloque (15-12-2026, versión 3.11.1).

En la empresa el botón «Actualizar recordatorios» acababa en «No se pudo actualizar los
recordatorios»: escribía fila a fila (~9 000 consultas) y pasaba del límite de 30 s del
servidor. Ahora carga lo que hay de una vez y solo escribe lo que cambia (con la copia
de la empresa: 46 consultas, 0,4 s, el mismo resultado). Además se recalcula solo una
vez al día con la campana.

    python manage.py test notificaciones.tests_recordatorios_bloque
"""

from datetime import date
from unittest.mock import patch

from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.test import TestCase

from nomencladores.models import NProvincia

from .models import Notificacion
from .recordatorios import RecordatorioDetectado, generar_recordatorios, recordatorios_si_toca


class RecordatoriosEnBloqueTests(TestCase):

    def setUp(self):
        from usuarios.models import CustomUser

        def usuario(nombre):
            u = CustomUser(username=nombre, is_active=True, es_admin=True)
            u.set_password('contraseña-de-prueba')
            u.save()
            return u

        self.admin = usuario('admin_uno')
        self.otro = usuario('admin_dos')
        self.provincia = NProvincia.objects.create(nombre='Provincia de prueba')
        self.tipo = ContentType.objects.get_for_model(NProvincia)
        self.detectados = []

    def _generar(self):
        detectados = list(self.detectados)
        with patch('notificaciones.recordatorios.DETECTORES',
                   ((NProvincia, 'REC-PRUEBA', lambda: iter(detectados)),)):
            return generar_recordatorios()

    def _detectar(self, titulo='Vence pronto', clave='a'):
        self.detectados = [RecordatorioDetectado(
            object_id=str(self.provincia.pk), titulo=titulo, mensaje='Detalle',
            fecha_objetivo=date(2027, 1, 10), clave_extra=clave)]

    def _filas(self):
        return Notificacion.objects.filter(codigo_regla='REC-PRUEBA').order_by('destinatario__username')

    def test_crea_uno_por_destinatario_y_no_duplica(self):
        self._detectar()
        self.assertEqual(self._generar()['generados'], 2)
        self._generar()
        self.assertEqual(self._filas().count(), 2)
        self.assertEqual({f.estado for f in self._filas()}, {Notificacion.Estado.ACTIVA})

    def test_actualiza_el_texto_sin_tocar_leido(self):
        self._detectar()
        self._generar()
        self._filas().update(leido=True)
        self._detectar(titulo='Vence mañana')
        self._generar()
        self.assertEqual({(f.titulo, f.leido) for f in self._filas()}, {('Vence mañana', True)})

    def test_lo_que_ya_no_se_detecta_se_resuelve_para_todos(self):
        self._detectar()
        self._generar()
        self.detectados = []
        self._generar()
        self.assertEqual({f.estado for f in self._filas()}, {Notificacion.Estado.RESUELTA})

    def test_un_descartado_no_se_reabre_y_un_resuelto_si(self):
        self._detectar()
        self._generar()
        descartado, resuelto = list(self._filas())
        Notificacion.objects.filter(pk=descartado.pk).update(estado=Notificacion.Estado.DESCARTADA)
        Notificacion.objects.filter(pk=resuelto.pk).update(estado=Notificacion.Estado.RESUELTA)
        self._generar()
        descartado.refresh_from_db()
        resuelto.refresh_from_db()
        self.assertEqual(descartado.estado, Notificacion.Estado.DESCARTADA)
        self.assertEqual(resuelto.estado, Notificacion.Estado.ACTIVA)

    def test_pocas_consultas_aunque_haya_muchos(self):
        self.detectados = [RecordatorioDetectado(
            object_id=str(self.provincia.pk), titulo='Vence', mensaje='Detalle',
            fecha_objetivo=date(2027, 1, 10), clave_extra=str(n)) for n in range(200)]
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as consultas:
            self._generar()
        self.assertLessEqual(len(consultas), 10)   # antes: unas 3 por recordatorio y destinatario
        self.assertEqual(self._filas().count(), 400)

    def test_se_recalcula_una_vez_al_dia(self):
        cache.clear()
        with patch('notificaciones.recordatorios.generar_recordatorios', return_value={'generados': 0}) as generar:
            recordatorios_si_toca()
            recordatorios_si_toca()
        self.assertEqual(generar.call_count, 1)

    def test_si_falla_no_rompe_y_lo_reintenta_la_siguiente_vez(self):
        cache.clear()
        with patch('notificaciones.recordatorios.generar_recordatorios', side_effect=RuntimeError('fallo')) as generar:
            self.assertIsNone(recordatorios_si_toca())
            recordatorios_si_toca()
        self.assertEqual(generar.call_count, 2)
