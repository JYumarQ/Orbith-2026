#!/usr/bin/env bash
# ==========================================================================
#  Arma el paquete de Orbith para el servidor sin internet (desde la 3.10.0).
#  Se ejecuta en el PC del desarrollador (Git Bash), NUNCA en el servidor.
#
#  Uso (desde la carpeta del repositorio, con todo en commit):
#      bash despliegue/armar_paquete.sh
#
#  Deja en ../Orbith-Despliegue/<versión>/ los dos archivos que van en la memoria:
#    - orbith.tar.gz : código del último commit (sin CLAUDE.md, .claude ni este
#                      script) + paquetes de Python en despliegue/paquetes + lista
#                      de huellas despliegue/MANIFIESTO.txt (la comprueba el ensayo
#                      del admin y vale para «sha256sum -c»).
#    - INSTALAR.txt  : la hoja de despliegue/INSTALAR.txt con la huella real del
#                      paquete en lugar de HUELLA_DEL_PAQUETE (UTF-8 con BOM y CRLF,
#                      para que se lea bien en Windows).
#  La versión se lee de core/changelog.py. No lleva contraseñas: core/.env no
#  está en git y el servidor usa el suyo.
# ==========================================================================
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
# Se pueden cambiar con variables de entorno (por ejemplo, para probar el script).
DESPLIEGUE="${DESPLIEGUE:-$(cd "$REPO/.." && pwd)/Orbith-Despliegue}"
RUEDAS="${RUEDAS:-$DESPLIEGUE/fuentes/paquetes-python-linux-py312.tar.gz}"
PYTHON="${PYTHON:-$REPO/.venv/Scripts/python.exe}"

cd "$REPO"
git diff --quiet HEAD || { echo "Hay cambios sin commit: el paquete sale del último commit. Haga commit primero."; exit 1; }
[ -f "$RUEDAS" ] || { echo "No encuentro los paquetes de Python: $RUEDAS"; exit 1; }

# La misma lectura que el ensayo del admin: la primera versión de la lista CHANGELOG.
VERSION="$("$PYTHON" -I -c "
import sys
sys.path.insert(0, sys.argv[1])
from core.actualizacion import _version_de
print(_version_de(sys.argv[1]) or '')
" "$(cygpath -w "$REPO")")"
[ -n "$VERSION" ] || { echo "No encuentro la versión en core/changelog.py"; exit 1; }
SALIDA="$DESPLIEGUE/$VERSION"
# Nunca se pisa un paquete ya armado: puede ser el que ya está en la memoria USB.
[ ! -e "$SALIDA/orbith.tar.gz" ] || { echo "Ya existe $SALIDA/orbith.tar.gz. Si de verdad quiere rearmarlo, bórrelo a mano antes."; exit 1; }
TRABAJO="$(mktemp -d)"
trap 'rm -rf "$TRABAJO"' EXIT

echo "Armando Orbith $VERSION (commit $(git rev-parse --short HEAD))..."
git -c core.autocrlf=false archive --format=tar --prefix=orbith/ HEAD -- . \
    ':(exclude)CLAUDE.md' ':(exclude).claude' ':(exclude)docs' ':(exclude)despliegue/armar_paquete.sh' \
    | tar -xf - -C "$TRABAJO"

mkdir -p "$TRABAJO/orbith/despliegue/paquetes"
tar -xzf "$RUEDAS" -C "$TRABAJO/orbith/despliegue/paquetes"

"$PYTHON" -I -c "
import sys
sys.path.insert(0, sys.argv[1])
from core.actualizacion import escribir_manifiesto
print('Archivos en la lista de huellas:', escribir_manifiesto(sys.argv[2]))
" "$(cygpath -w "$REPO")" "$(cygpath -w "$TRABAJO/orbith")"

(cd "$TRABAJO" && tar --owner=0 --group=0 -czf orbith.tar.gz orbith)
HUELLA="$(sha256sum "$TRABAJO/orbith.tar.gz" | cut -d' ' -f1)"

mkdir -p "$SALIDA"
cp "$TRABAJO/orbith.tar.gz" "$SALIDA/orbith.tar.gz"
"$PYTHON" -I -c "
import io, sys
texto = io.open(sys.argv[1], encoding='utf-8').read()
assert texto.count('HUELLA_DEL_PAQUETE') == 1, 'INSTALAR.txt debe tener HUELLA_DEL_PAQUETE una vez'
io.open(sys.argv[3], 'w', encoding='utf-8-sig', newline='\r\n').write(texto.replace('HUELLA_DEL_PAQUETE', sys.argv[2]))
" "$(cygpath -w "$REPO/despliegue/INSTALAR.txt")" "$HUELLA" "$(cygpath -w "$SALIDA/INSTALAR.txt")"

# Comprobación como la hará el servidor: una sola carpeta «orbith», sin .env,
# y la lista de huellas coincide.
(cd "$TRABAJO/orbith" && sha256sum -c --quiet despliegue/MANIFIESTO.txt)
if tar -tzf "$SALIDA/orbith.tar.gz" | grep -qE '(^|/)(CLAUDE\.md|\.claude/|\.env)$'; then
    echo "ERROR: el paquete lleva un archivo que no debe."; exit 1
fi

echo
echo "Listo en $SALIDA"
echo "  orbith.tar.gz  $(du -h "$SALIDA/orbith.tar.gz" | cut -f1)"
echo "  huella         $HUELLA"
