"""Tests del cálculo de créditos y de la agrupación del PDF.

Vienen de tests/test_seleccion.py (la web antigua de src/ui), adaptados a web/pdf.py.
"""
import sys
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pdf  # noqa: E402


def fila(origen, ects_origen, destino, ects_destino, grupo=None):
    return {
        "origen": {"codigo": origen, "ects": ects_origen},
        "destino": {"codigo": destino, "ects": ects_destino},
        "grupo": grupo,
    }


def test_seleccion_vacia():
    assert pdf.calcular_ects([]) == (0, 0)


def test_una_equivalencia_individual():
    assert pdf.calcular_ects([fila("001", 6, "CS1301", 4.5)]) == (6, 4.5)


def test_no_duplica_creditos_de_origen():
    resultados = [fila("001", 6, "CS1301", 4.5), fila("001", 6, "CS1331", 4.5)]
    assert pdf.calcular_ects(resultados) == (6, 9)


def test_no_duplica_creditos_de_destino():
    resultados = [fila("001", 3, "CS1301", 6), fila("002", 3, "CS1301", 6)]
    assert pdf.calcular_ects(resultados) == (6, 6)


def test_grupo_nm_sin_duplicar_creditos():
    resultados = [
        fila("001", 3, "CS1301", 4.5),
        fila("001", 3, "CS1331", 4.5),
        fila("002", 6, "CS1301", 4.5),
        fila("002", 6, "CS1331", 4.5),
    ]
    assert pdf.calcular_ects(resultados) == (9, 9)


def test_propuestas_individuales_no_se_agrupan():
    a, b = fila("001", 6, "CS1", 6), fila("002", 6, "CS2", 6)
    assert pdf._propuestas_seleccionadas([a, b]) == [[a], [b]]


def test_grupo_es_una_sola_propuesta_aunque_sus_filas_no_vayan_seguidas():
    parte_a = fila("001", 3, "CS1", 6, grupo=1)
    individual = fila("002", 6, "CS2", 6)
    parte_b = fila("003", 3, "CS1", 6, grupo=1)
    assert pdf._propuestas_seleccionadas([parte_a, individual, parte_b]) == [
        [parte_a, parte_b],
        [individual],
    ]


def _completa(codigo, ects_origen, ects_destino, aviso, grupo=None):
    return {
        "origen": {"codigo": codigo, "nombre": f"Asignatura {codigo}", "ects": ects_origen},
        "destino": {"codigo": f"D{codigo}", "nombre": f"Course {codigo}", "ects": ects_destino},
        "score": 0.8,
        "etiqueta": "SUGERENCIA_IA",
        "aviso_ects": aviso,
        "grupo": grupo,
    }


def test_aviso_de_ects_dispares():
    assert pdf._aviso([_completa("1", 6, 3, True)]) == "ECTS dispares"
    assert pdf._aviso([_completa("1", 6, 6, False)]) == ""
    # En las n:m basta con que lo lleve el grupo.
    assert pdf._aviso([_completa("1", 3, 9, True, 1), _completa("2", 3, 9, True, 1)]) != ""


def test_el_pdf_muestra_el_aviso_de_ects():
    contenido = pdf.generar_pdf(
        {"nombre": "Ana", "grado": "G", "universidad": "U"},
        [_completa("1", 6, 3, True), _completa("2", 6, 6, False)],
    )
    texto = " ".join(p.extract_text() for p in PdfReader(BytesIO(contenido)).pages)
    assert "Aviso" in texto
    assert texto.count("ECTS dispares") == 1


def test_pdf_con_nombres_largos_y_caracteres_especiales():
    resultado = _completa("1", 6, 6, False)
    resultado["origen"]["nombre"] = (
        "Investigación & diseño <avanzado> "
        "de sistemas biomédicos para diagnóstico y tratamiento"
    )
    resultado["destino"]["nombre"] = (
        "Design & testing <advanced> "
        "of instrumentation and computational methods for biomedical engineering"
    )
    contenido = pdf.generar_pdf(
        {"nombre": "Ángela & <Fran>", "grado": "Ingeniería Biomédica", "universidad": "U"},
        [resultado],
    )

    pagina = PdfReader(BytesIO(contenido)).pages[0]
    texto = " ".join(pagina.extract_text().split())
    assert "Ángela & <Fran>" in texto
    for lado in ("origen", "destino"):
        asignatura = resultado[lado]
        assert f"{asignatura['nombre']} ({asignatura['codigo']})" in texto

    cabecera = next(operandos for operandos, op in pagina.get_contents().operations if op == b"re")
    x, _, ancho, _ = cabecera
    assert x + ancho <= float(pagina.mediabox.width) - 1.4 * pdf.cm


def test_pdf_divide_un_grupo_nm_mayor_que_una_pagina():
    resultados = [_completa(f"U{i:02}", 6, 3, True, grupo=7) for i in range(40)]
    for resultado in resultados:
        resultado["origen"]["nombre"] += " de ingeniería y diseño de sistemas" * 4
        resultado["etiqueta"] = "PRECEDENTE_APROBADO"

    contenido = pdf.generar_pdf({"nombre": "Ana", "grado": "G", "universidad": "U"}, resultados)
    paginas = [p.extract_text() for p in PdfReader(BytesIO(contenido)).pages]
    texto = " ".join(" ".join(paginas).split())

    assert len(paginas) > 1
    for resultado in resultados:
        for lado in ("origen", "destino"):
            assert texto.count(f"({resultado[lado]['codigo']})") == 1
    assert texto.count("Precedente aprobado") == 1
    assert texto.count("ECTS dispares") == 1
    assert "240 ECTS UC3M · 120 ECTS destino" in texto


def test_pdf_con_muchas_filas_repite_la_cabecera():
    resultados = [_completa(f"{i:03}", 6, 6, False) for i in range(200)]
    contenido = pdf.generar_pdf({"nombre": "Ana", "grado": "G", "universidad": "U"}, resultados)
    paginas = [p.extract_text() for p in PdfReader(BytesIO(contenido)).pages]

    paginas_con_filas = [texto for texto in paginas if "Sugerencia IA" in texto]
    assert len(paginas_con_filas) > 1
    assert all("Asignaturas UC3M" in texto for texto in paginas_con_filas)
    texto = " ".join(paginas)
    assert texto.count("Sugerencia IA") == 200
    assert "(D000)" in texto
    assert "(D199)" in texto
    assert "1200 ECTS UC3M · 1200 ECTS destino" in texto


def test_hay_hueco_entre_la_fecha_y_la_tabla():
    resultado = {
        "origen": {"codigo": "001", "nombre": "Origen", "ects": 6},
        "destino": {"codigo": "CS1", "nombre": "Destino", "ects": 6},
        "grupo": None,
        "etiqueta": "SUGERENCIA_IA",
        "aviso_ects": False,
    }
    datos = {"nombre": "Prueba", "grado": "Grado", "universidad": "Universidad"}
    alturas = {}

    def anotar(texto, cm, tm, _fuente, _tamano):
        for clave in ("Fecha:", "Asignaturas UC3M"):
            if clave in texto:
                alturas[clave] = tm[5] * cm[3] + cm[5]

    pagina = PdfReader(BytesIO(pdf.generar_pdf(datos, [resultado]))).pages[0]
    pagina.extract_text(visitor_text=anotar)
    # Sin separación, las dos líneas quedaban a unos 18 puntos.
    assert alturas["Fecha:"] - alturas["Asignaturas UC3M"] > 28
