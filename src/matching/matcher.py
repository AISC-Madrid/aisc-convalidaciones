"""Generación de sugerencias y precedentes para una combinación grado × universidad."""

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from src.embeddings.generar_embeddings import cargar_embeddings
from src.embeddings.index import buscar_top_k
from src.models import HistoricalMatch, Match, Resultados, Subject
from src.models.match import ects_dispares

UMBRAL_PROVISIONAL = 0.7
TOP_K = 3
MODELO_EMBEDDINGS = "multilingual-e5-small"


@dataclass(frozen=True)
class Precedente:
    """Fila histórica con sus códigos vigentes ya reconciliados y enlazados."""

    historico: HistoricalMatch
    codigo_origen: str
    codigo_destino: str


def _indices_por_codigo(metadatos: dict[str, object], catalogo: str) -> dict[str, int]:
    asignaturas = metadatos.get("asignaturas")
    if not isinstance(asignaturas, list):
        raise ValueError(f"Faltan asignaturas en los metadatos de {catalogo}.")

    indices: dict[str, int] = {}
    for posicion, asignatura in enumerate(asignaturas):
        if not isinstance(asignatura, dict) or not isinstance(
            asignatura.get("codigo"), str
        ):
            raise ValueError(f"Metadatos de asignaturas inválidos en {catalogo}.")
        codigo = asignatura["codigo"]
        if codigo in indices:
            raise ValueError(
                f"El código {codigo!r} está duplicado en los embeddings de {catalogo}."
            )
        indices[codigo] = posicion
    return indices


def _catalogo_por_codigo(
    asignaturas: Sequence[Subject],
    indices_embeddings: dict[str, int],
    catalogo: str,
) -> dict[str, Subject]:
    por_codigo: dict[str, Subject] = {}
    for asignatura in asignaturas:
        if asignatura.codigo in por_codigo:
            raise ValueError(f"El código {asignatura.codigo!r} está duplicado en {catalogo}.")
        if asignatura.codigo not in indices_embeddings:
            raise ValueError(f"No hay embedding para {catalogo} {asignatura.codigo!r}.")
        por_codigo[asignatura.codigo] = asignatura
    return por_codigo


def _avisos_por_grupo(
    precedentes: Sequence[Precedente],
    origenes_por_codigo: dict[str, Subject],
    destinos_por_codigo: dict[str, Subject],
) -> dict[int, bool]:
    origenes: dict[int, dict[str, float]] = defaultdict(dict)
    destinos: dict[int, dict[str, float]] = defaultdict(dict)
    for precedente in precedentes:
        grupo = precedente.historico.grupo
        if grupo is None:
            continue
        origenes[grupo][precedente.codigo_origen] = origenes_por_codigo[
            precedente.codigo_origen
        ].ects
        destinos[grupo][precedente.codigo_destino] = destinos_por_codigo[
            precedente.codigo_destino
        ].ects

    avisos = {}
    for grupo, codigos_origen in origenes.items():
        codigos_destino = destinos[grupo]
        total_origen = sum(codigos_origen.values())
        total_destino = sum(codigos_destino.values())
        avisos[grupo] = ects_dispares(total_origen, total_destino)
    return avisos


def _limitar_score(score: float) -> float:
    return min(1.0, max(0.0, score))


