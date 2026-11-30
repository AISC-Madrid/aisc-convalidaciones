"""Export del piloto con bases de datos y embeddings inventados."""

import sqlite3
from contextlib import closing

import pytest

from src.embeddings.generar_embeddings import generar_embeddings_corpus
from src.export.exportar import GRADO, UNIVERSIDAD, exportar
from src.export.resultados_bd import leer


@pytest.fixture
def datos(tmp_path):
    uc3m = tmp_path / "uc3m.sqlite"
    with closing(sqlite3.connect(uc3m)) as c, c:
        c.executescript(
            """
            CREATE TABLE subjects (codigo, nombre, curso_academico, idioma, tipo, creditos, url);
            CREATE TABLE subject_plans (codigo, plan, estudio, curso_academico);
            CREATE TABLE dest_subjects (id INTEGER PRIMARY KEY, universidad, codigo, nombre, ects);
            CREATE TABLE old_to_new (old_code, new_code, method);

            INSERT INTO subjects VALUES
                ('U1', 'Physics', '2026/2027', 'EN', 'FB', 6, 'en/U1'),
                ('U1', 'Física', '2026/2027', 'ES', 'FB', 6, 'es/U1'),
                ('U2', 'Thesis', '2026/2027', 'EN', 'Bachelor Thesis', 12, NULL);
            -- U1 está en los dos planes: debe salir una sola vez.
            INSERT INTO subject_plans VALUES
                ('U1', '522', '257', '2026/2027'), ('U1', '419', '257', '2026/2027'),
                ('U2', '522', '257', '2026/2027');
            INSERT INTO dest_subjects VALUES
                (1, 'GATECH', 'D1', 'Physics I', 6), (2, 'GATECH', 'D2', 'Physics II', 6),
                (3, 'GATECH', 'SIN', 'No credits', NULL);
            INSERT INTO old_to_new VALUES ('V1', 'U1', 'exact'), ('U2', 'U2', 'code');
            """
        )

    historico = tmp_path / "historico.sqlite"
    with closing(sqlite3.connect(historico)) as c, c:
        c.execute(
            "CREATE TABLE historical_matches (id INTEGER PRIMARY KEY, curso_academico, pais, "
            "universidad, grado, uc3m_codigo, uc3m_nombre, ects, curso, tipo, destino_codigo, "
            "destino_nombre, grupo, dest_subject_id, link_method)"
        )
        filas = [
            # id, uc3m, destino, grupo, dest_subject_id, link_method
            (1, "V1", "D1", None, 1, "code"),  # precedente con código antiguo
            (2, "U2", "D2", 7, 2, "code"),  # grupo roto: la otra fila no tiene créditos
            (3, "U2", "SIN", 7, 3, "code"),
        ]
        c.executemany(
            "INSERT INTO historical_matches VALUES (?, '2025-2026', 'EEUU', 'GATECH', ?, ?, "
            "'Nombre', 6, NULL, NULL, ?, 'Destino', ?, ?, ?)",
            [(i, GRADO, uc, dest, grupo, id_, metodo) for i, uc, dest, grupo, id_, metodo in filas],
        )

    corpus_por_nombre = (("uc3m", ["U1", "U2"]), ("gatech", ["D1", "D2", "SIN"]))
    for semilla, (nombre, codigos) in enumerate(corpus_por_nombre):
        corpus = tmp_path / f"corpus_{nombre}.jsonl"
        corpus.write_text(
            "".join(f'{{"codigo": "{c}", "nombre": "{c}", "texto": "{c}"}}\n' for c in codigos),
            encoding="utf-8",
        )
        generar_embeddings_corpus(
            corpus,
            tmp_path / f"embeddings_{nombre}.npy",
            tmp_path / f"embeddings_{nombre}.json",
            simular=True,
            semilla=semilla,  # distinta en cada lado; si no, salen vectores idénticos
        )

    return {
        "uc3m": uc3m,
        "historico": historico,
        "embeddings": tmp_path,
        "salida": tmp_path / "resultados.sqlite",
    }


def test_exporta_a_la_bd(datos):
    # Umbral 1: ninguna sugerencia con vectores aleatorios, solo el precedente.
    resultados, descartadas = exportar(1.0, permitir_simulados=True, **datos)

    with closing(sqlite3.connect(datos["salida"])) as conexion:
        assert leer(conexion, GRADO, UNIVERSIDAD) == resultados
    (precedente,) = resultados.resultados
    assert precedente.etiqueta == "PRECEDENTE_APROBADO"
    assert (precedente.origen.codigo, precedente.destino.codigo) == ("U1", "D1")
    assert (precedente.origen.nombre, precedente.origen.url) == ("Física", "es/U1")
    assert [fila.id for fila in descartadas] == [2, 3]


def test_sugerencias_sin_asignaturas_sin_creditos(datos):
    resultados, _ = exportar(0.0, permitir_simulados=True, **datos)

    assert "SIN" not in {m.destino.codigo for m in resultados.resultados}
    tipos = {m.origen.codigo: m.origen.tipo for m in resultados.resultados}
    assert tipos["U2"] is None


def test_no_publica_embeddings_simulados(datos):
    with pytest.raises(ValueError, match="simulados"):
        exportar(0.7, **datos)
    assert not datos["salida"].exists()


def test_falta_una_bd(datos):
    datos["historico"].unlink()
    with pytest.raises(FileNotFoundError, match="historico"):
        exportar(0.7, permitir_simulados=True, **datos)
    assert not datos["historico"].exists()
