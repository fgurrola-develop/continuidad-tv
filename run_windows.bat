@echo off
cd /d "%~dp0"

REM Estas credenciales crean el primer administrador si la tabla users esta vacia.
REM Despues administra las cuentas desde Usuarios dentro de la aplicacion.
REM Cambia tambien la clave secreta antes de conectar otras computadoras.
set "CONTINUIDAD_ADMIN_USER=admin"
set "CONTINUIDAD_ADMIN_PASSWORD=CAMBIA-ESTA-CONTRASENA"
set "CONTINUIDAD_SECRET_KEY=CAMBIA-ESTA-CLAVE-SECRETA-POR-UNA-LARGA-Y-ALEATORIA"

py -m pip install -r requirements.txt
py -m waitress --listen=0.0.0.0:5000 app:app
pause
