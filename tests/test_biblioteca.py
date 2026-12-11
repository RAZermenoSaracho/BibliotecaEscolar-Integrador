from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, timedelta
from html.parser import HTMLParser
from http.client import HTTPConnection
import os
from threading import Barrier, Thread
import unittest
from urllib.parse import urlencode
from uuid import uuid4

from psycopg2 import errors, sql

import app


HOY = date(2026, 1, 28)
VENCE = date(2026, 2, 4)
URL_PRUEBAS = f"postgresql://127.0.0.1/{app.BASE_PRUEBAS}"


class ConfiguracionYPresentacion(unittest.TestCase):
    def test_acepta_la_base_de_pruebas_local(self):
        opciones = app.configuracion_postgres(app.BASE_PRUEBAS, URL_PRUEBAS)
        self.assertEqual(opciones["dbname"], app.BASE_PRUEBAS)
        self.assertEqual(opciones["hostaddr"], "127.0.0.1")

    def test_pruebas_rechazan_base_de_aplicacion(self):
        for nombre in (app.BASE_APLICACION, app.BASE_DEMO, "postgres"):
            with self.subTest(base=nombre):
                with self.assertRaisesRegex(app.ErrorDeConfiguracion, app.BASE_PRUEBAS):
                    app.BasePostgres(app.BASE_PRUEBAS, f"postgresql://127.0.0.1/{nombre}")

    def test_rechaza_conexion_remota_o_desvio_por_hostaddr(self):
        for url in (
            f"postgresql://192.0.2.2/{app.BASE_PRUEBAS}",
            URL_PRUEBAS + "?hostaddr=192.0.2.2",
        ):
            with self.subTest(url=url), self.assertRaises(app.ErrorDeConfiguracion):
                app.configuracion_postgres(app.BASE_PRUEBAS, url)

    def test_configuracion_invalida_omite_el_valor_de_conexion(self):
        valor = "valor-privado-de-prueba"
        with self.assertRaises(app.ErrorDeConfiguracion) as error:
            app.configuracion_postgres(app.BASE_PRUEBAS, f"postgresql://{valor}@[/")
        self.assertNotIn(valor, str(error.exception))

    def test_mensajes_html_escape_y_formularios_etiquetados(self):
        pagina = app.pagina("/alumnos", "Alumnos", app.formulario_alumnos(),
                            '<img src=x onerror="1">', error=True)
        self.assertIn('&lt;img src=x onerror=&quot;1&quot;&gt;', pagina)
        self.assertNotIn('<img', pagina)
        self.assertIn('role="alert"', pagina)
        self.assertIn('<label for="matricula">', pagina)
        self.assertIn('action="/alumnos"', pagina)


class FormulariosHTML(HTMLParser):
    def __init__(self, contenido):
        super().__init__(convert_charrefs=True)
        self.formularios = {}
        self.campos = None
        self.selector = None
        self.feed(contenido)

    def handle_starttag(self, tag, attrs):
        atributos = dict(attrs)
        if tag == "form" and atributos.get("method") == "post":
            self.campos = {}
            self.formularios[atributos["action"]] = self.campos
        elif self.campos is not None and tag in {"input", "select"}:
            nombre = atributos["name"]
            self.campos[nombre] = [atributos.get("value", "")] if tag == "input" else []
            if tag == "select":
                self.selector = nombre
        elif tag == "option" and self.selector is not None:
            if atributos["value"]:
                self.campos[self.selector].append(atributos["value"])

    def handle_endtag(self, tag):
        if tag == "select":
            self.selector = None
        elif tag == "form":
            self.campos = None


