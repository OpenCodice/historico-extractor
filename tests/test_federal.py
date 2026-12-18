import subprocess

from historico import federal


def _c(sha, dia, titulo, **trailers):
    return {"sha": sha, "dia": dia, "titulo": titulo,
            "trailers": {k.replace("_", "-"): v if isinstance(v, list) else [v] for k, v in trailers.items()}}


EXTRACCION = [
    _c("a1", "2026-11-16", "Alta de LFT", Documento="lft", Tipo="alta", Publicacion="2026-05-14"),
    _c("a2", "2026-11-16", "Alta de LGS", Documento="lgs", Tipo="alta", Publicacion="2024-06-07"),
    _c("a3", "2026-11-23", "Corrección de extracción LFT: art. 513", Documento="lft", Tipo="correccion"),
    _c("a4", "2026-11-30", "Índices", Tipo="indice"),
    _c("a5", "2026-12-07", "Reforma LFT (DOF 2026-12-01): art. 2", Documento="lft", Tipo="reforma",
       Publicacion="2026-12-01"),
    _c("a6", "2026-12-08", "Retiro de LGS: abrogada", Documento="lgs", Tipo="retiro"),
]


def test_cada_version_extraida_lleva_el_texto_de_su_ultima_correccion():
    leyes = federal.versiones_extraidas(EXTRACCION)
    assert [(v["tipo"], v["texto"], v["fecha"]) for v in leyes["lft"]] == [
        ("alta", "a3", "2026-05-14"), ("reforma", "a5", "2026-12-01")]
    assert [(v["tipo"], v["texto"]) for v in leyes["lgs"]] == [("alta", "a2"), ("retiro", None)]
    assert leyes["lft"][1]["etiqueta"] == "LFT"


def test_de_lo_archivado_solo_entra_lo_anterior_a_la_version_del_alta():
    rama = [_c("h1", "2006-01-17", "Versión LFT", Publicacion="2006-01-17"),
            _c("h2", "2012-11-30", "Versión LFT", Publicacion=["2012-04-09", "2012-11-30"]),
            _c("h3", "2026-05-14", "Versión LFT", Publicacion="2026-05-14")]
    assert [v["texto"] for v in federal.versiones_archivadas(rama, "lft", "LFT", "2026-05-14")] == ["h1", "h2"]


def test_las_versiones_de_todas_las_leyes_van_por_fecha_y_la_primera_de_cada_ley_es_su_alta():
    extraidas = federal.versiones_extraidas(EXTRACCION)
    archivadas = {"lft": federal.versiones_archivadas(
        [_c("h1", "2006-01-17", "Versión LFT", Publicacion="2006-01-17")], "lft", "LFT", "2026-05-14")}
    pasos = federal.planear(extraidas, archivadas)
    assert [(p["clave"], p["fecha"], p["tipo"], p["extraida"]) for p in pasos] == [
        ("lft", "2006-01-17", "alta", False), ("lgs", "2024-06-07", "alta", True),
        ("lft", "2026-05-14", "reforma", True), ("lft", "2026-12-01", "reforma", True),
        ("lgs", "2026-12-08", "retiro", True)]


def test_el_mensaje_dice_de_donde_salio_el_texto():
    paso = {"clave": "lft", "tipo": "reforma", "fecha": "2012-11-30", "etiqueta": "LFT", "extraida": False,
            "trailers": {"Publicacion": ["2012-04-09", "2012-11-30"], "Publicacion-Origen": ["notas"],
                         "Fuente": ["https://web.archive.org/x/LFT.pdf"], "Fuente-Sha256": ["ab"],
                         "Extractor": ["OpenCodice/fiscal-extractor@17fc8b1"]}}
    texto = federal.mensaje(paso, {"A": ["003-bis"], "M": ["002", "047"], "D": []})
    assert texto.splitlines()[0] == "Reforma LFT (DOF 2012-11-30): arts. 2, 3 bis, 47"
    assert "Publicacion: 2012-04-09\nPublicacion: 2012-11-30\nPublicacion-Origen: notas\nMedio: DOF\n" in texto
    assert "Articulos-Adicionados: 003-bis\nArticulos-Modificados: 002, 047\nVerificacion: archivado\n" in texto
    assert texto.endswith("Extractor: OpenCodice/fiscal-extractor@17fc8b1\n")
    muchos = federal.mensaje(paso, {"A": [], "M": [f"{n:03d}" for n in range(1, 20)], "D": []})
    assert muchos.splitlines()[0] == "Reforma LFT (DOF 2012-11-30): 19 artículos"


