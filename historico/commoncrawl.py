"""Los PDF de LeyesBiblio que guarda Common Crawl y Wayback no.

Common Crawl rastrea la web completa cada cierto tiempo y publica cada
respuesta dentro de un archivo WARC (ARC antes de 2013); su índice dice en qué
archivo, en qué posición y con qué longitud quedó cada una. Aporta pocas
versiones, pero algunas no están en ningún otro lado.

`commoncrawl.tsv` es el registro de lo que sirve: los PDF completos de
documentos declarados cuyo contenido Wayback no tiene. `sondear` lo rehace
recorriendo todos los índices; las tandas solo lo leen.
"""
import gzip
import http.client
import json
import pathlib
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from . import RAIZ, configuracion

REGISTRO = RAIZ / "commoncrawl.tsv"
COLUMNAS = ("captura", "url", "registro", "posicion", "longitud")
INDICES = "https://index.commoncrawl.org"
DATOS = "https://data.commoncrawl.org"
CARPETA = "diputados.gob.mx/LeyesBiblio/pdf/*"
AGENTE = {"User-Agent": "OpenCodice-historico"}
FALLO_DE_RED = (OSError, http.client.HTTPException)
LARGO = re.compile(rb"^Content-Length:\s*(\d+)\s*$", re.I | re.M)


def leer_registro() -> list[dict]:
    if not REGISTRO.exists():
        return []
    return [dict(zip(COLUMNAS, l.split("\t"))) for l in REGISTRO.read_text().splitlines()[1:]]


def del_documento(patron: str) -> list[dict]:
    """Los registros cuyo archivo lleva alguno de los nombres del documento."""
    nombre = re.compile(patron, re.I)
    return [r for r in leer_registro() if nombre.fullmatch(r["url"].rsplit("/", 1)[-1])]


def lugar(r: dict) -> str:
    """Dónde está el registro, como lo guarda el manifiesto."""
    return f"{r['registro']}:{r['posicion']}:{r['longitud']}"


def direccion(lugar_: str) -> str:
    """La dirección pública del registro, con el rango de bytes que ocupa en
    su archivo: es la procedencia que lleva el commit."""
    archivo, posicion, longitud = lugar_.rsplit(":", 2)
    return f"{DATOS}/{archivo}#bytes={posicion}-{int(posicion) + int(longitud) - 1}"


def cuerpo(registro: bytes) -> bytes | None:
    """El PDF de un registro WARC o ARC ya descomprimido, o None si no está
    entero. Common Crawl corta lo que pasa de su tope (512 KB en los primeros
    rastreos, 1 MB después). Los registros WARC lo marcan y ajustan el
    `Content-Length` de la respuesta a lo guardado; los ARC no marcan nada y
    conservan el del servidor, que entonces no coincide con lo que traen."""
    inicio = registro.find(b"HTTP/1.")
    fin = registro.find(b"\r\n\r\n", inicio)
    if inicio < 0 or fin < 0 or b"WARC-Truncated" in registro[:inicio]:
        return None
    declarado = LARGO.search(registro[inicio:fin])
    if not declarado:
        return None
    datos = registro[fin + 4:fin + 4 + int(declarado[1])]
    if len(datos) != int(declarado[1]) or not datos.startswith(b"%PDF"):
        return None
    return datos


def _pedir(url: str, cabeceras: dict | None = None, intentos: int = 8) -> bytes | None:
    """Common Crawl contesta 503 cuando va cargado: se insiste despacio."""
    for intento in range(intentos):
        try:
            return urllib.request.urlopen(
                urllib.request.Request(url, headers=AGENTE | (cabeceras or {})), timeout=120).read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return b""
        except FALLO_DE_RED:
            pass
        time.sleep(10 * (intento + 1))
    return None


def bajar(lugar_: str) -> bytes | None:
    """El PDF de un registro, pidiendo solo sus bytes del archivo."""
    archivo, posicion, longitud = lugar_.rsplit(":", 2)
    rango = f"bytes={posicion}-{int(posicion) + int(longitud) - 1}"
    crudo = _pedir(f"{DATOS}/{archivo}", {"Range": rango})
    if not crudo:
        return None
    try:
        return cuerpo(gzip.decompress(crudo))
    except (OSError, EOFError):
        return None


def sondear(cache: pathlib.Path, en_wayback: set[str], avisar=print) -> int:
    """Rehace el registro. `en_wayback`: las huellas (sha1 en base32, la misma
    que usa Common Crawl) de lo que Wayback ya tiene. Cada índice se pide una
    vez y queda en `cache`; un rastreo nuevo solo suma el suyo."""
    cache.mkdir(parents=True, exist_ok=True)
    lista = _pedir(f"{INDICES}/collinfo.json")
    if not lista:
        raise RuntimeError("Common Crawl no entregó la lista de sus índices")
    consulta = urllib.parse.urlencode({
        "url": CARPETA, "output": "json", "filter": "=status:200",
        "fl": "timestamp,url,digest,length,filename,offset"})
    patrones = [re.compile(d["archivos"], re.I) for d in configuracion()["documentos"]]
    vistos, filas = set(en_wayback), []
    for indice in sorted(c["id"] for c in json.loads(lista)):
        guardado = cache / f"{indice}.jsonl"
        if not guardado.exists():
            texto = _pedir(f"{INDICES}/{indice}-index?{consulta}")
            if texto is None:
                raise RuntimeError(f"{indice}: el índice no respondió")
            guardado.write_bytes(texto)
            time.sleep(4)
        for linea in guardado.read_text().splitlines():
            c = json.loads(linea)
            nombre = c["url"].rsplit("/", 1)[-1]
            if c["digest"] in vistos or not any(p.fullmatch(nombre) for p in patrones):
                continue
            vistos.add(c["digest"])
            r = {"captura": c["timestamp"], "url": c["url"], "registro": c["filename"],
                 "posicion": c["offset"], "longitud": c["length"]}
            entero = cache / f"{c['digest']}.entero"
            if not entero.exists():
                entero.write_text("si" if bajar(lugar(r)) else "no")
                time.sleep(1)
            if entero.read_text() == "si":
                filas.append(r)
                avisar(f"{c['timestamp']} {nombre}")
    filas.sort(key=lambda r: (r["captura"], r["url"]))
    REGISTRO.write_text("\n".join(
        ["\t".join(COLUMNAS)] + ["\t".join(r[c] for c in COLUMNAS) for r in filas]) + "\n")
    return len(filas)
