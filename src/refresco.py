"""Actualiza los datos del piloto y recalcula los resultados, de principio a fin.

Encadena los pasos que ya existen: scraping de la UC3M y del destino, histórico,
reconciliación, enlace, corpus, embeddings y export. Se para antes de exportar si alguna
descarga falla, para no publicar un catálogo incompleto.

Uso, desde la raíz del repo (``make refresh`` hace lo mismo):
    python -m src.refresco --umbral 0.8699
"""

import argparse
import importlib.util
from collections.abc import Sequence
from pathlib import Path

from src.embeddings import generar_corpus_destino, generar_corpus_uc3m
from src.embeddings.generar_corpus_uc3m import PLANES_PILOTO
from src.embeddings.generar_embeddings import DIRECTORIO_DATOS, generar_embeddings_catalogos
from src.export.exportar import exportar
from src.loaders import historical_xls, link_catalog
from src.models import Resultados
from src.reconciliation import old_to_new
from src.scrapers import destination
from src.scrapers.uc3m import ANIO_ACTUAL, cargar_curso
from src.scrapers.uc3m_client import ClienteUC3M

UC3M = DIRECTORIO_DATOS / "uc3m.sqlite"
HISTORICO = DIRECTORIO_DATOS / "historico.sqlite"


def _comprobar_requisitos(simular: bool) -> None:
    """Falla al principio, y no después de una hora de descargas."""
    for ruta in (UC3M, HISTORICO):
        if not ruta.is_file():
            raise FileNotFoundError(f"Falta {ruta}: python -m src.sync.datos descargar")
    if not simular and importlib.util.find_spec("sentence_transformers") is None:
        raise RuntimeError('Faltan los embeddings: python -m pip install -e ".[embeddings]"')


def _scrapear(cliente) -> None:
    planes = [int(plan) for plan in PLANES_PILOTO]
    stats = cargar_curso(ANIO_ACTUAL, cliente, UC3M, planes=planes)
    if stats["planes"] < len(planes) or stats["errores"]:
        raise RuntimeError(f"Descarga de la UC3M incompleta, no se exporta: {stats}")
    fallidos = destination.ejecutar("gatech", UC3M)
    if fallidos:
        raise RuntimeError(f"Faltan departamentos de destino, no se exporta: {fallidos}")


def refrescar(umbral: float, *, cliente=None, simular: bool = False) -> tuple[Resultados, Path]:
    """Ejecuta todos los pasos y devuelve los resultados y el SQLite donde quedan.

    Con ``simular`` los vectores son aleatorios y todo va a ``data/processed/simulados/``,
    para no pisar los resultados reales.
    """
    _comprobar_requisitos(simular)

    print("1/5 Scraping de la UC3M y de Georgia Tech")
    _scrapear(cliente or ClienteUC3M())

    print("2/5 Histórico")
    if any(historical_xls.RAW_DIR.glob("*.xls")):
        historical_xls.load_historical(database_path=HISTORICO)
    else:
        print(f"Sin Excel en {historical_xls.RAW_DIR}: se usa {HISTORICO} como está")

    print("3/5 Reconciliación y enlace")
    print(old_to_new.resumen(old_to_new.ejecutar(HISTORICO, UC3M)))
    print(link_catalog.resumen(link_catalog.ejecutar(HISTORICO, UC3M)))

    print("4/5 Corpus y embeddings")
    generar_corpus_uc3m.generar_corpus(UC3M)
    generar_corpus_destino.generar_corpus(UC3M)
    generar_embeddings_catalogos(simular=simular)

    print("5/5 Matching y export")
    datos = DIRECTORIO_DATOS / "simulados" if simular else DIRECTORIO_DATOS
    salida = datos / "resultados.sqlite"
    resultados, descartadas = exportar(
        umbral,
        uc3m=UC3M,
        historico=HISTORICO,
        embeddings=datos,
        salida=salida,
        permitir_simulados=simular,
    )
    precedentes = sum(m.etiqueta == "PRECEDENTE_APROBADO" for m in resultados.resultados)
    print(
        f"{salida}: {precedentes} precedentes, "
        f"{len(resultados.resultados) - precedentes} sugerencias, umbral {umbral}, "
        f"{len(descartadas)} filas del histórico descartadas"
    )
    return resultados, salida


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--umbral", type=float, required=True, help="El calibrado en 6A.")
    parser.add_argument(
        "--simular",
        action="store_true",
        help="Vectores aleatorios, solo para probar el flujo: los resultados no valen.",
    )
    args = parser.parse_args(argv)
    refrescar(args.umbral, simular=args.simular)
    if not args.simular:
        print("Para publicarlos: python -m src.sync.volcar_mysql exportar --solo-resultados")


if __name__ == "__main__":
    main()