class BibliotecaPostgres(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.url = os.environ.get("DATABASE_URL")
        if not cls.url:
            raise unittest.SkipTest(f"Define DATABASE_URL para {app.BASE_PRUEBAS}.")
        cls.administrativa = app.BasePostgres(app.BASE_PRUEBAS, cls.url)
        try:
            with closing(cls.administrativa.conectar()):
                pass
        except app.psycopg2.OperationalError:
            raise RuntimeError("No se pudo conectar con la base local exclusiva de pruebas.") from None

    def setUp(self):
        esquema = f"prueba_{uuid4().hex}"
        self.base = app.BasePostgres(app.BASE_PRUEBAS, self.url, esquema)
        with closing(self.administrativa.conectar()) as conn, conn, conn.cursor() as cursor:
            cursor.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(esquema)))
        self.addCleanup(self.borrar_esquema, esquema)
        app.inicializar(self.base)
        self.conn = self.base.conectar()
        self.addCleanup(self.conn.close)

    def borrar_esquema(self, esquema):
        with closing(self.administrativa.conectar()) as conn, conn, conn.cursor() as cursor:
            cursor.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(esquema)))

    def valor(self, consulta):
        with self.conn, self.conn.cursor() as cursor:
            cursor.execute(consulta)
            return cursor.fetchone()[0]

    def altas(self):
        app.alta_alumno(self.conn, "a-01", "Elena Mora")
        app.alta_ejemplar(self.conn, "e-01", "Lecturas del viento")
        return self.valor("SELECT id FROM alumnos"), app.catalogo(self.conn)[0]["id"]

    def test_altas_validas_y_catalogo_disponible(self):
        self.altas()
        self.assertEqual(self.valor("SELECT matricula FROM alumnos"), "A-01")
        ejemplar, = app.catalogo(self.conn)
        self.assertEqual((ejemplar["codigo"], ejemplar["titulo"]), ("E-01", "Lecturas del viento"))
        self.assertIsNone(ejemplar["prestamo_activo"])

    def test_campos_obligatorios(self):
        for funcion, clave, texto in (
            (app.alta_alumno, "", "Elena"),
            (app.alta_alumno, "A-01", "  "),
            (app.alta_ejemplar, "", "Lecturas"),
            (app.alta_ejemplar, "E-01", "  "),
        ):
            with self.subTest(clave=clave, texto=texto), self.assertRaisesRegex(
                app.ErrorDeFormulario, "obligatorio"
            ):
                funcion(self.conn, clave, texto)

    def test_matricula_y_codigo_duplicados(self):
        self.altas()
        with self.assertRaisesRegex(app.ErrorDeFormulario, "matrícula"):
            app.alta_alumno(self.conn, " a-01 ", "Otro nombre")
        with self.assertRaisesRegex(app.ErrorDeFormulario, "código"):
            app.alta_ejemplar(self.conn, " e-01 ", "Otro título")
        self.assertEqual(self.valor("SELECT nombre FROM alumnos"), "Elena Mora")
        self.assertEqual(self.valor("SELECT titulo FROM ejemplares"), "Lecturas del viento")

    def test_prestamo_valido_y_catalogo_prestado(self):
        alumno, ejemplar = self.altas()
        app.prestar(self.conn, alumno, ejemplar, HOY)
        fila, = app.historial(self.conn, HOY)
        self.assertEqual((fila["prestado_en"], fila["vence_en"]), (HOY, VENCE))
        self.assertEqual(fila["estado"], "Activo")
        self.assertEqual(app.catalogo(self.conn)[0]["prestamo_activo"], fila["id"])

    def test_rechaza_referencias_inexistentes(self):
        alumno, ejemplar = self.altas()
        with self.assertRaisesRegex(app.ErrorDeFormulario, "alumno"):
            app.prestar(self.conn, alumno + 1, ejemplar, HOY)
        with self.assertRaisesRegex(app.ErrorDeFormulario, "ejemplar"):
            app.prestar(self.conn, alumno, ejemplar + 1, HOY)
        self.assertEqual(app.historial(self.conn, HOY), [])

    def test_rechaza_prestamo_activo_duplicado(self):
        alumno, ejemplar = self.altas()
        app.prestar(self.conn, alumno, ejemplar, HOY)
        with self.assertRaisesRegex(app.ErrorDeFormulario, "préstamo activo"):
            app.prestar(self.conn, alumno, ejemplar, HOY)
        with self.assertRaises(errors.UniqueViolation), self.conn, self.conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO prestamos (alumno_id, ejemplar_id, prestado_en, vence_en) "
                "VALUES (%s, %s, %s, %s)", (alumno, ejemplar, HOY, VENCE),
            )
        self.assertEqual(len(app.historial(self.conn, HOY)), 1)

    def test_prestamos_simultaneos_dejan_un_solo_activo(self):
        alumno, ejemplar = self.altas()
        barrera = Barrier(2)

        def solicitar():
            with closing(self.base.conectar()) as conn:
                barrera.wait(timeout=5)
                try:
                    app.prestar(conn, alumno, ejemplar, HOY)
                    return "registrado"
                except app.ErrorDeFormulario as error:
                    return str(error)

        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados = list(pool.map(lambda _: solicitar(), range(2)))
        self.assertCountEqual(resultados, ["registrado", "El ejemplar ya tiene un préstamo activo."])
        self.assertEqual(len(app.historial(self.conn, HOY)), 1)

    def test_devolucion_repetida_conserva_fecha_y_permite_nuevo_prestamo(self):
        alumno, ejemplar = self.altas()
        app.prestar(self.conn, alumno, ejemplar, HOY)
        prestamo, = app.historial(self.conn, HOY)
        devolucion = HOY + timedelta(days=2)
        app.devolver(self.conn, prestamo["id"], devolucion)
        self.assertIsNone(app.catalogo(self.conn)[0]["prestamo_activo"])
        with self.assertRaisesRegex(app.ErrorDeFormulario, "ya estaba registrada"):
            app.devolver(self.conn, prestamo["id"], devolucion + timedelta(days=1))
        devuelto, = app.historial(self.conn, devolucion)
        self.assertEqual((devuelto["devuelto_en"], devuelto["estado"]), (devolucion, "Devuelto"))
        app.prestar(self.conn, alumno, ejemplar, devolucion)
        self.assertEqual(len(app.historial(self.conn, devolucion)), 2)

    def test_historial_identifica_vencido_despues_del_ultimo_dia(self):
        alumno, ejemplar = self.altas()
        app.prestar(self.conn, alumno, ejemplar, HOY)
        self.assertEqual(app.historial(self.conn, VENCE)[0]["estado"], "Activo")
        fila, = app.historial(self.conn, VENCE + timedelta(days=1))
        self.assertEqual((fila["nombre"], fila["matricula"]), ("Elena Mora", "A-01"))
        self.assertEqual((fila["titulo"], fila["codigo"]), ("Lecturas del viento", "E-01"))
        self.assertEqual(fila["estado"], "Vencido")
        self.assertIsNone(fila["devuelto_en"])

    def test_persistencia_al_reabrir_y_reinicializar(self):
        alumno, ejemplar = self.altas()
        app.prestar(self.conn, alumno, ejemplar, HOY)
        self.conn.close()
        app.inicializar(self.base)
        with closing(self.base.conectar()) as nueva:
            fila, = app.historial(nueva, HOY)
            self.assertEqual((fila["matricula"], fila["codigo"]), ("A-01", "E-01"))

    def test_flujo_http_con_los_formularios_reales(self):
        with app.ServidorBiblioteca(0, self.base) as servidor:
            hilo = Thread(target=servidor.serve_forever, daemon=True)
            hilo.start()
            try:
                self.verificar_flujo_http(*servidor.server_address)
            finally:
                servidor.shutdown()
                hilo.join()

    def verificar_flujo_http(self, host, port):
        def solicitar(ruta, datos=None, estado=200):
            with closing(HTTPConnection(host, port, timeout=5)) as cliente:
                if datos is None:
                    cliente.request("GET", ruta)
                else:
                    cliente.request("POST", ruta, urlencode(datos),
                                    {"Content-Type": "application/x-www-form-urlencoded"})
                respuesta = cliente.getresponse()
                contenido = respuesta.read().decode()
                self.assertEqual(respuesta.status, estado, contenido)
                return respuesta.getheader("Location") if estado == 303 else contenido

        self.assertIn(".estado", solicitar("/estilos.css"))
        for ruta, datos in (
            ("/alumnos", {"matricula": "A-HTTP", "nombre": "Luna <Ríos>"}),
            ("/ejemplares", {"codigo": "E-HTTP", "titulo": "Sol & viento"}),
        ):
            campos = FormulariosHTML(solicitar(ruta)).formularios[ruta]
            self.assertEqual(set(campos), set(datos))
            self.assertIn("registrado", solicitar(solicitar(ruta, datos, 303)))

        self.assertIn("Disponible", solicitar("/"))
        campos = FormulariosHTML(solicitar("/prestamos")).formularios["/prestamos"]
        datos = {nombre: valores[0] for nombre, valores in campos.items()}
        vista = solicitar(solicitar("/prestamos", datos, 303))
        self.assertIn("Préstamo registrado.", vista)
        self.assertIn("Luna &lt;Ríos&gt;", vista)
        self.assertIn("Sol &amp; viento", vista)
        self.assertIn("Prestado", solicitar("/"))
        self.assertIn("préstamo activo", solicitar("/prestamos", datos, 400))

        campos = FormulariosHTML(vista).formularios["/devoluciones"]
        datos = {nombre: valores[0] for nombre, valores in campos.items()}
        vista = solicitar(solicitar("/devoluciones", datos, 303))
        self.assertIn("Devolución registrada.", vista)
        self.assertIn("Devuelto", vista)
        self.assertIn("Disponible", solicitar("/"))
        self.assertIn("ya estaba registrada", solicitar("/devoluciones", datos, 400))
