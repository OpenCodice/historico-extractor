"""La línea del tiempo de la CPEUM desde 1917: un commit por publicación del DOF.

De 2006 en adelante hay versiones extraídas del PDF consolidado de la Cámara
(la rama `cpeum`): son las anclas. Antes no hay PDF consolidado: lo que
existe es el texto original y cada decreto, y una transcripción pública que
los aplica uno por uno (`transcripcion` en `documentos.json`). Esa
transcripción da la estructura (qué publicación tocó qué párrafo) y el texto
de lo que ya no existía en 2006; lo demás lo pone el texto extraído:

  - el estado de un artículo en la última publicación que cubre un ancla es
    el del ancla, literal;
  - un párrafo de la transcripción que llega sin cambios a un ancla lleva la
    redacción oficial desde la publicación en que nació. Si las notas de la
    Cámara anotan en ese tramo una reforma del artículo que la transcripción
    no aplicó, la redacción oficial vale solo desde esa fecha;
  - un párrafo que la transcripción reemplaza antes de llegar a un ancla se
    queda transcrito: es lo único sin cotejar, y cada commit dice cuántos son.

Las notas de reforma de la Cámara no van en el texto: aquí la nota es el
historial.
"""
import bisect
import collections
import difflib
import functools
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess

from . import decretos, ocr
from .cadena import FIRMA, PRIMER_DIA_DE_GIT, _git, _trailers

MESES = {m: n for n, m in enumerate(
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split(), 1)}
PUBLICADO = re.compile(r"Publicad[oa]s?\s+en\s+el\s+Diario\s+Oficial\s+de\s+la\s+Federación\s+el\s+"
                       r"(\d+)\S*\s+de\s+(\w+)\s+de[l]?\s+(\d{4})", re.S)
MARCA = re.compile(r"^(?:\d+[oa]?|[a-zñ]|[IVXLC]+|[A-Z]|#)[.)]\s")
LINEA_DE_NOTA = re.compile(r"_.*_")
FECHA = re.compile(r"(\d{2})-(\d{2})-\s?(\d{4})")
SIMILITUD = 0.6


def letras(texto: str) -> str:
    return re.sub(r"[\W_]+", "", texto).lower()


