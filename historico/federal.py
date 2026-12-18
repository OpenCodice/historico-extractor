"""La línea del tiempo de las leyes federales: un commit por versión de cada ley.

Sale de dos historiales que ya existen, sin extraer nada:

  - la extracción vigente (`leyes-federales`): el alta de cada ley y sus
    reformas, verificadas por la vigilancia. Una corrección de extracción no
    es una publicación del DOF: el texto de cada versión es el de su última
    corrección;
  - las versiones archivadas (una rama por ley, de las capturas del PDF de
    la Cámara): las anteriores a la versión con que la ley se dio de alta.

Las versiones de todas las leyes van en una sola cadena, por fecha del DOF.
"""
import collections
import os
import pathlib
import re
import tempfile

from .cadena import FIRMA, PRIMER_DIA_DE_GIT, _correr, _git

LISTAS = (("A", "Adicionados"), ("M", "Modificados"), ("D", "Derogados"))
COPIADOS = ("Publicacion-Origen", "Fuente", "Fuente-Sha256", "Extractor", "Configuracion")
EN_EL_TITULO = 8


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


def versiones_extraidas(commits: list[dict]) -> dict[str, list[dict]]:
    """De cada ley, su alta y sus reformas en la extracción, cada una con el
    commit que dejó su texto definitivo, y su retiro si lo hubo."""
    leyes = collections.defaultdict(list)
    for c in commits:
        t = c["trailers"]
        tipo, clave = (t.get("Tipo") or [""])[0], (t.get("Documento") or [""])[0]
        if not clave:
            continue
        if tipo in ("alta", "reforma"):
            previa = leyes[clave][-1]["fecha"] if leyes[clave] else ""
            leyes[clave].append({
                "clave": clave, "tipo": tipo, "texto": c["sha"], "trailers": t, "extraida": True,
                "fecha": max(max(t.get("Publicacion") or [c["dia"]]), previa),
                "etiqueta": c["titulo"].removeprefix("Alta de ") if tipo == "alta" else leyes[clave][-1]["etiqueta"]})
        elif tipo in ("correccion", "metadatos") and leyes[clave]:
            leyes[clave][-1]["texto"] = c["sha"]
        elif tipo == "retiro" and leyes[clave]:
            leyes[clave].append({**leyes[clave][-1], "tipo": "retiro", "texto": None, "trailers": {},
                                 "fecha": max(c["dia"], leyes[clave][-1]["fecha"])})
    return dict(leyes)


def versiones_archivadas(commits: list[dict], clave: str, etiqueta: str, antes_de: str) -> list[dict]:
    """Las versiones de la rama archivada de una ley publicadas antes de la
    versión con que se dio de alta."""
    salida = []
    for c in commits:
        publicaciones = c["trailers"].get("Publicacion")
        if publicaciones and max(publicaciones) < antes_de:
            salida.append({"clave": clave, "tipo": "reforma", "texto": c["sha"], "trailers": c["trailers"],
                           "extraida": False, "fecha": max(publicaciones), "etiqueta": etiqueta})
    salida.sort(key=lambda v: v["fecha"])
    return salida


def planear(extraidas: dict[str, list[dict]], archivadas: dict[str, list[dict]]) -> list[dict]:
    """Todas las versiones en orden de fecha. La primera de cada ley es su alta."""
    pasos = []
    for clave, suyas in extraidas.items():
        serie = [dict(v) for v in archivadas.get(clave, []) + suyas]
        for n, v in enumerate(serie):
            v["orden"] = n
            if v["tipo"] != "retiro":
                v["tipo"] = "reforma" if n else "alta"
        pasos += serie
    return sorted(pasos, key=lambda v: (v["fecha"], v["clave"], v["orden"]))


def _articulos(claves: list[str]) -> str:
    if len(claves) > EN_EL_TITULO:
        return f"{len(claves)} artículos"
    nombres = ", ".join(re.sub(r"^0+(?=\d)", "", c).replace("-", " ") for c in claves)
    return f"{'arts.' if len(claves) > 1 else 'art.'} {nombres}"


