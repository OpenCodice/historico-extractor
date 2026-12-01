"""Capturas de Wayback del PDF de un documento, cada una con la fecha de su portada.

LeyesBiblio publica cada ley en una sola URL que se sobrescribe con cada
reforma; las versiones anteriores solo sobreviven en las capturas de Wayback.
El manifiesto (`manifiestos/<clave>.tsv`) es la procedencia de cada versión:
qué captura, de qué URL, con qué sha256 y qué «Última reforma» dice su portada.
"""
import hashlib
import http.client
import pathlib
import re
import time
import urllib.parse
import urllib.request

import pdfplumber

from . import MANIFIESTOS, almacen, commoncrawl, configuracion

CDX = "https://web.archive.org/cdx/search/cdx"
CARPETA_PDF = "diputados.gob.mx/LeyesBiblio/pdf/"
CARPETA_MOVIL = "diputados.gob.mx/LeyesBiblio/pdf_mov/"
COLUMNAS = ("archivo", "captura", "url", "sha256", "bytes", "version", "paginas", "origen", "fechada_por", "registro")
NOTA_DOF = re.compile(r"DOF (\d{2})-(\d{2})-\s?(\d{4})")
PORTADA = re.compile(
    r"[ÚU]ltimas?\s+[Rr]eformas?\s+(?:publicadas?\s+)?(?:en\s+el\s+)?(?:DOF|D\.O\.F\.)?"
    r"\s*:?\s*(\d{1,2})[-/](\d{1,2})[-/](\d{4})", re.S)
AGENTE = {"User-Agent": "OpenCodice-historico"}
PAUSA = 4
FALLO_DE_RED = (OSError, http.client.HTTPException)


MESES = {m: n for n, m in enumerate(
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split(), 1)}
ORIGEN = re.compile(
    r"publicad[oa]s?\s+en\s+el\s+Diario\s+Oficial\s+de\s+la\s+Federación\s+(?:el\s+(?:día\s+)?)?"
    r"(\d{1,2})\s*[º°o]?\.?\s+de\s+([a-z]+)\s+(?:del?\s+)?(\d{4})", re.I)


def version_de_portada(texto: str) -> str:
    """La fecha de la última reforma; una ley sin reformas está en la versión
    de su publicación."""
    m = PORTADA.search(texto)
    return f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}" if m else origen_de_portada(texto)


def origen_de_portada(texto: str) -> str:
    """Cuándo se publicó la ley. Distingue a una ley de la que abrogó con el
    mismo nombre y, a veces, el mismo archivo (la LISR de 2002 y la de 2013)."""
    m = ORIGEN.search(texto)
    if not m or m[2].lower() not in MESES:
        return ""
    return f"{m[3]}-{MESES[m[2].lower()]:02d}-{int(m[1]):02d}"


def _ilegible(fila: dict) -> bool:
    return (fila.get("version") or "").startswith("ilegible")


def fechada_por(clave: str) -> str:
    """'portada', o 'notas' en los documentos declarados con `version_por_notas`:
    la Cámara no siempre cambia la portada (en el Código de Comercio, cuando
    solo se actualizan sus cantidades), y la versión es entonces la fecha más
    reciente que anotan sus artículos."""
    propio = configuracion().get("por_documento", {}).get(clave, {})
    return "notas" if propio.get("version_por_notas") else "portada"


def leer_portada(pdf: pathlib.Path, por_notas: bool = False, tope: str = "9999") -> tuple[str, int, str]:
    """(versión, páginas, origen). Wayback trunca algunas capturas a 1 MB: esas
    no abren y quedan sin versión, con el motivo en su lugar. Con `por_notas`,
    la versión es la mayor entre la portada y las notas, sin pasar de `tope`
    (el día de la captura)."""
    try:
        with pdfplumber.open(pdf) as doc:
            portada = doc.pages[0].extract_text() or ""
            version = version_de_portada(portada)
            if por_notas:
                anotadas = {f"{a}-{m}-{d}" for p in doc.pages
                            for d, m, a in NOTA_DOF.findall(p.extract_text() or "")}
                version = max([version] + [f for f in anotadas if f <= tope])
            return version, len(doc.pages), origen_de_portada(portada)
    except Exception as e:
        return f"ilegible: {type(e).__name__}", 0, ""


