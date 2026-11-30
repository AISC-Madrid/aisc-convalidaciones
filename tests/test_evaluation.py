import pytest

from src.matching.evaluation import (
    calcular_posiciones,
    evaluar_rankings,
    mrr,
    recall_at_k,
)


def test_recall_at_k_cuenta_posiciones_dentro_del_limite():
    assert recall_at_k([0, 2, 3], 3) == pytest.approx(2 / 3)


def test_recall_at_k_cuenta_fallos_y_none_en_el_total():
    assert recall_at_k([None, 4, 1], 2) == pytest.approx(1 / 3)


def test_recall_at_k_con_lista_vacia():
    assert recall_at_k([], 1) == 0.0


@pytest.mark.parametrize("k", [0, -1])
def test_recall_at_k_rechaza_k_menor_que_uno(k):
    with pytest.raises(ValueError):
        recall_at_k([0], k)


def test_recall_at_k_rechaza_posiciones_negativas():
    with pytest.raises(ValueError):
        recall_at_k([0, -1], 1)


@pytest.mark.parametrize(
    ("posiciones", "esperado"),
    [
        ([0], 1.0),
        ([1], 0.5),
        ([0, 1], 0.75),
        ([None], 0.0),
        ([0, None], 0.5),
        ([], 0.0),
    ],
)
def test_mrr(posiciones, esperado):
    assert mrr(posiciones) == pytest.approx(esperado)


def test_mrr_rechaza_posiciones_negativas():
    with pytest.raises(ValueError):
        mrr([0, -1])


def test_calcular_posiciones_acierto_en_primera_posicion():
    assert calcular_posiciones([["A"]], [["A", "B"]]) == [0]


def test_calcular_posiciones_acierto_en_posicion_tres():
    assert calcular_posiciones([["A"]], [["B", "C", "D", "A"]]) == [3]


def test_calcular_posiciones_codigo_fuera_del_top_cinco():
    assert calcular_posiciones([["A"]], [["B", "C", "D", "E", "F", "A"]]) == [5]


def test_calcular_posiciones_elige_la_equivalencia_mejor_posicionada():
    assert calcular_posiciones([["A", "B"]], [["C", "B", "A"]]) == [1]


def test_calcular_posiciones_normaliza_mayusculas_y_espacios():
    assert calcular_posiciones([[" cs101 "]], [["CS 101", "  cs101"]]) == [1]


def test_calcular_posiciones_sin_codigo_valido_devuelve_none():
    assert calcular_posiciones([["A"]], [["B", "C"]]) == [None]


def test_calcular_posiciones_con_listas_vacias():
    assert calcular_posiciones([], []) == []


def test_calcular_posiciones_rechaza_longitudes_distintas():
    with pytest.raises(ValueError):
        calcular_posiciones([["A"]], [])


def test_evaluar_rankings_devuelve_metricas_y_marca_resultado_orientativo():
    resultados = evaluar_rankings(
        [["A"], ["B"], ["C"]],
        [["A"], ["X", "B"], ["X", "X", "X", "C"]],
    )

    assert resultados == {
        "n_muestras": 3,
        "recall_at_1": pytest.approx(1 / 3),
        "recall_at_5": 1.0,
        "mrr": pytest.approx(7 / 12),
        "orientativo": True,
    }


def test_evaluar_rankings_sin_consultas_devuelve_metricas_cero():
    assert evaluar_rankings([], []) == {
        "n_muestras": 0,
        "recall_at_1": 0.0,
        "recall_at_5": 0.0,
        "mrr": 0.0,
        "orientativo": True,
    }


@pytest.mark.parametrize(("n_muestras", "orientativo"), [(29, True), (30, False)])
def test_evaluar_rankings_umbral_orientativo(n_muestras, orientativo):
    resultados = evaluar_rankings([["A"]] * n_muestras, [["A"]] * n_muestras)

    assert resultados["n_muestras"] == n_muestras
    assert resultados["orientativo"] is orientativo
