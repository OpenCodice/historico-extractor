"""La historia de cada ley federal: una cadena de commits por ley, un tag por versión.

Sale de dos historiales que ya existen, sin extraer nada:

  - la extracción vigente (`main` de `leyes-federales`): el alta de cada ley
    y sus reformas, verificadas por la vigilancia. Una corrección de
    extracción no es una publicación del DOF: el texto de cada versión es el
    de su última corrección;
  - las versiones archivadas (una rama por ley, de las capturas del PDF de
    la Cámara): las anteriores a la versión con que la ley se dio de alta.

Una versión es un PDF: dos commits seguidos de una ley nunca salen del mismo.
Cada ley tiene su propia cadena, sin rama: el tag `{ley}/{fecha}` es la
dirección de la versión y su padre es la versión anterior. Regenerar una ley
no mueve las demás, y `main` no cambia.

El texto de cada versión es, byte a byte, el que dio el extractor, así que
se comprueba con git y nada más (`comprobar`): el árbol de una versión
extraída es el del commit de `main` que nombra su trailer `Extraccion`, y el
de la última versión de cada ley es el de `main`.
"""
import collections
import json
import os
import pathlib
import re
import subprocess

from .cadena import FIRMA, PRIMER_DIA_DE_GIT, _correr, _git

LISTAS = (("A", "Adicionados"), ("M", "Modificados"), ("D", "Derogados"))
DE_LA_FUENTE = ("Fuente", "Fuente-Sha256", "Extractor", "Configuracion")
EN_EL_TITULO = 8
VACIO = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


def _commits(repo: pathlib.Path, ref: str) -> list[dict]:
    """Los commits de `ref`, del primero al último, con sus trailers (los que
    se repiten, como `Publicacion`, en lista)."""
    salida = []
    for bloque in _git(repo, "log", "--reverse", "--format=%H%x01%ad%x01%B%x02", "--date=short", ref).split("\x02"):
        if "\x01" not in bloque:
            continue
        sha, dia, cuerpo = bloque.strip().split("\x01", 2)
        trailers = collections.defaultdict(list)
        for linea in cuerpo.splitlines():
            m = re.match(r"([A-Z][\w-]+): (.+)", linea)
            if m:
                trailers[m[1]].append(m[2].strip())
        salida.append({"sha": sha, "dia": dia, "titulo": cuerpo.splitlines()[0], "trailers": trailers})
    return salida


def _uno(trailers: dict, clave: str) -> str:
    return (trailers.get(clave) or [""])[0]


def versiones_extraidas(commits: list[dict]) -> dict[str, list[dict]]:
    """De cada ley vigente, su alta y sus reformas en la extracción. El texto
    y su fuente son los del commit que lo dejó definitivo."""
    leyes = collections.defaultdict(list)
    for c in commits:
        t = c["trailers"]
        tipo, clave = _uno(t, "Tipo"), _uno(t, "Documento")
        if not clave:
            continue
        if tipo in ("alta", "reforma"):
            previa = leyes[clave][-1]["fecha"] if leyes[clave] else ""
            leyes[clave].append({
                "clave": clave, "texto": c["sha"], "fuente": t, "extraida": True,
                "origen": _uno(t, "Publicacion-Origen"),
                "fecha": max(max(t.get("Publicacion") or [c["dia"]]), previa),
                "etiqueta": c["titulo"].removeprefix("Alta de ") if tipo == "alta" else leyes[clave][-1]["etiqueta"]})
        elif tipo in ("correccion", "metadatos") and leyes[clave]:
            leyes[clave][-1] |= {"texto": c["sha"], "fuente": t}
        elif tipo == "retiro":
            leyes.pop(clave, None)
    return dict(leyes)


def versiones_archivadas(commits: list[dict], clave: str, etiqueta: str, antes_de: str) -> list[dict]:
    """Las versiones de la rama archivada de una ley publicadas antes de la
    versión con que se dio de alta."""
    salida = []
    for c in commits:
        publicaciones = c["trailers"].get("Publicacion")
        if publicaciones and max(publicaciones) < antes_de:
            salida.append({"clave": clave, "texto": c["sha"], "fuente": c["trailers"], "extraida": False,
                           "origen": _uno(c["trailers"], "Publicacion-Origen"),
                           "fecha": max(publicaciones), "etiqueta": etiqueta})
    salida.sort(key=lambda v: v["fecha"])
    return salida


