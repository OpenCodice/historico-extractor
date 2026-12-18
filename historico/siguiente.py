"""La publicación siguiente de una línea del tiempo ya publicada.

La línea desde 1917 (`reconstruccion.py`) se arma de una vez. Después, cada
reforma llega por la vigilancia semanal del extractor, que la verifica contra
el PDF oficial y la deja en la rama de extracción del repo de datos: el texto
con sus notas, tal como lo publica la Cámara. Aquí esa reforma se vuelve el
commit siguiente de la línea: los artículos que la reforma cambió, sin notas,
los transitorios de su decreto y la metadata.

Solo entran a la línea los artículos que cambian entre el commit de la
reforma y su padre en la extracción. Una corrección de lectura no es una
publicación del DOF y no pasa por aquí.
"""
import json
import os
import pathlib
import re

from . import decretos, transitorios
from .cadena import FIRMA, PRIMER_DIA_DE_GIT, _correr, _git
from .reconstruccion import _archivo, _titulo, fechas_de_notas, parrafos_de_md


class Aplazada(Exception):
    """La reforma no se puede publicar todavía; el motivo dice qué falta."""


def _trailers(repo, rev: str) -> list[tuple[str, str]]:
    cuerpo = _git(repo, "log", "-1", "--format=%B", rev)
    return [tuple(l.split(": ", 1)) for l in cuerpo.splitlines() if re.match(r"[A-Z][\w-]+: ", l)]


def _valores(trailers: list[tuple[str, str]], clave: str) -> list[str]:
    return [v for k, v in trailers if k == clave]


def _leer(repo, rev: str, ruta: str) -> str | None:
    codigo, salida = _correr("git", "show", f"{rev}:{ruta}", cwd=repo)
    return None if codigo else salida + "\n"


def _articulos(repo, rev: str) -> dict[str, str]:
    """Clave → texto de cada artículo de ese commit."""
    rutas = _git(repo, "ls-tree", "--name-only", rev, "articulos/").split()
    return {pathlib.PurePosixPath(r).stem: _leer(repo, rev, r) for r in rutas if r.endswith(".md")}


def sin_notas(texto: str) -> str:
    return _archivo(*parrafos_de_md(texto))


def ultima_fuente(repo, linea: str) -> tuple[str, int]:
    """El sha256 del PDF de la última publicación extraída de la línea y el
    número de su último decreto."""
    fuente, decreto = None, 0
    for rev in _git(repo, "rev-list", linea).split():
        trailers = _trailers(repo, rev)
        decreto = max([decreto, *map(int, _valores(trailers, "Decreto"))])
        if _valores(trailers, "Fuente-Sha256"):
            fuente = _valores(trailers, "Fuente-Sha256")[0]
            break
    if fuente is None:
        raise RuntimeError(f"{linea} no tiene ninguna publicación extraída")
    return fuente, decreto


def pendientes(repo, linea: str, extraccion: str) -> list[str]:
    """Las reformas de la extracción posteriores a la última de la línea."""
    fuente, _ = ultima_fuente(repo, linea)
    commits = _git(repo, "rev-list", "--reverse", extraccion).split()
    datos = [dict(_trailers(repo, c)) for c in commits]
    con_esa = [i for i, t in enumerate(datos) if t.get("Fuente-Sha256") == fuente]
    if not con_esa:
        raise RuntimeError(f"la extracción no tiene la fuente {fuente[:12]} de la punta de la línea")
    return [c for c, t in list(zip(commits, datos))[con_esa[-1] + 1:] if t.get("Tipo") == "reforma"]


def _estructura(repo, rev: str) -> dict[str, tuple]:
    indice = json.loads(_leer(repo, rev, "metadata/articulos.json"))
    return {a["clave"]: (a["etiqueta"], a["titulo"], a["capitulo"]) for a in indice["articulos"]}


def _decretos_de(cronologia: dict, fechas: list[str], desde: int) -> list[dict]:
    return sorted((d for d in cronologia["decretos"] if d["numero"] > desde and d["fecha"] in fechas),
                  key=lambda d: d["numero"])