class Blobs:
    """Lee objetos de un repo con un solo proceso de git."""

    def __init__(self, repo):
        self.repo = repo
        self.proceso = subprocess.Popen(["git", "cat-file", "--batch"], cwd=repo,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.vistos = {}

    def leer(self, sha: str) -> str:
        if sha not in self.vistos:
            self.proceso.stdin.write(sha.encode() + b"\n")
            self.proceso.stdin.flush()
            largo = int(self.proceso.stdout.readline().split()[2])
            self.vistos[sha] = self.proceso.stdout.read(largo + 1)[:-1].decode("utf-8")
        return self.vistos[sha]

    def arbol(self, rev: str, carpeta: str) -> dict[str, str]:
        archivos = {}
        for linea in _git(self.repo, "ls-tree", "-r", rev, carpeta).splitlines():
            meta, ruta = linea.split("\t")
            archivos[pathlib.PurePosixPath(ruta).stem] = meta.split()[2]
        return archivos

    def cerrar(self):
        self.proceso.stdin.close()
        self.proceso.wait()


def parrafos_de_rst(texto: str) -> list[str]:
    """Los párrafos de un artículo de la transcripción: los separa un renglón
    en blanco o, en una lista, la marca del inciso siguiente."""
    parrafos, actual, sangria = [], None, 0
    for linea in texto.splitlines():
        if not linea.strip():
            actual = None
            continue
        sangrado = len(linea) - len(linea.lstrip())
        if actual is None or (MARCA.match(linea.strip()) and sangrado <= sangria):
            actual = [linea.strip()]
            parrafos.append(actual)
            sangria = sangrado
        else:
            actual.append(linea.strip())
    return [re.sub(r"\s+", " ", " ".join(p).replace("\\", "")) for p in parrafos]


def cuerpo_de_rst(texto: str) -> list[str]:
    return [p.replace("*", "") for p in parrafos_de_rst(texto) if not re.fullmatch(r"\*\*Artículo \d+.*\*\*", p)]


def transitorios_de_rst(texto: str) -> list[str]:
    return [re.sub(r"^\*\*(.+)\*\*$", r"## \1", p) for p in parrafos_de_rst(texto)]


NIVEL = {"-": "##", "~": "###", "^": "####"}


def estructura_de_rst(texto: str) -> list[tuple[str, str]]:
    """Los títulos, capítulos y secciones del articulado, cada uno con la
    clave del primer artículo que le sigue: (clave, encabezado en Markdown)."""
    lineas, abiertos, estructura = texto.splitlines(), [], []
    for linea, subrayado in zip(lineas, lineas[1:] + [""]):
        if linea.strip() and re.fullmatch(r"([-~^])\1{3,}", subrayado.strip()):
            if linea.lower().startswith("artículos transitorios"):
                break
            abiertos.append(f"{NIVEL[subrayado[0]]} {linea.strip()}")
        elif m := re.fullmatch(r"\.\. include:: (\d{3})\.rst", linea.strip()):
            estructura += [(m[1], encabezado) for encabezado in abiertos]
            abiertos = []
    return estructura


def indice(estructura: list[tuple[str, str]], encabezados: dict[str, str]) -> str:
    """El índice del articulado: cada división con los artículos que abarca."""
    abre = collections.defaultdict(list)
    for clave, encabezado in estructura:
        abre[clave].append(encabezado)
    bloques = ["# Constitución Política de los Estados Unidos Mexicanos"]
    for clave in sorted(encabezados):
        bloques += abre.pop(clave[:3], [])
        renglon = f"- [{encabezados[clave].removeprefix('# ')}](articulos/{clave}.md)"
        if bloques[-1].startswith("- "):
            bloques[-1] += "\n" + renglon
        else:
            bloques.append(renglon)
    return "\n\n".join(bloques) + "\n"


def metadata(estructura: list[tuple[str, str]], encabezados: dict[str, str], reformas: dict[str, list[str]],
             version: str) -> dict:
    """`metadata/articulos.json`, con la forma que publica el extractor: de
    cada artículo, su título y capítulo y las fechas en que cambió."""
    abre, division, articulos = collections.defaultdict(list), {"##": "", "###": ""}, []
    for clave, encabezado in estructura:
        abre[clave].append(encabezado)
    for clave in sorted(encabezados):
        for encabezado in abre.pop(clave[:3], []):
            nivel, nombre = encabezado.split(" ", 1)
            if nivel in division:
                division[nivel] = nombre.split(".")[0]
                if nivel == "##":
                    division["###"] = ""
        fechas = sorted(f for f, claves in reformas.items() if clave in claves)
        articulos.append({
            "clave": clave, "articulo": int(clave[:3]), "sufijo": clave[4:],
            "etiqueta": encabezados[clave].removeprefix("# "), "titulo": division["##"], "capitulo": division["###"],
            "ultima_reforma": fechas[-1] if fechas else None, "num_reformas": len(fechas), "reformas": fechas,
            "archivo": f"articulos/{clave}.md"})
    return {"fuente": "Diario Oficial de la Federación — CPEUM, H. Cámara de Diputados", "version": version,
            "articulos": articulos}


def parrafos_de_md(texto: str) -> tuple[str, list[str]]:
    """(encabezado, párrafos) de un artículo extraído, sin las notas."""
    lineas = [l.strip() for l in texto.splitlines() if l.strip()]
    return (next((l for l in lineas if l.startswith("# ")), ""),
            [l for l in lineas if not l.startswith("# ") and not LINEA_DE_NOTA.fullmatch(l)])


def fechas_de_notas(texto: str) -> set[str]:
    return {f"{a}-{m}-{d}" for l in texto.splitlines() if LINEA_DE_NOTA.fullmatch(l.strip())
            for d, m, a in FECHA.findall(l)}


def _parecido(a: str, b: str) -> float:
    x, y = collections.Counter(a.lower().split()), collections.Counter(b.lower().split())
    return 2 * sum((x & y).values()) / max(1, sum(x.values()) + sum(y.values()))


def _pares_en_orden(xs: list[str], ys: list[str]) -> list[tuple[int, int]]:
    """El emparejamiento en orden que más parecido suma, solo entre párrafos
    que se parecen."""
    n, m = len(xs), len(ys)
    valor = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            p = _parecido(xs[i], ys[j])
            valor[i][j] = max(valor[i + 1][j], valor[i][j + 1],
                              valor[i + 1][j + 1] + p if p >= SIMILITUD else 0.0)
    pares, i, j = [], 0, 0
    while i < n and j < m:
        p = _parecido(xs[i], ys[j])
        if p >= SIMILITUD and valor[i][j] == valor[i + 1][j + 1] + p:
            pares.append((i, j))
            i, j = i + 1, j + 1
        elif valor[i][j] == valor[i + 1][j]:
            i += 1
        else:
            j += 1
    return pares


@functools.lru_cache(maxsize=None)
def alinear(suyos: tuple[str, ...], oficiales: tuple[str, ...]) -> tuple[dict, frozenset, frozenset]:
    """Empareja los párrafos de la transcripción con los del texto oficial.
    Devuelve ({índice suyo: índices oficiales}, suyos sin par, oficiales sin par).
    Un párrafo que el oficial parte en varios (o al revés) cuenta como par."""
    pares, solos_x, solos_y = {}, set(), set()
    kx, ky = [letras(p) for p in suyos], [letras(p) for p in oficiales]
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, kx, ky, autojunk=False).get_opcodes():
        if op == "equal":
            pares.update({i1 + d: (j1 + d,) for d in range(i2 - i1)})
        elif i2 > i1 and j2 > j1 and "".join(kx[i1:i2]) == "".join(ky[j1:j2]):
            pares[i1] = tuple(range(j1, j2))
            pares.update({i: () for i in range(i1 + 1, i2)})
        else:
            hechos = _pares_en_orden(list(suyos[i1:i2]), list(oficiales[j1:j2]))
            pares.update({i1 + i: (j1 + j,) for i, j in hechos})
            solos_x |= set(range(i1, i2)) - {i1 + i for i, _ in hechos}
            solos_y |= set(range(j1, j2)) - {j1 + j for _, j in hechos}
    return pares, frozenset(solos_x), frozenset(solos_y)


def _mismo(a: list[str], b: list[str]) -> dict[int, int]:
    """Qué párrafo de `a` es, sin cambios, cuál de `b`."""
    mapa = {}
    for bloque in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        mapa.update({bloque.a + d: bloque.b + d for d in range(bloque.size)})
    return mapa


