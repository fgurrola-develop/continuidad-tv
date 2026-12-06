# Sistema de continuidad de televisión

Aplicación web para administrar la continuidad diaria de programación televisiva, cortes comerciales y spots.

## Versión de referencia

La versión más reciente disponible en los archivos de trabajo es la **3.9**, que incorpora validación para impedir que dos programas se traslapen en el horario.

## Historial de versiones disponibles

| Versión | Cambios |
|---|---|
| 3.7 | Colores para identificar spots especiales |
| 3.8 | El color seleccionado ocupa todo el fondo del spot |
| 3.9 | Validación de horarios para impedir traslapes entre programas |

La versión 3.6 se menciona en el historial del proyecto, pero su archivo ZIP no está disponible en los archivos de trabajo actuales. No se incluye una copia reconstruida para evitar presentar código no verificado como original.

## Estructura de la aplicación

- `app.py`: aplicación Flask y lógica del servidor.
- `templates/`: páginas HTML.
- `static/`: JavaScript y CSS.
- `requirements.txt`: dependencias de Python.
- `run_linux.sh` y `run_windows.bat`: scripts de inicio.

## Ejecución

### Windows

1. Instalar Python 3.
2. Abrir una terminal en la carpeta del proyecto.
3. Instalar dependencias: `pip install -r requirements.txt`.
4. Ejecutar `run_windows.bat`.

### Linux

1. Instalar Python 3.
2. Abrir una terminal en la carpeta del proyecto.
3. Instalar dependencias: `pip install -r requirements.txt`.
4. Dar permiso y ejecutar: `chmod +x run_linux.sh && ./run_linux.sh`.

Consulta las instrucciones completas de instalación y operación antes de poner el sistema en producción.

## Datos y seguridad

No subir al repositorio bases de datos reales, archivos `.env`, contraseñas, respaldos ni información personal de operadores. El repositorio debe contener código y documentación, no datos de producción.
