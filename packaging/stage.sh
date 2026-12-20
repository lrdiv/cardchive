#!/usr/bin/env bash
# Called by scripts/pack-deb.sh from the project root with STAGE,
# INSTALL_PREFIX, APP_INSTALL_DIR and PKG_NAME set. Installs only the runtime
# package: no tests, fixtures, venv or docs. Portable (no GNU `install -D`) so
# it also works if the build runs natively on macOS.
set -euo pipefail

put() {  # put MODE SRC DEST
    mkdir -p "$(dirname "$3")"
    install -m "$1" "$2" "$3"
}

# smoke.py is a developer tool, not part of the app.
while IFS= read -r f; do
    put 0644 "$f" "$STAGE$APP_INSTALL_DIR/$f"
done < <(find cardchive -name '*.py' -not -path '*/__pycache__/*' \
              -not -name smoke.py | sort)

# The launcher is what the .desktop entry's Exec= points at.
put 0755 packaging/launcher.sh "$STAGE$INSTALL_PREFIX/bin/$PKG_NAME"
