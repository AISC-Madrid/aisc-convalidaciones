"""Pruebas del flujo 6A con catálogos pequeños de prueba."""

import csv
import json
import random
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from src.embeddings.generar_embeddings import DIMENSION

NOTEBOOK = Path(__file__).resolve().parents[1] / "notebooks" / "04_calibration.ipynb"


def ejecutar(celda, variables):
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    codigo = next(c for c in notebook["cells"] if c["id"] == celda)
    exec("".join(codigo["source"]), variables)


def test_calibracion_cobertura_y_revision(tmp_path):
    def catalogo(nombre, codigos):
        vectores = np.zeros((len(codigos), DIMENSION), dtype=np.float32)
        vectores[:, 0] = 1
        if nombre == "gatech":
            vectores[0, :2] = [0, 1]
        np.save(tmp_path / f"embeddings_{nombre}.npy", vectores)
        meta = {
            "simulado": False,
            "dimension": DIMENSION,
            "asignaturas": [{"codigo": c, "nombre": c} for c in codigos],
        }
        ruta = tmp_path / f"embeddings_{nombre}.json"
        ruta.write_text(json.dumps(meta), encoding="utf-8")
        return ruta, meta

    ruta, meta = catalogo("uc3m", ["A", "B"])
    catalogo("gatech", ["X", "Y"])
    train = SimpleNamespace(new_code="A", catalogo_codigo="X")
    ausente = SimpleNamespace(new_code="C", catalogo_codigo="X")
    entorno = dict(
        datos=tmp_path,
        revision=tmp_path,
        pares_train=[train],
        pares_holdout=[ausente],
        pares=[train, ausente],
        transversales=set(),
        random=random,
    )
    ejecutar("vectores", entorno)
    assert entorno["holdout_cubierto"] == []
    ejecutar("umbral", entorno)
    assert entorno["umbral"] == 0
    ejecutar("sugerencias", entorno)
    hoja = entorno["hoja"]
    with hoja.open(encoding="utf-8-sig", newline="") as f:
        filas = list(csv.DictReader(f))
    assert {(f["codigo_uc3m"], f["codigo_gatech"]) for f in filas} == {("A", "Y"), ("B", "Y")}
    filas[0]["revision"] = "razonable"
    with hoja.open("w", encoding="utf-8-sig", newline="") as f:
        escritor = csv.DictWriter(f, filas[0])
        escritor.writeheader()
        escritor.writerows(filas)
    ejecutar("sugerencias", entorno)
    assert entorno["revisadas"][0]["revision"] == "razonable"
    ejecutar("resumen", entorno)
    meta["simulado"] = True
    ruta.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(ValueError, match="embeddings reales"):
        ejecutar("vectores", entorno)
