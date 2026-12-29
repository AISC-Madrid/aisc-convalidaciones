"""Pipeline completo con scrapers y datos sintéticos aislados en tmp_path."""

import sqlite3
from pathlib import Path

from src.embeddings import generar_corpus_destino, generar_corpus_uc3m, generar_embeddings
from src.export.exportar import GRADO, UNIVERSIDAD, exportar
from src.export.resultados_bd import leer
from src.loaders.historical_xls import save_historical
from src.loaders.link_catalog import ejecutar as enlazar_historico
from src.models.historical import HistoricalMatch
from src.reconciliation.old_to_new import (
    cargar_codigos_historico,
    cargar_estudios,
    cargar_plan_vigente,
    guardar_reconciliacion,
    indice_vigente,
    nivel_2,
    reconciliar,
)
from src.scrapers import destination
from src.scrapers.uc3m import cargar_curso
from src.scrapers.uc3m_client import AsignaturaPlan, Plan


class ClienteUC3MSintetico:
    def listar_planes(self, solo_grados_activos: bool = True) -> list[Plan]:
        return [
            Plan(522, "Plan de prueba", 257, True, True),
            Plan(419, "Otro plan de prueba", 257, True, True),
        ]

    def listar_asignaturas(self, plan: int, ano: int) -> list[AsignaturaPlan]:
        asignaturas = [
            AsignaturaPlan(10001, "Anatomía", "Human Anatomy", 522, 257),
            AsignaturaPlan(10002, "Fisiología", "Physiology", 522, 257),
        ]
        if plan == 419:
            return [asignaturas[0]]
        return asignaturas

    def descargar_ficha(self, est: int, plan: int, asig: int, anio: int, idioma: str) -> bytes:
        nombres = {
            10001: ("Anatomía", "Human Anatomy"),
            10002: ("Fisiología", "Physiology"),
        }
        nombre = nombres[asig][idioma == "EN"]
        if idioma == "EN":
            cabecera = "<strong>Type:</strong> Basic core <strong>ECTS credits:</strong> 6"
            objetivos = "Study the structure and function of the human body."
            titulos = ("Objectives", "Description of contents")
        else:
            cabecera = "<strong>Tipo:</strong> Formación básica <strong>Créditos:</strong> 6"
            objetivos = "Estudio de la estructura y función del cuerpo humano."
            titulos = ("Objetivos", "Descripción de contenidos")
        html = f"""
        <html><body>
          <div class="asignatura">({asig})</div>
          <div class="asignatura">{nombre}</div>
          {cabecera}
          <div class="panel apartado"><div class="panel-heading">{titulos[0]}</div>
            <div class="panel-body"><div class="tarea">{objetivos}</div></div>
          </div>
          <div class="panel apartado"><div class="panel-heading">{titulos[1]}</div>
            <div class="panel-body"><div class="tarea">Contenido sintético.</div></div>
          </div>
        </body></html>
        """
        return html.encode("utf-8")


def test_pipeline_completo_en_datos_temporales(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    datos = tmp_path / "data" / "processed"
    datos.mkdir(parents=True)
    uc3m = datos / "uc3m.sqlite"
    historico = datos / "historico.sqlite"
    monkeypatch.setattr(
        destination,
        "CONFIG_DIR",
        Path(__file__).resolve().parents[1] / "config" / "scrapers",
    )

    cargar_curso(
        2026,
        ClienteUC3MSintetico(),
        uc3m,
        planes=(522, 419),
        idiomas=("ES", "EN"),
    )

    configuracion = destination.cargar_config

    def config_un_departamento(universidad: str) -> dict:
        config = configuracion(universidad)
        config["departments"] = ["BMED"]
        return config

    catalogo_html = """
    <html><body>
      <div class="courseblock">
        <p class="courseblocktitle"><strong>TEST 1000. Human Anatomy. 3 Credit Hours.</strong></p>
        <p class="courseblockdesc">An introduction to human anatomy.</p>
      </div>
      <div class="courseblock">
        <p class="courseblocktitle">
          <strong>TEST 2000. Human Physiology. 3 Credit Hours.</strong>
        </p>
        <p class="courseblockdesc">An introduction to human physiology.</p>
      </div>
    </body></html>
    """
    monkeypatch.setattr(destination, "cargar_config", config_un_departamento)
    monkeypatch.setattr(
        destination,
        "descargar_departamento",
        lambda _prefijo, _config: catalogo_html,
    )
    assert destination.ejecutar("gatech", uc3m) == []

    registro = HistoricalMatch(
        curso_academico="2025-2026",
        pais="EEUU",
        universidad="Georgia Institute of Technology",
        grado=GRADO,
        uc3m_codigo="10001",
        uc3m_nombre="Anatomía",
        ects=6,
        destino_codigo="TEST 1000",
        destino_nombre="Human Anatomy",
    )
    save_historical([registro], historico)
    enlaces = enlazar_historico(
        historico,
        uc3m,
        tmp_path / "enlace_pendiente.md",
        uni="gatech",
    )
    assert len(enlaces) == 1

    actuales = cargar_plan_vigente(uc3m)
    reconciliaciones = reconciliar(
        cargar_codigos_historico(historico),
        indice_vigente(actuales, cargar_estudios(uc3m, "2026/2027")),
        nivel_2,
    )
    guardar_reconciliacion(reconciliaciones, uc3m)

    corpus_uc3m = datos / "corpus_uc3m.jsonl"
    corpus_destino = datos / "corpus_gatech.jsonl"
    generar_corpus_uc3m.generar_corpus(uc3m, corpus_uc3m)
    generar_corpus_destino.generar_corpus(uc3m, corpus_destino)
    generar_embeddings.main(
        ["--simular", "--salida", str(datos / "embeddings"), "--semilla", "123"]
    )

    salida = datos / "resultados.sqlite"
    resultados, descartadas = exportar(
        1.0,
        uc3m=uc3m,
        historico=historico,
        embeddings=datos / "embeddings" / "simulados",
        salida=salida,
        permitir_simulados=True,
    )

    assert descartadas == []
    assert [(m.etiqueta, m.origen.codigo, m.destino.codigo) for m in resultados.resultados] == [
        ("PRECEDENTE_APROBADO", "10001", "TEST 1000")
    ]
    with sqlite3.connect(salida) as conexion:
        assert leer(conexion, GRADO, UNIVERSIDAD) == resultados
        assert conexion.execute("SELECT COUNT(*) FROM combinaciones").fetchone() == (1,)
        assert conexion.execute("SELECT COUNT(*) FROM resultados").fetchone() == (1,)