def mensaje(paso: dict, cambios: dict[str, list[str]]) -> str:
    t, tocados = paso["trailers"], sorted(sum(cambios.values(), []))
    if paso["tipo"] == "retiro":
        return f"Retiro de {paso['etiqueta']}\n\nDocumento: {paso['clave']}\nTipo: retiro\n"
    titulo = (f"Alta de {paso['etiqueta']} (DOF {paso['fecha']})" if paso["tipo"] == "alta" else
              f"Reforma {paso['etiqueta']} (DOF {paso['fecha']})" + (f": {_articulos(tocados)}" if tocados else ""))
    lineas = [titulo, "", f"Documento: {paso['clave']}", f"Tipo: {paso['tipo']}"]
    lineas += [f"Publicacion: {f}" for f in t.get("Publicacion") or [paso["fecha"]]]
    lineas += [f"Publicacion-Origen: {v}" for v in t.get("Publicacion-Origen", [])] + ["Medio: DOF"]
    if paso["tipo"] == "reforma":
        lineas += [f"Articulos-{nombre}: {', '.join(cambios[estado])}" for estado, nombre in LISTAS if cambios[estado]]
    lineas.append(f"Verificacion: {'extraido' if paso['extraida'] else 'archivado'}")
    lineas += [f"{k}: {t[k][0]}" for k in COPIADOS[1:] if t.get(k)]
    return "\n".join(lineas) + "\n"


