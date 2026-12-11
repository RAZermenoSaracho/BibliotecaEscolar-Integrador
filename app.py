"""Aplicación local para el control de préstamos de una biblioteca escolar."""

import argparse
from contextlib import closing
from datetime import date, timedelta
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import psycopg2
from psycopg2.extensions import parse_dsn
from psycopg2.extras import DictCursor


CSS = Path(__file__).resolve().parent / "static" / "estilos.css"
BASE_APLICACION = "biblioteca_escolar_ais"
BASE_PRUEBAS = "biblioteca_escolar_ais_pruebas"
BASE_DEMO = "biblioteca_escolar_ais_demo"

SCHEMA = """
CREATE TABLE IF NOT EXISTS alumnos (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    matricula TEXT NOT NULL UNIQUE CHECK (length(trim(matricula)) BETWEEN 1 AND 40),
    nombre TEXT NOT NULL CHECK (length(trim(nombre)) BETWEEN 1 AND 120)
);

CREATE TABLE IF NOT EXISTS ejemplares (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    codigo TEXT NOT NULL UNIQUE CHECK (length(trim(codigo)) BETWEEN 1 AND 40),
    titulo TEXT NOT NULL CHECK (length(trim(titulo)) BETWEEN 1 AND 160)
);

CREATE TABLE IF NOT EXISTS prestamos (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    alumno_id BIGINT NOT NULL REFERENCES alumnos(id),
    ejemplar_id BIGINT NOT NULL REFERENCES ejemplares(id),
    prestado_en DATE NOT NULL,
    vence_en DATE NOT NULL CHECK (vence_en = prestado_en + 7),
    devuelto_en DATE CHECK (devuelto_en >= prestado_en)
);

CREATE UNIQUE INDEX IF NOT EXISTS un_prestamo_activo_por_ejemplar
    ON prestamos(ejemplar_id) WHERE devuelto_en IS NULL;
"""


class ErrorDeFormulario(ValueError):
    """Entrada inválida o acción incompatible con el estado actual."""


class ErrorDeConfiguracion(ValueError):
    """Configuración incompleta, inválida o dirigida a otra base."""


def configuracion_postgres(base_esperada, url):
    if not url:
        raise ErrorDeConfiguracion(f"Define DATABASE_URL para la base {base_esperada}.")
    if not url.startswith(("postgresql://", "postgres://")):
        raise ErrorDeConfiguracion("DATABASE_URL debe ser una URL de PostgreSQL.")
    try:
        opciones = parse_dsn(url)
    except psycopg2.ProgrammingError:
        raise ErrorDeConfiguracion("DATABASE_URL tiene un formato inválido.") from None
    if opciones.get("dbname") != base_esperada:
        raise ErrorDeConfiguracion(f"DATABASE_URL debe apuntar a la base {base_esperada}.")
    host = opciones.get("host", "127.0.0.1")
    if host not in {"127.0.0.1", "localhost", "::1", "/tmp", "/private/tmp"}:
        raise ErrorDeConfiguracion("DATABASE_URL debe usar una dirección local.")
    opciones_permitidas = {"dbname", "host", "port", "user", "password", "sslmode"}
    if opciones.keys() - opciones_permitidas:
        raise ErrorDeConfiguracion("DATABASE_URL contiene parámetros de conexión no admitidos.")
    opciones["host"] = host
    if not host.startswith("/"):
        opciones["hostaddr"] = "127.0.0.1" if host == "localhost" else host
    else:
        opciones["hostaddr"] = ""
    opciones["port"] = opciones.get("port", "5432")
    return opciones


class BasePostgres:
    def __init__(self, base_esperada, url, esquema="public"):
        self.nombre = base_esperada
        self.esquema = esquema
        self._opciones = configuracion_postgres(base_esperada, url)

    def conectar(self):
        conn = psycopg2.connect(**self._opciones, connect_timeout=5, cursor_factory=DictCursor)
        try:
            with conn, conn.cursor() as cursor:
                cursor.execute("SELECT pg_catalog.current_database()")
                if cursor.fetchone()[0] != self.nombre:
                    raise ErrorDeConfiguracion("PostgreSQL respondió desde una base inesperada.")
                cursor.execute("SELECT pg_catalog.set_config('search_path', %s, false)", (self.esquema,))
        except Exception:
            conn.close()
            raise
        return conn


