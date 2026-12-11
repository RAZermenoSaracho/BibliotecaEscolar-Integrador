# Proyecto Integrador · Biblioteca Escolar

| Dato | Información |
| --- | --- |
| Alumno | Ricardo Arturo Zermeño Saracho |
| Materia | Aplicaciones de la Ingeniería en Software |
| Institución | Hybridge |
| Entrega | Proyecto Integrador, Checkpoint 8 |
| Usuario | Bibliotecario de una escuela |
| Prestatarios | Alumnos registrados con datos ficticios para las pruebas y la demostración |

## 1. Problema, objetivo y alcance

El registro manual de préstamos y devoluciones dificulta identificar qué ejemplares están disponibles, quién los tiene y cuándo deben regresar. El proyecto centraliza esas operaciones en una aplicación web local en español que conserva el historial y muestra los préstamos activos vencidos.

El alcance comprende el alta de alumnos y ejemplares, la consulta del catálogo y el registro y seguimiento de préstamos y devoluciones. Quedan fuera del alcance las cuentas, multas, notificaciones y el despliegue público.

## 2. Planeación por fases

| Fase | Trabajo |
| --- | --- |
| Planeación | Delimitar el problema, identificar al bibliotecario y definir una entrega local con código, pruebas y manual. |
| Análisis de requerimientos | Traducir el flujo de la biblioteca en seis requisitos funcionales y criterios observables de aceptación. |
| Diseño | Modelar las acciones del bibliotecario, las páginas web y las relaciones entre alumnos, ejemplares y préstamos. |
| Desarrollo | Construir el catálogo y las altas. Incorporar préstamos, devoluciones, historial y persistencia en PostgreSQL. |
| Pruebas | Ejercitar validaciones, concurrencia y persistencia. Reproducir por HTTP las acciones de los formularios y registrar el resultado real. |
| Implementación y entrega | Documentar la preparación y la operación local, conservar el código en Git y reunir el documento y el diagrama. |

La metodología incremental permite revisar un primer flujo antes de incorporar reglas de fechas y concurrencia. El **incremento 1** incorpora altas y consulta del catálogo (RF-01 a RF-03). El **incremento 2** agrega préstamos, devoluciones e historial (RF-04 a RF-06) y conecta la disponibilidad del catálogo con los préstamos activos.

## 3. Requisitos y criterios de aceptación

| ID | Requisito | Criterio de aceptación |
| --- | --- | --- |
| RF-01 | Registrar alumnos | Con matrícula y nombre se confirma el alta y el alumno aparece como opción de préstamo. Una matrícula repetida o un campo vacío se rechazan. |
| RF-02 | Registrar ejemplares | Con código y título se confirma el alta y el ejemplar aparece en el catálogo. Un código repetido o un campo vacío se rechazan. |
| RF-03 | Consultar el catálogo | Un ejemplar nuevo o devuelto se muestra como **Disponible**. Con un préstamo activo se muestra como **Prestado**. |
| RF-04 | Registrar un préstamo | Con alumno registrado y ejemplar disponible, se guarda la fecha local y el vencimiento siete días naturales después. Solicitudes simultáneas sobre el mismo ejemplar dejan exactamente un préstamo activo. |
| RF-05 | Registrar la devolución | Se guarda la fecha local, el catálogo vuelve a mostrar **Disponible** y una segunda devolución conserva la primera fecha. |
| RF-06 | Consultar el historial | Cada fila muestra alumno, matrícula, ejemplar, código, fechas y estado. Un préstamo sin devolución se muestra **Vencido** desde el día siguiente al vencimiento. |
| RNF-01 | Persistencia | Los registros permanecen al cerrar y reiniciar la aplicación con la misma base de PostgreSQL. |
| RNF-02 | Operación local | La aplicación escucha únicamente en `127.0.0.1`, usa PostgreSQL local y permite efectuar las operaciones en el navegador. |
| RNF-03 | Integridad de datos | El servidor valida campos e identificadores, usa parámetros en las consultas y escapa los valores dinámicos de HTML. PostgreSQL protege la unicidad y las referencias. |

## 4. Diagrama UML de casos de uso

![Diagrama UML con el bibliotecario, el límite del sistema y los seis casos de uso](casos-de-uso.svg)

El bibliotecario realiza las operaciones del sistema. Los alumnos son prestatarios y sus datos quedan asociados al préstamo.

## 5. Arquitectura y archivos

El navegador muestra HTML en español y una hoja de estilos local. Un servidor HTTP de la biblioteca estándar de Python atiende las páginas y los formularios. Python usa `psycopg2` para conectar con PostgreSQL y lee la conexión de `DATABASE_URL`.

| Entidad | Datos principales | Relación |
| --- | --- | --- |
| Alumno | Identificador, matrícula única, nombre | Un alumno puede tener varios préstamos. |
| Ejemplar | Identificador, código único, título | Un ejemplar puede tener varios préstamos históricos y hasta uno activo. |
| Préstamo | Identificador, alumno, ejemplar, fecha inicial, vencimiento y fecha de devolución | Las claves foráneas enlazan con un alumno y un ejemplar. La devolución vacía identifica un préstamo activo. |

El catálogo calcula la disponibilidad a partir del préstamo activo. El índice único parcial sobre el ejemplar se aplica cuando la devolución es nula. El alta del préstamo usa una transacción y el índice resuelve la concurrencia. La devolución se guarda mediante una actualización transaccional condicionada a que la devolución siga vacía. El historial compara la fecha de vencimiento con el día local.