def serie(archivadas: list[dict], extraidas: list[dict]) -> list[dict]:
    """Las versiones de una ley, en orden. Cuando dos seguidas salen del mismo
    PDF son la misma versión: queda la posterior (la extraída, si la hay), con
    la fecha que se leyó de las notas antes que la de la portada."""
    salida = []
    for v in archivadas + extraidas:
        previa = salida[-1] if salida else None
        sha = _uno(v["fuente"], "Fuente-Sha256")
        if previa and sha and sha == _uno(previa["fuente"], "Fuente-Sha256"):
            fecha = previa["fecha"] if (previa["origen"], v["origen"]) == ("notas", "portada") else v["fecha"]
            salida[-1] = {**v, "fecha": fecha}
        else:
            salida.append(dict(v))
    return salida


def publicaciones(reformas: dict, desde: str, hasta: str) -> list[str]:
    """Las fechas de reforma que una versión trae de más sobre la anterior:
    más de una dice que no hay copia de las versiones intermedias."""
    return sorted({f for f in reformas if desde < f < hasta} | {hasta})


def _articulos(claves: list[str]) -> str:
    if len(claves) > EN_EL_TITULO:
        return f"{len(claves)} artículos"
    nombres = ", ".join(re.sub(r"^0+(?=\d)", "", c).replace("-", " ") for c in claves)
    return f"{'arts.' if len(claves) > 1 else 'art.'} {nombres}"


def mensaje(version: dict, primera: bool, fechas: list[str], anteriores: int, cambios: dict[str, list[str]]) -> str:
    """El primer commit de una ley no es su alta: es la versión más antigua
    que se tiene, y dice cuántas reformas ya traía."""
    tocados = sorted(sum(cambios.values(), []))
    titulo = (f"Primera versión de {version['etiqueta']} (DOF {version['fecha']})" if primera else
              f"Reforma {version['etiqueta']} (DOF {version['fecha']})" + (f": {_articulos(tocados)}" if tocados else ""))
    lineas = [titulo, "", f"Documento: {version['clave']}", f"Tipo: {'version' if primera else 'reforma'}"]
    lineas += [f"Publicacion: {f}" for f in fechas]
    lineas += [f"Publicacion-Origen: {version['origen']}"] * bool(version["origen"]) + ["Medio: DOF"]
    if primera:
        lineas.append(f"Reformas-Anteriores: {anteriores}")
    else:
        lineas += [f"Articulos-{nombre}: {', '.join(cambios[estado])}" for estado, nombre in LISTAS if cambios[estado]]
    lineas.append(f"Verificacion: {'extraido' if version['extraida'] else 'archivado'}")
    if version["extraida"]:
        lineas.append(f"Extraccion: {version['texto']}")
    lineas += [f"{k}: {_uno(version['fuente'], k)}" for k in DE_LA_FUENTE if _uno(version["fuente"], k)]
    return "\n".join(lineas) + "\n"


def _subarbol(repo: pathlib.Path, ref: str, ruta: str) -> str:
    codigo, sha = _correr("git", "rev-parse", "-q", "--verify", f"{ref}:{ruta}", cwd=repo)
    return "" if codigo else sha.strip()


def _mktree(repo: pathlib.Path, hijos: dict[str, str]) -> str:
    texto = "".join(f"040000 tree {sha}\t{nombre}\n" for nombre, sha in sorted(hijos.items()) if sha)
    return subprocess.run(["git", "mktree"], cwd=repo, input=texto, capture_output=True, text=True,
                          check=True).stdout.strip()


def _arbol(repo: pathlib.Path, origen: str, clave: str) -> str:
    """El árbol de una versión: la carpeta de la ley y la de su metadata,
    tal como están en el commit del que sale."""
    metadata = _subarbol(repo, origen, f"metadata/{clave}")
    return _mktree(repo, {clave: _subarbol(repo, origen, clave),
                          "metadata": _mktree(repo, {clave: metadata}) if metadata else ""})


def _cambios(repo: pathlib.Path, antes: str, despues: str, clave: str) -> dict[str, list[str]]:
    cambios = {"A": [], "M": [], "D": []}
    for linea in _git(repo, "diff-tree", "-r", "--name-status", "--no-renames", antes, despues, "--",
                      clave).splitlines():
        estado, ruta = linea.split("\t")
        cambios[estado].append(pathlib.PurePosixPath(ruta).stem)
    return cambios


def _reformas(repo: pathlib.Path, ref: str, clave: str) -> dict:
    codigo, texto = _correr("git", "show", f"{ref}:metadata/{clave}/reformas.json", cwd=repo)
    return {} if codigo else json.loads(texto)


