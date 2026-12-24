import os
from pathlib import Path
import environ

BASE_DIR = Path(__file__).resolve().parent.parent

# Definimos el esquema (NombreVariable=(Tipo, ValorPorDefecto)) al instanciar
# El valor por defecto de DEBUG es False A PROPÓSITO: si `core/.env` se pierde o
# se despliega sin él, el sistema debe arrancar en modo seguro. Con `True` como
# defecto, producción mostraría trazas completas (rutas de ficheros, versiones,
# fragmentos de configuración) ante cualquier error. El entorno local define
# DEBUG=True en su propio .env, así que el desarrollo no cambia.
env = environ.Env(
    DEBUG=(bool, False)
)
env.read_env(BASE_DIR / "core" / ".env", encoding="utf-8")


SECRET_KEY = env('SECRET_KEY')
DEBUG = env('DEBUG')  # Limpio y sin errores: toma el tipo y default definidos arriba

#SECRET_KEY = 'django-insecure-ee#a$ki#9h1=@&4o8u^e4aih+0g-=c5h+yrx0n2i-bgiwjnxe_'
#DEBUG = True
ALLOWED_HOSTS = ['*']
EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

AUTH_USER_MODEL = 'usuarios.CustomUser'

# Application definition
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'import_export',
    'django_htmx',
    #?APLICACIONES
    'bolsa', 'contratos', 'strorganizativa', 'nomencladores',
    'notificaciones', 'dashboard', 'configuracion', 'usuarios', 'auditoria',
    'solicitudes', 'informes',  'informe_inteligente', 'informes_anexo',
    'soporte', 'subsanacion', 'cierres', 'progreso', 'prenomina', 'ranking',
    # Orbith en el teléfono: solo consulta (23-12-2026).
    'movil',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    # WhiteNoise comprime los ficheros ESTÁTICOS, pero no el HTML que genera
    # Django, y aquí las páginas son grandes: el Gestor de Plantilla son 270 KB
    # y el Dashboard 229 KB, que comprimidos bajan a ~55 KB y ~45 KB (un 80%
    # menos en CADA navegación). Con conexiones lentas es la diferencia más
    # grande que se puede conseguir con una sola línea.
    #
    # Va después de SecurityMiddleware y antes de WhiteNoise, que es el orden
    # que documenta Django. Las respuestas ya comprimidas (o demasiado cortas
    # para que compense) las deja intactas, así que las exportaciones a Excel y
    # Word no se ven afectadas.
    'django.middleware.gzip.GZipMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django_htmx.middleware.HtmxMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.auth.middleware.LoginRequiredMiddleware',
    # La sesión abierta desde el teléfono solo abre `/movil/` (23-12-2026).
    'movil.middleware.SesionTelefonoMiddleware',
    'auditoria.middleware.CurrentUserMiddleware',
    # Marca «con permiso especial» en Auditoría, limpia en cada petición (25-10-2026).
    'usuarios.permisos_especiales.PermisoEspecialMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    # Recoge los logros de la Guía de la petición y los entrega en una cookie
    # (ver su docstring). Va ANTES de DeteccionExportacionMiddleware para que
    # los logros de una exportación también se recojan.
    'progreso.middleware.LogrosGuiaMiddleware',
    'progreso.middleware.DeteccionExportacionMiddleware',
    # Ranking Mensual: cierra el mes el día 1 y cuenta las descargas.
    'ranking.middleware.RankingMiddleware',
    # Al final a propósito: ver docstring de ControlAccesoMiddleware.
    'usuarios.middleware.ControlAccesoMiddleware',
]

ROOT_URLCONF = 'core.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [os.path.join(BASE_DIR, 'templates')],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'core.context_processors.orbith',
            ],
            # `core` no es una app instalada (es el paquete de configuración), así
            # que sus etiquetas de plantilla no se descubren solas: hay que
            # registrarlas aquí para poder hacer `{% load estaticos %}`.
            'libraries': {
                'estaticos': 'core.templatetags.estaticos',
                # Sigla y color globales del sexo, del nivel educacional y de la
                # categoría ocupacional. Los usan plantillas de varios módulos,
                # así que viven en `core` y no en ninguno de ellos.
                'presentacion': 'core.templatetags.presentacion',
                # Pie común de las tablas (base/partials/tabla_paginacion.html).
                'paginacion': 'core.templatetags.paginacion',
            },
        },
    },
]

