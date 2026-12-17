import json
from datetime import date
from math import sqrt

import numpy as np
import pytest

from src.matching.matcher import Precedente, generar_resultados
from src.models import HistoricalMatch, Subject


@pytest.fixture
def archivos_embeddings(tmp_path):
    def guardar(nombre, codigos, vectores):
        ruta_vectores = tmp_path / f"embeddings_{nombre}.npy"
        ruta_metadatos = tmp_path / f"embeddings_{nombre}.json"
        np.save(ruta_vectores, np.asarray(vectores, dtype=np.float32), allow_pickle=False)
        ruta_metadatos.write_text(
            json.dumps(
                {
                    "dimension": 384,
                    "simulado": True,
                    "asignaturas": [
                        {"codigo": codigo, "nombre": codigo} for codigo in codigos
                    ],
                }
            ),
            encoding="utf-8",
        )
        return ruta_vectores, ruta_metadatos

    origen = np.zeros(384, dtype=np.float32)
    origen[0] = 1.0
    codigos_destino = [f"D{indice:02}" for indice in range(12)]
    puntuaciones = [0.99 - indice * 0.02 for indice in range(9)] + [0.69, 0.6, 0.2]
    vectores_destino = []
    for puntuacion in puntuaciones:
        vector = np.zeros(384, dtype=np.float32)
        vector[:2] = [puntuacion, sqrt(1 - puntuacion**2)]
        vectores_destino.append(vector)

    return {
        "uc3m": guardar("uc3m", ["U1", "U2"], [origen, origen]),
        "destino": guardar("gatech", codigos_destino, vectores_destino),
    }


@pytest.fixture
def catalogos():
    origenes = [Subject(codigo="U1", nombre="Asignatura UC3M", ects=6)]
    destinos = [
        Subject(
            codigo=f"D{indice:02}",
            nombre=f"Asignatura destino {indice}",
            ects=6,
        )
        for indice in range(12)
    ]
    return origenes, destinos


def _historico(codigo_destino, *, ects=6, grupo=None):
    return HistoricalMatch(
        curso_academico="2025-2026",
        pais="ESTADOS UNIDOS",
        universidad="GEORGIA INSTITUTE OF TECHNOLOGY",
        grado="GRADO DE PRUEBA",
        uc3m_codigo="CODIGO_ANTIGUO",
        uc3m_nombre="Asignatura UC3M",
        ects=ects,
        destino_codigo=codigo_destino,
        destino_nombre=f"Asignatura {codigo_destino}",
        grupo=grupo,
    )


def _generar(archivos_embeddings, catalogos, precedentes=(), **cambios):
    origenes, destinos = catalogos
    return generar_resultados(
        grado="Grado de prueba",
        universidad="Georgia Tech",
        origenes=origenes,
        destinos=destinos,
        precedentes=precedentes,
        ruta_embeddings_uc3m=archivos_embeddings["uc3m"][0],
        ruta_metadatos_uc3m=archivos_embeddings["uc3m"][1],
        ruta_embeddings_destino=archivos_embeddings["destino"][0],
        ruta_metadatos_destino=archivos_embeddings["destino"][1],
        generado=date(2026, 1, 2),
        **cambios,
    )


def test_conserva_precedente_fuera_del_top3_y_bajo_umbral(
    archivos_embeddings, catalogos
):
    precedente = Precedente(
        historico=_historico("D11"),
        codigo_origen="U1",
        codigo_destino="D11",
    )

    resultado = _generar(archivos_embeddings, catalogos, [precedente])

    sugerencias = [fila for fila in resultado.resultados if fila.etiqueta == "SUGERENCIA_IA"]
    assert [fila.destino.codigo for fila in sugerencias] == ["D00", "D01", "D02"]
    aprobado = next(fila for fila in resultado.resultados if fila.etiqueta == "PRECEDENTE_APROBADO")
    assert aprobado.destino.codigo == "D11"
    assert aprobado.score == pytest.approx(0.2)


def test_limita_las_sugerencias_a_tres_por_asignatura(archivos_embeddings, catalogos):
    origenes, destinos = catalogos
    segundo_origen = Subject(codigo="U2", nombre="Segunda asignatura UC3M", ects=6)

    resultado = _generar(archivos_embeddings, ([*origenes, segundo_origen], destinos), umbral=0)

    assert [(fila.origen.codigo, fila.destino.codigo) for fila in resultado.resultados] == [
        (origen, destino)
        for origen in ("U1", "U2")
        for destino in ("D00", "D01", "D02")
    ]


def test_catalogo_con_menos_de_tres_asignaturas(archivos_embeddings, catalogos):
    origenes, destinos = catalogos

    resultado = _generar(archivos_embeddings, (origenes, destinos[:2]))

    assert [fila.destino.codigo for fila in resultado.resultados] == ["D00", "D01"]


def test_precedente_en_top3_no_ocupa_una_plaza_de_sugerencia(archivos_embeddings, catalogos):
    precedente = Precedente(
        historico=_historico("D00"),
        codigo_origen="U1",
        codigo_destino="D00",
    )

    resultado = _generar(archivos_embeddings, catalogos, [precedente])

    par = [
        fila for fila in resultado.resultados
        if (fila.origen.codigo, fila.destino.codigo) == ("U1", "D00")
    ]
    assert len(par) == 1
    assert par[0].etiqueta == "PRECEDENTE_APROBADO"
    sugerencias = [fila for fila in resultado.resultados if fila.etiqueta == "SUGERENCIA_IA"]
    assert [fila.destino.codigo for fila in sugerencias] == ["D01", "D02", "D03"]