def leer_transcripcion(repo: pathlib.Path, commit: str) -> list[dict]:
    """Las publicaciones de la transcripción, en su orden: fecha del DOF que
    declara cada commit y el árbol de artículos y transitorios que deja."""
    blobs, pasos, anterior = Blobs(repo), [], {}
    registro = _git(repo, "log", "--reverse", "--format=%H%x01%B%x02", commit)
    for bloque in registro.split("\x02"):
        if "\x01" not in bloque:
            continue
        sha, cuerpo = bloque.strip().split("\x01", 1)
        m = PUBLICADO.search(cuerpo)
        completo = blobs.arbol(sha, "CPEUM/")
        arbol = {k: v for k, v in completo.items() if re.fullmatch(r"T?\d{3}", k)}
        if not m or m[2].lower() not in MESES or arbol == anterior:
            anterior = arbol or anterior
            continue
        pasos.append({"sha": sha, "fecha": f"{m[3]}-{MESES[m[2].lower()]:02d}-{int(m[1]):02d}",
                      "titulo": cuerpo.splitlines()[0], "arbol": arbol, "indice": completo.get("cpeum"),
                      "toca": {k for k in arbol if arbol[k] != anterior.get(k)}})
        anterior = arbol
    for p in pasos:
        p["texto"] = {k: blobs.leer(p["arbol"][k]) for k in p["toca"]}
        p["estructura"] = estructura_de_rst(blobs.leer(p["indice"])) if p["indice"] else []
    blobs.cerrar()
    return pasos


ERRATA = re.compile(r"Fe de erratas|Aclaración")


def _estado(pasos: list[dict], hasta: int, clave: str) -> list[str]:
    """Los párrafos del artículo tras la publicación `hasta`."""
    for paso in reversed(pasos[:hasta + 1]):
        if clave in paso["toca"]:
            return cuerpo_de_rst(paso["texto"][clave])
    raise ValueError(f"el artículo {clave} no existe en la publicación {hasta}")


def _poner(paso: dict, clave: str, parrafos: list[str]) -> None:
    paso["toca"].add(clave)
    paso["texto"][clave] = "\n\n".join(parrafos)


def _unico(parrafos: list[str], cumple, que: str) -> int:
    indices = [n for n, p in enumerate(parrafos) if cumple(p)]
    if len(indices) != 1:
        raise ValueError(f"{que}: {len(indices)} párrafos, se esperaba uno")
    return indices[0]


def _trasladar(base: list[str], antes: list[str], despues: list[str], que: str) -> list[str]:
    """Aplica sobre `base` lo que cambia de `antes` a `despues`. Solo si ese
    cambio cae en párrafos que `base` y `antes` comparten."""
    en_base, salida = _mismo(antes, base), list(base)
    cambios = [op for op in difflib.SequenceMatcher(None, antes, despues, autojunk=False).get_opcodes()
               if op[0] != "equal"]
    for _, i1, i2, j1, j2 in reversed(cambios):
        if i2 > i1:
            destino = [en_base.get(i) for i in range(i1, i2)]
            if None in destino or destino != list(range(destino[0], destino[0] + i2 - i1)):
                raise ValueError(f"{que}: las dos publicaciones cambian el mismo párrafo")
            inicio, fin = destino[0], destino[-1] + 1
        elif i1 and i1 - 1 in en_base:
            inicio = fin = en_base[i1 - 1] + 1
        elif i1 in en_base:
            inicio = fin = en_base[i1]
        else:
            raise ValueError(f"{que}: no se sabe dónde cae el párrafo nuevo")
        salida[inicio:fin] = despues[j1:j2]
    return salida


def ordenar(pasos: list[dict]) -> None:
    """Pone en orden de fecha las publicaciones que la transcripción trae
    después de una posterior (una aclaración antes del decreto siguiente).
    Si las dos tocan el mismo artículo, cada una se queda con sus párrafos."""
    i = 1
    while i < len(pasos):
        if pasos[i]["fecha"] >= pasos[i - 1]["fecha"]:
            i += 1
            continue
        tarde, pronto = pasos[i - 1], pasos[i]
        que = f"{pronto['fecha']} tras {tarde['fecha']}"
        if not tarde["estructura"] == pronto["estructura"] == pasos[i - 2]["estructura"]:
            raise ValueError(f"{que}: cambia la estructura y no se pueden reordenar")
        for clave in sorted(tarde["toca"] & pronto["toca"]):
            if clave.startswith("T"):
                raise ValueError(f"{que}: las dos tocan el transitorio {clave}")
            final = pronto["texto"][clave]
            _poner(pronto, clave, _trasladar(_estado(pasos, i - 2, clave), cuerpo_de_rst(tarde["texto"][clave]),
                                             cuerpo_de_rst(final), f"{que}, artículo {clave}"))
            tarde["texto"][clave] = final
        pasos[i - 1], pasos[i] = pronto, tarde
        i = max(1, i - 1)


def corregir(pasos: list[dict], correcciones: list[dict]) -> None:
    """Un error de copia de la transcripción, declarado con lo que imprimió el
    DOF: se corrige desde la publicación en que nació. La publicación que
    solo lo enmendaba deja de tocar el artículo."""
    for c in correcciones:
        clave, hechas = c["articulo"], 0
        for i, paso in enumerate(pasos):
            if clave not in paso["toca"] or paso["fecha"] < c["desde"]:
                continue
            parrafos = cuerpo_de_rst(paso["texto"][clave])
            hechas += sum(c["dice"] in p for p in parrafos)
            _poner(paso, clave, [p.replace(c["dice"], c["debe_decir"]) for p in parrafos])
            if i and cuerpo_de_rst(paso["texto"][clave]) == _estado(pasos, i - 1, clave):
                paso["toca"].discard(clave)
                del paso["texto"][clave]
        if not hechas:
            raise ValueError(f"corrección del artículo {clave}: la transcripción no dice «{c['dice']}»")


