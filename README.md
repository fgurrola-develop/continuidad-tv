# Sistema de continuidad de televisión

Aplicación web para organizar la continuidad diaria de un canal de televisión: programas, cortes comerciales y spots, con registro de horas reales de operación.

## Versión actual

**3.21 — Catálogo y continuidad de PRESENTA / PRESENTÓ**

### Funcionalidades

- Programación diaria de programas con hora de inicio y fin.
- Cortes comerciales asociados a cada programa, con horario deseado y registro de hora real.
- Catálogo de programas y spots para reutilizar elementos mediante búsqueda.
- Definición de la cantidad de cortes al crear una programación y captura del horario deseado de cada corte.
- **Plantillas de cortes por programa:** la primera programación guarda automáticamente la cantidad de cortes y sus horarios habituales. Al volver a seleccionar el programa, el sistema carga esa plantilla.
- Los cambios puntuales de una fecha no modifican la plantilla habitual. El administrador puede marcar la opción para actualizarla cuando cambie la estructura normal del programa.
- Se puede cambiar la posición de los spots dentro de cada corte con controles para moverlos arriba o abajo; el orden queda guardado y se registra en auditoría.
- Tipo de cliente seleccionable para cada spot: Local, Clasificación, Ley audiencia, Ayuntamiento, Gobierno, Promocionales, INE y RTC.
- Colores de fondo para identificar spots especiales.
- Validación para evitar que los horarios de dos programas se traslapen.
- Usuarios con roles de administrador y operador.
- Registro de eventos de operación y bitácora de cambios con el usuario responsable.

## Historial de versiones

| Versión | Cambios principales |
|---|---|
| 3.6 | Bitácora de auditoría de cambios y eventos. |
| 3.7 | Colores para identificar spots especiales. |
| 3.8 | El color seleccionado ocupa el fondo completo del spot. |
| 3.9 | Validación de horarios para impedir traslapes entre programas. |
| 3.10 | Al crear un programa se indica la cantidad de cortes y el horario deseado de cada uno. |
| 3.11 | Plantillas reutilizables de cortes y horarios por programa. |
| 3.12 | Fin del programa registrado manualmente por el operador después de completar los cortes. |
| 3.13 | Tipo de cliente seleccionable y visible en spots. |
| 3.14 | Reordenamiento de spots dentro de cada corte. |
| 3.15 | Permite agregar un mismo spot a varios cortes del programa. |
| 3.16 | Clasificación de contenido y aviso de cortinilla de responsabilidad. |
| 3.17 | Clasificación y aviso de cortinilla visibles también en programas. |
| 3.18 | Menciones independientes entre cortes, con registro de hora real. |
| 3.19 | Catálogo reutilizable de menciones. |
| 3.20 | Tipo de programa: Programa Mixto o Programa de Opinión. |
| 3.21 | Catálogo PRESENTA/PRESENTÓ y programación al inicio, entre cortes, al cierre de corte o al final del programa.

## Tecnologías

- Python 3
- Flask
- SQLite
- Waitress
- HTML, CSS y JavaScript

## Estructura del proyecto

- `app.py`: servidor Flask, API, autenticación y acceso a la base de datos.
- `templates/`: vistas HTML.
- `static/app.js`: interacción del lado del navegador.
- `static/style.css`: estilos de la interfaz.
- `requirements.txt`: dependencias de Python.
- `run_linux.sh`: inicio en Linux.
- `run_windows.bat`: inicio en Windows.

## Instalación y ejecución

### Requisitos

- Python 3 instalado.
- Acceso a una terminal.
- Puerto TCP 5000 disponible (o ajustar la configuración de ejecución).

### Linux

Desde la carpeta del proyecto:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Configura antes de iniciar las credenciales iniciales y la clave secreta. Puedes definirlas en la terminal:

```bash
export CONTINUIDAD_ADMIN_USER="admin"
export CONTINUIDAD_ADMIN_PASSWORD="CAMBIA-POR-UNA-CONTRASENA-SEGURA"
export CONTINUIDAD_SECRET_KEY="CAMBIA-POR-UNA-CLAVE-ALEATORIA-LARGA"
```

Después inicia la aplicación:

```bash
chmod +x run_linux.sh
./run_linux.sh
```

El servidor Waitress escucha en el puerto 5000. Desde el mismo equipo abre:

`http://127.0.0.1:5000`

Desde otra computadora de la red local, utiliza la dirección IP del servidor:

`http://IP-DEL-SERVIDOR:5000`

Asegúrate de permitir el puerto en el firewall solo para las redes que deban acceder.

### Windows

1. Instala Python 3.
2. Abre la carpeta del proyecto.
3. Antes de ejecutar, edita `run_windows.bat` y cambia la contraseña inicial y la clave secreta por valores seguros.
4. Ejecuta `run_windows.bat`.
5. Abre `http://127.0.0.1:5000`.

## Base de datos

La base de datos SQLite se crea automáticamente en:

`data/continuidad.db`

La aplicación ejecuta migraciones aditivas al iniciar para incorporar columnas nuevas a bases de datos existentes, incluida la columna utilizada para guardar las plantillas de cortes. Aun así, **haz un respaldo antes de actualizar una instalación en producción**.