def test_umbral_es_configurable_y_se_aplica_como_minimo(archivos_embeddings, catalogos):
    resultado = _generar(archivos_embeddings, catalogos, umbral=0.99)

    assert resultado.umbral == 0.99
    assert [fila.destino.codigo for fila in resultado.resultados] == ["D00"]
    assert resultado.resultados[0].score == pytest.approx(0.99)


def test_sugerencia_avisa_si_diferencia_ects_supera_el_25_por_ciento(
    archivos_embeddings, catalogos
):
    origenes, destinos = catalogos
    destinos[0] = destinos[0].model_copy(update={"ects": 8})

    resultado = _generar(
        archivos_embeddings,
        (origenes, destinos),
        umbral=0.99,
    )

    sugerencia = next(fila for fila in resultado.resultados if fila.etiqueta == "SUGERENCIA_IA")
    assert sugerencia.destino.codigo == "D00"
    assert sugerencia.aviso_ects


@pytest.mark.parametrize(
    ("ects_destino", "aviso_esperado"),
    [(7.5, False), (8, True)],
)
def test_precedente_avisa_solo_si_diferencia_ects_supera_el_25_por_ciento(
    archivos_embeddings, catalogos, ects_destino, aviso_esperado
):
    precedente = Precedente(
        historico=_historico("D00"),
        codigo_origen="U1",
        codigo_destino="D00",
    )
    origenes, destinos = catalogos
    destinos[0] = destinos[0].model_copy(update={"ects": ects_destino})

    resultado = _generar(
        archivos_embeddings,
        (origenes, destinos),
        [precedente],
    )

    aprobado = next(fila for fila in resultado.resultados if fila.etiqueta == "PRECEDENTE_APROBADO")
    assert aprobado.aviso_ects is aviso_esperado


def test_grupo_nm_compara_totales_de_ects_y_conserva_el_grupo(
    archivos_embeddings, catalogos
):
    origenes, destinos = catalogos
    destinos[0] = destinos[0].model_copy(update={"ects": 2.4})
    destinos[1] = destinos[1].model_copy(update={"ects": 3.6})
    precedentes = [
        Precedente(_historico("D00", grupo=7), "U1", "D00"),
        Precedente(_historico("D01", grupo=7), "U1", "D01"),
    ]

    resultado = _generar(archivos_embeddings, (origenes, destinos), precedentes)

    filas = [fila for fila in resultado.resultados if fila.etiqueta == "PRECEDENTE_APROBADO"]
    assert len(filas) == 2
    assert {fila.grupo for fila in filas} == {7}
    assert not any(fila.aviso_ects for fila in filas)


def test_grupo_nm_de_varias_uc3m_a_un_destino_compara_totales(
    archivos_embeddings, catalogos
):
    _, destinos = catalogos
    origenes = [
        Subject(codigo="U1", nombre="Asignatura UC3M 1", ects=4),
        Subject(codigo="U2", nombre="Asignatura UC3M 2", ects=2),
    ]
    precedentes = [
        Precedente(_historico("D00", ects=4, grupo=8), "U1", "D00"),
        Precedente(_historico("D00", ects=2, grupo=8), "U2", "D00"),
    ]

    resultado = _generar(archivos_embeddings, (origenes, destinos[:1]), precedentes)

    filas = [fila for fila in resultado.resultados if fila.etiqueta == "PRECEDENTE_APROBADO"]
    assert len(filas) == 2
    assert {fila.grupo for fila in filas} == {8}
    assert not any(fila.aviso_ects for fila in filas)


def test_conserva_un_par_compartido_entre_grupos_historicos(
    archivos_embeddings, catalogos
):
    origenes, destinos = catalogos
    destinos = [
        destinos[0].model_copy(update={"ects": 3}),
        destinos[1].model_copy(update={"ects": 3}),
        destinos[2].model_copy(update={"ects": 3}),
    ]
    precedentes = [
        Precedente(_historico("D00", grupo=7), "U1", "D00"),
        Precedente(_historico("D01", grupo=7), "U1", "D01"),
        Precedente(_historico("D00", grupo=8), "U1", "D00"),
        Precedente(_historico("D02", grupo=8), "U1", "D02"),
    ]

    resultado = _generar(archivos_embeddings, (origenes, destinos), precedentes)

    compartidos = [
        fila for fila in resultado.resultados
        if fila.etiqueta == "PRECEDENTE_APROBADO" and fila.destino.codigo == "D00"
    ]
    assert [fila.grupo for fila in compartidos] == [7, 8]


def test_precedentes_historicos_duplicados_se_emiten_una_sola_vez(
    archivos_embeddings, catalogos
):
    precedente = Precedente(
        historico=_historico("D00"),
        codigo_origen="U1",
        codigo_destino="D00",
    )

    resultado = _generar(archivos_embeddings, catalogos, [precedente, precedente])

    aprobados = [fila for fila in resultado.resultados if fila.etiqueta == "PRECEDENTE_APROBADO"]
    assert len(aprobados) == 1


def test_rechaza_asignatura_del_catalogo_sin_embedding(archivos_embeddings, catalogos):
    origenes, destinos = catalogos
    destinos[0] = destinos[0].model_copy(update={"codigo": "NO-EMBEDDING"})

    with pytest.raises(ValueError, match="No hay embedding para destino"):
        _generar(archivos_embeddings, (origenes, destinos))
