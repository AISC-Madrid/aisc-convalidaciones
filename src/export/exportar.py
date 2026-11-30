"""Calcula los resultados del piloto y los guarda en la base de datos.

Junta el catálogo UC3M, el de Georgia Tech y los precedentes del histórico, llama al matcher
(``src.matching.matcher``) y guarda la combinación con ``resultados_bd``. Necesita
``uc3m.sqlite`` e ``historico.sqlite`` (enlazado y reconciliado) y los embeddings reales.

Uso, desde la raíz del repo:
    python -m src.export.exportar --umbral 0.7
    python -m src.sync.volcar_mysql exportar --solo-resultados
"""

import argparse
import sqlite3
from collections.abc import Sequence
from contextlib import closing
from pathlib import Path
from typing import get_args

from src.embeddings.generar_corpus_uc3m import CURSO_ACADEMICO, ESTUDIO_PILOTO, PLANES_PILOTO
from src.embeddings.generar_embeddings import DIRECTORIO_DATOS, cargar_embeddings
from src.export.resultados_bd import RUTA_RESULTADOS, guardar_en
from src.loaders.link_report import FilaEnlace, cargar_filas, es_enlazada, es_piloto
from src.matching.matcher import Precedente, generar_resultados
from src.models import HistoricalMatch, Resultados, Subject
from src.models.subject import Tipo

# Los mismos nombres que scripts/generar_ejemplo_200.py: así el export sustituye al ejemplo.
GRADO = "Grado en Ingeniería Biomédica"
UNIVERSIDAD = "Georgia Institute of Technology"


def _consultar(ruta: Path, consulta: str, parametros: Sequence = ()) -> list[sqlite3.Row]:
    uri = f"{ruta.resolve().as_uri()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conexion:
        conexion.row_factory = sqlite3.Row
        return conexion.execute(consulta, parametros).fetchall()


def cargar_origenes(uc3m: Path) -> list[Subject]:
    """Asignaturas del piloto: las mismas del corpus (fichas EN), con el nombre en español."""
    filas = _consultar(
        uc3m,
        f"""
        SELECT DISTINCT en.codigo,
            COALESCE(NULLIF(es.nombre, ''), en.nombre) AS nombre,
            en.creditos AS ects, en.tipo, COALESCE(es.url, en.url) AS url
        FROM subjects AS en
        JOIN subject_plans AS p
            ON p.codigo = en.codigo AND p.curso_academico = en.curso_academico
        LEFT JOIN subjects AS es
            ON es.codigo = en.codigo AND es.curso_academico = en.curso_academico
            AND es.idioma = 'ES'
        WHERE en.idioma = 'EN' AND en.curso_academico = ? AND p.estudio = ?
            AND p.plan IN ({", ".join("?" * len(PLANES_PILOTO))})
        ORDER BY en.codigo
        """,
        (CURSO_ACADEMICO, ESTUDIO_PILOTO, *PLANES_PILOTO),
    )
    return [
        # La UC3M usa más tipos que el contrato (TFG, complementarias...): van sin tipo.
        Subject(**{**fila, "tipo": fila["tipo"] if fila["tipo"] in get_args(Tipo) else None})
        for fila in filas
    ]


def cargar_destinos(uc3m: Path) -> list[Subject]:
    """Catálogo de Georgia Tech. Sin créditos no hay `Subject`: esas asignaturas se quedan fuera."""
    filas = _consultar(
        uc3m,
        "SELECT codigo, nombre, ects FROM dest_subjects "
        "WHERE universidad = 'GATECH' AND ects > 0 ORDER BY codigo",
    )
    return [Subject(**fila) for fila in filas]