WSGI_APPLICATION = 'core.wsgi.application'


# Database
# https://docs.djangoproject.com/en/5.1/ref/settings/#databases

# DATABASES = {
#     'default': {
#         'ENGINE': 'django.db.backends.sqlite3',
#         'NAME': BASE_DIR / 'db.sqlite3',
#     }
# }

# Las credenciales viven en `core/.env` (ignorado por git). Antes estaban aquí en
# texto plano y viajaban en cada commit.
# `CONN_MAX_AGE` reutiliza la conexión durante un minuto en vez de abrir y
# cerrar una por CADA petición. Importa especialmente en Windows: allí cada
# conexión nueva obliga a PostgreSQL a CREAR UN PROCESO que debe reengancharse
# al segmento de memoria compartida. Es el mecanismo exacto que falla cuando el
# sistema se queda sin memoria confirmable («could not reattach to shared
# memory ... error code 1455»).
#
# `CONN_HEALTH_CHECKS` es obligatorio si se reutilizan conexiones: comprueba que
# la conexión guardada sigue viva antes de usarla. Sin esto, tras un reinicio
# del servicio de PostgreSQL la aplicación seguiría intentando una conexión
# muerta y devolvería errores hasta que caducara el minuto.
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': env('DATABASE_NAME'),
        'USER': env('DATABASE_USER'),
        'PASSWORD': env('DATABASE_PASSWORD'),
        'HOST': env('DATABASE_HOST'),
        'PORT': env('DATABASE_PORT'),
        'CONN_MAX_AGE': 60,
        'CONN_HEALTH_CHECKS': True,
    }
}


# Password validation
# https://docs.djangoproject.com/en/5.1/ref/settings/#auth-password-validators

# Reglas de contraseña. Apuntan a `usuarios.validadores` y no directamente a los
# de Django porque estos emitían sus mensajes en el idioma de LANGUAGE_CODE
# ('en-us' hasta el 19-11-2026), y en Orbith todo mensaje va en español: al dar de alta una
# cuenta se leía "This password is too common.". Las subclases reutilizan la
# lógica de Django intacta —incluida la lista de 20.000 contraseñas comunes— y
# solo sustituyen el texto. Ver el docstring de ese módulo.
#
# Declararlas AQUÍ es lo que hace que se apliquen solas en los TRES sitios donde
# se fija una contraseña: el alta de usuario, el cambio desde «Mi Perfil» y el
# panel de administración de Django. Antes cada uno aplicaba reglas distintas, y
# el cambio aceptaba claves que el alta rechazaba (`Password1` entre ellas).
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'usuarios.validadores.NoParecidaAlUsuario'},
    {
        'NAME': 'usuarios.validadores.LongitudMinima',
        # Explícito aunque coincida con el defecto de Django: es el número que
        # aparece en el mensaje que lee el usuario.
        'OPTIONS': {'min_length': 8},
    },
    {'NAME': 'usuarios.validadores.NoDemasiadoComun'},
    {'NAME': 'usuarios.validadores.NoSoloNumeros'},
    # Regla propia de Orbith: Django no la trae. Ya se exigía en el cambio de
    # contraseña; ahora alcanza también al alta y al panel de administración.
    {'NAME': 'usuarios.validadores.MayusculaYDigito'},
]


# Internationalization
# https://docs.djangoproject.com/en/5.1/topics/i18n/

# Español desde el 19-11-2026: todo lo que escribe Django sale en español. Sus
# formatos de fecha y número los ajusta `core/formatos/es/formats.py` para que no
# cambie nada de lo que ya funcionaba (fechas internas aaaa-mm-dd, punto decimal).
LANGUAGE_CODE = 'es'
FORMAT_MODULE_PATH = ['core.formatos']
TIME_ZONE = 'America/Havana'
USE_I18N = True
USE_TZ = True


# Configuración de archivos estáticos y multimedia
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

