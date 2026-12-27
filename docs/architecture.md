# Arquitectura de datos del buscador de convalidaciones

El proceso local combina los catálogos y el histórico de convalidaciones para generar propuestas por grado y universidad. Los [comandos del piloto](../README.md#ejecutar-el-piloto) reproducen el proceso con Ingeniería Biomédica y Georgia Tech.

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
    I --> J["Generar archivos SQL de resultados"]
    J --> K["MySQL del servidor (importación en phpMyAdmin)"]
    K --> L["Web Streamlit"]
    L --> M["PDF para el tutor"]

    subgraph LOCAL["En local"]
        A
        B
        C
        D
        E
        F
        G
        H
        I
        J
    end
    subgraph SERVIDOR["En el servidor (Coolify)"]
        K
        L
    end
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
- **`SUGERENCIA_IA`** identifica un destino que alcanza el umbral y cuyo par todavía no figura como precedente. Se proponen como máximo los tres más similares por asignatura. Solo entran en el catálogo de exportación destinos con ECTS positivos.

La evaluación mide la posición de los destinos aprobados en el conjunto reservado. La precisión de las sugerencias se estima por separado mediante la [muestra revisada a mano](sugerencias_6a.csv).

## Almacenamiento y exportación de resultados

[resultados_bd.py](../src/export/resultados_bd.py) guarda una fila por grado y universidad en `combinaciones`, con fecha, modelo y umbral. Cada fila de `resultados` contiene su `combinacion_id`, los datos de las dos asignaturas, la puntuación, la etiqueta, el grupo y el aviso de ECTS. Recalcular una combinación sustituye sus filas dentro de una transacción.

[volcar_mysql.py](../src/sync/volcar_mysql.py) genera archivos SQL comprimidos a partir de `resultados.sqlite`. Con `--solo-resultados`, el SQL incluye todas las combinaciones locales y sus propuestas. Al importarlo se recrean ambas tablas.

## Web y despliegue

La web solo lee resultados ya calculados: no carga el modelo ni calcula similitudes. Su única fuente es la MySQL del servidor; no hay JSON de respaldo.

| Módulo de `web/` | Qué hace |
|---|---|
| `app.py` | Punto de entrada de Streamlit: pinta las pantallas y la navegación. |
| `catalogo.py` | `conectar()` abre la MySQL con las variables `MYSQL_*`. También da la pantalla Catálogo: código, nombre, ECTS y enlace, nunca temarios. |
| `bd_resultados.py` | Lee `combinaciones` para los desplegables y `resultados` para las propuestas. Guarda las lecturas en caché 10 minutos. |
| `resultados.py` | Lógica de la tabla de resultados, sin Streamlit. Agrupa cada convalidación n:m en un bloque para que sus filas no se separen al ordenar ni al filtrar. |
| `pdf.py` | `generar_pdf` crea con `reportlab` la propuesta para el tutor a partir de las filas seleccionadas. |

`bd_resultados.cargar()` devuelve la cabecera de la combinación y sus propuestas con la forma descrita en la [referencia técnica](referencia_tecnica.md) (§5, Paso 5). Los grados y universidades del desplegable salen de `combinaciones`, así que una combinación nueva aparece al importarla, sin tocar la web.

La imagen se construye desde la raíz del repo con `web/Dockerfile`, pero solo copia `web/`: así lo decide `web/Dockerfile.dockerignore`, que deja fuera los tests, la BD, `.env` y `data/`. Como no lleva `src/`, `bd_resultados.py` repite la lista de columnas de `resultados_bd.py`, y un test comprueba que coinciden. Si cambias las columnas del export, cambia las dos.

La conexión usa un usuario de MySQL de solo lectura. Las credenciales se configuran en Coolify y nunca van en git ni en la imagen. Si falta una variable o la MySQL no responde, `conectar()` lanza `BDNoDisponible` y la web sigue arrancando, con un aviso en Resultados y Catálogo.

Coolify construye la imagen con `web/Dockerfile`, expone el puerto `8501` y comprueba que la app sigue viva con `/_stcore/health`. Un push a la rama del webhook vuelve a desplegar. Publicar resultados nuevos no necesita despliegue: basta con importarlos en phpMyAdmin.

La MySQL solo es accesible dentro del servidor. Por eso una copia de la web arrancada en local no ve datos: sirve para comprobar que arranca, y los resultados se revisan en la web desplegada.