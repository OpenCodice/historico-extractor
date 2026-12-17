"""El texto de un decreto tal como lo publicó el DOF, para cotejar contra él.

La Cámara guarda cada decreto de reforma (`LeyesBiblio/ref/dof/`). Los de 1993
en adelante y el texto original de 1917 son PDF con texto, a dos o tres
columnas; los anteriores son imágenes y no se leen aquí.
"""
import collections
import hashlib
import pathlib
import re
import urllib.request

from .capturas import AGENTE

MARCA = re.compile(r"^(?:\d+[oa]?|[a-zñ]|[IVXLC]+|[A-Z])[.)]\s+")
TRAMO = 25


def letras(texto: str) -> str:
    return re.sub(r"[\W_]+", "", texto).lower()


def columnas(pagina, minimo: int = 4, cruzan: float = 0.15) -> list[tuple[float, float]]:
    """Las columnas de una página: las separa una franja vertical que casi
    ningún renglón cruza (el membrete y los títulos sí la cruzan)."""
    palabras = pagina.extract_words()
    if not palabras:
        return []
    ancho = int(pagina.width) + 2
    renglones = collections.defaultdict(set)
    for p in palabras:
        renglones[round(p["top"] / 3)].update(range(max(0, int(p["x0"])), min(ancho, int(p["x1"]) + 1)))
    cubre = [0] * ancho
    for xs in renglones.values():
        for x in xs:
            cubre[x] += 1
    izquierda = max(0, int(min(p["x0"] for p in palabras)))
    derecha = min(ancho - 1, int(max(p["x1"] for p in palabras)))
    cortes, inicio = [], None
    for x in range(izquierda, derecha + 1):
        if cubre[x] <= len(renglones) * cruzan:
            inicio = x if inicio is None else inicio
        else:
            if inicio is not None and x - inicio >= minimo and inicio > izquierda:
                cortes.append((inicio + x) / 2)
            inicio = None
    bordes = [0, *cortes, pagina.width]
    return [(a, b) for a, b in zip(bordes, bordes[1:]) if b - a > 40]


def leer(pdf: pathlib.Path) -> str:
    """Las letras del decreto, columna por columna."""
    import pdfplumber
    partes = []
    with pdfplumber.open(pdf) as doc:
        for pagina in doc.pages:
            for a, b in columnas(pagina):
                partes.append(pagina.crop((a, 0, b, pagina.height)).extract_text() or "")
    return letras("\n".join(partes))


def bajar(url: str, carpeta: pathlib.Path) -> tuple[pathlib.Path, str]:
    """(archivo, sha256) del decreto; lo descarga si no está en `carpeta`."""
    destino = carpeta / url.rsplit("/", 1)[-1]
    if not destino.exists():
        carpeta.mkdir(parents=True, exist_ok=True)
        datos = urllib.request.urlopen(urllib.request.Request(url, headers=AGENTE), timeout=120).read()
        if not datos.startswith(b"%PDF"):
            raise RuntimeError(f"{url}: no es un PDF")
        destino.write_bytes(datos)
    return destino, hashlib.sha256(destino.read_bytes()).hexdigest()


def trae(parrafo: str, decreto: str) -> bool:
    """¿El decreto trae ese párrafo, letra por letra? Vale sin la marca del
    inciso (la transcripción la normaliza) y partido en dos tramos: entre una
    columna y la siguiente se cuela el membrete de la página."""
    for texto in (parrafo, MARCA.sub("", parrafo)):
        clave = letras(texto)
        if not clave:
            continue
        if clave in decreto:
            return True
        n = len(clave)
        while n > TRAMO and clave[:n] not in decreto:
            n -= 1
        if n >= TRAMO and len(clave) - n >= TRAMO and clave[n:] in decreto:
            return True
    return False