# OJO: `STATICFILES_STORAGE` (el ajuste antiguo) fue ELIMINADO en Django 5.1 y
# este proyecto va por Django 5.2, así que estaba ahí sin efecto ninguno: el
# almacenamiento real era el `StaticFilesStorage` de serie. Consecuencias en
# producción, que es donde se notaba la lentitud al pulsar en la barra lateral:
#
#   * Sin precompresión: WhiteNoise servía los ficheros en crudo. Solo
#     `vendor/css/core.css` son 959 KB que comprimidos bajan a ~110 KB.
#   * Sin nombres con hash: WhiteNoise no puede marcar los ficheros como
#     "inmutables", así que el navegador revalidaba los ~30 estáticos de cada
#     página EN CADA NAVEGACIÓN. Con hash pasan a `Cache-Control: immutable`
#     durante un año y, de la segunda página en adelante, no se descarga nada.
#
# El almacenamiento con manifiesto exige que todo `{% static %}` apunte a un
# fichero que exista: si falta uno, `collectstatic` falla en el despliegue en
# lugar de dejar un 404 silencioso en producción. `core.storages` es ese
# almacenamiento de WhiteNoise con una única excepción documentada: los mapas de
# código (`*.map`), que varias librerías de terceros mencionan sin incluirlos.
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "core.storages.AlmacenEstaticosOrbith",
    },
}
MEDIA_URL = '/media/'
# Los ficheros SUBIDOS (logo de la empresa, avatares, imágenes de los reportes)
# no están en git: si cada actualización sustituye la carpeta del proyecto, se
# pierden (puntos 4 y 9 de las inconformidades, 24-10-2026). Con MEDIA_DIR en
# `core/.env` viven en una carpeta FUERA del proyecto que ninguna actualización
# toca, por ejemplo `MEDIA_DIR=/srv/orbith_media`. Sin esa línea, todo sigue como
# siempre (`media/` dentro del proyecto).
MEDIA_ROOT = Path(env('MEDIA_DIR', default=str(BASE_DIR / "media")))

# El default de Django (2.5 MB) se queda corto para el reporte de problemas,
# que admite hasta 4 imágenes de 2 MB cada una más el texto del mensaje.
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024  # 10 MB
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024  # 10 MB

# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# core/settings.py

if DEBUG:
    # Desarrollo (local)
    SECURE_SSL_REDIRECT = False
    SESSION_COOKIE_SECURE = False
    CSRF_COOKIE_SECURE = False

    # Tunel temporal (cloudflared) para que alguien fuera de la red revise el
    # portatil sin publicarlo permanentemente. Cloudflare termina el HTTPS en
    # su borde y reenvia a este runserver por HTTP simple, asi que:
    #
    # 1. Django recibe un Origin "https://..." en una peticion que el ve como
    #    insegura -> sin CSRF_TRUSTED_ORIGINS la verificacion de CSRF falla
    #    con "Origin checking failed", que es exactamente el error que
    #    aparecio al usar el tunel.
    # 2. SECURE_PROXY_SSL_HEADER hace que Django confie en el encabezado
    #    X-Forwarded-Proto que cloudflared SI envia, y trate la peticion como
    #    HTTPS de verdad (request.is_secure() == True).
    #
    # El comodin cubre cualquier subdominio de trycloudflare.com: un "quick
    # tunnel" genera uno aleatorio distinto cada vez que se arranca. No afecta
    # a produccion: esta rama solo se activa con DEBUG=True.
    CSRF_TRUSTED_ORIGINS = ['https://*.trycloudflare.com']
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
else:
    # Producción
    ALLOWED_HOSTS = ['orbith.eleccmg.une.cu', 'localhost']  # sin "https://"

    CSRF_TRUSTED_ORIGINS = ['https://orbith.eleccmg.une.cu']

    # Sin EMAIL_HOST configurado en ningún sitio y sin un solo send_mail() en
    # todo el proyecto, el backend SMTP era configuración muerta que solo
    # sugería una salida a Internet inexistente. Producción usa el mismo
    # backend de consola fijado arriba: coherente con el requisito de
    # funcionar 100% offline en la intranet.

    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_BROWSER_XSS_FILTER = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_REDIRECT_EXEMPT = []
    SECURE_SSL_REDIRECT = True
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

    # SOLO Postgres en prod (sin duplicados). Producción REDEFINE el diccionario
    # entero, así que `CONN_MAX_AGE` y `CONN_HEALTH_CHECKS` hay que repetirlos
    # aquí: sin esto, la mejora solo existiría en desarrollo, que es justo donde
    # menos falta hace. Ver la nota larga en el bloque de arriba.
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': env('DATABASE_NAME'),
            'USER': env('DATABASE_USER'),
            'PASSWORD': env('DATABASE_PASSWORD'),
            'HOST': env('DATABASE_HOST'),
            'PORT': env('DATABASE_PORT'),
            'CONN_MAX_AGE': 60,
            'CONN_HEALTH_CHECKS': True,
        }
    }