def separar_erratas(pasos: list[dict], erratas: list[dict]) -> None:
    """Una fe de erratas que la transcripción aplicó dentro de su decreto: el
    decreto vuelve a decir lo que imprimió el DOF y lo enmendado entra en la
    fecha de la fe de erratas, en su publicación (que se crea si no viene)."""
    for e in erratas:
        clave, que = e["articulo"], f"errata del {e['fecha']}, artículo {e['articulo']}"
        d = _unico(pasos, lambda p: p["fecha"] == e["decreto"] and clave in p["toca"], f"{que}: decreto")
        enmendado = cuerpo_de_rst(pasos[d]["texto"][clave])
        impreso = list(enmendado)
        for dice, debe_decir in e["cambios"]:
            n = _unico(impreso, lambda p: debe_decir in p, f"{que}: «{debe_decir}»")
            if impreso[n].count(debe_decir) != 1:
                raise ValueError(f"{que}: «{debe_decir}» aparece más de una vez")
            impreso[n] = impreso[n].replace(debe_decir, dice)
        suyas = [n for n, p in enumerate(pasos) if p["fecha"] == e["fecha"] and ERRATA.match(p["titulo"])]
        if len(suyas) > 1:
            raise ValueError(f"{que}: hay {len(suyas)} publicaciones de erratas ese día")
        if not suyas:
            previo = max(n for n, p in enumerate(pasos) if p["fecha"] <= e["fecha"])
            pasos.insert(previo + 1, {
                "sha": None, "fecha": e["fecha"], "titulo": e["titulo"], "propia": True,
                "arbol": pasos[previo]["arbol"], "indice": pasos[previo]["indice"],
                "estructura": pasos[previo]["estructura"], "toca": set(), "texto": {}})
            suyas = [previo + 1]
        if any(clave in p["toca"] for p in pasos[d + 1:suyas[0] + 1]):
            raise ValueError(f"{que}: otra publicación toca el artículo antes de la fe de erratas")
        _poner(pasos[d], clave, impreso)
        _poner(pasos[suyas[0]], clave, enmendado)


def adelantar(pasos: list[dict], adelantos: list[dict]) -> None:
    """Un párrafo que la transcripción aplicó con una publicación posterior a
    la que lo trajo: entra en la suya."""
    for a in adelantos:
        clave, que = a["articulo"], f"adelanto al {a['fecha']}, artículo {a['articulo']}"
        suya = _unico(pasos, lambda p: p["fecha"] == a["fecha"] and not ERRATA.match(p["titulo"]), f"{que}: decreto")
        otra = _unico(pasos, lambda p: p["fecha"] == a["aplicado"] and clave in p["toca"], f"{que}: aplicado")
        if clave in pasos[suya]["toca"] or any(clave in p["toca"] for p in pasos[suya + 1:otra]):
            raise ValueError(f"{que}: el artículo cambia entre las dos publicaciones")
        parrafos, despues = _estado(pasos, suya - 1, clave), cuerpo_de_rst(pasos[otra]["texto"][clave])
        empieza = lambda p: p.startswith(a["parrafo"])
        parrafos[_unico(parrafos, empieza, f"{que}: antes")] = despues[_unico(despues, empieza, f"{que}: después")]
        _poner(pasos[suya], clave, parrafos)


def complementar(pasos: list[dict], complementos: list[dict]) -> None:
    """Mete en su lugar las publicaciones que la transcripción no trae, con el
    texto declarado (leído del escaneo del decreto)."""
    for c in complementos:
        i = max(n for n, p in enumerate(pasos) if p["fecha"] <= c["fecha"])
        pasos.insert(i + 1, {
            "sha": None, "fecha": c["fecha"], "titulo": c["titulo"], "propia": True,
            "arbol": pasos[i]["arbol"], "indice": pasos[i]["indice"], "estructura": pasos[i]["estructura"],
            "toca": set(c["articulos"]),
            "texto": {clave: "\n\n".join(parrafos) for clave, parrafos in c["articulos"].items()}})


def leer_anclas(repo: pathlib.Path, ref: str, carpeta: str) -> list[dict]:
    blobs, anclas = Blobs(repo), []
    for sha in _git(repo, "rev-list", "--reverse", ref).split():
        trailers = _trailers(repo, sha)
        arbol = blobs.arbol(sha, f"{carpeta}/")
        anclas.append({"sha": sha, "fecha": trailers["Publicacion"], "trailers": trailers, "arbol": arbol,
                       "texto": {k: blobs.leer(v) for k, v in arbol.items()}})
    blobs.cerrar()
    return anclas


def ligar_cronologia(pasos: list[dict], cronologia: dict) -> list[str]:
    """Le pone a cada publicación su decreto de la cronología de la Cámara.
    Devuelve lo que no se pudo ligar."""
    por_fecha, erratas = collections.defaultdict(list), collections.defaultdict(list)
    for d in cronologia["decretos"]:
        por_fecha[d["fecha"]].append(d)
        for pub in d["publicaciones"]:
            if pub.get("etiqueta"):
                erratas[pub["fecha"]].append((d, pub))
    for pub in cronologia["original"]["publicaciones"]:
        if pub.get("etiqueta"):
            erratas[pub["fecha"]].append((None, pub))
    sueltos = []
    pasos[0] |= {"tipo": "alta", "decretos": [], "archivos": cronologia["original"]["publicaciones"][0]["archivos"]}
    for paso in pasos[1:]:
        es_errata = ERRATA.match(paso["titulo"])
        if es_errata and erratas.get(paso["fecha"]):
            de = erratas[paso["fecha"]]
            paso |= {"tipo": "erratas", "etiqueta": de[0][1]["etiqueta"],
                     "decretos": [d for d, _ in de if d], "archivos": de[0][1]["archivos"]}
        elif not es_errata and por_fecha.get(paso["fecha"]):
            decreto = por_fecha[paso["fecha"]].pop(0)
            paso |= {"tipo": "reforma", "decretos": [decreto], "archivos": decreto["publicaciones"][0]["archivos"]}
        else:
            paso |= {"tipo": "erratas" if es_errata else "reforma", "decretos": [], "archivos": []}
            sueltos.append(f"{paso['fecha']} {paso['titulo']}")
    sueltos += [f"decreto {d['numero']} ({f}) sin publicación en la transcripción"
                for f, ds in por_fecha.items() for d in ds]
    return sueltos


