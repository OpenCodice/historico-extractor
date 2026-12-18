"""El texto de un decreto escaneado, leído por reconocimiento óptico.

Los decretos de 1921 a 1992 son imágenes del Diario Oficial a 150 ppp. Se leen
con el reconocedor de texto de macOS (`vision/ocr.swift`), que solo corre ahí:
por eso la lectura se guarda en `ocr/`, junto al sha256 del PDF del que salió,
y el cotejo la toma de ahí. Una lectura óptica se equivoca en letras sueltas:
contra ella solo se puede cotejar por parecido (`parecido`), nunca letra por
letra.
"""
import collections
import difflib
import hashlib
import json
import pathlib
import subprocess
import tempfile

from .decretos import letras

AQUI = pathlib.Path(__file__).parent
MOTOR = "vision-macos/accurate/es-ES/300ppp"
SEMILLA = 8
HOLGURA = 8
PARECIDO = 0.9


def reconocer(pdf: pathlib.Path) -> list[list[dict]]:
    """Los renglones de cada página, con su caja (en fracciones de la página)."""
    binario = AQUI / "vision" / "ocr"
    fuente = binario.with_suffix(".swift")
    if not binario.exists() or binario.stat().st_mtime < fuente.stat().st_mtime:
        subprocess.run(["swiftc", "-O", str(fuente), "-o", str(binario)], check=True)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-r", "300", "-png", str(pdf), f"{tmp}/p"], check=True)
        imagenes = sorted(pathlib.Path(tmp).glob("p-*.png"))
        salida = subprocess.run([str(binario), *map(str, imagenes)], check=True, capture_output=True, text=True).stdout
    return [json.loads(linea)["lineas"] for linea in salida.splitlines()]


def _cortes(renglones: list[dict], cruzan: float = 0.12, minimo: int = 4) -> list[float]:
    """Dónde se separan las columnas: franjas verticales que casi ningún
    renglón cruza. En milésimas del ancho de la página."""
    filas = collections.defaultdict(set)
    for r in renglones:
        # La caja de un renglón sale con holgura: sin ella, dos columnas
        # pegadas se tocan.
        filas[round(r["y"] * 400)].update(range(int(r["x"] * 1000) + HOLGURA,
                                                int((r["x"] + r["w"]) * 1000) - HOLGURA + 1))
    cubre = collections.Counter(x for xs in filas.values() for x in xs)
    if not cubre:
        return []
    cortes, inicio = [], None
    for x in range(min(cubre), max(cubre) + 1):
        if cubre[x] <= len(filas) * cruzan:
            inicio = x if inicio is None else inicio
        else:
            if inicio is not None and x - inicio >= minimo:
                cortes.append((inicio + x) / 2000)
            inicio = None
    return cortes


def en_orden(renglones: list[dict]) -> list[dict]:
    """Los renglones de una página en orden de lectura: por bandas (un título
    a todo lo ancho abre una nueva) y, dentro de cada una, columna por columna."""
    cortes = _cortes(renglones)
    bandas = [[]]
    for r in sorted(renglones, key=lambda r: r["y"]):
        cruza = [c for c in cortes if r["x"] + 0.02 < c < r["x"] + r["w"] - 0.02]
        if cruza:
            bandas += [[r], []]
        else:
            bandas[-1].append(r)
    lineas = []
    for banda in bandas:
        columna = lambda r: sum(1 for c in cortes if r["x"] + r["w"] / 2 > c)
        porciones = collections.defaultdict(list)
        for r in banda:
            porciones[columna(r)].append(r)
        for c in sorted(porciones):
            # Los pedazos de un mismo renglón llegan sueltos: van de izquierda a derecha.
            lineas += sorted(porciones[c], key=lambda r: (round(r["y"] * 250), r["x"]))
    return lineas


def ordenar(renglones: list[dict]) -> str:
    return "\n".join(r["t"] for r in en_orden(renglones))


def leer(pdf: pathlib.Path, carpeta: pathlib.Path) -> str:
    """El texto guardado del decreto; lo reconoce y lo guarda si falta o si el
    PDF cambió."""
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    destino = carpeta / f"{pdf.stem}.json"
    if destino.exists():
        guardado = json.loads(destino.read_text(encoding="utf-8"))
        if guardado["sha256"] == sha and guardado["motor"] == MOTOR:
            return "\n\n".join(guardado["paginas"])
    paginas = [ordenar(p) for p in reconocer(pdf)]
    carpeta.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps({"archivo": pdf.name, "sha256": sha, "motor": MOTOR, "paginas": paginas},
                                  ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return "\n\n".join(paginas)


class Lectura:
    """Las letras de una lectura óptica, indexadas para buscar un párrafo por
    parecido."""

    def __init__(self, texto: str):
        self.letras = letras(texto)
        self.donde = collections.defaultdict(list)
        for i in range(len(self.letras) - SEMILLA + 1):
            self.donde[self.letras[i:i + SEMILLA]].append(i)

    def parecido(self, parrafo: str) -> tuple[float, str]:
        """(fracción de las letras del párrafo que la lectura trae en orden,
        el tramo de la lectura donde está)."""
        clave = letras(parrafo)
        if not clave or not self.letras:
            return 0.0, ""
        if clave in self.letras:
            return 1.0, clave
        # Cada semilla compartida vota por el desfase entre párrafo y lectura;
        # el párrafo está donde se juntan los votos.
        votos = collections.Counter()
        for i in range(0, max(1, len(clave) - SEMILLA + 1)):
            for j in self.donde.get(clave[i:i + SEMILLA], ()):
                votos[(j - i) // 64] += 1
        mejor = (0.0, "")
        for cubeta, _ in votos.most_common(3):
            a = max(0, cubeta * 64 - 96)
            tramo = self.letras[a:a + len(clave) + 256]
            bloques = difflib.SequenceMatcher(None, clave, tramo, autojunk=False).get_matching_blocks()
            comunes = sum(b.size for b in bloques)
            if comunes / len(clave) > mejor[0]:
                usados = [b for b in bloques if b.size]
                mejor = (comunes / len(clave), tramo[usados[0].b:usados[-1].b + usados[-1].size])
        return mejor
