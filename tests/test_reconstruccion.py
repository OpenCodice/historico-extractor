import pytest
from historico import decretos, reconstruccion as r


def test_los_parrafos_de_la_transcripcion_se_parten_por_renglon_en_blanco_o_inciso():
    rst = ("**Artículo 73**\n\nEl Congreso tiene\nfacultad:\n\n"
           "I. Para admitir\n   nuevos Estados.\n\n"
           "   1. Sobre comercio;\n   2. Sobre el\n      aprovechamiento;\n")
    assert r.cuerpo_de_rst(rst) == ["El Congreso tiene facultad:", "I. Para admitir nuevos Estados.",
                                    "1. Sobre comercio;", "2. Sobre el aprovechamiento;"]


def test_un_articulo_extraido_se_lee_sin_sus_notas():
    md = "# Artículo 82.\n\nPara ser Presidente se requiere:\n\n_Párrafo reformado DOF 07-10-2026_\n\nI. Ser ciudadano.\n"
    assert r.parrafos_de_md(md) == ("# Artículo 82.", ["Para ser Presidente se requiere:", "I. Ser ciudadano."])
    assert r.fechas_de_notas(md) == {"2026-10-07"}


def test_alinear_empareja_lo_parecido_y_deja_solo_lo_que_no_tiene_par():
    suyos = ("Uno igual.", "La calidad de mexicanos se adquiere por nacimiento.", "Derogada.")
    oficiales = ("Uno igual.", "La nacionalidad mexicana se adquiere por nacimiento.", "Un párrafo que faltaba entero.")
    pares, solos, nuevos = r.alinear(suyos, oficiales)
    assert pares == {0: (0,), 1: (1,)} and solos == {2} and nuevos == {2}


def test_un_parrafo_que_el_oficial_parte_en_dos_cuenta_como_par():
    pares, solos, nuevos = r.alinear(("Primera parte. Segunda parte.",), ("Primera parte.", "Segunda parte."))
    assert pares == {0: (0, 1)} and not solos and not nuevos


def _paso(fecha, textos):
    return {"fecha": fecha, "toca": set(textos), "texto": {k: "\n\n".join(v) for k, v in textos.items()}}


def _articulo(pasos, anclas):
    anclas = [{"fecha": f, "texto": {"001": "# Artículo 1o.\n\n" + "\n\n".join(ps)}} for f, ps in anclas]
    fechas, cubre, ancla_de = r.planear(pasos, anclas)
    articulo = r.Articulo("001", pasos, anclas, fechas, cubre)
    return [[p for p in articulo.texto(i, ancla_de[i])[1]] for i in range(len(pasos))]


def test_la_redaccion_oficial_vale_desde_que_nacio_el_parrafo_y_lo_reemplazado_queda_transcrito():
    pasos = [_paso("1917-02-05", {"001": ["Todo individuo gozara de garantias.", "Queda prohibida la esclavitud vieja."]}),
             _paso("1950-01-01", {"001": ["Todo individuo gozara de garantias.", "Está prohibida la esclavitud."]}),
             _paso("2006-04-07", {})]
    oficial = ["Todo individuo gozará de garantías.", "Está prohibida la esclavitud."]
    en_1917, en_1950, en_2006 = _articulo(pasos, [("2006-04-07", oficial)])
    assert en_1917 == [("Todo individuo gozará de garantías.", None), ("Queda prohibida la esclavitud vieja.", 0)]
    assert en_1950 == en_2006 == [(p, None) for p in oficial]


def test_una_reforma_que_la_transcripcion_omitio_no_se_adelanta():
    pasos = [_paso("1917-02-05", {"001": ["La calidad de mexicanos se adquiere por nacimiento o naturalización."]}),
             _paso("1997-03-20", {}), _paso("2006-04-07", {})]
    oficial = ["La nacionalidad mexicana se adquiere por nacimiento o naturalización.",
               "_Párrafo reformado DOF 20-03-1997_"]
    en_1917, en_1997, _ = _articulo(pasos, [("2006-04-07", oficial)])
    assert en_1917 == [("La calidad de mexicanos se adquiere por nacimiento o naturalización.", 0)]
    assert en_1997 == [("La nacionalidad mexicana se adquiere por nacimiento o naturalización.", None)]