def inicializar(base, demo=False):
    with closing(base.conectar()) as conn, conn, conn.cursor() as cursor:
        cursor.execute(SCHEMA)
        if demo:
            cursor.executemany(
                "INSERT INTO alumnos (matricula, nombre) VALUES (%s, %s) "
                "ON CONFLICT(matricula) DO NOTHING",
                [("DEMO-A01", "Lucía Robles"), ("DEMO-A02", "Mateo Luna")],
            )
            cursor.executemany(
                "INSERT INTO ejemplares (codigo, titulo) VALUES (%s, %s) "
                "ON CONFLICT(codigo) DO NOTHING",
                [("DEMO-E01", "Atlas del cielo"), ("DEMO-E02", "Jardines urbanos"),
                 ("DEMO-E03", "Historias del río")],
            )


def validar_texto(valor, etiqueta, maximo, clave=False):
    valor = valor.strip()
    if clave:
        valor = valor.upper()
    if not valor:
        raise ErrorDeFormulario(f"{etiqueta} es un campo obligatorio.")
    if len(valor) > maximo or any(not caracter.isprintable() for caracter in valor):
        raise ErrorDeFormulario(
            f"{etiqueta} debe contener hasta {maximo} caracteres imprimibles."
        )
    return valor


def alta_alumno(conn, matricula, nombre):
    matricula = validar_texto(matricula, "La matrícula", 40, clave=True)
    nombre = validar_texto(nombre, "El nombre", 120)
    with conn, conn.cursor() as cursor:
        cursor.execute(
            "INSERT INTO alumnos (matricula, nombre) VALUES (%s, %s) "
            "ON CONFLICT(matricula) DO NOTHING", (matricula, nombre),
        )
        if not cursor.rowcount:
            raise ErrorDeFormulario("Ya existe un alumno con esa matrícula.")


def alta_ejemplar(conn, codigo, titulo):
    codigo = validar_texto(codigo, "El código", 40, clave=True)
    titulo = validar_texto(titulo, "El título", 160)
    with conn, conn.cursor() as cursor:
        cursor.execute(
            "INSERT INTO ejemplares (codigo, titulo) VALUES (%s, %s) "
            "ON CONFLICT(codigo) DO NOTHING", (codigo, titulo),
        )
        if not cursor.rowcount:
            raise ErrorDeFormulario("Ya existe un ejemplar con ese código.")


def catalogo(conn):
    with conn, conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT e.id, e.codigo, e.titulo, p.id AS prestamo_activo
            FROM ejemplares e
            LEFT JOIN prestamos p ON p.ejemplar_id = e.id AND p.devuelto_en IS NULL
            ORDER BY e.titulo, e.codigo
            """
        )
        return cursor.fetchall()


def prestar(conn, alumno_id, ejemplar_id, hoy):
    vencimiento = hoy + timedelta(days=7)
    with conn, conn.cursor() as cursor:
        cursor.execute("SELECT id FROM alumnos WHERE id = %s", (alumno_id,))
        if cursor.fetchone() is None:
            raise ErrorDeFormulario("Selecciona un alumno registrado.")
        cursor.execute("SELECT id FROM ejemplares WHERE id = %s", (ejemplar_id,))
        if cursor.fetchone() is None:
            raise ErrorDeFormulario("Selecciona un ejemplar registrado.")
        cursor.execute(
            """
            INSERT INTO prestamos (alumno_id, ejemplar_id, prestado_en, vence_en)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT(ejemplar_id) WHERE devuelto_en IS NULL DO NOTHING
            """,
            (alumno_id, ejemplar_id, hoy, vencimiento),
        )
        if not cursor.rowcount:
            raise ErrorDeFormulario("El ejemplar ya tiene un préstamo activo.")


def devolver(conn, prestamo_id, hoy):
    with conn, conn.cursor() as cursor:
        cursor.execute(
            """
            UPDATE prestamos SET devuelto_en = %s
            WHERE id = %s AND devuelto_en IS NULL AND prestado_en <= %s
            """,
            (hoy, prestamo_id, hoy),
        )
        if cursor.rowcount:
            return
        cursor.execute("SELECT devuelto_en FROM prestamos WHERE id = %s", (prestamo_id,))
        prestamo = cursor.fetchone()
        if prestamo is None:
            raise ErrorDeFormulario("No se encontró el préstamo.")
        if prestamo["devuelto_en"] is not None:
            raise ErrorDeFormulario("La devolución ya estaba registrada.")
        raise ErrorDeFormulario("La fecha de devolución es anterior a la fecha del préstamo.")


def historial(conn, hoy):
    with conn, conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT p.id, a.matricula, a.nombre, e.codigo, e.titulo,
                   p.prestado_en, p.vence_en, p.devuelto_en,
                   CASE WHEN p.devuelto_en IS NOT NULL THEN 'Devuelto'
                        WHEN p.vence_en < %s THEN 'Vencido'
                        ELSE 'Activo' END AS estado
            FROM prestamos p
            JOIN alumnos a ON a.id = p.alumno_id
            JOIN ejemplares e ON e.id = p.ejemplar_id
            ORDER BY p.prestado_en DESC, p.id DESC
            """,
            (hoy,),
        )
        return cursor.fetchall()


