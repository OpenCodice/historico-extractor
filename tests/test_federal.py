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
    assert [(v["texto"], v["fecha"]) for v in leyes["lft"]] == [("a3", "2026-05-14"), ("a5", "2026-12-01")]
    assert "lgs" not in leyes
    assert leyes["lft"][1]["etiqueta"] == "LFT"


def test_de_lo_archivado_solo_entra_lo_anterior_a_la_version_del_alta():
    rama = [_c("h1", "2006-01-17", "Versión LFT", Publicacion="2006-01-17"),
            _c("h2", "2012-11-30", "Versión LFT", Publicacion=["2012-04-09", "2012-11-30"]),
            _c("h3", "2026-05-14", "Versión LFT", Publicacion="2026-05-14")]
    assert [v["texto"] for v in federal.versiones_archivadas(rama, "lft", "LFT", "2026-05-14")] == ["h1", "h2"]


def test_dos_versiones_del_mismo_pdf_son_una_sola_y_queda_la_extraida():
    archivada = {"clave": "pef", "texto": "h1", "fecha": "2025-11-21", "origen": "notas", "extraida": False,
                 "fuente": {"Fuente-Sha256": ["ab"]}}
    extraida = {"clave": "pef", "texto": "a1", "fecha": "2026-11-16", "origen": "portada", "extraida": True,
                "fuente": {"Fuente-Sha256": ["ab"]}}
    otra = {**extraida, "texto": "a2", "fecha": "2026-12-01", "fuente": {"Fuente-Sha256": ["cd"]}}
    assert [(v["texto"], v["fecha"]) for v in federal.serie([archivada], [extraida, otra])] == [
        ("a1", "2025-11-21"), ("a2", "2026-12-01")]


def test_una_version_dice_las_publicaciones_que_acumula():
    reformas = {"2012-04-09": ["2"], "2012-11-30": ["3"], "2015-06-12": ["4"]}
    assert federal.publicaciones(reformas, "2006-01-17", "2012-11-30") == ["2012-04-09", "2012-11-30"]
    assert federal.publicaciones(reformas, "2012-11-30", "2019-05-01") == ["2015-06-12", "2019-05-01"]


def test_el_mensaje_dice_de_donde_salio_el_texto():
    version = {"clave": "lft", "fecha": "2012-11-30", "etiqueta": "LFT", "extraida": False, "origen": "notas",
               "texto": "h2", "fuente": {"Fuente": ["https://web.archive.org/x/LFT.pdf"], "Fuente-Sha256": ["ab"],
                                         "Extractor": ["OpenCodice/fiscal-extractor@17fc8b1"]}}
    texto = federal.mensaje(version, False, ["2012-04-09", "2012-11-30"], 0,
                            {"A": ["003-bis"], "M": ["002", "047"], "D": []})
    assert texto.splitlines()[0] == "Reforma LFT (DOF 2012-11-30): arts. 2, 3 bis, 47"
    assert "Publicacion: 2012-04-09\nPublicacion: 2012-11-30\nPublicacion-Origen: notas\nMedio: DOF\n" in texto
    assert "Articulos-Adicionados: 003-bis\nArticulos-Modificados: 002, 047\nVerificacion: archivado\n" in texto
    assert texto.endswith("Extractor: OpenCodice/fiscal-extractor@17fc8b1\n")
    primera = federal.mensaje({**version, "extraida": True}, True, ["2012-11-30"], 26, {"A": ["001"], "M": [], "D": []})
    assert primera.splitlines()[0] == "Primera versión de LFT (DOF 2012-11-30)"
    assert "Tipo: version\n" in primera and "Reformas-Anteriores: 26\nVerificacion: extraido\nExtraccion: h2\n" in primera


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