def test_entre_dos_anclas_un_articulo_al_que_no_le_paso_nada_lleva_la_lectura_mas_reciente():
    pasos = [_paso("2006-04-07", {"001": ["El periodo dura seis años."]}), _paso("2007-01-01", {}),
             _paso("2008-06-18", {})]
    estados = _articulo(pasos, [("2006-04-07", ["El periodo dura seis años."]),
                                ("2008-06-18", ["El período dura seis años."])])
    assert estados == [[("El período dura seis años.", None)]] * 3


def test_un_parrafo_esta_en_su_decreto_sin_la_marca_del_inciso_o_partido_por_el_membrete():
    decreto = decretos.letras("Art. 1o.- En los Estados Unidos Mexicanos todo individuo gozará de las garantías "
                              "150 DIARIO OFICIAL que otorga esta Constitución, las cuales no podrán restringirse. "
                              "(a) Sobre comercio exterior.")
    assert decretos.trae("a. Sobre comercio exterior.", decreto)
    assert decretos.trae("En los Estados Unidos Mexicanos todo individuo gozará de las garantías que otorga esta "
                         "Constitución, las cuales no podrán restringirse.", decreto)
    assert not decretos.trae("En los Estados Unidos Mexicanos toda persona gozará de los derechos humanos.", decreto)
    assert not decretos.trae("a. Sobre comercio.", "")


def test_el_indice_pone_cada_division_antes_de_su_primer_articulo():
    rst = ("Título Primero\n--------------\n\nCapítulo I. De las Garantías Individuales\n~~~~~~~~~~~~\n\n"
           ".. include:: 001.rst\n\n.. include:: 002.rst\n\nCapítulo II. De los Mexicanos\n~~~~~~~~~~~~\n\n"
           ".. include:: 030.rst\n\nArtículos transitorios\n----------------------\n\n.. include:: T000.rst\n")
    estructura = r.estructura_de_rst(rst)
    assert estructura == [("001", "## Título Primero"), ("001", "### Capítulo I. De las Garantías Individuales"),
                          ("030", "### Capítulo II. De los Mexicanos")]
    assert r.indice(estructura, {"001": "# Artículo 1o.", "002": "# Artículo 2o.", "030": "# Artículo 30"}) == (
        "# Constitución Política de los Estados Unidos Mexicanos\n\n## Título Primero\n\n"
        "### Capítulo I. De las Garantías Individuales\n\n- [Artículo 1o.](articulos/001.md)\n"
        "- [Artículo 2o.](articulos/002.md)\n\n### Capítulo II. De los Mexicanos\n\n- [Artículo 30](articulos/030.md)\n")


def test_una_publicacion_que_la_transcripcion_no_trae_entra_en_su_fecha_con_el_texto_declarado():
    pasos = [{"fecha": f, "arbol": {}, "indice": None, "estructura": [], "toca": set(), "texto": {}}
             for f in ("1929-09-06", "1931-12-19")]
    r.complementar(pasos, [{"fecha": "1931-02-07", "titulo": "Artículos 43 y 45",
                            "articulos": {"045": ["Los Estados conservan sus límites."]}}])
    assert [p["fecha"] for p in pasos] == ["1929-09-06", "1931-02-07", "1931-12-19"]
    assert pasos[1]["toca"] == {"045"} and pasos[1]["propia"]
    assert r.cuerpo_de_rst(pasos[1]["texto"]["045"]) == ["Los Estados conservan sus límites."]


def _publicacion(fecha, textos, titulo="Artículo 1"):
    return {"fecha": fecha, "titulo": titulo, "arbol": {}, "indice": None, "estructura": [], "toca": set(textos),
            "texto": {k: "\n\n".join(v) for k, v in textos.items()}}