def _armar(repo: pathlib.Path, extraccion: str, archivados) -> tuple[dict[str, str], dict]:
    """Hace los commits de todas las leyes y devuelve el sha que le toca a
    cada tag y el informe. `archivados(clave)`: los commits de las versiones
    archivadas de esa ley."""
    extraidas = versiones_extraidas(_commits(repo, extraccion))
    entorno = {**os.environ, **FIRMA}
    tags, informe = {}, {"leyes": {}}
    for clave, suyas in sorted(extraidas.items()):
        archivadas = versiones_archivadas(archivados(clave), clave, suyas[0]["etiqueta"], suyas[0]["fecha"])
        reformas = _reformas(repo, extraccion, clave)
        padre, arbol, previa, hechas = None, VACIO, None, []
        for v in serie(archivadas, suyas):
            nuevo = _arbol(repo, v["texto"], clave)
            cambios = _cambios(repo, arbol, nuevo, clave)
            if padre and not any(cambios.values()):
                continue
            fechas = publicaciones(reformas, previa["fecha"], v["fecha"]) if previa else [v["fecha"]]
            texto = mensaje(v, padre is None, fechas, sum(f < v["fecha"] for f in reformas), cambios)
            cuando = f"{max(v['fecha'], PRIMER_DIA_DE_GIT)}T12:00:00+00:00"
            padre = _git(repo, "commit-tree", nuevo, *(["-p", padre] if padre else []), "-m", texto,
                         env={**entorno, "GIT_AUTHOR_DATE": cuando, "GIT_COMMITTER_DATE": cuando}).strip()
            tags[f"{clave}/{v['fecha']}"] = padre
            hechas.append({"fecha": v["fecha"], "extraida": v["extraida"], "publicaciones": len(fechas),
                           "articulos": sum(map(len, cambios.values())),
                           "union": bool(previa) and v["extraida"] and not previa["extraida"]})
            arbol, previa = nuevo, v
        informe["leyes"][clave] = hechas
    return tags, informe


def _tags(repo: pathlib.Path) -> dict[str, str]:
    """Los tags de versión que hay en el repo: `{ley}/{fecha}` → sha."""
    lineas = _git(repo, "for-each-ref", "--format=%(refname:lstrip=2) %(objectname)", "refs/tags").splitlines()
    return {nombre: sha for nombre, sha in map(str.split, lineas) if re.fullmatch(r".+/\d{4}-\d\d-\d\d", nombre)}


def _poner(repo: pathlib.Path, tags: dict[str, str]) -> dict[str, list[str]]:
    """Deja en el repo exactamente esos tags y dice cuáles cambiaron."""
    antes = _tags(repo)
    cambios = {"nuevos": sorted(set(tags) - set(antes)), "borrados": sorted(set(antes) - set(tags)),
               "movidos": sorted(t for t in set(tags) & set(antes) if tags[t] != antes[t])}
    ordenes = [f"update {'refs/tags/' + t} {tags[t]}" for t in cambios["nuevos"] + cambios["movidos"]]
    ordenes += [f"delete refs/tags/{t}" for t in cambios["borrados"]]
    if ordenes:
        subprocess.run(["git", "update-ref", "--stdin"], cwd=repo, input="\n".join(ordenes) + "\n", text=True,
                       check=True)
    return cambios


def construir(historico: pathlib.Path, extraccion: pathlib.Path, repo: pathlib.Path,
              ref: str = "origin/main", avisar=print) -> dict:
    """Arma en `repo` la historia de todas las leyes desde las ramas del
    repo de versiones archivadas, y devuelve el informe."""
    if not (repo / ".git").exists():
        repo.mkdir(parents=True, exist_ok=True)
        _git(repo, "init", "-q")
    _git(repo, "fetch", "-q", "--no-tags", str(historico.resolve()), "+refs/remotes/origin/*:refs/archivadas/*")
    _git(repo, "fetch", "-q", "--no-tags", str(extraccion.resolve()), f"+refs/remotes/{ref}:refs/extraccion")
    ramas = set(_git(repo, "for-each-ref", "--format=%(refname:lstrip=2)", "refs/archivadas").split())
    tags, informe = _armar(repo, "refs/extraccion",
                           lambda clave: _commits(repo, f"refs/archivadas/{clave}") if clave in ramas else [])
    _poner(repo, tags)
    informe["fallas"] = comprobar(repo, "refs/extraccion")
    avisar(resumen(informe))
    return informe


def actualizar(repo: pathlib.Path, extraccion: str = "origin/main", avisar=print) -> dict:
    """Pone al día los tags de un clon del repo de datos con lo que haya
    entrado a `main`: el tag de cada reforma nueva, la cadena de una ley
    nueva, y el de una versión cuyo texto corrigió la extracción (su tag se
    mueve). Las versiones archivadas son las que ya están en sus tags; con lo
    mismo en `main`, da los mismos hashes y no cambia nada."""
    puntas = {}
    for tag, sha in sorted(_tags(repo).items()):
        puntas[tag.rpartition("/")[0]] = sha
    archivados = lambda clave: [c for c in _commits(repo, puntas[clave])  # noqa: E731
                                if _uno(c["trailers"], "Verificacion") == "archivado"] if clave in puntas else []
    tags, informe = _armar(repo, extraccion, archivados)
    informe["cambios"] = _poner(repo, tags)
    informe["fallas"] = comprobar(repo, extraccion)
    avisar(resumen(informe))
    return informe


