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