| Archivo | Contenido |
| --- | --- |
| [`app.py`](../app.py) | Esquema, conexión, validación, operaciones, páginas y servidor HTTP. |
| [`static/estilos.css`](../static/estilos.css) | Presentación y estados visuales del catálogo y el historial. |
| [`tests/test_biblioteca.py`](../tests/test_biblioteca.py) | Pruebas de configuración, presentación, PostgreSQL y formularios HTTP. |
| [`README.md`](../README.md) | Preparación de bases, ejecución, pruebas y demostración. |
| [`.gitignore`](../.gitignore) | Exclusión de archivos privados, bases locales en archivo y archivos generados por Python. |

## 6. Verificación ejecutada

Se comprobó la importación de `psycopg2` 2.9.9 con Python 3.12.16 en Conda `mig`. La resolución por nombre de Conda devolvió `NoWritableEnvsDirError` en esta sesión. Se usó `conda run -p "$HOME/odoo-lab/envs/mig" python` para verificar con el mismo entorno.

| Verificación | Resultado real |
| --- | --- |
| Ejecución sin `DATABASE_URL` | **5 pruebas ejecutadas y aprobadas**. La preparación de la clase con 11 pruebas de integración se omitió por falta de URL de pruebas. |
| Ejecución con la URL de la aplicación | **5 aprobadas** y un error de preparación esperado. La suite rechazó la base de la aplicación antes de conectarse. |
| Ejecución con la URL de pruebas | **5 aprobadas** y un error de preparación. La conexión se bloqueó antes de ejecutar las 11 pruebas de integración. |
| Inicialización y arranque | Pendientes. `psql` recibió `Operation not permitted` tanto por TCP a `127.0.0.1:5432` como por el socket local. También se denegó abrir un puerto HTTP de loopback. |
| Compilación de Python | `python -m compileall -q app.py tests` terminó con código 0 en `mig`. |

Las pruebas de integración implementadas cubren altas, duplicados, referencias, préstamos, concurrencia con dos conexiones, devoluciones, historial, vencimiento, persistencia y el flujo de los formularios por HTTP en un puerto libre. Queda por confirmar desde una sesión con acceso local que PostgreSQL acepte conexiones, que el usuario tenga permiso para crear las bases exclusivas y que esas 11 pruebas pasen. La sesión no modificó las bases del equipo.

## 7. Manual breve de usuario

### Preparar y arrancar

Desde la raíz del repositorio, crea las bases exclusivas una vez con un usuario local autorizado. Los ejemplos usan la configuración local de autenticación. Proporciona en privado cualquier credencial que tu instalación requiera.

```sh
export CONDA_ENVS_PATH="$HOME/odoo-lab/envs"
createdb -h 127.0.0.1 biblioteca_escolar_ais
createdb -h 127.0.0.1 biblioteca_escolar_ais_pruebas
export DATABASE_URL='postgresql://127.0.0.1/biblioteca_escolar_ais'
conda run -n mig python app.py --init-db
conda run -n mig python app.py --host 127.0.0.1 --port 8000
```

Abre [Biblioteca Escolar](http://127.0.0.1:8000) en el navegador. Para detener el servidor, presiona Ctrl+C en la terminal.

### Operar la biblioteca

1. En **Alumnos**, captura una matrícula y un nombre ficticio. Pulsa **Registrar alumno** y verifica el mensaje de confirmación.
2. En **Ejemplares**, captura un código y un título. Pulsa **Registrar ejemplar** y comprueba en **Catálogo** que aparezca como **Disponible**.
3. En **Nuevo préstamo**, selecciona al alumno y un ejemplar disponible. Pulsa **Registrar préstamo** y consulta la fecha de vencimiento en **Historial**.
4. En **Historial**, revisa alumno, ejemplar, fechas y estado. Un registro **Vencido** sigue activo hasta que se registre su devolución.
5. En **Historial**, pulsa **Registrar devolución** en el préstamo correspondiente. Comprueba la fecha de devolución, el estado **Devuelto** y la disponibilidad en **Catálogo**.

### Base de datos, demostración y pruebas

Los datos quedan en el servidor local de PostgreSQL, en el esquema `public` de la base indicada por `DATABASE_URL`. Para usar datos ficticios precargados, crea la base separada de demostración y arranca con `--demo`.

```sh
createdb -h 127.0.0.1 biblioteca_escolar_ais_demo
DATABASE_URL='postgresql://127.0.0.1/biblioteca_escolar_ais_demo' conda run -n mig python app.py --host 127.0.0.1 --port 8000 --demo
```

En otra terminal, desde el repositorio, la suite usa la base exclusiva de pruebas. Si Conda devuelve `NoWritableEnvsDirError` al usar el nombre, sustituye `-n mig` por `-p "$HOME/odoo-lab/envs/mig"` en el comando correspondiente.

```sh
export CONDA_ENVS_PATH="$HOME/odoo-lab/envs"
DATABASE_URL='postgresql://127.0.0.1/biblioteca_escolar_ais_pruebas' conda run -n mig python -m unittest discover -s tests -v
conda run -n mig python -m compileall -q app.py tests
git status --short
```

## Referencia académica

Hybridge. Proyecto Integrador Aplicado, consigna del Checkpoint 8. [Material académico de Hybridge](https://hub.hybridge.education/doc/proyecto-integrador-aplicado-qWA8TQcXpi)
