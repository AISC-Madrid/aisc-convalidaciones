# Arquitectura del buscador de convalidaciones

El equipo calcula las equivalencias en local y publica los resultados en MySQL. Cuando un alumno elige un grado y un destino, la web lee las propuestas ya calculadas. Los [comandos del piloto](../README.md#ejecutar-el-piloto) reproducen el proceso con Ingeniería Biomédica y Georgia Tech.

```mermaid
flowchart TD
    A["Fichas UC3M y catálogo de destino"] --> B["uc3m.sqlite"]
    C["Excel de convalidaciones"] --> D["historico.sqlite"]
    B --> E["Reconciliar códigos y enlazar asignaturas"]
    D --> E
    B --> F["Corpus y embeddings"]
    E --> G["Calibrar el umbral"]
    F --> G
    E --> H["Calcular precedentes y sugerencias"]
    F --> H
    G --> H
    H --> I["resultados.sqlite"]
    I --> J["Importar resultados en MySQL"]
    J --> K["Web Streamlit y propuesta en PDF"]
```

## Cómo se identifica una convalidación

El [catálogo local](esquema_bd.md) y el histórico se guardan en `data/processed/`. Una fila del Excel puede tener un código UC3M antiguo o un nombre de destino que difiere del catálogo. Para utilizarla se resuelven ambos extremos.

| Origen del dato | Cómo se enlaza | Dónde queda el enlace |
|---|---|---|
| UC3M | [old_to_new.py](../src/reconciliation/old_to_new.py) busca el código vigente, una coincidencia exacta de nombre normalizado o una equivalencia revisada a mano. | `uc3m.sqlite` guarda la relación entre `old_code` y `new_code` en `old_to_new`. |
| Destino | [link_catalog.py](../src/loaders/link_catalog.py) busca por código, alias y nombre. Los casos ambiguos quedan pendientes. | En `historico.sqlite`, `historical_matches.dest_subject_id` apunta a `dest_subjects.id` del catálogo. `link_method` registra el método. |

Las dos bases deben corresponderse. Si se reconstruye el catálogo de destino, pueden cambiar sus identificadores internos. Si se recargan los Excel, se rehace la tabla del histórico. En ambos casos hay que [actualizar los enlaces](../README.md#preparar-los-datos-de-origen).

## Cómo se puntúan las propuestas

El [codificador](../src/embeddings/encoder.py) divide las fichas largas en fragmentos de unos 400 tokens, promedia sus vectores y normaliza el resultado. Cada fila de la matriz de 384 columnas se identifica por su posición en el JSON de metadatos. Al cambiar el corpus se regeneran juntos la matriz y el JSON.

El [notebook de calibración](../notebooks/04_calibration.ipynb) usa pares aprobados con códigos resueltos y excluye asignaturas transversales y pares duplicados. Separa las asignaturas UC3M antes de calcular el umbral para que una misma asignatura quede en un solo conjunto. Con los pares de entrenamiento que tienen ambos vectores, descarta los cosenos inferiores a la mediana menos tres desviaciones absolutas medianas (MAD) y toma el percentil 5 del resto.

El [matcher](../src/matching/matcher.py) calcula el coseno mediante el producto de vectores normalizados. La puntuación mide similitud de contenido. La etiqueta indica el motivo por el que aparece la propuesta.

- **`PRECEDENTE_APROBADO`** conserva un enlace válido del histórico aunque su puntuación sea baja. Si falta una fila de una convalidación conjunta, el [exportador](../src/export/exportar.py) descarta el grupo completo.
- **`SUGERENCIA_IA`** identifica un destino entre los diez más similares que alcanza el umbral y cuyo par todavía no figura como precedente. Solo entran en el catálogo de exportación destinos con ECTS positivos.

La evaluación mide la posición de los destinos aprobados en el conjunto reservado. La precisión de las sugerencias se estima por separado mediante la [muestra revisada a mano](sugerencias_6a.csv).

## Qué recibe la web

[resultados_bd.py](../src/export/resultados_bd.py) guarda una fila por grado y universidad en `combinaciones`, con fecha, modelo y umbral. Cada fila de `resultados` contiene su `combinacion_id`, los datos de las dos asignaturas, la puntuación, la etiqueta, el grupo y el aviso de ECTS. Recalcular una combinación sustituye sus filas dentro de una transacción.

[volcar_mysql.py](../src/sync/volcar_mysql.py) genera las partes SQL para importar en orden. Con `--solo-resultados` se recrean las dos tablas de propuestas a partir de la copia local. El catálogo del servidor se carga por separado si hace falta actualizarlo.

En Streamlit, [bd_resultados.py](../web/bd_resultados.py) consulta las combinaciones disponibles y sus filas con acceso de lectura. [resultados.py](../web/resultados.py) gestiona los filtros y la selección de grupos, y [pdf.py](../web/pdf.py) genera la propuesta para el tutor. La pantalla [Catálogo](../web/catalogo.py) consulta las fichas en MySQL. Los detalles de conexión y despliegue están en el [README](../README.md#despliegue-de-la-web).
