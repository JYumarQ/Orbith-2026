"""Actualizar Orbith DE VERDAD desde el admin (16-12-2026, versión 3.12.0).

Decisiones del usuario (ver la memoria «Actualizar desde la web»): lo hace el
Administrador desde el panel de administración (Soporte › Actualizar Orbith); con
aviso de 5 minutos a los usuarios (o «Ahora»); si algo falla, Orbith lo DESHACE TODO
SOLO; al terminar sigue en mantenimiento y un Administrador lo reabre desde Usuarios.

Cómo va, en cuatro fases (el estado vive en `estado.json`, FUERA de la carpeta de
Orbith, porque esa carpeta se cambia por la nueva):

1. **Preparar** (`preparar`, proceso aparte, Orbith funcionando normal): abre el
   paquete en ``orbith-actualizaciones/nueva``, comprueba sus huellas y que la
   versión sea más nueva, copia ``core/.env``, crea su entorno de Python en
   ``orbith-actualizaciones/entornos/<fecha>`` (la carpeta nueva lo enlaza como
   ``venv``: así el entorno nunca cambia de sitio y sus programas siguen funcionando
   cuando la carpeta pasa a llamarse ``orbith``), instala los paquetes sin internet y
   comprueba la versión nueva. Es lo que más tarda y no molesta a nadie.
2. **Programar** (`programar`, al pulsar «Actualizar»): aviso de mantenimiento de 5
   minutos (o ahora) y arranca el proceso que aplica.
3. **Aplicar** (`aplicar`, proceso aparte): espera a la hora; si se canceló, no hace
   nada. Copia la base, trae las fotos y el registro de errores, aplica los cambios de
   la base con la versión nueva, cambia las carpetas (``orbith`` → ``orbith-<fecha>`` y
   la preparada → ``orbith``) y prueba que la versión nueva arranca. Si algo falla,
   devuelve las carpetas y la base a como estaban.
4. **Reiniciar** (`reiniciar_orbith`): detiene el proceso principal de Orbith. El
   servidor lo arranca solo con la versión nueva en la siguiente visita (gunicorn.socket
   de systemd, comprobado en `reinicio_posible`); no hace falta ningún permiso nuevo.
   La versión nueva, al ver el estado «reiniciando» con su número, lo da por terminado
   (`comprobar_tras_reinicio`).

Seguridad: nunca usa sudo, nunca borra la versión anterior ni las copias de la base, y
solo borra lo que ella misma crea (la carpeta «nueva» de un intento anterior).

Nombres (petición de Informática, 16-12-2026): en /home/ebm ninguna carpeta lleva el
número de versión. La versión en uso es siempre ``orbith``; la anterior se guarda como
``orbith-<fecha en que dejó de usarse>``, igual que hace Informática a mano (con la hora
si ese día ya existe una); las copias de la base van a ``orbith-respaldos`` (como el
script) y todo lo demás, dentro de ``orbith-actualizaciones``. El proceso que aplica no usa el ORM después de cambiar las carpetas (su
código ya cargado es el de la versión anterior).
"""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import time
from datetime import datetime, timedelta
from pathlib import Path

from core import actualizacion as ensayo

#: Fases del estado. «preparando» y «aplicando» tienen un proceso trabajando.
PREPARANDO, PREPARADA, ERROR_PREPARAR = 'preparando', 'preparada', 'error_preparar'
PROGRAMADA, APLICANDO, REINICIANDO = 'programada', 'aplicando', 'reiniciando'
TERMINADA, DESHECHA, FALLIDA = 'terminada', 'deshecha', 'fallida'
EN_MARCHA = (PREPARANDO, PROGRAMADA, APLICANDO, REINICIANDO)

#: Un proceso que no escribe en su registro en este tiempo se da por muerto.
MINUTOS_SIN_SENALES = 90

TEXTO_FASE = {
    PREPARANDO: 'Preparando la versión nueva (Orbith sigue funcionando)…',
    PREPARADA: 'Lista para actualizar',
    ERROR_PREPARAR: 'No se pudo preparar',
    PROGRAMADA: 'Cuenta atrás: los usuarios están avisados',
    APLICANDO: 'Actualizando (Orbith está en mantenimiento)…',
    REINICIANDO: 'Reiniciando Orbith con la versión nueva…',
    TERMINADA: 'Actualizada',
    DESHECHA: 'Falló y se deshizo: Orbith sigue con la versión anterior',
    FALLIDA: 'Falló y NO se pudo deshacer: hace falta Informática',
}


# --------------------------------------------------------------------------
# Carpetas y estado
# --------------------------------------------------------------------------

def _base_dir():
    from django.conf import settings
    return Path(settings.BASE_DIR)


def carpeta_de_versiones():
    """La carpeta que contiene a «orbith» (en el servidor, /home/ebm)."""
    return _base_dir().parent


