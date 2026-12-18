from historico import ocr


def renglon(t, x, y, w=0.44):
    return {"t": t, "x": x, "y": y, "w": w, "h": 0.01, "c": 1.0}


def test_una_pagina_a_dos_columnas_se_lee_columna_por_columna_y_un_titulo_ancho_abre_otra_banda():
    pagina = [renglon("DIARIO OFICIAL", 0.2, 0.01, 0.6)]
    for i in range(10):
        pagina += [renglon(f"izquierda {i}", 0.04, 0.05 + i * 0.01), renglon(f"derecha {i}", 0.52, 0.051 + i * 0.01)]
    pagina.append(renglon("PODER EJECUTIVO", 0.2, 0.2, 0.6))
    for i in range(10):
        pagina += [renglon(f"abajo izquierda {i}", 0.04, 0.25 + i * 0.01), renglon(f"abajo derecha {i}", 0.52, 0.251 + i * 0.01)]
    lineas = ocr.ordenar(pagina).splitlines()
    assert lineas[:3] == ["DIARIO OFICIAL", "izquierda 0", "izquierda 1"]
    assert lineas[10:12] == ["izquierda 9", "derecha 0"]
    assert lineas[21:23] == ["PODER EJECUTIVO", "abajo izquierda 0"]
    assert lineas[-1] == "abajo derecha 9"


def test_un_parrafo_se_parece_a_su_lectura_optica_aunque_fallen_letras_sueltas():
    lectura = ocr.Lectura("Por el Estado de Colima: rúbrica.\nARTICULO 73.— Fracción XXVII.— Para estable-\n"
                          "cer, organizar y sostener en toda la repaolica escue-\nlas rurales, elementales, superiores\n"
                          "y demis institutos concernientes a la cultura general")
    parecido, tramo = lectura.parecido("Para establecer, organizar y sostener en toda la República escuelas rurales,"
                                       " elementales, superiores y demás institutos concernientes a la cultura general")
    assert 0.93 < parecido < 1 and tramo.startswith("paraestablecer")
    assert lectura.parecido("El Congreso tiene facultad para admitir nuevos Estados a la Unión Federal")[0] < 0.5
