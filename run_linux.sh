#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

# Estas credenciales crean el primer administrador solo cuando no existe uno activo.
# Despues administra las cuentas desde el panel Usuarios. Configura una clave secreta segura.
export CONTINUIDAD_ADMIN_USER="${CONTINUIDAD_ADMIN_USER:-admin}"
export CONTINUIDAD_ADMIN_PASSWORD="${CONTINUIDAD_ADMIN_PASSWORD:-CAMBIA-ESTA-CONTRASENA}"
export CONTINUIDAD_SECRET_KEY="${CONTINUIDAD_SECRET_KEY:-CAMBIA-ESTA-CLAVE-SECRETA-POR-UNA-LARGA-Y-ALEATORIA}"

python3 -m pip install -r requirements.txt
python3 -m waitress --listen=0.0.0.0:5000 app:app
