import argparse
import json
import pathlib
import sys

from . import RAIZ, configuracion, documento
from . import (almacen, cadena, capturas, coherencia, commoncrawl, declarar, decretos, ocr, reconstruccion, reedicion,
               siguiente, tanda)

EXTRACTOR = {"constitucion": "constitucion-extractor", "federal": "fiscal-extractor"}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="historico")
    sub = p.add_subparsers(dest="orden", required=True)

    sp = sub.add_parser("capturas", help="baja de Wayback las capturas de un documento y fecha cada una")
    sp.add_argument("clave")
    sp.add_argument("--capturas", default=RAIZ / "capturas", type=pathlib.Path)

    sp = sub.add_parser("cadena", help="reconstruye la rama del documento, un commit por versión")
    sp.add_argument("clave")
    sp.add_argument("--out", required=True, type=pathlib.Path, help="repo de datos del histórico")
    sp.add_argument("--capturas", default=RAIZ / "capturas", type=pathlib.Path)
    sp.add_argument("--extractores", default=RAIZ.parent, type=pathlib.Path,
                    help="carpeta con los clones de constitucion-extractor y fiscal-extractor")
    sp.add_argument("--desde-cero", action="store_true")
    sp.add_argument("--informe", type=pathlib.Path, help="escribe aquí lo que pasó con cada versión")

    sp = sub.add_parser("coherencia", help="compuerta: ningún artículo cambia sin causa")
    sp.add_argument("--extractores", default=RAIZ.parent, type=pathlib.Path)
    sp.add_argument("clave")
    sp.add_argument("--out", required=True, type=pathlib.Path)
    sp.add_argument("--capturas", default=RAIZ / "capturas", type=pathlib.Path)
    sp.add_argument("--json", type=pathlib.Path)

    sp = sub.add_parser("declarar", help="declara las leyes federales del registro vigente")
    sp.add_argument("--registro", required=True, type=pathlib.Path, help="fuentes.json de leyes-federales")
    sp.add_argument("--capturas", default=RAIZ / "capturas", type=pathlib.Path)

    sp = sub.add_parser("tanda", help="procesa unos cuantos documentos de punta a punta")
    sp.add_argument("--lote", type=int, default=40)
    sp.add_argument("--claves", default="", help="claves separadas por espacio; vacío = las que tocan")
    sp.add_argument("--out", required=True, type=pathlib.Path, help="clon de OpenCodice/historico")
    sp.add_argument("--capturas", default=RAIZ / "capturas", type=pathlib.Path)
    sp.add_argument("--extractores", default=RAIZ.parent, type=pathlib.Path)
    sp.add_argument("--publicar", action="store_true", help="empuja las ramas que pasen y el índice")
    sp.add_argument("--desde-cero", action="store_true")

    sp = sub.add_parser("faltantes", help="mide qué versiones le faltan a cada rama publicada")
    sp.add_argument("claves", nargs="*", help="vacío = todas las publicadas")
    sp.add_argument("--out", required=True, type=pathlib.Path, help="clon de OpenCodice/historico")

    sp = sub.add_parser("almacen", help="copia al almacén propio las capturas registradas que aún no tiene")
    sp.add_argument("--capturas", default=RAIZ / "capturas", type=pathlib.Path)
    sp.add_argument("--minutos", default=240, type=int)

    sp = sub.add_parser("commoncrawl", help="rehace el registro de lo que Common Crawl guarda y Wayback no")
    sp.add_argument("--capturas", default=RAIZ / "capturas", type=pathlib.Path)

    sp = sub.add_parser("linea", help="la línea del tiempo desde el texto original, un commit por publicación")
    sp.add_argument("clave")
    sp.add_argument("--out", required=True, type=pathlib.Path, help="repo donde queda la rama")
    sp.add_argument("--anclas", required=True, type=pathlib.Path, help="clon de OpenCodice/historico")
    sp.add_argument("--transcripcion", required=True, type=pathlib.Path, help="clon de la transcripción declarada")
    sp.add_argument("--cronologia", required=True, type=pathlib.Path,
                    help="cronologia/<clave>.json de congreso-mexicano")
    sp.add_argument("--decretos", default=RAIZ / "capturas" / "_decretos", type=pathlib.Path,
                    help="donde se guardan los PDF de los decretos")
    sp.add_argument("--json", type=pathlib.Path)

    sp = sub.add_parser("federales", help="la línea del tiempo de las leyes federales, de lo archivado y lo extraído")
    sp.add_argument("--historico", type=pathlib.Path, help="clon del repo de versiones archivadas")
    sp.add_argument("--extraccion", type=pathlib.Path, help="clon de leyes-federales")
    sp.add_argument("--out", type=pathlib.Path, help="repo donde quedan los tags")
    sp.add_argument("--json", type=pathlib.Path)
    sp.add_argument("--actualizar", type=pathlib.Path, metavar="CLON",
                    help="en vez de armar, pone al día los tags de ese clon de leyes-federales con su main")
    sp.add_argument("--publicar", action="store_true", help="con --actualizar: sube los tags que cambiaron")
    sp.add_argument("--comprobar", type=pathlib.Path, metavar="CLON",
                    help="en vez de armar, comprueba los tags de ese clon de leyes-federales contra su main")
    sp = sub.add_parser("lecturas", help="lee por reconocimiento óptico los decretos escaneados (solo en macOS)")
    sp.add_argument("clave")
    sp.add_argument("--cronologia", required=True, type=pathlib.Path)
    sp.add_argument("--decretos", default=RAIZ / "capturas" / "_decretos", type=pathlib.Path)

    sp = sub.add_parser("siguiente", help="agrega a la línea del tiempo las reformas nuevas de la extracción")
    sp.add_argument("--repo", required=True, type=pathlib.Path,
                    help="clon del repo de datos, con la línea a la vista")
    sp.add_argument("--linea", default="origin/main")
    sp.add_argument("--extraccion", default="origin/extraccion")
    sp.add_argument("--cronologia", type=pathlib.Path, help="cronologia/cpeum.json de congreso-mexicano")
    sp.add_argument("--decretos", default=RAIZ / "capturas" / "_decretos", type=pathlib.Path)
    sp.add_argument("--comprobar", nargs=2, metavar=("BASE", "CABEZA"),
                    help="en vez de agregar, comprueba que esos commits son los que da la extracción")
    sp.add_argument("--etiquetar", action="store_true",
                    help="en vez de agregar, pone el tag de su decreto a cada reforma de la línea")

    args = p.parse_args(argv)
    if args.orden == "siguiente":
        if args.etiquetar:
            print(" ".join(siguiente.etiquetar(args.repo, args.linea)))
            return 0
        cronologia = json.loads(args.cronologia.read_text(encoding="utf-8"))
        if args.comprobar:
            errores = siguiente.comprobar(args.repo, *args.comprobar, args.extraccion, cronologia, args.decretos,
                                          RAIZ / "_trabajo" / "comprobar")
            print("\n".join(errores) or "los commits son los que da la extracción")
            return 1 if errores else 0
        hechos, motivo = siguiente.publicar(args.repo, args.linea, args.extraccion, cronologia, args.decretos)
        print(f"commits={hechos}")
        if motivo:
            print(f"aplazada={motivo}")
        return 0
    if args.orden == "federales":
        from . import federal
        if args.comprobar:
            fallas = federal.comprobar(args.comprobar)
            print("\n".join(fallas) or "todas las versiones cuadran con main")
            return 1 if fallas else 0
        if args.actualizar:
            informe = federal.actualizar(args.actualizar)
            if args.publicar and not informe["fallas"]:
                federal.publicar(args.actualizar, informe["cambios"])
            return 1 if informe["fallas"] else 0
        informe = federal.construir(args.historico, args.extraccion, args.out)
        if args.json:
            args.json.write_text(json.dumps(informe, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return 1 if informe["fallas"] else 0
    if args.orden == "lecturas":
        cronologia = json.loads(args.cronologia.read_text(encoding="utf-8"))
        for decreto in cronologia["decretos"]:
            for publicacion in decreto["publicaciones"]:
                formatos = {a["formato"]: a["url"] for a in publicacion["archivos"]}
                if "pdf" not in formatos and "imagen" in formatos:
                    archivo, _ = decretos.bajar(formatos["imagen"], args.decretos)
                    texto = ocr.leer(archivo, RAIZ / "lecturas" / args.clave)
                    print(f"{archivo.name}: {len(texto)} caracteres")
        return 0
    if args.orden == "linea":
        linea = configuracion()["lineas"][args.clave]
        juicios = RAIZ / "verificaciones" / f"{linea['rama']}.json"
        informe = reconstruccion.construir(
            linea["transcripcion"], args.transcripcion, args.anclas, f"origin/{linea['anclas']}",
            json.loads(args.cronologia.read_text(encoding="utf-8")), args.out, linea["rama"], args.decretos,
            RAIZ / "lecturas" / args.clave, json.loads(juicios.read_text(encoding="utf-8")) if juicios.exists() else [],
            estructura=RAIZ / linea["estructura"] if linea.get("estructura") else None)
        if args.json:
            args.json.write_text(json.dumps(informe, ensure_ascii=False, indent=1) + "\n")
        print(reconstruccion.resumen(informe))
        return 1 if any(p["sin_causa"] for p in informe["pasos"]) else 0
    if args.orden == "commoncrawl":
        capturas.listar(".*", args.capturas / "_cdx.txt")
        en_wayback = {l.split()[-1] for l in (args.capturas / "_cdx.txt").read_text().splitlines() if l.strip()}
        print(f"{commoncrawl.sondear(args.capturas / '_cc', en_wayback)} registros de Common Crawl")
        return 0
    if args.orden == "almacen":
        r = almacen.copiar(args.capturas, args.minutos)
        print(json.dumps(r, ensure_ascii=False))
        print(f"pendiente={'true' if r['faltan'] else 'false'}")
        return 0
    if args.orden == "faltantes":
        print(tanda.medir_faltantes(args.out, args.claves or None))
        return 0
    if args.orden == "tanda":
        quedan = tanda.correr(args.lote, args.claves.split() or None,
                              args.capturas, args.out, args.extractores, args.publicar, args.desde_cero)
        print(f"pendiente={'true' if quedan else 'false'}")
        return 0
    if args.orden == "declarar":
        leyes, con_numero = declarar.declarar(args.registro, args.capturas / "_indices")
        print(f"{leyes} leyes federales declaradas; {con_numero} con el número de su PDF antiguo")
        return 0
    doc = documento(args.clave)

    if args.orden == "capturas":
        filas = capturas.descargar(doc["clave"], doc["archivos"], args.capturas / doc["clave"],
                                   movil=doc.get("movil"))
        con = capturas.versiones(doc["clave"])
        print(f"{doc['clave']}: {len(filas)} capturas, {len(con)} versiones"
              f" ({min(con, default='—')} a {max(con, default='—')}),"
              f" {sum(1 for f in filas if f['version'].startswith('ilegible'))} ilegibles")
        return 0

    if args.orden == "cadena":
        filas = cadena.construir(
            doc, args.capturas / doc["clave"], args.out,
            args.extractores / EXTRACTOR[doc["extractor"]],
            RAIZ / "_trabajo" / doc["clave"], desde_cero=args.desde_cero)
        if args.informe:
            args.informe.write_text(json.dumps(filas, ensure_ascii=False, indent=1) + "\n")
        fuera = [f for f in filas if f["estado"] != "ok"]
        print(f"{doc['clave']}: {len(filas) - len(fuera)} versiones nuevas, {len(fuera)} fuera")
        return 0

    pasos = coherencia.medir(args.out, doc["clave"], reedicion.lector(
        doc["clave"], args.capturas,
        args.extractores / EXTRACTOR["federal"] if doc["extractor"] == "federal" else None))
    if args.json:
        args.json.write_text(json.dumps(pasos, ensure_ascii=False, indent=1) + "\n")
    print(coherencia.informe(pasos))
    return 1 if any(p["sin_explicar"] for p in pasos) else 0


if __name__ == "__main__":
    sys.exit(main())