def listar(patron: str, cache: pathlib.Path | None = None,
           carpeta: str = CARPETA_PDF) -> list[tuple[str, str]]:
    """(captura, url) de cada contenido distinto archivado para ese nombre de
    archivo. El listado es el de toda la carpeta de LeyesBiblio; con `cache`
    se pide una vez al día y sirve para todos los documentos."""
    if cache and cache.exists() and time.time() - cache.stat().st_mtime < 86400:
        return filtrar(cache.read_text().splitlines(), patron)
    consulta = urllib.parse.urlencode({
        "url": carpeta, "matchType": "prefix", "collapse": "digest",
        "fl": "timestamp,original,digest", "filter": "statuscode:200"})
    pedido = urllib.request.Request(f"{CDX}?{consulta}", headers=AGENTE)
    for intento in range(4):
        try:
            texto = urllib.request.urlopen(pedido, timeout=300).read().decode()
            break
        except FALLO_DE_RED:
            if intento == 3:
                raise
            time.sleep(30 * (intento + 1))
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(texto)
    return filtrar(texto.splitlines(), patron)


def filtrar(lineas: list[str], patron: str) -> list[tuple[str, str]]:
    nombre = re.compile(patron, re.I)
    vistos, capturas = set(), []
    for linea in lineas:
        partes = linea.split()
        if len(partes) != 3:
            continue
        ts, url, digest = partes
        if nombre.fullmatch(url.rsplit("/", 1)[-1]) and digest not in vistos:
            vistos.add(digest)
            capturas.append((ts, url))
    return sorted(capturas)


def leer_manifiesto(clave: str) -> list[dict]:
    ruta = MANIFIESTOS / f"{clave}.tsv"
    if not ruta.exists():
        return []
    return [dict(zip(COLUMNAS, l.split("\t"))) for l in ruta.read_text().splitlines()[1:]]


def escribir_manifiesto(clave: str, filas: list[dict]) -> None:
    filas = sorted(filas, key=lambda f: f["captura"])
    cuerpo = ["\t".join(COLUMNAS)] + ["\t".join(str(f.get(c, "")) for c in COLUMNAS) for f in filas]
    MANIFIESTOS.mkdir(exist_ok=True)
    (MANIFIESTOS / f"{clave}.tsv").write_text("\n".join(cuerpo) + "\n")


def es_movil(fila: dict) -> bool:
    return "/pdf_mov/" in fila.get("url", "")


def fuente(fila: dict) -> str:
    """La dirección pública de la que se puede volver a bajar la captura."""
    if fila.get("registro"):
        return commoncrawl.direccion(fila["registro"])
    return f"https://web.archive.org/web/{fila['captura']}id_/{fila['url']}"


def _de_origen(fila: dict) -> bytes | None:
    if fila.get("registro"):
        return commoncrawl.bajar(fila["registro"])
    return _bajar(fuente(fila))


