"""API REST de ejemplo - Taller de Programacion II (Solemne 3).

Recurso: estaciones de monitoreo de calidad del aire (datos ficticios).
Base de datos: Cloudflare D1 (SQLite), conectada con el nombre DB.

Metodos:
  GET    /                    informacion de la API
  GET    /estaciones          lista todas (filtro opcional ?tipo=Urbana)
  GET    /estaciones/{id}     obtiene una
  POST   /estaciones          crea una          (cuerpo JSON)
  PUT    /estaciones/{id}     reemplaza una     (cuerpo JSON completo)
  PATCH  /estaciones/{id}     modifica campos   (cuerpo JSON parcial)
  DELETE /estaciones/{id}     elimina una

Proteccion: cada IP puede hacer como maximo 25 peticiones cada 10 segundos
(unas 2,5 por segundo). Si se pasa, la API responde 429 Too Many Requests.
"""
import json
from urllib.parse import urlparse, parse_qs

from js import Object
from pyodide.ffi import to_js
from workers import Response, WorkerEntrypoint

VERSION = "1.0.0"
CAMPOS = ["nombre", "comuna", "tipo", "pm25"]
TIPOS_VALIDOS = ["Urbana", "Rural"]

# Cabeceras CORS: permiten que una pagina web de otro dominio use la API.
CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, PUT, PATCH, DELETE, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
}

CREAR_TABLA = """
CREATE TABLE IF NOT EXISTS estaciones (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre  TEXT NOT NULL,
    comuna  TEXT NOT NULL,
    tipo    TEXT NOT NULL,
    pm25    REAL NOT NULL
)
"""


# ---------------------------------------------------------------- utilidades
def responder(datos, estado=200, extra=None):
    """Convierte un diccionario de Python en una respuesta HTTP con JSON."""
    cabeceras = dict(CORS)
    if extra:
        cabeceras.update(extra)
    return Response.json(datos, status=estado, headers=cabeceras)


def clasificar_episodio(pm25):
    """Nivel de episodio segun el PM2.5 diario (ug/m3)."""
    if pm25 >= 170:
        return "Emergencia"
    if pm25 >= 110:
        return "Preemergencia"
    if pm25 >= 80:
        return "Alerta"
    return "Sin episodio"


def con_episodio(fila):
    """Agrega a la fila un campo calculado (no se guarda en la base)."""
    fila["episodio"] = clasificar_episodio(fila["pm25"])
    return fila


def validar(datos, parcial=False):
    """Revisa el cuerpo JSON. Devuelve un mensaje de error o None si esta bien.

    parcial=False (POST y PUT): exige los cuatro campos.
    parcial=True  (PATCH): exige al menos uno.
    """
    if not isinstance(datos, dict):
        return "El cuerpo debe ser un objeto JSON"
    desconocidos = [c for c in datos if c not in CAMPOS]
    if desconocidos:
        return f"Campos no permitidos: {desconocidos}. Use {CAMPOS}"
    if parcial and not datos:
        return f"Envie al menos un campo de {CAMPOS}"
    if not parcial:
        faltan = [c for c in CAMPOS if c not in datos]
        if faltan:
            return f"Faltan campos: {faltan}"
    for campo in ["nombre", "comuna"]:
        if campo in datos and (not isinstance(datos[campo], str) or not datos[campo].strip()):
            return f"'{campo}' debe ser un texto no vacio"
    if "tipo" in datos and datos["tipo"] not in TIPOS_VALIDOS:
        return f"'tipo' debe ser uno de {TIPOS_VALIDOS}"
    if "pm25" in datos:
        valor = datos["pm25"]
        if isinstance(valor, bool) or not isinstance(valor, (int, float)) or valor < 0:
            return "'pm25' debe ser un numero mayor o igual a 0"
    return None