def carpeta_preparada():
    """La versión nueva mientras se prepara; al actualizar pasa a ser /home/ebm/orbith."""
    return ensayo.carpeta() / 'nueva'


def carpeta_de_entornos():
    return ensayo.carpeta() / 'entornos'


def nombre_libre(prefijo):
    """`<prefijo><fecha>`, o con la hora si ese día ya existe (dos cambios el mismo día)."""
    ahora = datetime.now()
    for formato in ('%Y-%m-%d', '%Y-%m-%d_%H%M', '%Y-%m-%d_%H%M%S'):
        ruta = Path(prefijo + ahora.strftime(formato))
        if not ruta.exists():
            return ruta
    raise ensayo.ErrorDeActualizacion('Ya existe %s.' % ruta)


def carpeta_de_respaldos():
    return carpeta_de_versiones() / 'orbith-respaldos'


def _ruta_estado():
    return ensayo.carpeta() / 'estado.json'


def leer_estado():
    try:
        with open(_ruta_estado(), encoding='utf-8') as fichero:
            return json.load(fichero)
    except (OSError, ValueError):
        return {}


def guardar_estado(**cambios):
    """Mezcla `cambios` en el estado y lo escribe de una vez (nunca a medias)."""
    estado = leer_estado()
    estado.update(cambios)
    estado['actualizado'] = time.time()
    ensayo.carpeta().mkdir(parents=True, exist_ok=True)
    temporal = _ruta_estado().with_suffix('.tmp')
    with open(temporal, 'w', encoding='utf-8') as fichero:
        json.dump(estado, fichero, ensure_ascii=False, indent=1)
    os.replace(temporal, _ruta_estado())
    return estado


def estado_actual():
    """El estado, dando por muerto un proceso que dejó de dar señales."""
    estado = leer_estado()
    fase = estado.get('fase')
    if fase in (PREPARANDO, APLICANDO) and time.time() - estado.get('actualizado', 0) > MINUTOS_SIN_SENALES * 60:
        estado = guardar_estado(fase=ERROR_PREPARAR if fase == PREPARANDO else FALLIDA,
                                mensaje='El proceso dejó de dar señales (¿se reinició el servidor?).')
    return estado


def version_como_tupla(version):
    return tuple(int(n) for n in re.findall(r'\d+', version or ''))


class Registro(ensayo.Registro):
    """El registro de una actualización real: cada línea también da señales de vida."""

    def escribir(self, texto=''):
        with open(self.ruta, 'a', encoding='utf-8') as fichero:
            fichero.write(texto + '\n')
        if _ruta_estado().exists():
            guardar_estado()


# --------------------------------------------------------------------------
# El servidor: ¿se puede reiniciar Orbith sin permisos?
# --------------------------------------------------------------------------

def _servicio():
    unidad, _ = ensayo._servicio()
    return unidad


def reinicio_posible():
    """`(True, explicación)` si el servidor arranca Orbith solo tras detenerlo.

    Hace falta que el servicio lo active un socket de systemd (gunicorn.socket): al
    pararse el proceso, el socket sigue escuchando y la siguiente visita lo arranca.
    """
    if not sys.platform.startswith('linux'):
        return False, 'Este equipo no es el servidor Linux: aquí no se puede reiniciar Orbith solo.'
    unidad = _servicio()
    if not unidad:
        return False, 'Orbith no corre dentro de un servicio de systemd.'
    _, activado = ensayo.ejecutar(['systemctl', 'show', unidad, '--property=TriggeredBy', '--value'], timeout=20)
    sockets = [s for s in activado.split() if s.endswith('.socket')]
    if not sockets:
        return False, ('El servicio %s no lo arranca un socket de systemd: si Orbith se detiene, no '
                       'volvería solo. Actualice con la memoria USB.' % unidad)
    codigo, salida = ensayo.ejecutar(['systemctl', 'is-active', sockets[0]], timeout=20)
    if codigo or salida.strip() != 'active':
        return False, 'El socket %s no está activo (%s).' % (sockets[0], salida.strip())
    return True, 'El servicio %s lo arranca %s: al detenerse, la siguiente visita lo arranca.' % (unidad, sockets[0])


def pid_principal():
    """El proceso principal de gunicorn (el que hay que detener), o None."""
    unidad = _servicio() if sys.platform.startswith('linux') else None
    candidatos = []
    if unidad:
        _, salida = ensayo.ejecutar(['systemctl', 'show', unidad, '--property=MainPID', '--value'], timeout=20)
        if salida.strip().isdigit() and int(salida.strip()) > 1:
            candidatos.append(int(salida.strip()))
    candidatos.append(os.getppid())
    for pid in candidatos:
        if _es_gunicorn_mio(pid):
            return pid
    return None


