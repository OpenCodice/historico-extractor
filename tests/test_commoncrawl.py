import gzip
import hashlib

from historico import cadena, capturas, commoncrawl, tanda

PDF = b"%PDF-1.4 una ley\r\n%%EOF\r\n"
LUGAR = "crawl-data/CC-MAIN-2017-13/segments/1/warc/x.warc.gz:100:50"


def respuesta(cuerpo: bytes, declarado: int) -> bytes:
    return (f"HTTP/1.1 200 OK\r\nContent-Type: application/pdf\r\nContent-Length: {declarado}\r\n\r\n".encode()
            + cuerpo)


def test_el_pdf_de_un_registro_warc_y_de_uno_arc():
    warc = (b"WARC/1.0\r\nWARC-Type: response\r\nContent-Length: 999\r\n\r\n"
            + respuesta(PDF, len(PDF)) + b"\r\n\r\n")
    arc = (b"http://www.diputados.gob.mx/LeyesBiblio/pdf/113.pdf 201.147.98.28 20100317215655 application/pdf 99\n"
           + respuesta(PDF, len(PDF)) + b"\n")
    assert commoncrawl.cuerpo(warc) == PDF
    assert commoncrawl.cuerpo(arc) == PDF


def test_un_registro_cortado_no_entrega_nada():
    assert commoncrawl.cuerpo(respuesta(PDF, len(PDF) + 4000)) is None
    assert commoncrawl.cuerpo(respuesta(b"<html>no es</html>", 18)) is None
    marcado = b"WARC/1.0\r\nWARC-Type: response\r\nWARC-Truncated: length\r\n\r\n" + respuesta(PDF, len(PDF))
    assert commoncrawl.cuerpo(marcado) is None


def test_la_procedencia_de_common_crawl_es_el_registro_con_su_rango():
    doc = {"clave": "locg", "sigla": "LOCG", "extractor": "federal"}
    fila = {"version": "2017-01-27", "captura": "20170326224637", "sha256": "abc", "registro": LUGAR,
            "url": "http://www.diputados.gob.mx/LeyesBiblio/pdf/168_270117.pdf"}
    m = cadena.mensaje(doc, fila, "38ac6e0", None)
    assert ("Fuente: https://data.commoncrawl.org/crawl-data/CC-MAIN-2017-13/segments/1/warc/x.warc.gz"
            "#bytes=100-149") in m
    assert "web.archive.org" not in m


def test_el_registro_se_pide_por_su_rango(monkeypatch):
    pedidos = []

    def pedir(url, cabeceras=None, intentos=8):
        pedidos.append((url, cabeceras))
        return gzip.compress(respuesta(PDF, len(PDF)))
    monkeypatch.setattr(commoncrawl, "_pedir", pedir)
    assert commoncrawl.bajar(LUGAR) == PDF
    assert pedidos == [("https://data.commoncrawl.org/crawl-data/CC-MAIN-2017-13/segments/1/warc/x.warc.gz",
                        {"Range": "bytes=100-149"})]


def test_common_crawl_solo_cubre_versiones_que_wayback_no_tiene(monkeypatch):
    def fila(captura, version, registro="", carpeta="pdf"):
        return {"archivo": f"{captura}_x.pdf", "captura": captura, "version": version, "origen": "1999-09-03",
                "url": f"http://www.diputados.gob.mx/LeyesBiblio/{carpeta}/x.pdf", "registro": registro}
    filas = [fila("2016", "2016-01-01"), fila("2017", "2016-01-01", LUGAR), fila("2018", "2017-01-27", LUGAR),
             fila("2019", "2018-05-05", carpeta="pdf_mov"), fila("2020", "2018-05-05", LUGAR)]
    monkeypatch.setattr(capturas, "leer_manifiesto", lambda clave: filas)
    elegidas = {v: f["captura"] for v, f in capturas.versiones("ninguna").items()}
    assert elegidas == {"2016-01-01": "2016", "2017-01-27": "2018", "2018-05-05": "2020"}


def test_los_registros_del_documento_entran_a_su_manifiesto(tmp_path, monkeypatch):
    registro = {"captura": "20170326224637", "url": "http://www.diputados.gob.mx/LeyesBiblio/pdf/168_270117.pdf",
                "registro": "x.warc.gz", "posicion": "100", "longitud": "50"}
    escritas = {}
    monkeypatch.setattr(commoncrawl, "leer_registro", lambda: [registro, registro | {"url": "http://x/otra.pdf"}])
    monkeypatch.setattr(commoncrawl, "bajar", lambda lugar: PDF if lugar == "x.warc.gz:100:50" else None)
    monkeypatch.setattr(capturas, "listar", lambda *a, **k: [])
    monkeypatch.setattr(capturas, "leer_manifiesto", lambda clave: [])
    monkeypatch.setattr(capturas, "escribir_manifiesto", lambda clave, filas: escritas.update(filas=filas))
    monkeypatch.setattr(capturas, "leer_portada", lambda *a: ("2017-01-27", 60, "1999-09-03"))
    monkeypatch.setattr(capturas.almacen, "guardar", lambda datos: True)
    monkeypatch.setattr(capturas.time, "sleep", lambda s: None)
    capturas.descargar("locg", r"(168)(_\d{6})?\.pdf", tmp_path / "locg")
    [fila] = escritas["filas"]
    assert fila["archivo"] == "20170326224637_cc_168_270117.pdf"
    assert fila["registro"] == "x.warc.gz:100:50" and fila["sha256"] == hashlib.sha256(PDF).hexdigest()


def test_un_documento_que_gana_registros_vuelve_a_tocar(monkeypatch):
    docs = [{"clave": "a", "archivos": "a\\.pdf"}, {"clave": "b", "archivos": "b\\.pdf"}]
    estados = {"a": {"fecha": "1", "fuentes": "portada|"}, "b": {"fecha": "2", "fuentes": "portada|"}}
    monkeypatch.setattr(tanda, "configuracion", lambda: {"documentos": docs})
    monkeypatch.setattr(tanda, "leer_estado", estados.get)
    monkeypatch.setattr(commoncrawl, "leer_registro", lambda: [{"url": "http://x/pdf/b.pdf"}])
    assert [d["clave"] for d in tanda.sin_intentar()] == ["b"]