class Articulo:
    """Un artículo a lo largo de la cadena: sus estados en la transcripción y
    en las anclas, y el texto que le toca en cada publicación."""

    def __init__(self, clave: str, pasos: list[dict], anclas: list[dict], fechas: list[str], cubre: list[int],
                 sin_efecto: frozenset[str] = frozenset()):
        self.clave, self.fechas, self.cubre = clave, fechas, cubre
        self.en, self.estados = [], []
        for i, paso in enumerate(pasos):
            if clave in paso["toca"]:
                self.en.append(i)
                self.estados.append(cuerpo_de_rst(paso["texto"][clave]))
        self.sigue = [_mismo(a, b) for a, b in zip(self.estados, self.estados[1:])]
        anotadas = set().union(*(fechas_de_notas(a["texto"][clave]) for a in anclas))
        tocadas = {fechas[i] for i in self.en}
        self.omitidas = sorted(f for f in anotadas - tocadas - sin_efecto if fechas[0] < f <= fechas[-1])
        # La publicación en que cae una reforma que la transcripción omitió:
        # la última de esa fecha o, si no hay, la primera posterior.
        self.paso_omitida = {f: (bisect.bisect_right(fechas, f) - 1 if f in fechas else bisect.bisect_left(fechas, f))
                             for f in self.omitidas}
        self.eventos = sorted(set(self.en) | set(self.paso_omitida.values()))
        self.oficial = [parrafos_de_md(a["texto"][clave]) for a in anclas]
        # La Cámara retoca puntuación, acentos y notas «sic» entre una edición
        # y otra sin que haya reforma. Eso no es un cambio de la ley: vale la
        # lectura más reciente, hacia atrás, en todo el artículo si no le pasó
        # nada en el tramo y, si le pasó, en los párrafos con las mismas letras.
        for u in range(len(anclas) - 2, -1, -1):
            (encabezado, antes), (_, despues) = self.oficial[u], self.oficial[u + 1]
            if self._ultimo_evento(cubre[u], cubre[u + 1]) is None:
                self.oficial[u] = (encabezado, despues)
                continue
            antes = list(antes)
            for i, j in _mismo([letras(p) for p in antes], [letras(p) for p in despues]).items():
                antes[i] = despues[j]
            self.oficial[u] = (encabezado, antes)

    def estado_en(self, paso: int) -> int:
        return bisect.bisect_right(self.en, paso) - 1

    def _adelante(self, t: int, hasta: int, indice: int):
        for mapa in self.sigue[t:hasta]:
            indice = mapa.get(indice)
            if indice is None:
                return None
        return indice

    def _nace(self, t: int, indice: int) -> int:
        """La publicación en que nació el párrafo `indice` del estado `t`."""
        while t > 0:
            atras = {v: k for k, v in self.sigue[t - 1].items()}
            if indice not in atras:
                break
            t, indice = t - 1, atras[indice]
        return self.en[t]

    def _ultimo_evento(self, desde: int, hasta: int):
        """El último paso de (desde, hasta] en que le pasó algo al artículo."""
        n = bisect.bisect_right(self.eventos, hasta) - 1
        return self.eventos[n] if n >= 0 and self.eventos[n] > desde else None

    def texto(self, paso: int, ancla: int | None) -> tuple[str, list[tuple[str, bool]]]:
        """(encabezado, [(párrafo, origen)]) del artículo tras la publicación
        `paso`; `ancla` es la primera que la cubre. El origen de un párrafo
        oficial es None; el de uno transcrito, la publicación en que nació."""
        t = self.estado_en(paso)
        if ancla is None:
            previa = len(self.oficial) - 1
            if self._ultimo_evento(self.cubre[previa], paso) is None:
                return self.oficial[previa][0], [(p, None) for p in self.oficial[previa][1]]
            return self.oficial[previa][0], [(p, self._nace(t, n)) for n, p in enumerate(self.estados[t])]
        encabezado, oficiales = self.oficial[ancla]
        cierre = self.cubre[ancla]
        if paso == cierre:
            return encabezado, [(p, None) for p in oficiales]
        previa = ancla - 1 if ancla else None
        inicio = self.cubre[previa] if previa is not None else -1
        if previa is not None and self._ultimo_evento(inicio, paso) is None:
            return encabezado, [(p, None) for p in self.oficial[previa][1]]
        # Después de lo último que le pasó al artículo en el tramo, su texto
        # ya es el del ancla.
        ultimo = self._ultimo_evento(inicio, cierre)
        if paso >= (ultimo if ultimo is not None else 0):
            return encabezado, [(p, None) for p in oficiales]
        t_cierre = self.estado_en(cierre)
        pares_f, solos_f, _ = alinear(tuple(self.estados[t_cierre]), tuple(oficiales))
        pares_b, solos_b, nuevos_b, desde_inicio, anteriores = {}, frozenset(), frozenset(), {}, []
        if previa is not None:
            anteriores = self.oficial[previa][1]
            t_inicio = self.estado_en(inicio)
            pares_b, solos_b, nuevos_b = alinear(tuple(self.estados[t_inicio]), tuple(anteriores))
            for i in range(len(self.estados[t_inicio])):
                j = self._adelante(t_inicio, t, i)
                if j is not None:
                    desde_inicio[j] = i
        salida = []

        def del_ancla_previa(indices):
            """Los párrafos del ancla anterior y, tras ellos, los que la
            transcripción no traía."""
            salida.extend((anteriores[j], None) for j in indices)
            siguiente = max(indices, default=-1) + 1
            while siguiente in nuevos_b and (indices or not salida):
                salida.append((anteriores[siguiente], None))
                siguiente += 1

        del_ancla_previa(())
        for indice, parrafo in enumerate(self.estados[t]):
            f = self._adelante(t, t_cierre, indice)
            b = desde_inicio.get(indice)
            if b in pares_b:
                # Vivía en el ancla anterior: conserva esa redacción hasta
                # que la transcripción lo cambie o termine el tramo.
                del_ancla_previa(pares_b[b])
            elif b in solos_b:
                continue
            elif f in pares_f:
                del_cierre = [oficiales[j] for j in pares_f[f]]
                nace = self._nace(t, indice)
                omitida = max((p for p in self.paso_omitida.values() if nace < p <= cierre), default=None)
                if omitida is not None and paso < omitida and letras(parrafo) != letras("".join(del_cierre)):
                    salida.append((parrafo, nace))
                else:
                    salida.extend((x, None) for x in del_cierre)
            else:
                salida.append((parrafo, self._nace(t, indice)))
        return encabezado, salida