PAGINAS = {
    "/": "Catálogo",
    "/alumnos": "Alumnos",
    "/ejemplares": "Ejemplares",
    "/prestamos": "Nuevo préstamo",
    "/historial": "Historial",
}
MENSAJES = {
    "alumno": "Alumno registrado.",
    "ejemplar": "Ejemplar registrado.",
    "prestamo": "Préstamo registrado.",
    "devolucion": "Devolución registrada.",
}


def html(valor):
    return escape(str(valor), quote=True)


def pagina(ruta, titulo, contenido, mensaje="", error=False):
    opciones = []
    for destino, etiqueta in PAGINAS.items():
        actual = ' aria-current="page"' if ruta == destino else ""
        opciones.append(f'<a href="{destino}"{actual}>{etiqueta}</a>')
    aviso = ""
    if mensaje:
        estilo = "error" if error else "exito"
        rol = "alert" if error else "status"
        aviso = f'<p class="aviso {estilo}" role="{rol}">{html(mensaje)}</p>'
    return f"""<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html(titulo)} | Biblioteca Escolar</title>
  <link rel="stylesheet" href="/estilos.css">
</head>
<body>
  <header>
    <div class="contenedor cabecera">
      <a class="marca" href="/">Biblioteca Escolar</a>
      <nav aria-label="Navegación principal">{"".join(opciones)}</nav>
    </div>
  </header>
  <main class="contenedor">
    <h1>{html(titulo)}</h1>
    {aviso}
    {contenido}
  </main>
</body>
</html>"""


def tabla(encabezados, filas):
    cabecera = "".join(f'<th scope="col">{html(titulo)}</th>' for titulo in encabezados)
    cuerpo = "".join(
        "<tr>" + "".join(f"<td>{celda}</td>" for celda in fila) + "</tr>"
        for fila in filas
    )
    return (
        '<div class="tabla" tabindex="0" role="region" aria-label="Tabla de resultados">'
        f"<table><thead><tr>{cabecera}</tr></thead><tbody>{cuerpo}</tbody></table></div>"
    )


def etiqueta_estado(estado):
    return f'<span class="estado {html(estado.lower())}">{html(estado)}</span>'


def vista_catalogo(conn):
    filas = [
        (html(fila["codigo"]), html(fila["titulo"]),
         etiqueta_estado("Disponible" if fila["prestamo_activo"] is None else "Prestado"))
        for fila in catalogo(conn)
    ]
    if not filas:
        return '<p>Todavía no hay ejemplares. <a href="/ejemplares">Registra un ejemplar</a>.</p>'
    return tabla(("Código", "Título", "Estado"), filas)


def formulario_alumnos():
    return """
    <form class="panel" method="post" action="/alumnos">
      <label for="matricula">Matrícula</label>
      <input id="matricula" name="matricula" maxlength="40" required>
      <label for="nombre">Nombre completo</label>
      <input id="nombre" name="nombre" maxlength="120" required>
      <button type="submit">Registrar alumno</button>
    </form>"""


def formulario_ejemplares():
    return """
    <form class="panel" method="post" action="/ejemplares">
      <label for="codigo">Código del ejemplar</label>
      <input id="codigo" name="codigo" maxlength="40" required>
      <label for="titulo">Título</label>
      <input id="titulo" name="titulo" maxlength="160" required>
      <button type="submit">Registrar ejemplar</button>
    </form>"""