def construir(historico: pathlib.Path, extraccion: pathlib.Path, repo: pathlib.Path, rama: str,
              estructura: pathlib.Path, ref: str = "origin/main", avisar=print) -> dict:
    """Deja en `repo` la rama con la cadena y devuelve el informe. La punta
    tiene que ser, archivo por archivo, la de la extracción."""
    if not (repo / ".git").exists():
        repo.mkdir(parents=True, exist_ok=True)
        _git(repo, "init", "-q")
    _git(repo, "fetch", "-q", "--no-tags", str(historico.resolve()), "+refs/remotes/origin/*:refs/archivadas/*")
    _git(repo, "fetch", "-q", "--no-tags", str(extraccion.resolve()), f"+refs/remotes/{ref}:refs/extraccion")
    extraidas = versiones_extraidas(_commits(repo, "refs/extraccion"))
    ramas = set(_git(repo, "for-each-ref", "--format=%(refname:lstrip=2)", "refs/archivadas").split())
    archivadas = {clave: versiones_archivadas(_commits(repo, f"refs/archivadas/{clave}"), clave,
                                              suyas[0]["etiqueta"], suyas[0]["fecha"])
                  for clave, suyas in extraidas.items() if clave in ramas}
    pasos = planear(extraidas, archivadas)

    with tempfile.TemporaryDirectory() as tmp:
        entorno = {**os.environ, **FIRMA, "GIT_INDEX_FILE": str(pathlib.Path(tmp) / "indice")}

        def commit(texto: str, fecha: str, padre: str | None) -> tuple[str, str]:
            arbol = _git(repo, "write-tree", env=entorno).strip()
            cuando = f"{max(fecha, PRIMER_DIA_DE_GIT)}T12:00:00+00:00"
            sha = _git(repo, "commit-tree", arbol, *(["-p", padre] if padre else []), "-m", texto,
                       env={**entorno, "GIT_AUTHOR_DATE": cuando, "GIT_COMMITTER_DATE": cuando}).strip()
            return sha, arbol

        def poner(origen: str, ruta: str) -> None:
            if not _correr("git", "cat-file", "-e", f"{origen}:{ruta}", cwd=repo)[0]:
                _git(repo, "read-tree", f"--prefix={ruta}/", f"{origen}:{ruta}", env=entorno)

        for archivo in sorted(estructura.iterdir()):
            blob = _git(repo, "hash-object", "-w", str(archivo)).strip()
            _git(repo, "update-index", "--add", "--cacheinfo", f"100644,{blob},{archivo.name}", env=entorno)
        punta, arbol = commit("Estructura del repositorio: licencia y README\n\nTipo: indice\n", PRIMER_DIA_DE_GIT, None)
        informe, etiquetas = {"pasos": []}, []
        for paso in pasos:
            clave = paso["clave"]
            _git(repo, "rm", "-r", "-q", "--cached", "--ignore-unmatch", "--", clave, f"metadata/{clave}", env=entorno)
            if paso["texto"]:
                poner(paso["texto"], clave)
                poner(paso["texto"], f"metadata/{clave}")
            nuevo = _git(repo, "write-tree", env=entorno).strip()
            cambios = {"A": [], "M": [], "D": []}
            for linea in _git(repo, "diff-tree", "-r", "--name-status", "--no-renames", arbol, nuevo, "--",
                              clave).splitlines():
                estado, ruta = linea.split("\t")
                cambios[estado].append(pathlib.PurePosixPath(ruta).stem)
            if nuevo == arbol:
                continue
            punta, arbol = commit(mensaje(paso, cambios), paso["fecha"], punta)
            etiquetas.append((f"{clave}/{paso['fecha']}", punta))
            informe["pasos"].append({"clave": clave, "fecha": paso["fecha"], "tipo": paso["tipo"],
                                     "extraida": paso["extraida"], "articulos": sum(map(len, cambios.values())),
                                     "union": paso["orden"] > 0 and paso["trailers"].get("Tipo") == ["alta"]})
        # Lo que no es de una ley (el registro de fuentes, los índices) va al
        # final, como está hoy en la extracción.
        for linea in _git(repo, "ls-tree", "-r", "refs/extraccion").splitlines():
            meta, ruta = linea.split("\t")
            partes = pathlib.PurePosixPath(ruta).parts
            if partes[0] in extraidas or partes[:1] == ("metadata",) and partes[1] in extraidas or \
                    (estructura / ruta).exists():
                continue
            modo, _, blob = meta.split()
            _git(repo, "update-index", "--add", "--cacheinfo", f"{modo},{blob},{ruta}", env=entorno)
        punta, arbol = commit("Registro de fuentes e índices al día\n\nTipo: indice\n", pasos[-1]["fecha"], punta)

    _git(repo, "update-ref", f"refs/heads/{rama}", punta)
    for etiqueta, sha in etiquetas:
        _git(repo, "tag", "-f", etiqueta, sha)
    distintos = [l.split("\t")[1] for l in _git(repo, "diff-tree", "-r", "--name-status", "refs/extraccion",
                                                punta).splitlines()
                 if not (estructura / l.split("\t")[1]).exists()]
    informe |= {"commits": len(informe["pasos"]) + 2, "leyes": len(extraidas),
                "leyes_con_archivo": sum(bool(v) for v in archivadas.values()),
                "distintos_de_la_extraccion": distintos}
    avisar(resumen(informe))
    return informe


def resumen(informe: dict) -> str:
    pasos = informe["pasos"]
    uniones = [p for p in pasos if p["union"]]
    return "\n".join([
        f"{informe['commits']} commits: {sum(not p['extraida'] for p in pasos)} versiones archivadas y "
        f"{sum(p['extraida'] for p in pasos)} extraídas, de {informe['leyes']} leyes "
        f"({informe['leyes_con_archivo']} con versiones anteriores a su alta)",
        f"de {pasos[0]['fecha']} a {pasos[-1]['fecha']}",
        f"uniones entre lo archivado y lo extraído: {len(uniones)}, "
        f"con {sum(p['articulos'] for p in uniones)} artículos distintos en total",
        f"archivos de la punta distintos de la extracción: {len(informe['distintos_de_la_extraccion'])}"])