def planear(pasos: list[dict], anclas: list[dict]) -> tuple[list[str], list[int], list[int | None]]:
    """La fecha de cada publicación, la última publicación que cubre cada
    ancla y el ancla que cubre a cada publicación."""
    fechas = [paso["fecha"] for paso in pasos]
    if fechas != sorted(fechas):
        raise ValueError("las publicaciones no están en orden de fecha")
    cubre = [bisect.bisect_right(fechas, a["fecha"]) - 1 for a in anclas]
    ancla_de = []
    for i in range(len(pasos)):
        n = bisect.bisect_left(cubre, i)
        ancla_de.append(n if n < len(anclas) else None)
    return fechas, cubre, ancla_de


def _archivo(encabezado: str, parrafos: list[str]) -> str:
    return "\n\n".join([encabezado, *parrafos]) + "\n"


def _titulo(paso: dict, cambiados: list[str]) -> str:
    arts = ", ".join(str(int(c)) for c in cambiados)
    cola = f": arts. {arts}" if len(cambiados) > 1 else f": art. {arts}" if cambiados else ""
    if paso["tipo"] == "alta":
        return f"Constitución de 1917 (DOF {paso['fecha']})"
    if paso["tipo"] == "erratas":
        return f"{paso.get('etiqueta', 'Fe de erratas')} CPEUM (DOF {paso['fecha']}){cola}"
    return f"Reforma CPEUM (DOF {paso['fecha']}){cola}"


def mensaje(paso: dict, cambios: dict, ancla: dict | None, niveles: dict, transcripcion: dict) -> str:
    lineas = [_titulo(paso, sorted(cambios["A"] + cambios["M"] + cambios["D"])), ""]
    if paso["decretos"] and paso["tipo"] == "reforma":
        lineas += [paso["decretos"][0]["titulo"], ""]
    lineas += ["Documento: cpeum", f"Tipo: {paso['tipo']}"]
    lineas += [f"Decreto: {d['numero']}" for d in paso["decretos"]]
    lineas += [f"Publicacion: {paso['fecha']}", "Medio: DOF"]
    for estado, nombre in (("A", "Adicionados"), ("M", "Modificados"), ("D", "Derogados")):
        if cambios[estado] and paso["tipo"] != "alta":
            lineas.append(f"Articulos-{nombre}: {', '.join(cambios[estado])}")
    if cambios["T"]:
        lineas.append(f"Transitorios: {', '.join(cambios['T'])}")
    lineas += [f"Decreto-Fuente: {a['url']}" for a in paso["archivos"] if a["formato"] != "word"]
    if paso.get("sha256"):
        lineas.append(f"Decreto-Sha256: {paso['sha256']}")
    if ancla:
        lineas += ["Verificacion: extraido", f"Fuente: {ancla['trailers']['Fuente']}",
                   f"Fuente-Sha256: {ancla['trailers']['Fuente-Sha256']}",
                   f"Extractor: {ancla['trailers']['Extractor']}"]
    else:
        lineas += ["Verificacion: reconstruido", f"Parrafos-Sin-Cotejar: {niveles['']}"]
        for nivel, nombre in (("optico", "Cotejo-Optico"), ("difiere", "Distintos-Del-Decreto")):
            if niveles[nivel]:
                lineas.append(f"Parrafos-{nombre}: {niveles[nivel]}")
    lineas.append("Transcripcion: OpenCodice/historico-extractor" if paso.get("propia") else
                  f"Transcripcion: {transcripcion['repo']}@{transcripcion['commit'][:12]}")
    return "\n".join(lineas) + "\n"


def huella(parrafo: str) -> str:
    return hashlib.sha256(parrafo.encode()).hexdigest()[:16]


