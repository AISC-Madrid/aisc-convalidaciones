"""``make refresh`` sobre datos sintéticos, sin red y en un directorio temporal."""

import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest

from src import refresco
from src.export.exportar import GRADO, UNIVERSIDAD
from src.export.resultados_bd import leer
from src.loaders.historical_xls import save_historical
from src.models.historical import HistoricalMatch
from src.scrapers import destination
from src.scrapers.uc3m import create_database
from tests.test_e2e import ClienteUC3MSintetico

RAIZ = Path(__file__).resolve().parents[1]
CATALOGO = """
<div class="courseblock">
  <p class="courseblocktitle"><strong>TEST 1000. Human Anatomy. 3 Credit Hours.</strong></p>
  <p class="courseblockdesc">An introduction to human anatomy.</p>
</div>
"""


@pytest.fixture
def piloto(tmp_path, monkeypatch):
    """Directorio de trabajo con las dos bases mínimas y el destino sin red."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(destination, "CONFIG_DIR", RAIZ / "config" / "scrapers")
    monkeypatch.setattr(destination, "descargar_departamento", lambda _prefijo, _cfg: CATALOGO)
    create_database(refresco.UC3M)
    registro = HistoricalMatch(
        curso_academico="2025-2026",
        pais="EEUU",
        universidad=UNIVERSIDAD,
        grado=GRADO,
        uc3m_codigo="10001",
        uc3m_nombre="Anatomía",
        ects=6,
        destino_codigo="TEST 1000",
        destino_nombre="Human Anatomy",
    )
    save_historical([registro], refresco.HISTORICO)
    return tmp_path


def test_refresca_de_principio_a_fin_y_se_puede_repetir(piloto):
    for _ in range(2):
        resultados, salida = refresco.refrescar(
            1.0, cliente=ClienteUC3MSintetico(), simular=True
        )
        assert [(m.etiqueta, m.origen.codigo, m.destino.codigo) for m in resultados.resultados] == [
            ("PRECEDENTE_APROBADO", "10001", "TEST 1000")
        ]

    with sqlite3.connect(salida) as conexion:
        assert leer(conexion, GRADO, UNIVERSIDAD) == resultados
        assert conexion.execute("SELECT COUNT(*) FROM resultados").fetchone() == (1,)
    # Lo simulado no toca los resultados reales.
    assert salida.parent.name == "simulados"
    assert not (piloto / "data/processed/resultados.sqlite").exists()


def test_no_exporta_si_falla_una_ficha(piloto):
    class ClienteConError(ClienteUC3MSintetico):
        def descargar_ficha(self, *args):
            raise ConnectionError("sin red")

    with pytest.raises(RuntimeError, match="UC3M incompleta"):
        refresco.refrescar(1.0, cliente=ClienteConError(), simular=True)
    assert not list(piloto.rglob("resultados.sqlite"))


def test_no_exporta_si_falta_un_departamento(piloto, monkeypatch):
    monkeypatch.setattr(destination, "ejecutar", lambda _uni, _bd: ["BMED"])
    with pytest.raises(RuntimeError, match="BMED"):
        refresco.refrescar(1.0, cliente=ClienteUC3MSintetico(), simular=True)
    assert not list(piloto.rglob("resultados.sqlite"))


def test_sin_bases_avisa_antes_de_descargar(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(FileNotFoundError, match="src.sync.datos descargar"):
        refresco.refrescar(1.0, cliente=ClienteUC3MSintetico(), simular=True)


@pytest.mark.skipif(shutil.which("make") is None, reason="make no está instalado")
def test_make_refresh_llama_al_modulo():
    orden = ["make", "-n", "refresh", "UMBRAL=0.9"]
    salida = subprocess.run(orden, cwd=RAIZ, capture_output=True, text=True, check=True).stdout
    assert "-m src.refresco --umbral 0.9" in salida