def descargar(clave: str, patron: str, destino: pathlib.Path, capturas=None,
              movil: str | None = None) -> list[dict]:
    """Deja el manifiesto al día: baja y fecha las capturas que aún no están
    en él. Las ya registradas no se vuelven a pedir (`asegurar` las trae si
    hacen falta). Se puede relanzar. `movil`: el patrón del nombre de la edición para
    móvil de la ley, que la Cámara publica en otra carpeta desde 2019 y se
    archivó en otros días que el PDF principal. A las de Wayback se suman los
    registros de Common Crawl del documento (`commoncrawl.tsv`)."""
    destino.mkdir(parents=True, exist_ok=True)
    filas = {f["archivo"]: f for f in leer_manifiesto(clave)}
    modo = fechada_por(clave)
    if capturas is None:
        capturas = listar(patron, destino.parent / "_cdx.txt")
        if movil:
            capturas += listar(movil, destino.parent / "_cdx_movil.txt", CARPETA_MOVIL)
        capturas += [(r["captura"], r["url"], commoncrawl.lugar(r)) for r in commoncrawl.del_documento(patron)]
    for ts, url, *resto in capturas:
        registro = resto[0] if resto else ""
        archivo = f"{ts}_{'cc_' if registro else ''}{url.rsplit('/', 1)[-1]}"
        ruta = destino / archivo
        # Una portada de la que no se leyó cuándo se publicó la ley se vuelve
        # a leer: sin ese dato sus capturas se mezclan con las de otra ley.
        if archivo in filas and (filas[archivo].get("origen") or _ilegible(filas[archivo])) \
                and (filas[archivo].get("fechada_por") or "portada") == modo:
            continue
        if not ruta.exists():
            datos = _de_origen({"captura": ts, "url": url, "registro": registro})
            if datos is None:
                continue
            ruta.write_bytes(datos)
            almacen.guardar(datos)
            time.sleep(PAUSA)
        datos = ruta.read_bytes()
        version, paginas, origen = leer_portada(ruta, modo == "notas", f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}")
        filas[archivo] = {"archivo": archivo, "captura": ts, "url": url,
                          "sha256": hashlib.sha256(datos).hexdigest(), "bytes": len(datos),
                          "version": version, "paginas": paginas, "origen": origen,
                          "fechada_por": modo, "registro": registro}
        escribir_manifiesto(clave, list(filas.values()))
    return list(filas.values())


def asegurar(fila: dict, destino: pathlib.Path) -> pathlib.Path:
    """El PDF de una captura del manifiesto, bajándolo si no está en disco.
    Tiene que ser el mismo que se fechó: se comprueba su sha256."""
    ruta = destino / fila["archivo"]
    if not ruta.exists():
        # Primero la copia propia: no depende de Wayback ni de su ritmo.
        datos = almacen.traer(fila["sha256"])
        if datos is None:
            datos = _de_origen(fila)
            if datos is None or hashlib.sha256(datos).hexdigest() != fila["sha256"]:
                raise RuntimeError(f"{fila['archivo']}: ni el almacén ni su archivo entregan la captura registrada")
            almacen.guardar(datos)
            time.sleep(PAUSA)
        destino.mkdir(parents=True, exist_ok=True)
        ruta.write_bytes(datos)
    return ruta


def _bajar(url: str) -> bytes | None:
    for intento in range(4):
        try:
            datos = urllib.request.urlopen(
                urllib.request.Request(url, headers=AGENTE), timeout=120).read()
            if datos.startswith(b"%PDF"):
                return datos
        except FALLO_DE_RED:
            pass
        time.sleep(30 * (intento + 1))
    return None


def _rango(fila: dict) -> int:
    """Qué captura se prefiere para una misma versión: el PDF principal de
    Wayback, luego el de Common Crawl y al final la edición para móvil."""
    return 2 if es_movil(fila) else 1 if fila.get("registro") else 0


def versiones(clave: str) -> dict[str, dict]:
    """Versión → su captura más reciente: la Cámara corrige erratas y notas
    sin cambiar la fecha de la portada, y la última captura las trae. La
    edición para móvil solo entra en las versiones sin captura del PDF
    principal: es el mismo texto con otros renglones. Un registro de Common
    Crawl, que sí es el PDF principal, entra cuando Wayback no tiene esa
    versión: así sumarlo nunca cambia de qué captura sale una ya publicada. Solo
    cuentan las capturas de la ley vigente: las de otra con otro día de
    publicación son de la ley que esta abrogó. Las versiones declaradas en
    `versiones_fuera` no entran: su lectura no es fiel al PDF."""
    filas = [f for f in leer_manifiesto(clave) if re.fullmatch(r"\d{4}-\d\d-\d\d", f["version"])]
    vigente = next((f["origen"] for f in reversed(filas) if f.get("origen")), "")
    elegidas = {}
    for f in filas:
        actual = elegidas.get(f["version"])
        if f.get("origen", "") in ("", vigente) and (actual is None or _rango(f) <= _rango(actual)):
            elegidas[f["version"]] = f
    fuera = configuracion().get("versiones_fuera", {}).get(clave, {})
    return dict(sorted((v, f) for v, f in elegidas.items() if v not in fuera))