def _estados(pasos, clave="001"):
    return [(p["fecha"], r.cuerpo_de_rst(p["texto"][clave])) for p in pasos if clave in p["toca"]]


def test_una_aclaracion_transcrita_antes_del_decreto_siguiente_queda_en_su_fecha():
    pasos = [_publicacion("1951-02-19", {"001": ["I. Uno.", "II. Dos podrá."]}),
             _publicacion("1975-03-17", {"001": ["I. Uno.", "II. Dos podrán."], "002": ["Enmendado."]}, "Fe de erratas"),
             _publicacion("1975-02-17", {"001": ["I. Uno reformado.", "II. Dos podrán."]})]
    r.ordenar(pasos)
    assert _estados(pasos) == [("1951-02-19", ["I. Uno.", "II. Dos podrá."]),
                               ("1975-02-17", ["I. Uno reformado.", "II. Dos podrá."]),
                               ("1975-03-17", ["I. Uno reformado.", "II. Dos podrán."])]
    assert pasos[2]["toca"] == {"001", "002"}


def test_dos_publicaciones_fuera_de_orden_que_cambian_el_mismo_parrafo_no_se_reordenan():
    pasos = [_publicacion("1951-02-19", {"001": ["I. Uno."]}),
             _publicacion("1975-03-17", {"001": ["I. Uno enmendado."]}, "Fe de erratas"),
             _publicacion("1975-02-17", {"001": ["I. Uno reformado."]})]
    with pytest.raises(ValueError, match="mismo párrafo"):
        r.ordenar(pasos)


def test_un_error_de_copia_se_corrige_desde_que_nacio_y_quien_lo_enmendaba_ya_no_toca_el_articulo():
    pasos = [_publicacion("1917-02-05", {"001": ["Otro podrá abstenerse."]}),
             _publicacion("1951-02-19", {"001": ["Pero podrá abstenerse."]}),
             _publicacion("1975-03-17", {"001": ["Pero podrán abstenerse."], "002": ["Enmendado."]}, "Fe de erratas")]
    r.corregir(pasos, [{"articulo": "001", "desde": "1951-02-19", "dice": "podrá abstenerse",
                        "debe_decir": "podrán abstenerse"}])
    assert _estados(pasos) == [("1917-02-05", ["Otro podrá abstenerse."]), ("1951-02-19", ["Pero podrán abstenerse."])]
    assert pasos[2]["toca"] == {"002"}
    with pytest.raises(ValueError, match="no dice"):
        r.corregir(pasos, [{"articulo": "001", "desde": "1951-02-19", "dice": "no está", "debe_decir": "x"}])


def test_una_errata_aplicada_dentro_del_decreto_vuelve_a_su_fecha():
    pasos = [_publicacion("1917-02-05", {"001": ["Dotados con aguas."]}),
             _publicacion("1934-01-10", {"001": ["Dotados con bosques, tierras y aguas."]}),
             _publicacion("1934-03-22", {"002": ["Otro."]}),
             _publicacion("1951-02-19", {"002": ["Otro, y más."]}),
             _publicacion("1951-03-14", {"003": ["Tercero."]}, "Fe de erratas")]
    r.separar_erratas(pasos, [
        {"fecha": "1934-03-03", "titulo": "Aclaración", "decreto": "1934-01-10", "articulo": "001",
         "cambios": [["con terrenos, tierras", "con bosques, tierras"]]},
        {"fecha": "1951-03-14", "titulo": "Fe de erratas", "decreto": "1951-02-19", "articulo": "002",
         "cambios": [["Otro y más", "Otro, y más"]]}])
    assert _estados(pasos) == [("1917-02-05", ["Dotados con aguas."]),
                               ("1934-01-10", ["Dotados con terrenos, tierras y aguas."]),
                               ("1934-03-03", ["Dotados con bosques, tierras y aguas."])]
    assert pasos[2]["propia"] and pasos[2]["titulo"] == "Aclaración"
    assert _estados(pasos, "002")[1:] == [("1951-02-19", ["Otro y más."]), ("1951-03-14", ["Otro, y más."])]
    assert pasos[5]["toca"] == {"002", "003"} and not pasos[5].get("propia")


