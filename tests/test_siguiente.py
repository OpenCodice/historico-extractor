import json
import subprocess

import pytest

from historico import decretos, siguiente, transitorios

SHA_A, SHA_B = "a" * 64, "b" * 64
NOTA = "_Párrafo reformado DOF 07-10-2026_"


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=p", "-c", "user.email=p@p", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def _indice(claves, capitulo="Capítulo I"):
    return {"fuente": "f", "version": "2026-06-02", "articulos": [
        {"clave": c, "articulo": int(c), "sufijo": None, "etiqueta": f"Artículo {int(c)}.", "titulo": "Título Primero",
         "capitulo": capitulo, "ultima_reforma": None, "num_reformas": 0, "reformas": [],
         "archivo": f"articulos/{c}.md"} for c in claves]}


def _escribir(repo, articulos, indice):
    (repo / "articulos").mkdir(exist_ok=True)
    (repo / "metadata").mkdir(exist_ok=True)
    for clave, texto in articulos.items():
        (repo / "articulos" / f"{clave}.md").write_text(texto, encoding="utf-8")
    (repo / "metadata" / "articulos.json").write_text(json.dumps(indice, ensure_ascii=False), encoding="utf-8")
    _git(repo, "add", "-A")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Una extracción con su alta, una corrección y una reforma, y una línea
    que llega hasta el alta."""
    r = tmp_path / "datos"
    r.mkdir()
    _git(r, "init", "-q", "-b", "extraccion")
    alta = {"001": "# Artículo 1.\n\nUno, con erata.\n\n_Artículo original_\n", "002": "# Artículo 2.\n\nDos.\n"}
    _escribir(r, alta, _indice(["001", "002"]))
    _git(r, "commit", "-q", "-m", f"Alta\n\nDocumento: cpeum\nTipo: alta\nFuente: u\nFuente-Sha256: {SHA_A}\nExtractor: OpenCodice/x@abc1234")
    _escribir(r, {"001": "# Artículo 1.\n\nUno, con errata.\n\n_Artículo original_\n"}, _indice(["001", "002"]))
    _git(r, "commit", "-q", "-m", f"Corrección\n\nDocumento: cpeum\nTipo: correccion\nFuente: u\nFuente-Sha256: {SHA_A}\nExtractor: OpenCodice/x@def5678")
    _escribir(r, {"002": f"# Artículo 2.\n\nDos, reformado.\n\n{NOTA}\n\nOtro párrafo.\n"}, _indice(["001", "002"]))
    _git(r, "commit", "-q", "-m", "Reforma\n\nDocumento: cpeum\nTipo: reforma\nPublicacion: 2026-10-07\n"
         f"Fuente: u2\nFuente-Sha256: {SHA_B}\nExtractor: OpenCodice/x@def5678")

    _git(r, "checkout", "-q", "--orphan", "linea")
    _git(r, "rm", "-rqf", ".")
    (r / "transitorios").mkdir()
    (r / "transitorios" / "284.md").write_text("## Artículo transitorio único\n\nVigor.\n", encoding="utf-8")
    (r / "indice.md").write_text("# Constitución\n", encoding="utf-8")
    (r / "metadata").mkdir()
    (r / "metadata" / "reformas.json").write_text("{}\n", encoding="utf-8")
    _escribir(r, {"001": "# Artículo 1.\n\nUno, con erata.\n", "002": "# Artículo 2.\n\nDos.\n"}, _indice(["001", "002"]))
    _git(r, "commit", "-q", "-m", f"Reforma CPEUM\n\nDocumento: cpeum\nTipo: reforma\nDecreto: 284\nPublicacion: 2026-06-02\n"
         f"Verificacion: extraido\nFuente: u\nFuente-Sha256: {SHA_A}\nExtractor: OpenCodice/x@abc1234")

    monkeypatch.setattr(decretos, "bajar", lambda url, carpeta: (carpeta / "d.pdf", "c" * 64))
    monkeypatch.setattr(decretos, "leer", lambda archivo: decretos.letras("Dos, reformado. Otro párrafo."))
    monkeypatch.setattr(transitorios, "leer", lambda archivo: ["## Artículo transitorio único", "Entra en vigor."])
    return r


def _cronologia(numero=285, fecha="2026-10-07"):
    return {"decretos": [{"numero": numero, "fecha": fecha, "titulo": "DECRETO por el que se reforma el artículo 2o.",
                          "publicaciones": [{"fecha": fecha, "archivos": [{"formato": "pdf", "url": "https://x/d.pdf"}]}]}]}


def test_la_reforma_entra_sin_notas_y_la_correccion_no(repo, tmp_path):
    hechos, motivo = siguiente.publicar(repo, "linea", "extraccion", _cronologia(), tmp_path, avisar=lambda _: None)
    assert (hechos, motivo) == (1, "")
    assert (repo / "articulos" / "002.md").read_text() == "# Artículo 2.\n\nDos, reformado.\n\nOtro párrafo.\n"
    assert "erata" in (repo / "articulos" / "001.md").read_text()
    assert (repo / "transitorios" / "285.md").read_text() == "## Artículo transitorio único\n\nEntra en vigor.\n"
    mensaje = _git(repo, "log", "-1", "--format=%B")
    assert mensaje.startswith("Reforma CPEUM (DOF 2026-10-07): art. 2\n\nDECRETO por el que")
    for linea in ("Decreto: 285", "Publicacion: 2026-10-07", "Articulos-Modificados: 002", "Transitorios: 285",
                  "Decreto-Fuente: https://x/d.pdf", f"Decreto-Sha256: {'c' * 64}", "Verificacion: extraido",
                  f"Fuente-Sha256: {SHA_B}", "Extractor: OpenCodice/x@def5678"):
        assert linea in mensaje.splitlines()
    assert _git(repo, "log", "-1", "--format=%an %ad", "--date=short") == "OpenCodice 2026-10-07"
    indice = json.loads((repo / "metadata" / "articulos.json").read_text())
    assert indice["version"] == "2026-10-07"
    assert indice["articulos"][1]["reformas"] == ["2026-10-07"] and indice["articulos"][0]["reformas"] == []
    assert json.loads((repo / "metadata" / "reformas.json").read_text()) == {"2026-10-07": ["002"]}
    assert siguiente.pendientes(repo, "linea", "extraccion") == []


def test_sin_decreto_en_la_cronologia_la_reforma_espera(repo, tmp_path):
    hechos, motivo = siguiente.publicar(repo, "linea", "extraccion", _cronologia(fecha="2026-09-01"), tmp_path)
    assert hechos == 0 and "cronología" in motivo
    assert _git(repo, "status", "--porcelain") == ""


def test_transitorios_que_no_se_dejan_leer_quedan_anotados(repo, tmp_path, monkeypatch):
    monkeypatch.setattr(transitorios, "leer", lambda archivo: [])
    siguiente.publicar(repo, "linea", "extraccion", _cronologia(), tmp_path, avisar=lambda _: None)
    mensaje = _git(repo, "log", "-1", "--format=%B").splitlines()
    assert "Transitorios-Sin-Leer: 285" in mensaje and not (repo / "transitorios" / "285.md").exists()


def test_un_cambio_de_estructura_no_se_proyecta(repo, tmp_path):
    _git(repo, "checkout", "-q", "extraccion")
    _escribir(repo, {"002": "# Artículo 2.\n\nDos, en otro capítulo.\n"}, _indice(["001", "002"], "Capítulo II"))
    _git(repo, "commit", "-q", "--amend", "-C", "HEAD")
    _git(repo, "checkout", "-q", "linea")
    hechos, motivo = siguiente.publicar(repo, "linea", "extraccion", _cronologia(), tmp_path)
    assert hechos == 0 and "se rehace" in motivo


def test_comprobar_rehace_los_commits_y_los_compara(repo, tmp_path):
    base = _git(repo, "rev-parse", "linea")
    siguiente.publicar(repo, "linea", "extraccion", _cronologia(), tmp_path, avisar=lambda _: None)
    assert siguiente.comprobar(repo, base, "linea", "extraccion", _cronologia(), tmp_path, tmp_path / "w") == []
    (repo / "articulos" / "001.md").write_text("# Artículo 1.\n\nEditado a mano.\n")
    _git(repo, "commit", "-qam", "a mano")
    assert siguiente.comprobar(repo, base, "linea", "extraccion", _cronologia(), tmp_path, tmp_path / "w2")


def test_etiquetar_pone_el_tag_de_cada_decreto(repo, tmp_path):
    siguiente.publicar(repo, "linea", "extraccion", _cronologia(), tmp_path, avisar=lambda _: None)
    assert siguiente.etiquetar(repo, "linea") == ["decreto-284", "decreto-285"]
    assert siguiente.etiquetar(repo, "linea") == []
