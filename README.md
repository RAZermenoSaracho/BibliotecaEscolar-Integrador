# Biblioteca Escolar

Proyecto Integrador de Aplicaciones de la Ingeniería en Software de Hybridge, de Ricardo Arturo Zermeño Saracho. La aplicación registra alumnos, ejemplares, préstamos y devoluciones, y permite consultar la disponibilidad y los vencimientos.

## Preparación local

Usa Python 3.10 o superior, PostgreSQL local y un controlador `psycopg2` ya instalado. En este equipo, el entorno Conda `mig` contiene Python 3.12.16 y `psycopg2` 2.9.9. Ejecuta los comandos desde la raíz de este repositorio.

En la primera preparación, crea las dos bases exclusivas si tu usuario local tiene permiso de creación. Usa el nombre de una base existente solo si ya está reservada para este proyecto. Los ejemplos usan la autenticación local configurada en el equipo. Si se requieren credenciales, configura `DATABASE_URL` de forma privada en la sesión.

```sh
export CONDA_ENVS_PATH="$HOME/odoo-lab/envs"
createdb -h 127.0.0.1 biblioteca_escolar_ais
createdb -h 127.0.0.1 biblioteca_escolar_ais_pruebas
export DATABASE_URL='postgresql://127.0.0.1/biblioteca_escolar_ais'
conda run -n mig python app.py --init-db
```

El usuario que ejecuta la aplicación necesita crear tablas en el esquema `public` de su base. El usuario de pruebas necesita crear esquemas en la base de pruebas. Si PostgreSQL admite conexiones por el socket de `/tmp`, el formato de conexión local es `postgresql:///biblioteca_escolar_ais?host=%2Ftmp`, con el nombre correspondiente en cada caso.

## Arranque

```sh
export CONDA_ENVS_PATH="$HOME/odoo-lab/envs"
export DATABASE_URL='postgresql://127.0.0.1/biblioteca_escolar_ais'
conda run -n mig python app.py --host 127.0.0.1 --port 8000
```

Abre [Biblioteca Escolar](http://127.0.0.1:8000) y usa el menú para completar los flujos. El servidor se ejecuta en primer plano y se detiene con Ctrl+C. El arranque crea las tablas si hacen falta y conserva los registros existentes.

## Pruebas y control de versiones

```sh
export CONDA_ENVS_PATH="$HOME/odoo-lab/envs"
DATABASE_URL='postgresql://127.0.0.1/biblioteca_escolar_ais_pruebas' conda run -n mig python -m unittest discover -s tests -v
conda run -n mig python -m compileall -q app.py tests
git status --short
```

La suite comprueba el nombre de la base antes de conectarse y verifica el nombre que reporta PostgreSQL antes de crear los esquemas temporales. Cada prueba de integración crea y elimina su propio esquema. La prueba HTTP toma un puerto libre en `127.0.0.1` y cierra el servidor al terminar. Si falta `DATABASE_URL`, solo se ejecutan las pruebas que funcionan sin PostgreSQL. Si la URL es incorrecta o la conexión falla, la suite devuelve un error de preparación.

En esta sesión, Conda devolvió `NoWritableEnvsDirError` al resolver `-n mig`. Si aparece ese error, usa el prefijo del mismo entorno en el comando correspondiente. Esta forma se comprobó para cargar el controlador, compilar y ejecutar las pruebas de configuración y presentación.

```sh
conda run -p "$HOME/odoo-lab/envs/mig" python -c 'import psycopg2; print(psycopg2.__version__)'
```

## Demostración opcional

```sh
export CONDA_ENVS_PATH="$HOME/odoo-lab/envs"
createdb -h 127.0.0.1 biblioteca_escolar_ais_demo
DATABASE_URL='postgresql://127.0.0.1/biblioteca_escolar_ais_demo' conda run -n mig python app.py --host 127.0.0.1 --port 8000 --demo
```

`--demo` exige la base de demostración y agrega dos alumnos y tres ejemplares ficticios. Puedes reiniciar la demostración con la misma base y conservar los préstamos generados.

La [entrega del proyecto](docs/Entrega_Proyecto_Integrador.md) contiene los criterios de aceptación, el diagrama UML, los resultados de verificación y el manual.