def test_una_errata_no_se_separa_si_lo_enmendado_no_esta_una_sola_vez():
    pasos = [_publicacion("1934-01-10", {"001": ["Con bosques.", "Con bosques también."]})]
    with pytest.raises(ValueError, match="2 párrafos"):
        r.separar_erratas(pasos, [{"fecha": "1934-03-03", "titulo": "Aclaración", "decreto": "1934-01-10",
                                   "articulo": "001", "cambios": [["Con terrenos", "Con bosques"]]}])


def test_un_parrafo_aplicado_con_la_publicacion_siguiente_entra_en_la_suya():
    pasos = [_publicacion("1917-02-05", {"073": ["XXIV. Contaduría.", "XXV. Derogada.", "VI. Jueces."]}),
             _publicacion("1934-12-13", {"003": ["La educación."]}, "Artículos 3 y 73"),
             _publicacion("1934-12-15", {"073": ["XXIV. Contaduría.", "XXV. Para establecer escuelas.",
                                                 "VI. Los Jueces."]})]
    r.adelantar(pasos, [{"fecha": "1934-12-13", "aplicado": "1934-12-15", "articulo": "073", "parrafo": "XXV. "}])
    assert _estados(pasos, "073")[1:] == [
        ("1934-12-13", ["XXIV. Contaduría.", "XXV. Para establecer escuelas.", "VI. Jueces."]),
        ("1934-12-15", ["XXIV. Contaduría.", "XXV. Para establecer escuelas.", "VI. Los Jueces."])]


def test_una_nota_declarada_sin_efecto_no_cuenta_como_reforma_omitida():
    pasos = [_paso("1917-02-05", {"001": ["Uno."]}), _paso("1995-01-03", {}), _paso("2006-04-07", {})]
    anclas = [{"fecha": "2006-04-07", "texto": {"001": "# Artículo 1o.\n\nUno.\n\n_Fe de erratas DOF 03-01-1995_"}}]
    fechas, cubre, _ = r.planear(pasos, anclas)
    assert r.Articulo("001", pasos, anclas, fechas, cubre).omitidas == ["1995-01-03"]
    assert r.Articulo("001", pasos, anclas, fechas, cubre, frozenset({"1995-01-03"})).omitidas == []


def test_las_publicaciones_fuera_de_orden_no_se_planean():
    with pytest.raises(ValueError, match="orden de fecha"):
        r.planear([_paso("1975-03-17", {}), _paso("1975-02-17", {})], [])


def test_la_metadata_lleva_titulo_capitulo_y_fechas_de_cada_articulo():
    estructura = [("001", "## Título Primero"), ("001", "### Capítulo I. De las Garantías Individuales"),
                  ("039", "## Título Segundo"), ("039", "### Capítulo I. De la Soberanía Nacional"),
                  ("108", "## Título Cuarto. De las Responsabilidades de los Funcionarios Públicos")]
    m = r.metadata(estructura, {"001": "# Artículo 1o.", "039": "# Artículo 39.", "108": "# Artículo 108."},
                   {"1921-07-08": ["039"], "1934-01-10": ["001", "039"]}, "1934-01-10")
    por = {a["clave"]: a for a in m["articulos"]}
    assert (por["001"]["titulo"], por["001"]["capitulo"]) == ("Título Primero", "Capítulo I")
    assert (por["108"]["titulo"], por["108"]["capitulo"]) == ("Título Cuarto", "")
    assert por["039"]["reformas"] == ["1921-07-08", "1934-01-10"] and por["039"]["num_reformas"] == 2
    assert por["001"]["etiqueta"] == "Artículo 1o." and m["version"] == "1934-01-10"