No elimines ni reemplaces la base de datos para instalar una versión nueva: contiene los usuarios, catálogos, programaciones y registros de operación.

## Plantillas de cortes

1. En el formulario de programación, selecciona un programa del catálogo.
2. Si el programa ya tiene plantilla, se cargarán sus cortes y horarios habituales.
3. Puedes ajustar las horas para la fecha que estás programando; esos cambios no alteran la plantilla.
4. Para cambiar la estructura que se utilizará habitualmente, marca **Actualizar la plantilla habitual de este programa** antes de guardar.
5. Si el programa todavía no tiene plantilla, la primera programación guardará automáticamente los cortes y horarios definidos.

La plantilla guarda la cantidad de cortes y sus horarios deseados. Los spots de cada corte se administran en la programación correspondiente.

## Seguridad y operación

- Cambia las credenciales de ejemplo antes de exponer el sistema a otros equipos.
- Utiliza una `CONTINUIDAD_SECRET_KEY` larga, aleatoria y privada.
- Las contraseñas de usuarios se almacenan mediante hash; no guardes contraseñas en texto plano.
- No publiques la base de datos real, archivos de configuración con secretos, respaldos ni datos personales en GitHub.
- Configura respaldos periódicos de `data/continuidad.db` y conserva al menos una copia fuera del servidor.
- Para producción, utiliza un servicio administrado por systemd y restringe el acceso de red según las necesidades del canal.

## Menciones entre cortes

- El administrador puede agregar una mención después de cualquier corte.
- Cada mención incluye nombre, descripción opcional y hora deseada.
- El operador registra la hora real seleccionando la mención y pulsando Enter, o usando el botón de registro.
- El programa no puede finalizar mientras haya cortes o menciones pendientes de registrar.

## Dependencias

Instala o actualiza las dependencias con:

```bash
pip install -r requirements.txt
```



### Versión 3.12
- El operador registra el fin del programa manualmente con Enter después de completar todos sus cortes.
- El sistema bloquea el fin del programa mientras haya cortes pendientes.


## Versión 3.15 — agregar un spot a varios cortes

- Al agregar un spot desde un corte, el administrador puede seleccionar uno o varios cortes del mismo programa.
- El sistema crea una aparición independiente del spot en cada corte seleccionado.
- Se conserva el catálogo, cliente, tipo de cliente, duración y color elegido.
- Cada aparición queda registrada individualmente en la bitácora de auditoría.
- La operación se valida en el servidor y se guarda en una sola transacción; no permite seleccionar cortes de otro programa.


## Versión 3.16 — clasificación y cortinilla de responsabilidad
- Cada spot del catálogo permite registrar clasificación de contenido: AA, A, B, B15, C o D, o dejarla sin definir.
- Se puede marcar si el spot requiere la cortinilla de responsabilidad del Canal 12.
- La clasificación y la advertencia se copian a cada corte donde se agrega el spot y se muestran también al operador.
- La cortinilla es únicamente una indicación visual; no crea ni transmite un spot adicional.


### Versión 3.18 — menciones entre cortes
- Agrega menciones independientes entre cortes comerciales.
- Registra nombre, descripción, hora deseada y hora real con Enter.
- El administrador puede editar o eliminar menciones antes de registrarlas.
- Se auditan altas, cambios, eliminaciones y registros de transmisión.


## Versión 3.19 — catálogo de menciones reutilizables
- Agrega un catálogo permanente de menciones con nombre y descripción.
- Al programar una mención entre cortes, el administrador la busca y selecciona; la descripción se completa desde el catálogo.
- La hora deseada y la hora real siguen siendo propias de cada aparición en la continuidad.
- Las menciones existentes se incorporan automáticamente al catálogo durante la migración, sin borrar registros ni horas reales.
- El catálogo permite crear, editar y archivar menciones; archivar no elimina las apariciones históricas.


## Versión 3.20 — tipo de programa
- Añade el campo opcional Tipo de programa al catálogo, con las opciones Programa Mixto y Programa de Opinión.
- El tipo se guarda por programa, se incluye en la API de continuidad y se muestra en la cabecera del programa junto a la clasificación y al aviso de cortinilla.
- La migración añade el campo sin alterar registros anteriores; los programas existentes quedan como Sin especificar hasta que se editen.


## Versión 3.21 — PRESENTA y PRESENTÓ
- Catálogo reutilizable separado por tipo: PRESENTA y PRESENTÓ, con nombre y descripción.
- PRESENTA se puede programar al inicio del programa o después de cualquier corte.
- PRESENTÓ se puede programar al cierre de cualquier corte o al final del programa.
- Cada aparición guarda su hora deseada y el operador registra la hora real con Enter.
- El operador puede seleccionar cada identificador en la continuidad y registrarlo con Enter.
- El programa no se puede finalizar mientras existan cortes, menciones o identificadores PRESENTA/PRESENTÓ pendientes.
- Las altas, modificaciones, archivados, eliminaciones y registros de transmisión quedan en auditoría.
- La migración crea las tablas nuevas sin eliminar ni modificar los datos anteriores.