def _repo(ruta, commits):
    """Un repo con una rama `main` vista como `origin/main` y los commits dados:
    (mensaje, {archivo: contenido | None})."""
    git = lambda *a: subprocess.run(["git", "-c", "user.name=p", "-c", "user.email=p@p", *a], cwd=ruta,
                                    check=True, capture_output=True, text=True).stdout
    ruta.mkdir()
    git("init", "-q", "-b", "main")
    for mensaje, archivos in commits:
        for nombre, contenido in archivos.items():
            destino = ruta / nombre
            if contenido is None:
                destino.unlink()
            else:
                destino.parent.mkdir(parents=True, exist_ok=True)
                destino.write_text(contenido)
        git("add", "-A")
        git("commit", "-q", "-m", mensaje)
    return git


def test_la_punta_de_la_cadena_es_la_extraccion_y_la_historia_de_cada_ley_empieza_en_su_archivo(tmp_path):
    git = _repo(tmp_path / "extraccion", [
        ("Estructura\n\nTipo: indice", {"README.md": "extracción\n", "LICENSE": "CC0\n"}),
        ("Alta de LFT\n\nDocumento: lft\nTipo: alta\nPublicacion: 2012-11-30\nFuente: https://x/LFT.pdf",
         {"lft/001.md": "uno de 2012 mal leido\n", "lft/002.md": "dos nuevo\n", "metadata/lft/reformas.json": "{}\n"}),
        ("Alta de LGS\n\nDocumento: lgs\nTipo: alta\nPublicacion: 1984-02-07", {"lgs/001.md": "salud\n"}),
        ("Corrección de extracción LFT: art. 1\n\nDocumento: lft\nTipo: correccion", {"lft/001.md": "uno de 2012\n"}),
        ("Registro\n\nTipo: indice", {"fuentes.json": "{}\n"}),
    ])
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    git = _repo(tmp_path / "historico", [
        ("Versión LFT (DOF 2006-01-17)\n\nDocumento: lft\nTipo: version\nPublicacion: 2006-01-17",
         {"lft/001.md": "uno de 2006\n"}),
        ("Versión LFT (DOF 2012-11-30)\n\nDocumento: lft\nTipo: version\nPublicacion: 2012-11-30",
         {"lft/001.md": "uno de 2012\n", "lft/002.md": "dos nuevo\n"}),
    ])
    git("update-ref", "refs/remotes/origin/lft", "HEAD")
    estructura = tmp_path / "estructura"
    estructura.mkdir()
    (estructura / "README.md").write_text("línea\n")
    (estructura / "LICENSE").write_text("CC0\n")
    salida = tmp_path / "salida"
    informe = federal.construir(tmp_path / "historico", tmp_path / "extraccion", salida, "linea", estructura,
                                avisar=lambda _: None)
    ver = lambda *a: subprocess.run(["git", *a], cwd=salida, check=True, capture_output=True, text=True).stdout
    assert informe["distintos_de_la_extraccion"] == []
    assert ver("log", "--reverse", "--format=%s %ad", "--date=short", "linea").splitlines() == [
        "Estructura del repositorio: licencia y README 1970-01-02",
        "Alta de LGS (DOF 1984-02-07) 1984-02-07",
        "Alta de LFT (DOF 2006-01-17) 2006-01-17",
        "Reforma LFT (DOF 2012-11-30): arts. 1, 2 2012-11-30",
        "Registro de fuentes e índices al día 2012-11-30"]
    assert ver("show", "lft/2006-01-17:lft/001.md") == "uno de 2006\n"
    assert ver("show", "linea:lft/001.md") == "uno de 2012\n"
    assert ver("show", "linea:README.md") == "línea\n"
    assert "Verificacion: extraido\nFuente: https://x/LFT.pdf" in ver("log", "-1", "--format=%B", "lft/2012-11-30")
    assert "Verificacion: archivado" in ver("log", "-1", "--format=%B", "lft/2006-01-17")