def generar_resultados(
    grado: str,
    universidad: str,
    origenes: Sequence[Subject],
    destinos: Sequence[Subject],
    precedentes: Sequence[Precedente] = (),
    *,
    ruta_embeddings_uc3m: str | Path,
    ruta_metadatos_uc3m: str | Path,
    ruta_embeddings_destino: str | Path,
    ruta_metadatos_destino: str | Path,
    umbral: float = UMBRAL_PROVISIONAL,
    modelo: str = MODELO_EMBEDDINGS,
    generado: date | None = None,
) -> Resultados:
    """Crea los resultados publicados a partir de catálogos y embeddings ya generados.

    Los precedentes deben traer los códigos vigentes resueltos mediante la reconciliación
    UC3M y el enlace con el catálogo de destino. Las rutas de vectores y metadatos se pasan
    por separado para poder usar cualquier catálogo ya generado. Los catálogos deben incluir
    solo asignaturas representables por `Subject` y cada código debe estar en sus embeddings.
    """
    vectores_uc3m, metadatos_uc3m = cargar_embeddings(
        ruta_embeddings_uc3m, ruta_metadatos_uc3m
    )
    vectores_destino, metadatos_destino = cargar_embeddings(
        ruta_embeddings_destino, ruta_metadatos_destino
    )
    indices_uc3m = _indices_por_codigo(metadatos_uc3m, "UC3M")
    indices_destino = _indices_por_codigo(metadatos_destino, "destino")
    origenes_por_codigo = _catalogo_por_codigo(origenes, indices_uc3m, "UC3M")
    destinos_por_codigo = _catalogo_por_codigo(destinos, indices_destino, "destino")

    precedentes_unicos: list[Precedente] = []
    identidades_precedentes: set[tuple[str, str, int | None]] = set()
    pares_precedentes: set[tuple[str, str]] = set()
    for precedente in precedentes:
        par = (precedente.codigo_origen, precedente.codigo_destino)
        if precedente.codigo_origen not in origenes_por_codigo:
            raise ValueError(f"El precedente no tiene origen en el catálogo: {par[0]!r}.")
        if precedente.codigo_destino not in destinos_por_codigo:
            raise ValueError(f"El precedente no tiene destino en el catálogo: {par[1]!r}.")
        identidad = (*par, precedente.historico.grupo)
        if identidad not in identidades_precedentes:
            identidades_precedentes.add(identidad)
            pares_precedentes.add(par)
            precedentes_unicos.append(precedente)

    miembros_por_grupo = Counter(
        precedente.historico.grupo
        for precedente in precedentes_unicos
        if precedente.historico.grupo is not None
    )
    avisos_grupo = _avisos_por_grupo(
        precedentes_unicos, origenes_por_codigo, destinos_por_codigo
    )

    codigos_destino = list(destinos_por_codigo)
    posiciones_destino = [indices_destino[codigo] for codigo in codigos_destino]
    matriz_destinos = vectores_destino[posiciones_destino]
    posicion_por_codigo = {codigo: indice for indice, codigo in enumerate(codigos_destino)}
    precedentes_por_origen: dict[str, list[Precedente]] = defaultdict(list)
    for precedente in precedentes_unicos:
        precedentes_por_origen[precedente.codigo_origen].append(precedente)

    resultados: list[Match] = []
    for codigo_origen, origen in origenes_por_codigo.items():
        vector_origen = vectores_uc3m[indices_uc3m[codigo_origen]]
        posiciones, puntuaciones = buscar_top_k(
            vector_origen, matriz_destinos, k=max(TOP_K, len(codigos_destino))
        )
        scores_por_posicion = {
            int(posicion): float(puntuacion)
            for posicion, puntuacion in zip(posiciones, puntuaciones, strict=True)
        }

        for precedente in precedentes_por_origen[codigo_origen]:
            grupo_historico = precedente.historico.grupo
            grupo = (
                grupo_historico
                if grupo_historico is not None and miembros_por_grupo[grupo_historico] > 1
                else None
            )
            posicion = posicion_por_codigo[precedente.codigo_destino]
            score = scores_por_posicion[posicion]
            aviso_ects = (
                avisos_grupo[grupo_historico]
                if grupo is not None
                else ects_dispares(origen.ects, destinos_por_codigo[precedente.codigo_destino].ects)
            )
            resultados.append(
                Match(
                    origen=origen,
                    destino=destinos_por_codigo[precedente.codigo_destino],
                    score=_limitar_score(score),
                    etiqueta="PRECEDENTE_APROBADO",
                    aviso_ects=aviso_ects,
                    grupo=grupo,
                )
            )

        sugerencias = 0
        for posicion_np in posiciones:
            posicion = int(posicion_np)
            score = scores_por_posicion[posicion]
            if score < umbral:
                continue
            destino = destinos_por_codigo[codigos_destino[posicion]]
            if (codigo_origen, destino.codigo) in pares_precedentes:
                continue
            resultados.append(
                Match(
                    origen=origen,
                    destino=destino,
                    score=_limitar_score(score),
                    etiqueta="SUGERENCIA_IA",
                    aviso_ects=ects_dispares(origen.ects, destino.ects),
                )
            )

            sugerencias += 1
            if sugerencias == TOP_K:
                break

    return Resultados(
        grado=grado,
        universidad=universidad,
        generado=date.today() if generado is None else generado,
        modelo=modelo,
        umbral=umbral,
        resultados=resultados,
    )