def test_cada_ley_es_una_cadena_de_tags_que_termina_en_el_texto_vigente(tmp_path):
    git = _repo(tmp_path / "extraccion", [
        ("Estructura\n\nTipo: indice", {"README.md": "extracción\n"}),
        ("Alta de LFT\n\nDocumento: lft\nTipo: alta\nPublicacion: 2012-11-30\nFuente: https://x/LFT.pdf\n"
         "Fuente-Sha256: p2012\nExtractor: e1",
         {"lft/001.md": "uno de 2012 mal leido\n", "lft/002.md": "dos nuevo\n",
          "metadata/lft/reformas.json": '{"2009-05-01": ["001"], "2012-11-30": ["002"]}\n'}),
        ("Alta de LGS\n\nDocumento: lgs\nTipo: alta\nPublicacion: 1984-02-07", {"lgs/001.md": "salud\n"}),
        ("Corrección de extracción LFT: art. 1\n\nDocumento: lft\nTipo: correccion\nFuente-Sha256: p2012\n"
         "Extractor: e2", {"lft/001.md": "uno de 2012\n"}),
    ])
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    correccion = git("rev-parse", "HEAD").strip()
    git = _repo(tmp_path / "historico", [
        ("Versión LFT (DOF 2006-01-17)\n\nDocumento: lft\nTipo: version\nPublicacion: 2006-01-17\n"
         "Fuente-Sha256: p2006", {"lft/001.md": "uno de 2006\n"}),
        ("Versión LFT (DOF 2012-11-29)\n\nDocumento: lft\nTipo: version\nPublicacion: 2012-11-29\n"
         "Fuente-Sha256: p2012", {"lft/001.md": "uno de 2012 leido de otro modo\n", "lft/002.md": "dos nuevo\n"}),
    ])
    git("update-ref", "refs/remotes/origin/lft", "HEAD")
    salida = tmp_path / "salida"
    informe = federal.construir(tmp_path / "historico", tmp_path / "extraccion", salida, avisar=lambda _: None)
    ver = lambda *a: subprocess.run(["git", *a], cwd=salida, check=True, capture_output=True, text=True).stdout
    assert informe["fallas"] == []
    assert ver("tag", "-l").split() == ["lft/2006-01-17", "lft/2012-11-30", "lgs/1984-02-07"]
    assert ver("log", "--format=%s", "lft/2012-11-30").splitlines() == [
        "Reforma LFT (DOF 2012-11-30): arts. 1, 2", "Primera versión de LFT (DOF 2006-01-17)"]
    ultimo = ver("log", "-1", "--format=%B", "lft/2012-11-30")
    assert "Publicacion: 2009-05-01\nPublicacion: 2012-11-30\n" in ultimo
    assert f"Verificacion: extraido\nExtraccion: {correccion}\nFuente-Sha256: p2012\nExtractor: e2" in ultimo
    assert ver("rev-parse", "lft/2012-11-30:lft") == ver("rev-parse", "refs/extraccion:lft")
    assert ver("ls-tree", "-r", "--name-only", "lgs/1984-02-07").split() == ["lgs/001.md"]

    ver("update-ref", "refs/tags/lft/2012-11-30", ver("rev-parse", "lft/2006-01-17").strip())
    assert federal.comprobar(salida, "refs/extraccion") == [
        "lft: sus tags no son una sola cadena en orden de fecha"]


def test_actualizar_agrega_el_tag_de_una_reforma_nueva_y_no_mueve_los_demas(tmp_path):
    git = _repo(tmp_path / "datos", [
        ("Alta de LFT\n\nDocumento: lft\nTipo: alta\nPublicacion: 2012-11-30\nFuente-Sha256: p2012",
         {"lft/001.md": "uno de 2012\n", "metadata/lft/reformas.json": '{"2012-11-30": ["001"]}\n'}),
    ])
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    _repo(tmp_path / "historico", [
        ("Versión LFT (DOF 2006-01-17)\n\nDocumento: lft\nTipo: version\nPublicacion: 2006-01-17\n"
         "Fuente-Sha256: p2006", {"lft/001.md": "uno de 2006\n"}),
    ])("update-ref", "refs/remotes/origin/lft", "HEAD")
    federal.construir(tmp_path / "historico", tmp_path / "datos", tmp_path / "salida", avisar=lambda _: None)
    git("fetch", "-q", str(tmp_path / "salida"), "refs/tags/*:refs/tags/*")
    antes = git("for-each-ref", "--format=%(refname) %(objectname)", "refs/tags")

    callar = lambda _: None
    assert federal.actualizar(tmp_path / "datos", avisar=callar)["cambios"] == {
        "nuevos": [], "borrados": [], "movidos": []}

    (tmp_path / "datos" / "lft" / "001.md").write_text("uno de 2019\n")
    (tmp_path / "datos" / "metadata" / "lft" / "reformas.json").write_text(
        '{"2012-11-30": ["001"], "2019-05-01": ["001"]}\n')
    git("commit", "-qam", "Reforma LFT (DOF 2019-05-01): art. 1\n\nDocumento: lft\nTipo: reforma\n"
        "Publicacion: 2019-05-01\nFuente-Sha256: p2019")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    informe = federal.actualizar(tmp_path / "datos", avisar=callar)
    assert informe["fallas"] == []
    assert informe["cambios"] == {"nuevos": ["lft/2019-05-01"], "borrados": [], "movidos": []}
    assert git("for-each-ref", "--format=%(refname) %(objectname)", "refs/tags").startswith(antes.strip())

    (tmp_path / "datos" / "lft" / "001.md").write_text("uno de 2019 bien leído\n")
    git("commit", "-qam", "Corrección de extracción LFT: art. 1\n\nDocumento: lft\nTipo: correccion\n"
        "Fuente-Sha256: p2019")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    assert federal.actualizar(tmp_path / "datos", avisar=callar)["cambios"] == {
        "nuevos": [], "borrados": [], "movidos": ["lft/2019-05-01"]}