def construir(transcripcion: dict, origen: pathlib.Path, anclas_repo: pathlib.Path, ancla_ref: str,
              cronologia: dict, repo: pathlib.Path, rama: str, pdf_decretos: pathlib.Path | None = None,
              lecturas: pathlib.Path | None = None, juicios: list[dict] = (), avisar=print,
              estructura: pathlib.Path | None = None) -> dict:
    """Deja en `repo` la rama con la cadena completa y devuelve el informe.
    Con `pdf_decretos` (donde se guardan los PDF de los decretos), lo
    transcrito se coteja contra el decreto que lo publicó; con `lecturas`
    (las lecturas ópticas guardadas de los decretos escaneados), contra ellas
    por parecido. Los `juicios` son los veredictos del agente sobre lo que la
    lectura óptica no trae letra por letra. Los archivos de `estructura` (el
    README y la licencia del repo) van en un commit inicial, antes del texto
    original."""
    juzgado = {(j["sha256"], j["parrafo"]): j["veredicto"] for j in juicios}
    pasos = leer_transcripcion(origen, transcripcion["commit"])
    ordenar(pasos)
    corregir(pasos, transcripcion.get("correcciones", []))
    separar_erratas(pasos, transcripcion.get("erratas_en_el_decreto", []))
    adelantar(pasos, transcripcion.get("aplicado_despues", []))
    complementar(pasos, transcripcion.get("complementos", []))
    sin_efecto = transcripcion.get("notas_sin_efecto", {})
    anclas = leer_anclas(anclas_repo, ancla_ref, "cpeum")
    sueltos = ligar_cronologia(pasos, cronologia)
    fechas, cubre, ancla_de = planear(pasos, anclas)
    articulos = {c: Articulo(c, pasos, anclas, fechas, cubre, frozenset(sin_efecto.get(c, ())))
                 for c in sorted(anclas[0]["arbol"])}
    if not (repo / ".git").exists():
        repo.mkdir(parents=True, exist_ok=True)
        _git(repo, "init", "-q")
    _git(repo, "symbolic-ref", "HEAD", f"refs/heads/{rama}")
    subprocess.run(["git", "update-ref", "-d", f"refs/heads/{rama}"], cwd=repo, capture_output=True)
    _git(repo, "read-tree", "--empty")
    for etiqueta in _git(repo, "tag", "-l", "original", "decreto-*").split():
        _git(repo, "tag", "-d", etiqueta)
    for sobra in repo.iterdir():
        if sobra.name != ".git":
            shutil.rmtree(sobra) if sobra.is_dir() else sobra.unlink()
    if estructura:
        for archivo in sorted(estructura.iterdir()):
            shutil.copy(archivo, repo / archivo.name)
        _git(repo, "add", "-A")
        inicio = f"{PRIMER_DIA_DE_GIT}T12:00:00+00:00"
        _git(repo, "commit", "-q", "-m", "Estructura del repositorio: licencia y README\n\nTipo: indice\n",
             env={**os.environ, **FIRMA, "GIT_AUTHOR_DATE": inicio, "GIT_COMMITTER_DATE": inicio})
    (repo / "articulos").mkdir()
    (repo / "transitorios").mkdir()
    informe = {"pasos": [], "sin_ligar": sueltos,
               "reformas_omitidas": {c: a.omitidas for c, a in articulos.items() if a.omitidas}}
    escrito, publicado, cotejado, transitorio_de, reformas = {}, {}, {}, {}, {}
    (repo / "metadata").mkdir()

    def cotejo(parrafo: str, nace: int) -> str:
        """`decreto` si la publicación que lo trajo lo tiene letra por letra
        (en su PDF, en la lectura óptica de su escaneo o a juicio del agente
        que miró el escaneo), `difiere` si el agente vio otra cosa impresa,
        `optico` si la lectura solo trae algo que se le parece lo bastante, o
        cadena vacía."""
        if nace not in publicado:
            publicado[nace] = None
            archivos = {a["formato"]: a["url"] for a in reversed(pasos[nace]["archivos"])}
            if pdf_decretos and "pdf" in archivos:
                archivo, pasos[nace]["sha256"] = decretos.bajar(archivos["pdf"], pdf_decretos)
                publicado[nace] = decretos.leer(archivo)
            elif lecturas and "imagen" in archivos:
                guardada = lecturas / (pathlib.PurePosixPath(archivos["imagen"]).stem + ".json")
                if guardada.exists():
                    lectura = json.loads(guardada.read_text(encoding="utf-8"))
                    pasos[nace]["sha256"] = lectura["sha256"]
                    publicado[nace] = ocr.Lectura("\n\n".join(lectura["paginas"]))
        if (nace, parrafo) not in cotejado:
            fuente = publicado[nace]
            if isinstance(fuente, ocr.Lectura):
                veredicto = juzgado.get((pasos[nace]["sha256"], huella(parrafo)))
                cotejado[nace, parrafo] = (
                    "decreto" if decretos.trae(parrafo, fuente.letras) or veredicto == "igual" else
                    "difiere" if veredicto == "difiere" else
                    "optico" if fuente.parecido(parrafo)[0] >= ocr.PARECIDO else "")
            else:
                cotejado[nace, parrafo] = "decreto" if fuente and decretos.trae(parrafo, fuente) else ""
        return cotejado[nace, parrafo]

    for i, paso in enumerate(pasos):
        niveles, sin_causa, encabezados, tocados = collections.Counter(), [], {}, []
        for clave, articulo in articulos.items():
            encabezado, parrafos = articulo.texto(i, ancla_de[i])
            niveles.update(cotejo(p, nace) for p, nace in parrafos if nace is not None)
            encabezados[clave] = encabezado
            contenido = _archivo(encabezado, [p for p, _ in parrafos])
            if escrito.get(clave) != contenido:
                (repo / "articulos" / f"{clave}.md").write_text(contenido, encoding="utf-8")
                if i and i not in articulo.eventos:
                    sin_causa.append(clave)
                escrito[clave] = contenido
                tocados.append(clave)
        (repo / "indice.md").write_text(indice(paso["estructura"], encabezados), encoding="utf-8")
        # Las fechas de reforma salen de lo que de verdad cambió en cada
        # publicación, no de las notas del texto.
        if i and tocados:
            reformas[fechas[i]] = sorted(set(reformas.get(fechas[i], [])) | set(tocados))
        for nombre, datos in (("reformas", reformas),
                              ("articulos", metadata(paso["estructura"], encabezados, reformas, fechas[i]))):
            (repo / "metadata" / f"{nombre}.json").write_text(
                json.dumps(datos, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        de_transitorios = collections.Counter()
        for clave in sorted(k for k in paso["toca"] if k.startswith("T")):
            parrafos = transitorios_de_rst(paso["texto"][clave])
            # Un decreto puede reformar los transitorios de otro: cada párrafo
            # se coteja contra la publicación que lo trajo.
            de_transitorios.update(cotejo(p, transitorio_de.setdefault((clave, p), i))
                                   for p in parrafos if not p.startswith("## "))
            (repo / "transitorios" / f"{clave[1:]}.md").write_text("\n\n".join(parrafos) + "\n", encoding="utf-8")
        _git(repo, "add", "-A")
        cambios = {"A": [], "M": [], "D": [], "T": [], "I": []}
        for linea in _git(repo, "diff", "--cached", "--name-status", "--no-renames").splitlines():
            estado, ruta = linea.split("\t")
            ruta = pathlib.PurePosixPath(ruta)
            if ruta.parent.name in ("articulos", "transitorios"):
                cambios["T" if ruta.parent.name == "transitorios" else estado].append(ruta.stem)
            else:
                cambios["I"].append(ruta.name)
        extraido = ancla_de[i] is not None and cubre[ancla_de[i]] == i
        fecha = f"{max(paso['fecha'], PRIMER_DIA_DE_GIT)}T12:00:00+00:00"
        _git(repo, "commit", "-q", "--allow-empty", "-m",
             mensaje(paso, cambios, anclas[ancla_de[i]] if extraido else None, niveles, transcripcion),
             env={**os.environ, **FIRMA, "GIT_AUTHOR_DATE": fecha, "GIT_COMMITTER_DATE": fecha})
        # La dirección estable de cada versión es el número que la Cámara le
        # da al decreto: los hashes cambian si la cadena se regenera.
        for etiqueta in ["original"] if not i else [f"decreto-{d['numero']:03d}" for d in paso["decretos"]
                                                    if paso["tipo"] == "reforma"]:
            _git(repo, "tag", etiqueta)
        informe["pasos"].append({
            "fecha": paso["fecha"], "tipo": paso["tipo"], "decretos": [d["numero"] for d in paso["decretos"]],
            "articulos": sorted(cambios["A"] + cambios["M"] + cambios["D"]), "transitorios": cambios["T"],
            "indice": "indice.md" in cambios["I"],
            "extraido": extraido, "sin_cotejar": niveles[""], "cotejo_optico": niveles["optico"],
            "difieren": niveles["difiere"],
            "transitorios_sin_cotejar": de_transitorios[""], "transitorios_cotejo_optico": de_transitorios["optico"],
            "transitorios_difieren": de_transitorios["difiere"],
            "sin_causa": sin_causa})
        avisar(f"{paso['fecha']} {paso['tipo']}: {len(informe['pasos'][-1]['articulos'])} artículos,"
               f" {niveles['']} párrafos sin cotejar, {niveles['optico']} con cotejo óptico")
    return informe


def resumen(informe: dict) -> str:
    pasos = informe["pasos"]
    extraidos = sum(1 for p in pasos if p["extraido"])
    vacios = [p for p in pasos if not p["articulos"] and not p["transitorios"]]
    sin_causa = [(p["fecha"], p["sin_causa"]) for p in pasos if p["sin_causa"]]
    return "\n".join([
        f"{len(pasos)} publicaciones de {pasos[0]['fecha']} a {pasos[-1]['fecha']}:"
        f" {extraidos} extraídas, {len(pasos) - extraidos} reconstruidas",
        f"párrafos sin cotejar: máximo {max(p['sin_cotejar'] for p in pasos)},"
        f" en la última reconstruida {next((p['sin_cotejar'] for p in reversed(pasos) if not p['extraido']), 0)}",
        f"párrafos con cotejo óptico: máximo {max(p['cotejo_optico'] for p in pasos)}",
        f"párrafos distintos de su decreto: máximo {max(p['difieren'] for p in pasos)}",
        f"párrafos de transitorios: {sum(p['transitorios_sin_cotejar'] for p in pasos)} sin cotejar,"
        f" {sum(p['transitorios_cotejo_optico'] for p in pasos)} con cotejo óptico,"
        f" {sum(p['transitorios_difieren'] for p in pasos)} distintos de su decreto",
        f"publicaciones sin cambio: {len(vacios)}",
        f"cambios sin decreto que los cause: {sum(len(c) for _, c in sin_causa)} en {len(sin_causa)} publicaciones",
        f"artículos con reformas que la transcripción omitió: {len(informe['reformas_omitidas'])}",
        f"sin ligar a la cronología: {len(informe['sin_ligar'])}",
    ])