def vista_prestamos(conn):
    with conn, conn.cursor() as cursor:
        cursor.execute("SELECT id, nombre, matricula FROM alumnos ORDER BY nombre, matricula")
        alumnos = cursor.fetchall()
    disponibles = [fila for fila in catalogo(conn) if fila["prestamo_activo"] is None]
    avisos = []
    if not alumnos:
        avisos.append('<p><a href="/alumnos">Registra un alumno</a> para iniciar un préstamo.</p>')
    if not disponibles:
        avisos.append(
            '<p>No hay ejemplares disponibles. Consulta el <a href="/">catálogo</a> '
            'o <a href="/ejemplares">registra un ejemplar</a>.</p>'
        )
    if avisos:
        return "".join(avisos)

    opciones_alumnos = "".join(
        f'<option value="{html(fila["id"])}">{html(fila["nombre"])} '
        f'({html(fila["matricula"])})</option>' for fila in alumnos
    )
    opciones_ejemplares = "".join(
        f'<option value="{html(fila["id"])}">{html(fila["titulo"])} '
        f'({html(fila["codigo"])})</option>' for fila in disponibles
    )
    return f"""
    <p>El plazo de devolución es de siete días naturales.</p>
    <form class="panel" method="post" action="/prestamos">
      <label for="alumno_id">Alumno</label>
      <select id="alumno_id" name="alumno_id" required>
        <option value="">Selecciona un alumno</option>
        {opciones_alumnos}
      </select>
      <label for="ejemplar_id">Ejemplar disponible</label>
      <select id="ejemplar_id" name="ejemplar_id" required>
        <option value="">Selecciona un ejemplar</option>
        {opciones_ejemplares}
      </select>
      <button type="submit">Registrar préstamo</button>
    </form>"""


def vista_historial(conn, hoy):
    filas = []
    for fila in historial(conn, hoy):
        devuelto = fila["devuelto_en"]
        accion = "—"
        if devuelto is None:
            accion = (
                '<form method="post" action="/devoluciones">'
                f'<input type="hidden" name="prestamo_id" value="{html(fila["id"])}">'
                f'<button type="submit" aria-label="Registrar devolución de {html(fila["codigo"])}">'
                "Registrar devolución</button></form>"
            )
        filas.append((
            f'{html(fila["nombre"])} ({html(fila["matricula"])})',
            f'{html(fila["titulo"])} ({html(fila["codigo"])})',
            html(fila["prestado_en"]), html(fila["vence_en"]), html(devuelto or "—"),
            etiqueta_estado(fila["estado"]), accion,
        ))
    if not filas:
        return '<p>Todavía no hay préstamos. <a href="/prestamos">Registra un préstamo</a>.</p>'
    return tabla(("Alumno", "Ejemplar", "Préstamo", "Vencimiento", "Devolución", "Estado",
                  "Acción"), filas)


def campo(formulario, nombre):
    valores = formulario.get(nombre, [""])
    if len(valores) != 1:
        raise ErrorDeFormulario("El formulario incluye un campo repetido.")
    return valores[0]


def identificador(formulario, nombre):
    valor = campo(formulario, nombre)
    if not (0 < len(valor) <= 19 and valor.isascii() and valor.isdecimal()):
        raise ErrorDeFormulario("Selecciona un registro válido.")
    numero = int(valor)
    if not 0 < numero <= 2**63 - 1:
        raise ErrorDeFormulario("Selecciona un registro válido.")
    return numero


