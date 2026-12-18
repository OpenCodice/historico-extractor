from historico import transitorios as t


def _renglon(texto, y, corto=False, sangria=0.0, tramo=(0, 0)):
    return {"texto": texto, "y": y, "corto": corto, "sangria": sangria, "tramo": tramo}


def test_un_parrafo_termina_en_el_renglon_que_no_llega_al_margen():
    lineas = [_renglon("Primero. El presente Decreto entrará en vigor el día", 10, sangria=14),
              _renglon("siguiente al de su publicación.", 21, corto=True),
              _renglon("Segundo. Se derogan las disposiciones que se opongan", 32, sangria=14),
              _renglon("a este Decreto.", 43, corto=True)]
    assert t.parrafos(lineas) == [
        "Primero. El presente Decreto entrará en vigor el día siguiente al de su publicación.",
        "Segundo. Se derogan las disposiciones que se opongan a este Decreto."]


def test_un_espacio_mayor_que_el_interlineado_separa_parrafos():
    lineas = [_renglon("a) El primer inciso, que llena su renglón hasta el margen", 10),
              _renglon("y sigue en este otro renglón, también completo, sin punto", 21),
              _renglon("y en este.", 32),
              _renglon("b) El segundo inciso, tras un espacio mayor que los demás", 48)]
    assert len(t.parrafos(lineas)) == 2


def test_al_cambiar_de_pagina_decide_la_sangria():
    sigue = [_renglon("El párrafo llena su último renglón de la página y continúa", 700, tramo=(0, 0)),
             _renglon("en la página siguiente.", 60, corto=True, tramo=(1, 0))]
    abre = [_renglon("El párrafo llena su último renglón de la página y ahí acaba.", 700, tramo=(0, 0)),
            _renglon("Tercero. Otro transitorio.", 60, corto=True, sangria=14, tramo=(1, 0))]
    assert len(t.parrafos(sigue)) == 1
    assert len(t.parrafos(abre)) == 2


def test_el_rotulo_de_cada_transitorio():
    assert t._ordinal("Primero.- El presente Decreto")[0] == "primero"
    assert t._ordinal("ÚNICO. El presente Decreto")[0] == "único"
    assert t._ordinal("Artículo Décimo Segundo.- Las legislaturas")[0] == "décimo segundo"
    assert t._ordinal("Decimoprimero. Los recursos")[0] == "décimo primero"
    assert t._ordinal("Décimo. El Congreso")[0] == "décimo"
    assert t._ordinal("Segundo párrafo del artículo 4o. que se reforma") is None
    rotulo, fin = t._ordinal("Tercero. Lo dispuesto")
    assert "Tercero. Lo dispuesto"[fin:] == "Lo dispuesto"