def mensaje(fecha: str, fechas: list[str], los_decretos: list[dict], cambios: dict, leidos: list[str],
            sin_leer: list[str], huellas: list[str], extraccion: dict) -> str:
    paso = {"tipo": "reforma", "fecha": fecha}
    lineas = [_titulo(paso, sorted(cambios["A"] + cambios["M"] + cambios["D"])), ""]
    lineas += [los_decretos[0]["titulo"], "", "Documento: cpeum", "Tipo: reforma"]
    lineas += [f"Decreto: {d['numero']}" for d in los_decretos]
    lineas += [f"Publicacion: {f}" for f in fechas] + ["Medio: DOF"]
    for estado, nombre in (("A", "Adicionados"), ("M", "Modificados"), ("D", "Derogados")):
        if cambios[estado]:
            lineas.append(f"Articulos-{nombre}: {', '.join(cambios[estado])}")
    if leidos:
        lineas.append(f"Transitorios: {', '.join(leidos)}")
    if sin_leer:
        lineas.append(f"Transitorios-Sin-Leer: {', '.join(sin_leer)}")
    lineas += [f"Decreto-Fuente: {a['url']}" for d in los_decretos for a in d["publicaciones"][0]["archivos"]
               if a["formato"] != "word"]
    lineas += [f"Decreto-Sha256: {h}" for h in huellas]
    lineas += ["Verificacion: extraido", f"Fuente: {extraccion['Fuente']}",
               f"Fuente-Sha256: {extraccion['Fuente-Sha256']}", f"Extractor: {extraccion['Extractor']}"]
    return "\n".join(lineas) + "\n"