# =========================================================================
# AUTENTICACIÓN Y SESIÓN
# =========================================================================

# `ModelBackend` con bloqueo por intentos fallidos. Se declara como backend (y no
# solo dentro del formulario del login) para que el bloqueo cubra TODAS las
# puertas, incluida la del panel de administración de Django.
AUTHENTICATION_BACKENDS = [
    'usuarios.backends.BackendConBloqueo',
]

# Techo absoluto de la sesión. La caducidad que se nota en el día a día es la de
# INACTIVIDAD (60 minutos), que aplica `usuarios.middleware.ControlAccesoMiddleware`;
# esto es solo el límite máximo que ninguna sesión puede superar aunque se use sin
# parar. Antes se quedaba en el valor por defecto de Django: DOS SEMANAS.
SESSION_COOKIE_AGE = 12 * 60 * 60  # 12 horas

# La cookie muere al cerrar el navegador. En PCs compartidas es la diferencia
# entre que el siguiente que se siente entre en Recursos Humanos o no.
SESSION_EXPIRE_AT_BROWSER_CLOSE = True

# NO se activa SESSION_SAVE_EVERY_REQUEST: haría que el sondeo automático del
# contador de notificaciones (cada 5 minutos, ver templates/base/navbar.html)
# renovara la sesión para siempre mientras hubiera una pestaña abierta, anulando
# por completo la caducidad por inactividad.

SESSION_COOKIE_HTTPONLY = True   # JavaScript no puede leer la cookie de sesión
SESSION_COOKIE_SAMESITE = 'Lax'  # no viaja en peticiones desde otros sitios
CSRF_COOKIE_SAMESITE = 'Lax'

# Asegúrate de haberlo añadido al final de settings.py
LOGIN_URL = 'login'  # Redirige a login si no autenticado
LOGOUT_REDIRECT_URL = 'login'  # A dónde llevar al cerrar sesión
LOGIN_REDIRECT_URL = '/'  # Redirige a la página principal




# Registro de errores (24-10-2026): un fichero por día en `logs/`, que el
# Administrador consulta en el admin de Django (Soporte → Registro de errores).
# Se puede llevar a otra carpeta con LOG_DIR en `core/.env`. Si la carpeta no se
# puede crear, Orbith arranca igual, solo con la consola. Ver core/registro_errores.py.
from core.registro_errores import configuracion_logging  # noqa: E402

import sys  # noqa: E402

CARPETA_REGISTRO_ERRORES = env('LOG_DIR', default=str(BASE_DIR / 'logs'))
# Las pruebas provocan errores A PROPÓSITO: no deben llenar el registro real.
_EJECUTANDO_PRUEBAS = len(sys.argv) > 1 and sys.argv[1] == 'test'
LOGGING = configuracion_logging(None if _EJECUTANDO_PRUEBAS else CARPETA_REGISTRO_ERRORES)

# Copias completas de la base (18-11-2026): el Administrador las prepara y descarga en
# el admin (Soporte → Copia de la base de datos). Carpeta que Nginx NO sirve; se puede
# llevar a otra con COPIAS_DIR en `core/.env`. Ver core/copia_base.py.
CARPETA_COPIAS_BD = env('COPIAS_DIR', default=str(BASE_DIR / 'copias_bd'))

# Paquetes subidos, registros y carpetas del ensayo de actualización (18-11-2026): el
# Administrador los gestiona en el admin (Soporte → Actualizar Orbith). Nginx no la
# sirve. Se puede llevar a otra con ACTUALIZACIONES_DIR. Ver core/actualizacion.py.
# Desde la 3.12.0 está JUNTO a la carpeta de Orbith (/home/ebm/orbith-actualizaciones) y
# no dentro: la actualización desde la web cambia la carpeta de Orbith por la nueva, y
# su estado y su registro tienen que seguir ahí para la versión nueva.
CARPETA_ACTUALIZACIONES = env('ACTUALIZACIONES_DIR',
                              default=str(BASE_DIR.parent / 'orbith-actualizaciones'))
