# Biblioteca Escolar

Proyecto Integrador de Aplicaciones de la Ingeniería en Software de Hybridge, de Ricardo Arturo Zermeño Saracho. La aplicación registra alumnos, ejemplares, préstamos y devoluciones, y permite consultar la disponibilidad y los vencimientos.

## Preparación local

Usa Python 3.10 o superior, PostgreSQL local y un controlador `psycopg2` ya instalado. En este equipo, el entorno Conda `mig` contiene Python 3.12.16 y `psycopg2` 2.9.9. Ejecuta los comandos desde la raíz de este repositorio.

La creación de bases es una operación de primera vez y requiere un usuario local autorizado. El bloque consulta el catálogo de PostgreSQL y crea únicamente las bases que falten. Usa esos nombres para las bases exclusivas de este proyecto. Los ejemplos usan la autenticación local del equipo. Si se requieren credenciales, configura `DATABASE_URL` de forma privada en la sesión.

```sh
export MIG_ENV="$HOME/odoo-lab/envs/mig"
psql -X -h 127.0.0.1 -p 5432 -d postgres -v ON_ERROR_STOP=1 <<'SQL'
SELECT format('CREATE DATABASE %I', bases.nombre)
FROM (VALUES ('biblioteca_escolar_ais'), ('biblioteca_escolar_ais_pruebas')) AS bases(nombre)
WHERE NOT EXISTS (SELECT 1 FROM pg_catalog.pg_database WHERE datname = bases.nombre)
\gexec
SQL
export DATABASE_URL='postgresql://127.0.0.1/biblioteca_escolar_ais'
conda run -p "$MIG_ENV" python app.py --init-db
```

El usuario que ejecuta la aplicación necesita crear tablas en el esquema `public` de su base. El usuario de pruebas necesita crear esquemas en la base de pruebas. Si PostgreSQL admite conexiones por el socket de `/tmp`, el formato de conexión local es `postgresql:///biblioteca_escolar_ais?host=%2Ftmp`, con el nombre correspondiente en cada caso.

## Arranque

```sh
export MIG_ENV="$HOME/odoo-lab/envs/mig"
export DATABASE_URL='postgresql://127.0.0.1/biblioteca_escolar_ais'
conda run -p "$MIG_ENV" python app.py --host 127.0.0.1 --port 8000
```

Abre [Biblioteca Escolar](http://127.0.0.1:8000) y usa el menú para completar los flujos. El servidor se ejecuta en primer plano y se detiene con Ctrl+C. El arranque crea las tablas si hacen falta y conserva los registros existentes.

## Pruebas y control de versiones

```sh
export MIG_ENV="$HOME/odoo-lab/envs/mig"
DATABASE_URL='postgresql://127.0.0.1/biblioteca_escolar_ais_pruebas' conda run -p "$MIG_ENV" python -m unittest discover -s tests -v
conda run -p "$MIG_ENV" python -m compileall -q app.py tests
git status --short
```

La suite comprueba el nombre de la base antes de conectarse y verifica el nombre que reporta PostgreSQL antes de crear los esquemas temporales. Cada prueba de integración crea y elimina su propio esquema. La prueba HTTP toma un puerto libre en `127.0.0.1` y cierra el servidor al terminar. Si falta `DATABASE_URL`, solo se ejecutan las pruebas que funcionan sin PostgreSQL. Si la URL es incorrecta o la conexión falla, la suite devuelve un error de preparación.

Ricardo verificó en su Mac la inicialización del esquema, el arranque en `http://127.0.0.1:8000` y la ejecución de la suite contra la base de pruebas. Pasaron **16 pruebas en 0.910 segundos**, sin omisiones (11 de integración y 5 de configuración y presentación). Después de la ejecución, `git status --short` quedó sin salida.

## Demostración opcional

Usa una base separada para la demostración. Créala la primera vez y arranca cuando el puerto `8000` esté libre.

```sh
export MIG_ENV="$HOME/odoo-lab/envs/mig"
psql -X -h 127.0.0.1 -p 5432 -d postgres -v ON_ERROR_STOP=1 <<'SQL'
SELECT format('CREATE DATABASE %I', 'biblioteca_escolar_ais_demo')
WHERE NOT EXISTS (SELECT 1 FROM pg_catalog.pg_database WHERE datname = 'biblioteca_escolar_ais_demo')
\gexec
SQL
DATABASE_URL='postgresql://127.0.0.1/biblioteca_escolar_ais_demo' conda run -p "$MIG_ENV" python app.py --host 127.0.0.1 --port 8000 --demo
```

`--demo` exige la base de demostración y agrega dos alumnos y tres ejemplares ficticios. Puedes reiniciar la demostración con la misma base y conservar los préstamos generados.

La [entrega del proyecto](docs/Entrega_Proyecto_Integrador.md) contiene los criterios de aceptación, el diagrama UML, los resultados de verificación y el manual.