def proyectar(repo: pathlib.Path, reforma: str, cronologia: dict, pdf_decretos: pathlib.Path,
              avisar=print) -> bool:
    """Deja en la rama que `repo` tiene a la vista el commit de esa reforma de
    la extracción. Devuelve False si la reforma no cambia el texto de ningún
    artículo (solo notas)."""
    trailers = _trailers(repo, reforma)
    fechas = sorted(_valores(trailers, "Publicacion"))
    antes, despues = _articulos(repo, f"{reforma}^"), _articulos(repo, reforma)
    cambios = {"A": [], "M": [], "D": []}
    for clave in sorted(set(antes) | set(despues)):
        previo = sin_notas(antes[clave]) if clave in antes else None
        nuevo = sin_notas(despues[clave]) if clave in despues else None
        if previo != nuevo:
            cambios["A" if previo is None else "D" if nuevo is None else "M"].append(clave)
    tocados = cambios["A"] + cambios["M"] + cambios["D"]
    if not tocados:
        return False
    if _estructura(repo, f"{reforma}^") != _estructura(repo, reforma):
        raise Aplazada("la reforma cambia artículos, títulos o capítulos: la línea se rehace entera")
    _, ultimo = ultima_fuente(repo, "HEAD")
    los_decretos = _decretos_de(cronologia, fechas, ultimo)
    if not los_decretos:
        raise Aplazada(f"la cronología todavía no trae el decreto del DOF {', '.join(fechas)}")

    for clave in tocados:
        (repo / "articulos" / f"{clave}.md").write_text(sin_notas(despues[clave]), encoding="utf-8")

    leidos, sin_leer, huellas, impreso = [], [], [], ""
    for decreto in los_decretos:
        numero = f"{decreto['numero']:03d}"
        pdf = next((a["url"] for a in decreto["publicaciones"][0]["archivos"] if a["formato"] == "pdf"), None)
        parrafos = []
        if pdf:
            archivo, huella = decretos.bajar(pdf, pdf_decretos)
            huellas.append(huella)
            impreso += decretos.leer(archivo)
            parrafos = transitorios.leer(archivo)
        if parrafos:
            (repo / "transitorios" / f"{numero}.md").write_text("\n\n".join(parrafos) + "\n", encoding="utf-8")
            leidos.append(numero)
        else:
            sin_leer.append(numero)

    fecha = fechas[-1]
    ruta = repo / "metadata" / "articulos.json"
    indice = json.loads(ruta.read_text(encoding="utf-8"))
    indice["version"] = fecha
    reformas = json.loads((repo / "metadata" / "reformas.json").read_text(encoding="utf-8"))
    for articulo in indice["articulos"]:
        if articulo["clave"] in tocados:
            # Con dos decretos en una misma edición del PDF, la nota del
            # artículo dice cuál de las fechas es la suya.
            suyas = sorted(fechas_de_notas(despues[articulo["clave"]]) & set(fechas)) or [fecha]
            articulo["reformas"] = sorted(set(articulo["reformas"]) | set(suyas))
            articulo["ultima_reforma"] = articulo["reformas"][-1]
            articulo["num_reformas"] = len(articulo["reformas"])
            for f in suyas:
                reformas[f] = sorted(set(reformas.get(f, [])) | {articulo["clave"]})
    for destino, datos in ((ruta, indice), (repo / "metadata" / "reformas.json", dict(sorted(reformas.items())))):
        destino.write_text(json.dumps(datos, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    nuevos = [p for clave in cambios["A"] + cambios["M"]
              for p in parrafos_de_md(despues[clave])[1]
              if clave not in antes or p not in parrafos_de_md(antes[clave])[1]]
    fuera = sum(1 for p in nuevos if not decretos.trae(p, impreso))
    avisar(f"DOF {fecha}, decreto {', '.join(str(d['numero']) for d in los_decretos)}: "
           f"{len(tocados)} artículos, {len(nuevos)} párrafos nuevos ({fuera} no están letra por letra en el decreto)")

    _git(repo, "add", "-A", "articulos", "transitorios", "metadata")
    sello = f"{max(fecha, PRIMER_DIA_DE_GIT)}T12:00:00+00:00"
    _git(repo, "commit", "-q", "-m",
         mensaje(fecha, fechas, los_decretos, cambios, leidos, sin_leer, huellas, dict(trailers)),
         env={**os.environ, **FIRMA, "GIT_AUTHOR_DATE": sello, "GIT_COMMITTER_DATE": sello})
    return True


def publicar(repo: pathlib.Path, linea: str, extraccion: str, cronologia: dict,
             pdf_decretos: pathlib.Path, avisar=print) -> tuple[int, str]:
    """Agrega a la rama a la vista (que debe estar en `linea`) las reformas
    pendientes de la extracción, en orden. Devuelve cuántos commits hizo y,
    si se detuvo antes de terminar, por qué."""
    hechos = 0
    for reforma in pendientes(repo, linea, extraccion):
        try:
            hechos += proyectar(repo, reforma, cronologia, pdf_decretos, avisar)
        except Aplazada as e:
            _git(repo, "checkout", "-q", "--", ".")
            _git(repo, "clean", "-qfd")
            return hechos, str(e)
    return hechos, ""


def comprobar(repo: pathlib.Path, base: str, cabeza: str, extraccion: str, cronologia: dict,
              pdf_decretos: pathlib.Path, trabajo: pathlib.Path) -> list[str]:
    """Rehace desde `base` lo que la extracción tiene pendiente y lo compara
    con los commits de `base..cabeza`: mismos mensajes y mismo árbol. Devuelve
    lo que no coincide."""
    _git(repo, "worktree", "add", "-q", "--detach", trabajo, base)
    try:
        publicar(trabajo, base, extraccion, cronologia, pdf_decretos, avisar=lambda _: None)
        propios = _git(trabajo, "log", "--reverse", "--format=%B%x00", f"{base}..HEAD").split("\0")
        ajenos = _git(repo, "log", "--reverse", "--format=%B%x00", f"{base}..{cabeza}").split("\0")
        errores = []
        if [m.strip() for m in propios] != [m.strip() for m in ajenos]:
            errores.append("los commits no son los que da la extracción")
        if _git(trabajo, "rev-parse", "HEAD^{tree}") != _git(repo, "rev-parse", f"{cabeza}^{{tree}}"):
            errores.append("el árbol no es el que da la extracción")
        return errores
    finally:
        _correr("git", "worktree", "remove", "--force", trabajo, cwd=repo)


def etiquetar(repo: pathlib.Path, linea: str) -> list[str]:
    """Pone el tag `decreto-NNN` a cada reforma de la línea que no lo tiene."""
    existentes = set(_git(repo, "tag", "-l", "decreto-*").split())
    nuevas = []
    for rev in _git(repo, "rev-list", "--reverse", linea).split():
        trailers = _trailers(repo, rev)
        if _valores(trailers, "Tipo") != ["reforma"]:
            continue
        for numero in _valores(trailers, "Decreto"):
            etiqueta = f"decreto-{int(numero):03d}"
            if etiqueta not in existentes:
                _git(repo, "tag", etiqueta, rev)
                existentes.add(etiqueta)
                nuevas.append(etiqueta)
    return nuevas