POR_PUSH = 100


def publicar(repo: pathlib.Path, cambios: dict[str, list[str]], remoto: str = "origin") -> None:
    """Sube los tags que cambiaron. GitHub rechaza un push con demasiados
    tags, así que van por lotes."""
    refs = [f"+refs/tags/{t}:refs/tags/{t}" for t in cambios["nuevos"] + cambios["movidos"]]
    refs += [f":refs/tags/{t}" for t in cambios["borrados"]]
    for n in range(0, len(refs), POR_PUSH):
        _git(repo, "push", "-q", remoto, *refs[n:n + POR_PUSH])


def comprobar(repo: pathlib.Path, extraccion: str = "origin/main") -> list[str]:
    """Lo que no cuadra entre los tags y la extracción, leyendo solo git."""
    fallas = []
    tags = collections.defaultdict(list)
    for nombre, sha in _tags(repo).items():
        clave, _, fecha = nombre.rpartition("/")
        tags[clave].append((fecha, sha))
    vigentes = versiones_extraidas(_commits(repo, extraccion))
    fallas += [f"{clave}: está en la extracción y no tiene versiones" for clave in sorted(set(vigentes) - set(tags))]
    for clave, suyos in sorted(tags.items()):
        suyos.sort()
        cadena = _commits(repo, suyos[-1][1])
        if [c["sha"] for c in cadena] != [sha for _, sha in suyos]:
            fallas.append(f"{clave}: sus tags no son una sola cadena en orden de fecha")
            continue
        reformas, previo, anterior = _reformas(repo, extraccion, clave), None, ""
        for (fecha, sha), c in zip(suyos, cadena):
            t, donde = c["trailers"], f"{clave}/{fecha}"
            if _uno(t, "Documento") != clave:
                fallas.append(f"{donde}: su trailer Documento dice otra ley")
            if previo and _uno(t, "Fuente-Sha256") == _uno(previo, "Fuente-Sha256"):
                fallas.append(f"{donde}: sale del mismo PDF que la versión anterior")
            if t.get("Publicacion") != (publicaciones(reformas, anterior, fecha) if previo else [fecha]):
                fallas.append(f"{donde}: sus publicaciones no son las de reformas.json")
            cambios = _cambios(repo, f"{sha}~1" if previo else VACIO, sha, clave)
            if previo and any(_uno(t, f"Articulos-{nombre}") != ", ".join(cambios[estado])
                              for estado, nombre in LISTAS):
                fallas.append(f"{donde}: sus listas de artículos no son su diff")
            if set(_git(repo, "ls-tree", "--name-only", sha).split()) - {clave, "metadata"}:
                fallas.append(f"{donde}: trae archivos que no son de la ley")
            if _uno(t, "Verificacion") == "extraido":
                origen = _uno(t, "Extraccion")
                if _correr("git", "merge-base", "--is-ancestor", origen, extraccion, cwd=repo)[0]:
                    fallas.append(f"{donde}: su extracción no es un commit de {extraccion}")
                elif _subarbol(repo, sha, clave) != _subarbol(repo, origen, clave):
                    fallas.append(f"{donde}: su texto no es el de su extracción")
            previo, anterior = t, fecha
        if clave not in vigentes:
            fallas.append(f"{clave}: tiene versiones y no está en la extracción")
        elif _subarbol(repo, suyos[-1][1], clave) != _subarbol(repo, extraccion, clave):
            fallas.append(f"{clave}: su última versión no es el texto vigente")
    return fallas


def resumen(informe: dict) -> str:
    versiones = [v for suyas in informe["leyes"].values() for v in suyas]
    uniones = [v for v in versiones if v["union"]]
    return "\n".join([
        f"{len(versiones)} versiones de {len(informe['leyes'])} leyes: "
        f"{sum(not v['extraida'] for v in versiones)} archivadas y {sum(v['extraida'] for v in versiones)} extraídas",
        f"leyes con más de una versión: {sum(len(s) > 1 for s in informe['leyes'].values())}",
        f"versiones que acumulan más de una publicación: {sum(v['publicaciones'] > 1 for v in versiones)}",
        f"uniones entre lo archivado y lo extraído: {len(uniones)}, "
        f"con {sum(v['articulos'] for v in uniones)} artículos distintos en total",
        f"fallas de la comprobación: {len(informe['fallas'])}"] + informe["fallas"][:20]
        + [f"tags {que}: {len(cuales)}" for que, cuales in informe.get("cambios", {}).items()])