# ------------------------------------------------------------------ Worker
class Default(WorkerEntrypoint):

    async def consultar(self, sql, *parametros):
        """Ejecuta SQL en D1 y devuelve la lista de filas como diccionarios."""
        consulta = self.env.DB.prepare(sql)
        if parametros:
            consulta = consulta.bind(*parametros)
        resultado = await consulta.run()
        return resultado.results.to_py()

    async def buscar(self, id_estacion):
        filas = await self.consultar("SELECT * FROM estaciones WHERE id = ?", id_estacion)
        return filas[0] if filas else None

    async def leer_json(self, request):
        """Lee el cuerpo de la peticion. Devuelve (datos, error)."""
        try:
            return json.loads(await request.text()), None
        except Exception:
            return None, "El cuerpo no es JSON valido"

    async def permitido(self, request):
        """Limite de peticiones por IP (binding LIMITADOR de wrangler.toml)."""
        ip = request.headers.get("CF-Connecting-IP") or "desconocida"
        resultado = await self.env.LIMITADOR.limit(to_js({"key": ip}, dict_converter=Object.fromEntries))
        return resultado.success

    async def fetch(self, request):
        metodo = request.method

        # 0. Limite de velocidad: frena a quien envia demasiadas peticiones.
        if not await self.permitido(request):
            return responder({"error": "Demasiadas peticiones. Espere 10 segundos."}, 429,
                             {"Retry-After": "10"})
        url = urlparse(request.url)
        partes = [p for p in url.path.split("/") if p]   # "/estaciones/3" -> ["estaciones", "3"]

        # Preflight CORS: el navegador pregunta que metodos se permiten.
        if metodo == "OPTIONS":
            return Response(None, status=204, headers=CORS)

        # Ruta raiz: presentacion de la API.
        if not partes:
            if metodo != "GET":
                return responder({"error": "Metodo no permitido"}, 405, {"Allow": "GET"})
            return responder({
                "api": "Estaciones de calidad del aire (demo)",
                "version": VERSION,
                "endpoints": [
                    "GET /estaciones",
                    "GET /estaciones?tipo=Urbana",
                    "GET /estaciones/{id}",
                    "POST /estaciones",
                    "PUT /estaciones/{id}",
                    "PATCH /estaciones/{id}",
                    "DELETE /estaciones/{id}",
                ],
            })

        if partes[0] != "estaciones" or len(partes) > 2:
            return responder({"error": "Ruta no encontrada", "ruta": url.path}, 404)

        try:
            await self.consultar(CREAR_TABLA)   # crea la tabla la primera vez

            # ---------- /estaciones (coleccion) ----------
            if len(partes) == 1:
                if metodo == "GET":
                    tipo = parse_qs(url.query).get("tipo", [None])[0]
                    if tipo:
                        filas = await self.consultar(
                            "SELECT * FROM estaciones WHERE lower(tipo) = lower(?) ORDER BY id", tipo)
                    else:
                        filas = await self.consultar("SELECT * FROM estaciones ORDER BY id")
                    return responder({"total": len(filas), "estaciones": [con_episodio(f) for f in filas]})

                if metodo == "POST":
                    datos, error = await self.leer_json(request)
                    error = error or validar(datos)
                    if error:
                        return responder({"error": error}, 400)
                    filas = await self.consultar(
                        "INSERT INTO estaciones (nombre, comuna, tipo, pm25) VALUES (?, ?, ?, ?) RETURNING *",
                        datos["nombre"].strip(), datos["comuna"].strip(), datos["tipo"], float(datos["pm25"]))
                    nueva = con_episodio(filas[0])
                    return responder(nueva, 201, {"Location": f"/estaciones/{nueva['id']}"})

                return responder({"error": "Metodo no permitido"}, 405, {"Allow": "GET, POST"})

            # ---------- /estaciones/{id} (un elemento) ----------
            if not partes[1].isdigit():
                return responder({"error": "El id debe ser un numero entero"}, 400)
            id_estacion = int(partes[1])
            actual = await self.buscar(id_estacion)
            if actual is None:
                return responder({"error": f"No existe la estacion {id_estacion}"}, 404)

            if metodo == "GET":
                return responder(con_episodio(actual))

            if metodo in ("PUT", "PATCH"):
                datos, error = await self.leer_json(request)
                error = error or validar(datos, parcial=(metodo == "PATCH"))
                if error:
                    return responder({"error": error}, 400)
                nuevo = {**actual, **datos}          # PATCH: mezcla; PUT: trae todo
                filas = await self.consultar(
                    "UPDATE estaciones SET nombre = ?, comuna = ?, tipo = ?, pm25 = ? WHERE id = ? RETURNING *",
                    nuevo["nombre"].strip(), nuevo["comuna"].strip(), nuevo["tipo"], float(nuevo["pm25"]),
                    id_estacion)
                return responder(con_episodio(filas[0]))

            if metodo == "DELETE":
                await self.consultar("DELETE FROM estaciones WHERE id = ?", id_estacion)
                return responder({"mensaje": f"Estacion {id_estacion} eliminada", "eliminada": actual})

            return responder({"error": "Metodo no permitido"}, 405,
                             {"Allow": "GET, PUT, PATCH, DELETE"})

        except Exception as e:
            # Cualquier error inesperado (por ejemplo, la base no esta conectada).
            return responder({"error": "Error interno del servidor", "detalle": str(e)}, 500)
