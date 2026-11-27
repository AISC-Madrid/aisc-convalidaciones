def recall_at_k(posiciones: list[int | None], k: int) -> float:
    if k < 1:
        raise ValueError("k debe ser al menos 1")
    if any(posicion is not None and posicion < 0 for posicion in posiciones):
        raise ValueError("Las posiciones no pueden ser negativas")
    if not posiciones:
        return 0.0

    aciertos = sum(
        posicion is not None and posicion < k
        for posicion in posiciones
    )
    return aciertos / len(posiciones)


def mrr(posiciones: list[int | None]) -> float:
    if any(posicion is not None and posicion < 0 for posicion in posiciones):
        raise ValueError("Las posiciones no pueden ser negativas")
    if not posiciones:
        return 0.0

    reciprocal_ranks = sum(
        1 / (posicion + 1)
        for posicion in posiciones
        if posicion is not None
    )
    return reciprocal_ranks / len(posiciones)


def calcular_posiciones(
    esperados: list[list[str] | set[str]],
    rankings: list[list[str]],
) -> list[int | None]:
    if len(esperados) != len(rankings):
        raise ValueError("esperados y rankings deben tener la misma longitud")

    posiciones = []
    for codigos_esperados, ranking in zip(esperados, rankings, strict=True):
        esperados_normalizados = {codigo.strip().upper() for codigo in codigos_esperados}
        posicion = next(
            (
                indice
                for indice, codigo in enumerate(ranking)
                if codigo.strip().upper() in esperados_normalizados
            ),
            None,
        )
        posiciones.append(posicion)

    return posiciones


def evaluar_rankings(
    esperados: list[list[str] | set[str]],
    rankings: list[list[str]],
) -> dict[str, int | float | bool]:
    posiciones = calcular_posiciones(esperados, rankings)
    n_muestras = len(posiciones)
    return {
        "n_muestras": n_muestras,
        "recall_at_1": recall_at_k(posiciones, 1),
        "recall_at_5": recall_at_k(posiciones, 5),
        "mrr": mrr(posiciones),
        "orientativo": n_muestras < 30,
    }