def _es_gunicorn_mio(pid):
    if not sys.platform.startswith('linux'):
        return False
    try:
        orden = Path('/proc/%d/cmdline' % pid).read_bytes().replace(b'\x00', b' ').decode('utf-8', 'replace')
        return 'gunicorn' in orden and os.stat('/proc/%d' % pid).st_uid == os.getuid()
    except OSError:
        return False


def reiniciar_orbith(pid, r, cual='nueva'):
    """Detiene el proceso principal; el socket de systemd lo arranca con la carpeta que
    haya en su sitio (la versión nueva o, al deshacer, la anterior).

    Este proceso muere con él (está dentro del mismo servicio): es lo último que hace.
    """
    if not pid or not _es_gunicorn_mio(pid):
        r.aviso('No se encontró el proceso principal de Orbith: reinicie el servicio a mano '
                '(o pida a Informática que lo haga).')
        return False
    r.bien('Deteniendo el proceso principal de Orbith (%d). La siguiente visita lo arranca '
           'con la versión %s.' % (pid, cual))
    time.sleep(1)
    os.kill(pid, signal.SIGTERM)
    return True


# --------------------------------------------------------------------------
# Procesos aparte
# --------------------------------------------------------------------------

def _lanzar(comando, *argumentos):
    from django.conf import settings
    opciones = ({'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS}
                if os.name == 'nt' else {'start_new_session': True})
    subprocess.Popen([sys.executable, str(Path(settings.BASE_DIR) / 'manage.py'), comando, *map(str, argumentos)],
                     cwd=str(settings.BASE_DIR), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, close_fds=True, **opciones)


def _ocupado():
    estado = estado_actual()
    if estado.get('fase') in EN_MARCHA:
        raise ensayo.ErrorDeActualizacion('Ya hay una actualización en marcha (%s).'
                                          % TEXTO_FASE.get(estado['fase'], estado['fase']))
    if ensayo.ensayo_en_curso():
        raise ensayo.ErrorDeActualizacion('Hay un ensayo en marcha. Espere a que termine.')


def lanzar_preparacion(paquete, usuario=''):
    paquete = Path(paquete)
    if paquete.parent.resolve() != ensayo.subidas().resolve() or not ensayo.PATRON_PAQUETE.match(paquete.name):
        raise ensayo.ErrorDeActualizacion('Ese paquete no está entre los subidos.')
    _ocupado()
    from core.changelog import ORBITH_VERSION
    nombre = 'actualizacion-%s.log' % datetime.now().strftime('%Y-%m-%d_%H%M%S')
    guardar_estado(fase=PREPARANDO, registro=nombre, paquete=paquete.name, usuario=usuario,
                   version_anterior=ORBITH_VERSION, version=None, mensaje='')
    _lanzar('preparar_actualizacion', paquete, nombre)
    return nombre


def programar(ahora, usuario=''):
    """Avisa del mantenimiento (o lo activa) y arranca el proceso que aplica."""
    from django.utils import timezone

    from usuarios import mantenimiento

    estado = estado_actual()
    if estado.get('fase') != PREPARADA:
        raise ensayo.ErrorDeActualizacion('Primero prepare la versión nueva.')
    if not Path(estado.get('carpeta_preparada', '')).is_dir():
        raise ensayo.ErrorDeActualizacion('La versión preparada ya no está: prepárela otra vez.')
    if ahora:
        mantenimiento.activar_ya()
        hora = timezone.now()
    else:
        hora = mantenimiento.avisar()
    guardar_estado(fase=PROGRAMADA, hora_corte=hora.timestamp(), pid_principal=pid_principal(),
                   usuario=usuario, mensaje='')
    _lanzar('aplicar_actualizacion')
    return hora


def cancelar():
    """Cancela la cuenta atrás (antes de que empiece a actualizar)."""
    from usuarios import mantenimiento

    if estado_actual().get('fase') != PROGRAMADA:
        raise ensayo.ErrorDeActualizacion('Ya no se puede cancelar: la actualización ha empezado.')
    guardar_estado(fase=PREPARADA, mensaje='Cuenta atrás cancelada.')
    if not mantenimiento.en_mantenimiento():
        mantenimiento.cancelar_aviso()


def comprobar_tras_reinicio():
    """Lo llama la página: si ya corre la versión nueva, la actualización terminó."""
    from core.changelog import ORBITH_VERSION

    estado = estado_actual()
    if estado.get('fase') == REINICIANDO and estado.get('version') == ORBITH_VERSION:
        Registro(estado['registro']).bien('Orbith %s está en marcha. Terminado: reabra Orbith desde '
                                          'Administración › Usuarios cuando lo haya comprobado.' % ORBITH_VERSION)
        estado = guardar_estado(fase=TERMINADA, terminado=time.time())
    return estado


# --------------------------------------------------------------------------
# 1. Preparar
# --------------------------------------------------------------------------

def _entorno_sin_django():
    entorno = {k: v for k, v in os.environ.items() if not k.startswith('DJANGO_')}
    entorno['PYTHONIOENCODING'] = 'utf-8'
    return entorno


def _python_del_entorno(entorno):
    return str(ensayo._bin(entorno) / ('python.exe' if os.name == 'nt' else 'python'))


def _python_de(carpeta):
    return _python_del_entorno(Path(carpeta) / 'venv')


def programas_mal_enlazados(entorno, carpetas_que_se_mueven):
    """Lista de problemas (vacía si todo va bien) de los programas del entorno de Python.

    Cada programa que instala pip (gunicorn, django-admin…) empieza con una línea que dice
    qué Python usar, con su ruta completa. Si esa ruta está dentro de una carpeta que se
    va a mover o cambiar de nombre, el programa deja de funcionar («no se encuentra»).
    """
    carpeta_bin = ensayo._bin(entorno)
    if not (carpeta_bin / 'gunicorn').is_file():
        return ['No se instaló el programa gunicorn (%s).' % (carpeta_bin / 'gunicorn')]
    prefijos = [str(Path(c)).rstrip('/\\') + '/' for c in carpetas_que_se_mueven]
    problemas = []
    for programa in sorted(carpeta_bin.iterdir()):
        if programa.is_symlink() or not programa.is_file():
            continue
        try:
            with open(programa, 'rb') as fichero:
                cabecera = fichero.read(1024).decode('utf-8', 'replace')
        except OSError:
            continue
        if not cabecera.startswith('#!'):
            continue
        for prefijo in prefijos:
            if prefijo in cabecera:
                problemas.append('%s usa un Python dentro de %s' % (programa.name, prefijo))
                break
    return problemas


def _borrar_preparadas_anteriores():
    for vieja in [carpeta_preparada(), *ensayo.carpeta().glob('nueva-temporal-*')]:
        if vieja.is_dir() and not vieja.is_symlink():
            shutil.rmtree(vieja, ignore_errors=True)


def preparar(paquete, nombre_registro):
    from django.conf import settings

    from core.changelog import ORBITH_VERSION

    r = Registro(nombre_registro)
    paquete = Path(paquete)
    try:
        r.escribir('ACTUALIZACIÓN DE ORBITH · %s en uso · %s'
                   % (ORBITH_VERSION, datetime.now().strftime('%d/%m/%Y %H:%M:%S')))
        r.escribir('Paquete: %s (%s, huella %s)' % (paquete.name, ensayo._mb(paquete.stat().st_size),
                                                  ensayo.huella(paquete)))
        r.escribir('Fase 1, preparar: Orbith sigue funcionando; no se toca su carpeta ni su base.')

        r.paso('¿Puede Orbith reiniciarse solo en este servidor?')
        posible, explicacion = reinicio_posible()
        if posible:
            r.bien(explicacion)
        elif settings.DEBUG:
            r.aviso(explicacion + ' (DEBUG: se sigue, para probar; habrá que reiniciar a mano).')
        else:
            r.mal(explicacion)
            return _fallo_preparar(r, explicacion)

        if posible and not pid_principal():
            r.mal('No se encuentra el proceso principal de Orbith: no se podría reiniciar.')
            return _fallo_preparar(r, 'No se encuentra el proceso principal de Orbith.')

        r.paso('Espacio y programas')
        libre = shutil.disk_usage(carpeta_de_versiones()).free
        if libre < 3 * paquete.stat().st_size + 1024 ** 3:
            r.mal('Queda poco espacio en %s: %s.' % (carpeta_de_versiones(), ensayo._mb(libre)))
            return _fallo_preparar(r, 'Poco espacio en disco.')
        r.bien('Libre: %s.' % ensayo._mb(libre))
        for programa in ('pg_dump', 'pg_restore'):
            if not shutil.which(programa):
                r.mal('No se encuentra %s: sin él no se puede copiar la base.' % programa)
                return _fallo_preparar(r, 'Falta %s.' % programa)
        r.bien('pg_dump y pg_restore disponibles.')

        r.paso('Abrir el paquete')
        _borrar_preparadas_anteriores()
        temporal = ensayo.carpeta() / ('nueva-temporal-%s' % datetime.now().strftime('%H%M%S'))
        temporal.mkdir(parents=True)
        try:
            extraida = ensayo._extraer(paquete, temporal)
        except (ensayo.ErrorDeActualizacion, tarfile.TarError, OSError, EOFError) as exc:
            shutil.rmtree(temporal, ignore_errors=True)
            r.mal('No se pudo abrir el paquete: %s' % exc)
            return _fallo_preparar(r, 'El paquete no se pudo abrir.')
        version = ensayo._version_de(extraida)
        if not version or version_como_tupla(version) <= version_como_tupla(ORBITH_VERSION):
            shutil.rmtree(temporal, ignore_errors=True)
            r.mal('El paquete trae la versión %s y en uso está la %s: solo se puede actualizar a una '
                  'versión más nueva.' % (version or 'desconocida', ORBITH_VERSION))
            return _fallo_preparar(r, 'La versión del paquete no es más nueva.')
        nueva = carpeta_preparada()
        extraida.rename(nueva)
        shutil.rmtree(temporal, ignore_errors=True)
        r.bien('Versión %s (en uso: %s), en %s.' % (version, ORBITH_VERSION, nueva))
        guardar_estado(version=version, carpeta_preparada=str(nueva))

        r.paso('Comprobar que el paquete está entero (lista de huellas)')
        problemas = ensayo.comprobar_manifiesto(nueva)
        if problemas:
            r.mal('El paquete no está entero:', '\n'.join(problemas[:30]))
            return _fallo_preparar(r, 'El paquete está dañado.')
        r.bien('Todos los archivos coinciden con su huella.')

        r.paso('Configuración: copiar core/.env de la versión en uso')
        shutil.copy2(_base_dir() / 'core' / '.env', nueva / 'core' / '.env')
        r.bien('Copiado (no se muestra su contenido).')

        r.paso('Entorno de Python e instalación de paquetes SIN internet')
        entorno_python = carpeta_de_entornos() / datetime.now().strftime('%Y-%m-%d_%H%M%S')
        entorno_python.parent.mkdir(parents=True, exist_ok=True)
        codigo, salida = ensayo.ejecutar([ensayo._python_base(), '-m', 'venv', str(entorno_python)], timeout=600)
        if codigo:
            r.mal('No se pudo crear el entorno de Python.', salida)
            return _fallo_preparar(r, 'No se pudo crear el entorno de Python.')
        try:
            os.symlink(entorno_python, nueva / 'venv', target_is_directory=True)
        except OSError as exc:
            if os.name != 'nt':
                r.mal('No se pudo enlazar el entorno de Python en la carpeta nueva: %s' % exc)
                return _fallo_preparar(r, 'No se pudo enlazar el entorno de Python.')
            # Windows (solo en el PC del desarrollador, para probar): sin permiso para
            # crear enlaces, el entorno se mueve dentro de la carpeta nueva.
            shutil.move(str(entorno_python), str(nueva / 'venv'))
            entorno_python = nueva / 'venv'
        guardar_estado(entorno=str(entorno_python))
        # El Python se llama por la ruta del entorno, que nunca cambia de nombre, y no por
        # «nueva/venv»: pip escribe esa ruta en la primera línea de cada programa (gunicorn…)
        # y «nueva» deja de existir al cambiar las carpetas (fallo del 21-12-2026).
        python = _python_del_entorno(entorno_python)
        codigo, salida = ensayo.ejecutar([python, '-m', 'pip', 'install', '--no-index',
                                          '--find-links=%s' % (nueva / 'despliegue' / 'paquetes'),
                                          '-r', str(nueva / 'requirements.txt')], timeout=1800)
        if codigo:
            r.mal('No se pudieron instalar los paquetes de Python.', salida)
            return _fallo_preparar(r, 'No se pudieron instalar los paquetes de Python.')
        if os.name != 'nt':
            problemas = programas_mal_enlazados(entorno_python, [nueva, _base_dir()])
            if problemas:
                r.mal('Algún programa del entorno nuevo dejaría de funcionar al cambiar las carpetas.',
                      '\n'.join(problemas))
                return _fallo_preparar(r, 'Los programas del entorno nuevo apuntan a una carpeta que se mueve.')
        r.bien('Paquetes instalados.')

        entorno = _entorno_sin_django()
        r.paso('Comprobar la versión nueva (manage.py check)')
        codigo, salida = ensayo.ejecutar([python, 'manage.py', 'check'], timeout=600, entorno=entorno, cwd=nueva)
        if codigo:
            r.mal('La versión nueva no pasa la comprobación.', salida)
            return _fallo_preparar(r, 'La versión nueva no pasa la comprobación.')
        r.bien('Sin problemas.')

        r.paso('Archivos estáticos de la versión nueva')
        codigo, salida = ensayo.ejecutar([python, 'manage.py', 'collectstatic', '--noinput'], timeout=900,
                                         entorno=entorno, cwd=nueva)
        if codigo:
            r.mal('Falló collectstatic.', salida)
            return _fallo_preparar(r, 'Fallaron los archivos estáticos.')
        r.bien((salida.strip().splitlines() or ['Hecho.'])[-1])

        r.paso('Cambios de la base que hará (solo se listan; se aplican al actualizar)')
        codigo, salida = ensayo.ejecutar([python, 'manage.py', 'migrate', '--plan'], timeout=600,
                                         entorno=entorno, cwd=nueva)
        if codigo:
            r.mal('No se pudo calcular la lista de cambios de la base.', salida)
            return _fallo_preparar(r, 'No se pudo calcular la lista de cambios de la base.')
        r.escribir('      ' + (salida.strip() or '(ninguno)').replace('\n', '\n      '))

        r.escribir('')
        r.escribir('=' * 100)
        r.escribir('PREPARADA: Orbith %s está lista. Pulse «Actualizar» en la página.' % version)
        guardar_estado(fase=PREPARADA, mensaje='')
    except Exception as exc:   # cualquier fallo inesperado queda en el registro
        import traceback
        r.mal('Fallo inesperado al preparar: %s' % exc, traceback.format_exc())
        _fallo_preparar(r, 'Fallo inesperado al preparar.')


def _fallo_preparar(r, mensaje):
    r.escribir('')
    r.escribir('=' * 100)
    r.escribir('NO SE PREPARÓ: %s Orbith sigue igual, no se ha tocado nada.' % mensaje)
    guardar_estado(fase=ERROR_PREPARAR, mensaje=mensaje)


# --------------------------------------------------------------------------
# 2. Aplicar
# --------------------------------------------------------------------------

def _conexion_pg():
    from django.conf import settings
    base = settings.DATABASES['default']
    con = ['-U', base['USER']] + (['-h', base['HOST']] if base.get('HOST') else []) \
        + (['-p', str(base['PORT'])] if base.get('PORT') else [])
    return base['NAME'], con, dict(os.environ, PGPASSWORD=base.get('PASSWORD') or '')


def _copiar_base(version, r):
    nombre, con, entorno = _conexion_pg()
    carpeta_de_respaldos().mkdir(parents=True, exist_ok=True)
    copia = carpeta_de_respaldos() / ('orbith_antes_%s_%s.dump' % (version, datetime.now().strftime('%Y%m%d_%H%M%S')))
    codigo, salida = ensayo.ejecutar([shutil.which('pg_dump') or 'pg_dump', '-Fc', *con, '-d', nombre,
                                      '-f', str(copia)], timeout=3600, entorno=entorno)
    if codigo:
        r.mal('No se pudo copiar la base.', salida)
        return None
    codigo, lista = ensayo.ejecutar([shutil.which('pg_restore') or 'pg_restore', '-l', str(copia)], timeout=600)
    if codigo or 'TABLE DATA' not in lista:
        r.mal('La copia de la base no se puede leer.', lista)
        return None
    r.bien('Copia de la base: %s (%s).' % (copia, ensayo._mb(copia.stat().st_size)))
    return copia


def _tablas_de_la_copia(copia):
    _, lista = ensayo.ejecutar([shutil.which('pg_restore') or 'pg_restore', '-l', str(copia)], timeout=600)
    return set(re.findall(r'^\d+; \d+ \d+ TABLE public (\S+) ', lista, re.M))


def deshacer_base(copia, r):
    """Deja la base EXACTAMENTE como en la copia: borra las tablas que creó la
    actualización y restaura el resto en una sola transacción."""
    from django.db import connection

    nombre, con, entorno = _conexion_pg()
    try:
        en_copia = _tablas_de_la_copia(copia)
        if not en_copia:
            r.mal('La copia de la base no trae tablas: no se puede deshacer.')
            return False
        connection.close()
        with connection.cursor() as cursor:
            cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            sobrantes = sorted({t[0] for t in cursor.fetchall()} - en_copia)
            for tabla in sobrantes:
                cursor.execute('DROP TABLE IF EXISTS "%s" CASCADE' % tabla.replace('"', ''))
        if sobrantes:
            r.bien('Tablas nuevas quitadas: %s.' % ', '.join(sobrantes))
        connection.close()
    except Exception as exc:
        r.mal('No se pudieron quitar las tablas nuevas: %s' % exc)
        return False
    codigo, salida = ensayo.ejecutar([shutil.which('pg_restore') or 'pg_restore', '--clean', '--if-exists',
                                      '--no-owner', '--no-privileges', '--single-transaction', *con,
                                      '-d', nombre, str(copia)], timeout=3600, entorno=entorno)
    if codigo:
        r.mal('No se pudo restaurar la copia de la base.', salida)
        return False
    r.bien('Base de datos restaurada desde %s.' % copia.name)
    return True


def _copiar_carpeta_si_esta_dentro(ruta, nueva, nombre, r):
    """Fotos y registro de errores: se copian si viven DENTRO de la carpeta de Orbith."""
    ruta, base = Path(ruta), _base_dir()
    try:
        relativa = ruta.resolve().relative_to(base.resolve())
    except ValueError:
        r.bien('%s: fuera de la carpeta de Orbith (%s), no hay que copiar.' % (nombre, ruta))
        return
    if not ruta.is_dir():
        r.bien('%s: no hay nada que copiar.' % nombre)
        return
    shutil.copytree(ruta, nueva / relativa, dirs_exist_ok=True)
    r.bien('%s: copiado.' % nombre)


def _probar_arranque(carpeta, r):
    """¿Arranca la versión nueva YA en su sitio? Carga Orbith y pide la página de entrada."""
    from django.conf import settings

    host = next((h for h in settings.ALLOWED_HOSTS if h and '*' not in h), 'localhost').lstrip('.')
    python = _python_de(carpeta)
    entorno = _entorno_sin_django()
    codigo, salida = ensayo.ejecutar([python, 'manage.py', 'check'], timeout=600, entorno=entorno, cwd=carpeta)
    if codigo:
        r.mal('La versión nueva no pasa la comprobación en su sitio.', salida)
        return False
    prueba = ('import os, sys; sys.path.insert(0, os.getcwd()); '
              'os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings"); '
              'from core.wsgi import application; from django.test import Client; '
              'r = Client().get("/accounts/login/", HTTP_HOST=%r, secure=True); '
              'print("respuesta", r.status_code); sys.exit(0 if r.status_code < 500 else 1)' % host)
    codigo, salida = ensayo.ejecutar([python, '-c', prueba], timeout=300, entorno=entorno, cwd=carpeta)
    if codigo:
        r.mal('La versión nueva no arranca.', salida)
        return False
    if sys.platform.startswith('linux'):
        codigo, salida = ensayo.ejecutar([str(Path(carpeta) / 'venv' / 'bin' / 'gunicorn'), '--version'], timeout=60)
        if codigo:
            r.mal('El programa gunicorn de la versión nueva no funciona.', salida)
            return False
    r.bien('La versión nueva arranca y responde.')
    return True


def _cerrar_conexion():
    """Conexión a la base nueva en cada consulta del proceso largo (y ninguna abierta
    al cambiar las carpetas)."""
    from django.db import connection
    connection.close()


def _esperar_la_hora(r):
    """True si llegó la hora y Orbith está en mantenimiento; False si se canceló."""
    from usuarios import mantenimiento

    while True:
        estado = leer_estado()
        if estado.get('fase') != PROGRAMADA:
            r.escribir('Cuenta atrás cancelada: no se actualiza.')
            return False
        if time.time() >= estado.get('hora_corte', 0):
            break
        # «Ahora» pulsado en Usuarios: no se espera al final de la cuenta atrás.
        _cerrar_conexion()
        if mantenimiento.en_mantenimiento():
            r.escribir('Mantenimiento activado antes de tiempo: se empieza ya.')
            return True
        time.sleep(3)
    for _ in range(10):
        _cerrar_conexion()
        if mantenimiento.en_mantenimiento():
            return True
        if leer_estado().get('fase') != PROGRAMADA:
            break
        time.sleep(1)
    r.escribir('El mantenimiento se canceló desde Usuarios: no se actualiza.')
    guardar_estado(fase=PREPARADA, mensaje='Se canceló el aviso de mantenimiento.')
    return False


def aplicar():
    estado = leer_estado()
    r = Registro(estado['registro'])
    version, nueva = estado.get('version'), Path(estado.get('carpeta_preparada', ''))
    base = _base_dir()
    r.paso('Fase 2: cuenta atrás hasta las %s' % datetime.fromtimestamp(estado.get('hora_corte', time.time()))
           .strftime('%H:%M:%S'))
    if not _esperar_la_hora(r):
        return
    guardar_estado(fase=APLICANDO)
    copia = None
    try:
        r.paso('Orbith en mantenimiento: empieza la actualización a %s' % version)
        if not nueva.is_dir():
            r.mal('La versión preparada ya no está en %s.' % nueva)
            return _fallo_sin_tocar(r, 'La versión preparada desapareció.')

        r.paso('Copia de la base de datos')
        copia = _copiar_base(version, r)
        if copia is None:
            return _fallo_sin_tocar(r, 'No se pudo copiar la base.')
        guardar_estado(copia=str(copia))

        r.paso('Fotos y registro de errores')
        from django.conf import settings
        _copiar_carpeta_si_esta_dentro(settings.MEDIA_ROOT, nueva, 'Fotos (media)', r)
        _copiar_carpeta_si_esta_dentro(settings.CARPETA_REGISTRO_ERRORES, nueva, 'Registro de errores', r)

        python = _python_de(nueva)
        entorno = _entorno_sin_django()
        r.paso('Aplicar los cambios de la base (migrate)')
        codigo, salida = ensayo.ejecutar([python, 'manage.py', 'migrate', '--noinput'], timeout=3600,
                                         entorno=entorno, cwd=nueva)
        r.escribir('      ' + sin_vacias(salida)[-6000:].replace('\n', '\n      '))
        if codigo:
            r.mal('Los cambios de la base fallaron.')
            return _deshacer(r, copia, None, 'Fallaron los cambios de la base.')
        codigo, salida = ensayo.ejecutar([python, 'manage.py', 'showmigrations', '--plan'], timeout=600,
                                         entorno=entorno, cwd=nueva)
        if codigo or '[ ]' in salida:
            r.mal('Quedan cambios de la base sin aplicar.', salida)
            return _deshacer(r, copia, None, 'Quedaron cambios de la base sin aplicar.')
        r.bien('Todos los cambios de la base aplicados.')

        r.paso('Tareas de la versión nueva (no detienen la actualización)')
        for orden in (['reparar_tipos_historico', '--aplicar'], ['poner_avisos_al_dia']):
            codigo, salida = ensayo.ejecutar([python, 'manage.py', *orden], timeout=1800, entorno=entorno, cwd=nueva)
            if codigo:
                r.aviso('%s no se pudo hacer (Orbith funciona igual): %s' % (orden[0], salida.strip()[-500:]))
            else:
                r.bien('%s: hecho.' % orden[0])

        r.paso('Cambiar la carpeta de Orbith por la nueva')
        _cerrar_conexion()
        anterior = nombre_libre(str(carpeta_de_versiones() / 'orbith-'))
        os.rename(base, anterior)
        try:
            os.rename(nueva, base)
        except OSError as exc:
            os.rename(anterior, base)
            r.mal('No se pudo poner la carpeta nueva en su sitio: %s' % exc)
            return _deshacer(r, copia, None, 'No se pudieron cambiar las carpetas.')
        guardar_estado(carpeta_anterior=str(anterior))
        r.bien('%s → %s (la versión anterior queda intacta ahí).' % (base, anterior))
        r.bien('%s → %s' % (nueva, base))

        r.paso('Probar que la versión nueva arranca')
        if not _probar_arranque(base, r):
            return _deshacer(r, copia, anterior, 'La versión nueva no arranca.')

        r.escribir('')
        r.escribir('=' * 100)
        r.escribir('ACTUALIZADA A %s. Falta reiniciar Orbith.' % version)
        guardar_estado(fase=REINICIANDO, mensaje='')
        r.paso('Reiniciar Orbith')
        reiniciar_orbith(leer_estado().get('pid_principal'), r)
    except Exception as exc:
        import traceback
        r.mal('Fallo inesperado: %s' % exc, traceback.format_exc())
        if copia is not None and leer_estado().get('fase') == APLICANDO:
            anterior = leer_estado().get('carpeta_anterior')
            _deshacer(r, copia, Path(anterior) if anterior else None, 'Fallo inesperado.')
        elif leer_estado().get('fase') == APLICANDO:
            _fallo_sin_tocar(r, 'Fallo inesperado.')


def sin_vacias(texto):
    return '\n'.join(l for l in (texto or '').splitlines() if l.strip())


def _fallo_sin_tocar(r, mensaje):
    r.escribir('')
    r.escribir('=' * 100)
    r.escribir('NO SE ACTUALIZÓ: %s No se tocó ni la carpeta ni la base. Orbith sigue en mantenimiento: '
               'reábralo desde Administración › Usuarios.' % mensaje)
    guardar_estado(fase=DESHECHA, mensaje=mensaje)


def _deshacer(r, copia, anterior, mensaje):
    """Devuelve la carpeta (si ya se cambió) y la base a como estaban."""
    base = _base_dir()
    r.paso('DESHACER: volver a la versión anterior')
    carpetas_bien = True
    if anterior is not None and Path(anterior).is_dir():
        try:
            fallida = nombre_libre(str(ensayo.carpeta() / 'fallida-'))
            os.rename(base, fallida)
            os.rename(anterior, base)
            r.bien('Carpeta anterior otra vez en %s (la nueva queda en %s).' % (base, fallida))
        except OSError as exc:
            carpetas_bien = False
            r.mal('No se pudo devolver la carpeta anterior: %s' % exc)
    base_bien = deshacer_base(Path(copia), r)
    r.escribir('')
    r.escribir('=' * 100)
    if carpetas_bien and base_bien:
        r.escribir('DESHECHO: %s Orbith sigue con la versión anterior, tal como estaba, y en mantenimiento: '
                   'reábralo desde Administración › Usuarios. Envíe este registro a Juan.' % mensaje)
        guardar_estado(fase=DESHECHA, mensaje=mensaje)
        if anterior is not None:
            # Algún proceso de Orbith pudo cargar ya la versión nueva: se reinicia para
            # que todos vuelvan a la anterior.
            reiniciar_orbith(leer_estado().get('pid_principal'), r, cual='anterior')
    else:
        r.escribir('NO SE PUDO DESHACER DEL TODO: %s Pida a Informática que siga «SI ALGO FALLA» de '
                   'INSTALAR.txt con esta copia de la base: %s' % (mensaje, copia))
        guardar_estado(fase=FALLIDA, mensaje=mensaje)
