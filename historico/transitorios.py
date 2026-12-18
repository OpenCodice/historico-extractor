"""Los transitorios de un decreto, leídos de su PDF del Diario Oficial.

Para un decreto que la transcripción todavía no trae. Solo lee PDF con texto:
los renglones de cada columna, con su posición. Un párrafo empieza donde el
renglón entra con sangría o lo separa un espacio mayor que el interlineado.
"""
import pathlib
import re
import statistics

from .decretos import columnas

TITULO = re.compile(r"(?:art[íi]culos?\s+)?transitorios?\.?", re.I)
CIERRE = re.compile(
    r"(?:sal[óo]n de sesiones|(?:ciudad de )?m[ée]xico,\s*(?:d\.\s*f\.,?\s*)?a\s+\d+[o°º]?\.?\s+de\s+[a-z]+\s+(?:de\s+)?\d{4})",
    re.I)
UNIDADES = ("primero", "segundo", "tercero", "cuarto", "quinto", "sexto", "séptimo", "octavo", "noveno")
ORDINALES = (["único", *UNIDADES, "décimo"] + [f"décimo {u}" for u in UNIDADES] + ["vigésimo"]
             + [f"vigésimo {u}" for u in UNIDADES] + ["trigésimo"] + [f"trigésimo {u}" for u in UNIDADES])
def _patron(ordinal: str) -> str:
    """El ordinal como lo escribe el DOF: con o sin acentos, y los compuestos
    juntos, separados o con guion («Décimo Primero», «Decimoprimero»)."""
    letras = {"a": "[aá]", "e": "[eé]", "i": "[ií]", "o": "[oó]", "u": "[uú]", " ": r"[\s-]*"}
    sin = ordinal.translate(str.maketrans("áéíóú", "aeiou"))
    return "".join(letras.get(c, c) for c in sin)


ROTULO = re.compile(
    r"(?:art[íi]culo\s+)?(?:transitorio\s+)?(?:"
    + "|".join(f"(?P<o{n}>{_patron(o)})" for n, o in sorted(enumerate(ORDINALES), key=lambda x: -len(x[1])))
    + r")\s*(?:[.:]\s*[-–—]*|[-–—]+)\s*", re.I)
MEMBRETE = 3
ES_MEMBRETE = re.compile(r"ICIAL|Secci[óo]n|\\b(?:19|20)\\d{2}\\b")
HOLGURA = 8
SANGRIA = 5


def _ordinal(texto: str) -> tuple[str, int] | None:
    """(ordinal, dónde termina su rótulo) si el párrafo abre un transitorio."""
    m = ROTULO.match(texto)
    return (ORDINALES[int(m.lastgroup[1:])], m.end()) if m else None


def renglones(pdf: pathlib.Path) -> list[dict]:
    """Los renglones del PDF en orden de lectura, con su columna. Sin el
    membrete de cada página (su primer renglón: fecha, «DIARIO OFICIAL» y
    folio), que una página a columnas reparte entre ellas."""
    import pdfplumber
    salida = []
    with pdfplumber.open(pdf) as doc:
        for n, pagina in enumerate(doc.pages):
            tramos = [pagina.crop((a, 0, b, pagina.height)).extract_text_lines() for a, b in columnas(pagina)]
            tope = min((l["top"] for lineas in tramos for l in lineas), default=0)
            for c, lineas in enumerate(tramos):
                lineas = [l for l in lineas if l["top"] > tope + MEMBRETE or not ES_MEMBRETE.search(l["text"])]
                margen = min((l["x0"] for l in lineas), default=0)
                borde = max((l["x1"] for l in lineas), default=0)
                for l in lineas:
                    salida.append({"texto": l["text"].strip(), "y": l["top"], "tramo": (n, c),
                                   "corto": l["x1"] < borde - HOLGURA, "sangria": l["x0"] - margen})
    return salida


def parrafos(lineas: list[dict]) -> list[str]:
    """El DOF justifica el texto: un párrafo termina en un renglón que no
    llega al margen derecho, o lo separa del siguiente un espacio mayor que
    el interlineado."""
    pasos = [b["y"] - a["y"] for a, b in zip(lineas, lineas[1:]) if a["tramo"] == b["tramo"] and b["y"] > a["y"]]
    interlineado = statistics.median(pasos) if pasos else 0
    salida, previo = [], None
    for l in lineas:
        if previo is None or previo["corto"]:
            nuevo = True
        elif l["tramo"] == previo["tramo"]:
            nuevo = l["y"] - previo["y"] > interlineado * 1.25
        else:
            # Al cambiar de página no hay espacio que medir: abre párrafo el
            # renglón que entra con más sangría que el anterior.
            nuevo = l["sangria"] > previo["sangria"] + SANGRIA
        if nuevo:
            salida.append(l["texto"])
        elif salida[-1].endswith("-") and l["texto"][:1].islower():
            salida[-1] = salida[-1][:-1] + l["texto"]
        else:
            salida[-1] += " " + l["texto"]
        previo = l
    return salida


def leer(pdf: pathlib.Path) -> list[str]:
    """Los transitorios del decreto como párrafos: `## Artículo transitorio
    <ordinal>` antes del texto de cada uno. Lista vacía si el PDF no deja
    ubicarlos sin duda (un solo título «Transitorios» y su cierre)."""
    lineas = renglones(pdf)
    titulos = [i for i, l in enumerate(lineas) if TITULO.fullmatch(l["texto"])]
    if len(titulos) != 1:
        return []
    cuerpo = lineas[titulos[0] + 1:]
    fin = next((i for i, l in enumerate(cuerpo) if CIERRE.match(l["texto"])), None)
    if not fin:
        return []
    salida = []
    for parrafo in parrafos(cuerpo[:fin]):
        rotulo = _ordinal(parrafo)
        if rotulo:
            salida.append(f"## Artículo transitorio {rotulo[0]}")
            parrafo = parrafo[rotulo[1]:].strip()
        elif not salida:
            return []
        if parrafo:
            salida.append(parrafo)
    return salida