def cargar_precedentes(
    historico: Path, uc3m: Path, origenes: Sequence[Subject], destinos: Sequence[Subject]
) -> tuple[list[Precedente], list[FilaEnlace]]:
    """Precedentes del piloto utilizables y filas del histórico que se descartan.

    Si a una convalidación n:m le falta alguna fila, se descarta entera: mostrar solo una
    parte daría por aprobado algo que no lo está.
    """
    codigos_origen = {s.codigo for s in origenes}
    codigos_destino = {s.codigo for s in destinos}
    filas = [fila for fila in cargar_filas(historico, uc3m) if es_piloto(fila)]
    validas = [
        fila
        for fila in filas
        if es_enlazada(fila)
        and fila.new_code in codigos_origen
        and fila.catalogo_codigo in codigos_destino
    ]
    ids = {fila.id for fila in validas}
    grupos_rotos = {f.grupo for f in filas if f.grupo is not None and f.id not in ids}
    validas = [fila for fila in validas if fila.grupo not in grupos_rotos]
    ids = {fila.id for fila in validas}

    historicos = {
        fila["id"]: HistoricalMatch.model_validate(dict(fila))
        for fila in _consultar(historico, "SELECT * FROM historical_matches")
        if fila["id"] in ids
    }
    precedentes = [
        Precedente(historicos[f.id], f.new_code, f.catalogo_codigo) for f in validas
    ]
    return precedentes, [fila for fila in filas if fila.id not in ids]


def exportar(
    umbral: float,
    *,
    uc3m: Path = DIRECTORIO_DATOS / "uc3m.sqlite",
    historico: Path = DIRECTORIO_DATOS / "historico.sqlite",
    embeddings: Path = DIRECTORIO_DATOS,
    salida: Path = RUTA_RESULTADOS,
    permitir_simulados: bool = False,
) -> tuple[Resultados, list[FilaEnlace]]:
    """Calcula la combinación del piloto, la guarda y devuelve también lo descartado."""
    for ruta in (uc3m, historico):
        # Sin esto, sqlite3 crearía un fichero vacío y el error llegaría después y confuso.
        if not ruta.is_file():
            raise FileNotFoundError(f"Falta {ruta}: python -m src.sync.datos descargar")
    rutas = {
        f"ruta_{parte}_{lado}": embeddings / f"embeddings_{fichero}.{extension}"
        for lado, fichero in (("uc3m", "uc3m"), ("destino", "gatech"))
        for parte, extension in (("embeddings", "npy"), ("metadatos", "json"))
    }
    if not permitir_simulados:
        for lado in ("uc3m", "destino"):
            _, metadatos = cargar_embeddings(
                rutas[f"ruta_embeddings_{lado}"], rutas[f"ruta_metadatos_{lado}"]
            )
            if metadatos.get("simulado"):
                raise ValueError("Los embeddings son simulados: no se publican como resultados.")

    origenes = cargar_origenes(uc3m)
    destinos = cargar_destinos(uc3m)
    precedentes, descartadas = cargar_precedentes(historico, uc3m, origenes, destinos)
    resultados = generar_resultados(
        GRADO, UNIVERSIDAD, origenes, destinos, precedentes, umbral=umbral, **rutas
    )
    guardar_en(salida, resultados)
    return resultados, descartadas


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--umbral", type=float, required=True, help="El calibrado en 6A.")
    parser.add_argument("--embeddings", type=Path, default=DIRECTORIO_DATOS)
    parser.add_argument("--salida", type=Path, default=RUTA_RESULTADOS)
    parser.add_argument(
        "--permitir-simulados",
        action="store_true",
        help="Solo para probar el flujo: los resultados no valen.",
    )
    args = parser.parse_args(argv)
    resultados, descartadas = exportar(
        args.umbral,
        embeddings=args.embeddings,
        salida=args.salida,
        permitir_simulados=args.permitir_simulados,
    )
    precedentes = sum(m.etiqueta == "PRECEDENTE_APROBADO" for m in resultados.resultados)
    print(
        f"{args.salida}: {len(resultados.resultados)} filas "
        f"({precedentes} precedentes, {len(resultados.resultados) - precedentes} sugerencias)"
    )
    ((sin_ects,),) = _consultar(
        DIRECTORIO_DATOS / "uc3m.sqlite",
        "SELECT COUNT(*) FROM dest_subjects "
        "WHERE universidad = 'GATECH' AND (ects IS NULL OR ects <= 0)",
    )
    print(f"Asignaturas de Georgia Tech excluidas por no tener ECTS: {sin_ects}")
    print(f"Filas del histórico del piloto descartadas: {len(descartadas)}")
    for fila in descartadas:
        print(
            f"  {fila.uc3m_codigo} {fila.uc3m_nombre} → "
            f"{fila.destino_codigo or '—'} {fila.destino_nombre} ({fila.link_method})"
        )


if __name__ == "__main__":
    main()
