"""Actualizar Orbith desde la web (16-12-2026, versión 3.12.0).

Aquí se prueban las fases, el cambio de carpetas y el deshacer con carpetas de prueba.
Lo que solo existe en el servidor Linux (reiniciar con systemd, pg_dump de verdad) se
sustituye por dobles; eso se prueba el día de la instalación con Informática delante.

    python manage.py test core.tests_actualizacion_real
"""

import shutil
import tarfile
import tempfile
import time
from pathlib import Path
from unittest import mock

from django.test import TestCase, override_settings

from configuracion.models import Configuracion
from core import actualizacion as ensayo
from core import actualizacion_real as real
from core.changelog import ORBITH_VERSION


class BaseActualizacion(TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.ajustes = override_settings(CARPETA_ACTUALIZACIONES=str(self.tmp / 'orbith-actualizaciones'))
        self.ajustes.enable()
        self.addCleanup(self.ajustes.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.config = Configuracion.objects.create(nombre_empresa='Empresa de prueba')
        cerrar = mock.patch.object(real, '_cerrar_conexion')
        cerrar.start()
        self.addCleanup(cerrar.stop)

    def paquete(self, version, danado=False):
        """Un orbith.tar.gz mínimo con su lista de huellas."""
        raiz = self.tmp / 'armado' / 'orbith'
        (raiz / 'core').mkdir(parents=True)
        (raiz / 'core' / 'changelog.py').write_text('CHANGELOG = [\n    {"version": "%s"},\n]\n' % version,
                                                    encoding='utf-8')
        ensayo.escribir_manifiesto(raiz)
        if danado:
            (raiz / 'core' / 'changelog.py').write_text('CHANGELOG = [{"version": "%s"}]  # tocado' % version,
                                                        encoding='utf-8')
        destino = ensayo.subidas() / 'orbith.tar.gz'
        with tarfile.open(destino, 'w:gz') as tar:
            tar.add(raiz, arcname='orbith')
        shutil.rmtree(self.tmp / 'armado')
        return destino


class FasesTests(BaseActualizacion):

    def test_comparar_versiones(self):
        self.assertGreater(real.version_como_tupla('3.12.1'), real.version_como_tupla('3.12.0'))
        self.assertGreater(real.version_como_tupla('3.10.0'), real.version_como_tupla('3.9.2'))

    def _preparar(self, paquete):
        with mock.patch.object(real, 'carpeta_de_versiones', return_value=self.tmp), \
                mock.patch.object(real, 'reinicio_posible', return_value=(True, 'prueba')), \
                mock.patch.object(real, 'pid_principal', return_value=1234):
            real.preparar(paquete, 'actualizacion-prueba.log')
        return real.leer_estado()

    def test_no_prepara_una_version_igual_o_mas_vieja(self):
        real.guardar_estado(fase=real.PREPARANDO, registro='actualizacion-prueba.log')
        estado = self._preparar(self.paquete(ORBITH_VERSION))
        self.assertEqual(estado['fase'], real.ERROR_PREPARAR)
        self.assertIn('no es más nueva', estado['mensaje'])
        self.assertFalse(real.carpeta_preparada().exists())
        self.assertEqual(list(ensayo.carpeta().glob('nueva-temporal-*')), [])

    def test_no_prepara_un_paquete_danado(self):
        real.guardar_estado(fase=real.PREPARANDO, registro='actualizacion-prueba.log')
        estado = self._preparar(self.paquete('99.0.0', danado=True))
        self.assertEqual(estado['fase'], real.ERROR_PREPARAR)
        self.assertIn('dañado', estado['mensaje'])

    @override_settings(DEBUG=False)
    def test_sin_reinicio_posible_no_prepara(self):
        real.guardar_estado(fase=real.PREPARANDO, registro='actualizacion-prueba.log')
        with mock.patch.object(real, 'carpeta_de_versiones', return_value=self.tmp), \
                mock.patch.object(real, 'reinicio_posible', return_value=(False, 'Sin socket de systemd.')):
            real.preparar(self.paquete('99.0.0'), 'actualizacion-prueba.log')
        self.assertEqual(real.leer_estado()['fase'], real.ERROR_PREPARAR)
        self.assertFalse(real.carpeta_preparada().exists())
        self.assertEqual(list(ensayo.carpeta().glob('nueva-temporal-*')), [])

    def test_programar_exige_preparada_y_avisa(self):
        with self.assertRaises(ensayo.ErrorDeActualizacion):
            real.programar(False)
        preparada = real.carpeta_preparada()
        preparada.mkdir(parents=True)
        real.guardar_estado(fase=real.PREPARADA, carpeta_preparada=str(preparada), version='99.0.0')
        with mock.patch.object(real, '_lanzar') as lanzar:
            real.programar(False)
        lanzar.assert_called_once_with('aplicar_actualizacion')
        self.config.refresh_from_db()
        self.assertIsNotNone(self.config.mantenimiento_desde)
        self.assertEqual(real.leer_estado()['fase'], real.PROGRAMADA)

    def test_cancelar_quita_el_aviso(self):
        preparada = real.carpeta_preparada()
        preparada.mkdir(parents=True)
        real.guardar_estado(fase=real.PREPARADA, carpeta_preparada=str(preparada), version='99.0.0')
        with mock.patch.object(real, '_lanzar'):
            real.programar(False)
        real.cancelar()
        self.config.refresh_from_db()
        self.assertIsNone(self.config.mantenimiento_desde)
        self.assertEqual(real.leer_estado()['fase'], real.PREPARADA)

    def test_cancelar_el_aviso_desde_usuarios_cancela_la_actualizacion(self):
        from django.urls import reverse

        from usuarios.models import CustomUser
        preparada = real.carpeta_preparada()
        preparada.mkdir(parents=True)
        real.guardar_estado(fase=real.PREPARADA, carpeta_preparada=str(preparada), version='99.0.0')
        with mock.patch.object(real, '_lanzar'):
            real.programar(False)
        self.client.force_login(CustomUser.objects.create_user(username='adm_act', password='x', es_admin=True))
        self.client.post(reverse('cancelar_aviso_mantenimiento'))
        self.assertEqual(real.leer_estado()['fase'], real.PREPARADA)

    def test_la_version_nueva_da_por_terminada_la_actualizacion(self):
        real.guardar_estado(fase=real.REINICIANDO, version=ORBITH_VERSION, registro='actualizacion-prueba.log')
        self.assertEqual(real.comprobar_tras_reinicio()['fase'], real.TERMINADA)

    def test_un_proceso_sin_senales_se_da_por_muerto(self):
        real.guardar_estado(fase=real.APLICANDO)
        estado = real.leer_estado()
        estado['actualizado'] = time.time() - 3 * 3600
        real._ruta_estado().write_text(__import__('json').dumps(estado), encoding='utf-8')
        self.assertEqual(real.estado_actual()['fase'], real.FALLIDA)

    def test_la_anterior_se_llama_con_la_fecha_y_con_la_hora_si_ya_existe(self):
        from datetime import datetime
        hoy = datetime.now().strftime('%Y-%m-%d')
        primera = real.nombre_libre(str(self.tmp / 'orbith-'))
        self.assertEqual(primera.name, 'orbith-' + hoy)
        primera.mkdir()   # la que Informática creó al instalar por USB ese mismo día
        segunda = real.nombre_libre(str(self.tmp / 'orbith-'))
        self.assertRegex(segunda.name, r'^orbith-%s_\d{4}$' % hoy)

    def _entorno_con_gunicorn(self, primera_linea):
        entorno = self.tmp / 'entornos' / '2026-12-21_102754'
        carpeta_bin = ensayo._bin(entorno)
        carpeta_bin.mkdir(parents=True)
        (carpeta_bin / 'gunicorn').write_text(primera_linea + '\nimport sys\n', encoding='utf-8')
        return entorno

    def test_gunicorn_que_apunta_a_la_carpeta_preparada_se_detecta(self):
        # Fallo real del 21-12-2026: pip escribió «.../nueva/venv/bin/python» en gunicorn
        # y «nueva» deja de existir al cambiar las carpetas.
        nueva = self.tmp / 'orbith-actualizaciones' / 'nueva'
        entorno = self._entorno_con_gunicorn('#!%s/venv/bin/python' % nueva)
        problemas = real.programas_mal_enlazados(entorno, [nueva, self.tmp / 'orbith'])
        self.assertEqual(len(problemas), 1)
        self.assertIn('gunicorn', problemas[0])

    def test_gunicorn_que_apunta_al_entorno_fijo_esta_bien(self):
        nueva = self.tmp / 'orbith-actualizaciones' / 'nueva'
        entorno = self.tmp / 'entornos' / '2026-12-21_102754'
        self._entorno_con_gunicorn('#!%s' % real._python_del_entorno(entorno))
        self.assertEqual(real.programas_mal_enlazados(entorno, [nueva, self.tmp / 'orbith']), [])

    def test_sin_gunicorn_es_un_problema(self):
        entorno = self.tmp / 'entornos' / 'vacio'
        ensayo._bin(entorno).mkdir(parents=True)
        self.assertTrue(real.programas_mal_enlazados(entorno, [self.tmp / 'nueva']))

    def test_pip_se_ejecuta_con_el_python_del_entorno_fijo(self):
        """Los paquetes se instalan con el Python de «entornos/…», nunca con «nueva/venv»."""
        real.guardar_estado(fase=real.PREPARANDO, registro='actualizacion-prueba.log')
        ordenes = []

        def ejecutar(orden, **kwargs):
            ordenes.append([str(o) for o in orden])
            return 0, 'hecho'

        with mock.patch.object(ensayo, 'ejecutar', side_effect=ejecutar), \
                mock.patch.object(real.os, 'symlink'), \
                mock.patch.object(real, 'programas_mal_enlazados', return_value=[]), \
                mock.patch.object(real.shutil, 'which', return_value='/usr/bin/programa'):
            estado = self._preparar(self.paquete('99.0.0'))
        self.assertEqual(estado['fase'], real.PREPARADA, estado.get('mensaje'))
        pip = next(o for o in ordenes if o[1:4] == ['-m', 'pip', 'install'])
        self.assertTrue(pip[0].startswith(str(real.carpeta_de_entornos())), pip[0])
        self.assertNotIn(str(real.carpeta_preparada()), pip[0])

    def test_tablas_de_la_copia(self):
        lista = ('215; 1259 16390 TABLE public auth_user orbith\n'
                 '3456; 0 16390 TABLE DATA public auth_user orbith\n'
                 '216; 1259 16400 TABLE public contratos_calta orbith\n')
        with mock.patch.object(ensayo, 'ejecutar', return_value=(0, lista)):
            self.assertEqual(real._tablas_de_la_copia(Path('x.dump')), {'auth_user', 'contratos_calta'})


class AplicarTests(BaseActualizacion):
    """El corte, con carpetas de prueba: «orbith» (en uso) y la preparada."""

    def setUp(self):
        super().setUp()
        self.base = self.tmp / 'orbith'
        (self.base / 'core').mkdir(parents=True)
        (self.base / 'core' / 'VIEJA').write_text('3.12.0', encoding='utf-8')
        self.nueva = real.carpeta_preparada()
        (self.nueva / 'core').mkdir(parents=True)
        (self.nueva / 'core' / 'NUEVA').write_text('99.0.0', encoding='utf-8')
        self.copia = self.tmp / 'copia.dump'
        self.copia.write_text('copia', encoding='utf-8')
        Configuracion.objects.filter(pk=self.config.pk).update(modo_mantenimiento=True)
        real.guardar_estado(fase=real.PROGRAMADA, hora_corte=time.time() - 1, version='99.0.0',
                            carpeta_preparada=str(self.nueva), registro='actualizacion-prueba.log')

    def _aplicar(self, migrate_ok=True, arranca=True, deshacer_ok=True):
        def ejecutar(orden, **kwargs):
            if 'migrate' in orden:
                return (0, 'OK') if migrate_ok else (1, 'error de prueba')
            if 'showmigrations' in orden:
                return 0, '[X] todo'
            return 0, 'hecho'
        with mock.patch.object(real, '_base_dir', return_value=self.base), \
                mock.patch.object(real, 'carpeta_de_versiones', return_value=self.tmp), \
                mock.patch.object(real, '_copiar_base', return_value=self.copia), \
                mock.patch.object(ensayo, 'ejecutar', side_effect=ejecutar), \
                mock.patch.object(real, '_probar_arranque', return_value=arranca), \
                mock.patch.object(real, 'deshacer_base', return_value=deshacer_ok) as deshacer, \
                mock.patch.object(real, 'reiniciar_orbith') as reiniciar:
            real.aplicar()
        return real.leer_estado(), deshacer, reiniciar

    def test_todo_bien_cambia_las_carpetas_y_reinicia(self):
        estado, deshacer, reiniciar = self._aplicar()
        self.assertEqual(estado['fase'], real.REINICIANDO)
        self.assertTrue((self.base / 'core' / 'NUEVA').exists())
        anterior = Path(estado['carpeta_anterior'])
        self.assertTrue((anterior / 'core' / 'VIEJA').exists())
        deshacer.assert_not_called()
        reiniciar.assert_called_once()

    def test_si_fallan_los_cambios_de_la_base_restaura_y_no_toca_carpetas(self):
        estado, deshacer, reiniciar = self._aplicar(migrate_ok=False)
        self.assertEqual(estado['fase'], real.DESHECHA)
        self.assertTrue((self.base / 'core' / 'VIEJA').exists())
        deshacer.assert_called_once()
        reiniciar.assert_not_called()

    def test_si_no_arranca_devuelve_la_carpeta_y_la_base(self):
        estado, deshacer, reiniciar = self._aplicar(arranca=False)
        self.assertEqual(estado['fase'], real.DESHECHA)
        self.assertTrue((self.base / 'core' / 'VIEJA').exists())
        self.assertTrue(list(ensayo.carpeta().glob('fallida-*')))
        deshacer.assert_called_once()
        reiniciar.assert_called_once()   # algún proceso pudo cargar ya la nueva

    def test_si_no_se_puede_deshacer_queda_fallida(self):
        estado, _, _ = self._aplicar(migrate_ok=False, deshacer_ok=False)
        self.assertEqual(estado['fase'], real.FALLIDA)

    def test_cancelada_no_hace_nada(self):
        real.guardar_estado(fase=real.PREPARADA)
        estado, deshacer, reiniciar = self._aplicar()
        self.assertEqual(estado['fase'], real.PREPARADA)
        self.assertTrue((self.base / 'core' / 'VIEJA').exists())
        deshacer.assert_not_called()
        reiniciar.assert_not_called()

    def test_si_quitaron_el_mantenimiento_no_actualiza(self):
        Configuracion.objects.filter(pk=self.config.pk).update(modo_mantenimiento=False)
        with mock.patch.object(real.time, 'sleep'):
            estado, deshacer, _ = self._aplicar()
        self.assertEqual(estado['fase'], real.PREPARADA)
        self.assertTrue((self.base / 'core' / 'VIEJA').exists())