class BibliotecaHTTP(BaseHTTPRequestHandler):
    def log_message(self, formato, *argumentos):
        # Las solicitudes pueden contener datos suministrados por el usuario.
        return

    def error_de_base(self):
        self.responder_pagina("", "Base de datos no disponible",
                              '<p><a href="/">Volver al catálogo</a></p>',
                              "Verifica que PostgreSQL local esté disponible.", estado=503)

    def responder(self, estado, contenido, tipo="text/html; charset=utf-8"):
        self.send_response(estado)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(contenido)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(contenido)

    def responder_pagina(self, ruta, titulo, contenido, mensaje="", estado=200):
        documento = pagina(ruta, titulo, contenido, mensaje, error=estado >= 400)
        self.responder(estado, documento.encode("utf-8"))

    def do_GET(self):
        url = urlsplit(self.path)
        ruta = url.path
        if ruta == "/estilos.css":
            self.responder(200, CSS.read_bytes(), "text/css; charset=utf-8")
            return
        if ruta not in PAGINAS:
            self.responder_pagina(ruta, "Página no encontrada",
                                   '<p><a href="/">Volver al catálogo</a></p>', estado=404)
            return
        try:
            with closing(self.server.base.conectar()) as conn:
                contenido = self.contenido_de(ruta, conn)
        except (psycopg2.Error, ErrorDeConfiguracion):
            self.error_de_base()
            return
        aviso = parse_qs(url.query).get("aviso", [""])[0]
        self.responder_pagina(ruta, PAGINAS[ruta], contenido, MENSAJES.get(aviso, ""))

    def contenido_de(self, ruta, conn):
        if ruta == "/":
            return vista_catalogo(conn)
        if ruta == "/alumnos":
            return formulario_alumnos()
        if ruta == "/ejemplares":
            return formulario_ejemplares()
        if ruta == "/prestamos":
            return vista_prestamos(conn)
        return vista_historial(conn, date.today())

    def leer_formulario(self):
        if self.headers.get_content_type() != "application/x-www-form-urlencoded":
            raise ErrorDeFormulario("Envía los datos desde el formulario de la biblioteca.")
        try:
            longitud = int(self.headers.get("Content-Length", "0"))
            if not 0 < longitud <= 16384:
                raise ValueError
            return parse_qs(
                self.rfile.read(longitud).decode("utf-8"), keep_blank_values=True,
                errors="strict", max_num_fields=12,
            )
        except ValueError as error:
            raise ErrorDeFormulario("El formulario está incompleto o tiene un formato inválido.") from error

    def do_POST(self):
        ruta = urlsplit(self.path).path
        destinos = {
            "/alumnos": ("/alumnos", "alumno"),
            "/ejemplares": ("/ejemplares", "ejemplar"),
            "/prestamos": ("/historial", "prestamo"),
            "/devoluciones": ("/historial", "devolucion"),
        }
        if ruta not in destinos:
            self.responder_pagina(ruta, "Operación no encontrada",
                                   '<p><a href="/">Volver al catálogo</a></p>', estado=404)
            return
        destino, aviso = destinos[ruta]
        origen = "/historial" if ruta == "/devoluciones" else ruta
        try:
            with closing(self.server.base.conectar()) as conn:
                try:
                    formulario = self.leer_formulario()
                    hoy = date.today()
                    if ruta == "/alumnos":
                        alta_alumno(conn, campo(formulario, "matricula"), campo(formulario, "nombre"))
                    elif ruta == "/ejemplares":
                        alta_ejemplar(conn, campo(formulario, "codigo"), campo(formulario, "titulo"))
                    elif ruta == "/prestamos":
                        prestar(conn, identificador(formulario, "alumno_id"),
                                identificador(formulario, "ejemplar_id"), hoy)
                    else:
                        devolver(conn, identificador(formulario, "prestamo_id"), hoy)
                except ErrorDeFormulario as error:
                    self.responder_pagina(origen, PAGINAS[origen], self.contenido_de(origen, conn),
                                           str(error), estado=400)
                    return
        except (psycopg2.Error, ErrorDeConfiguracion):
            self.error_de_base()
            return

        self.send_response(303)
        self.send_header("Location", f"{destino}?aviso={aviso}")
        self.send_header("Content-Length", "0")
        self.end_headers()


class ServidorBiblioteca(ThreadingHTTPServer):
    def __init__(self, puerto, base):
        self.base = base
        super().__init__(("127.0.0.1", puerto), BibliotecaHTTP)


def main():
    parser = argparse.ArgumentParser(description="Biblioteca Escolar")
    parser.add_argument("--host", choices=("127.0.0.1",), default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument("--init-db", action="store_true", help="Crea el esquema y termina.")
    modo.add_argument("--demo", action="store_true", help="Usa una base de demostración con datos ficticios.")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("--port debe estar entre 0 y 65535.")
    try:
        nombre = BASE_DEMO if args.demo else BASE_APLICACION
        base = BasePostgres(nombre, os.environ.get("DATABASE_URL"))
        inicializar(base, demo=args.demo)
        if args.init_db:
            print("Esquema de Biblioteca Escolar inicializado.")
            return
        with ServidorBiblioteca(args.port, base) as servidor:
            host, puerto = servidor.server_address
            print(f"Biblioteca Escolar disponible en http://{host}:{puerto}", flush=True)
            try:
                servidor.serve_forever()
            except KeyboardInterrupt:
                pass
    except ErrorDeConfiguracion as error:
        parser.exit(1, f"{error}\n")
    except psycopg2.OperationalError:
        parser.exit(1, "No se pudo conectar a PostgreSQL local. Verifica el servidor, la base y el acceso.\n")
    except psycopg2.Error:
        parser.exit(1, "PostgreSQL no pudo preparar el esquema. Verifica los permisos de la base.\n")
    except OSError as error:
        parser.exit(1, f"No se pudo abrir el servidor HTTP local (error {error.errno}).\n")


if __name__ == "__main__":
    main()
