# Buscador de Convalidaciones AISC — Referencia técnica

> Documento de consulta: fuentes de datos, diseño del pipeline y decisiones técnicas. El calendario, las tareas y la forma de trabajar del equipo están en `plan_trabajo.md`.

## 1. Resumen

Buscador de equivalencias de asignaturas para la movilidad no europea (MNE) de la UC3M. Combina el scraping de catálogos académicos, el matching semántico con embeddings multilingües y un umbral de similitud calibrado con el histórico oficial de convalidaciones de la UC3M. Presupuesto: **0 €** (software libre, planes gratuitos y portátiles del equipo; detalle en la Sección 8).

### Flujo del usuario

1. El alumno ya sabe cuál es su universidad de destino.
2. Selecciona su grado UC3M y esa universidad.
3. Ve qué asignaturas de su grado puede convalidar allí, con score y etiqueta (`PRECEDENTE_APROBADO` / `SUGERENCIA_IA`).
4. Exporta una propuesta en PDF para enviársela al tutor, que es quien decide.

## 2. Fases del proyecto

```mermaid
flowchart LR
    A["Fase 1 · MVP\n1 grado + 1 uni"] --> B["Fase 2\nTodos los grados\n+ misma uni"]
    B --> C["Fase 3\nMás universidades"]
    C --> D["Fase 4\nGrafo transitivo\n+ crowdsourcing"]

    style A fill:#2d6a4f,color:#fff
    style B fill:#40916c,color:#fff
    style C fill:#52b788,color:#fff
    style D fill:#74c69d,color:#fff
```

| Fase | Alcance | Esfuerzo estimado |
|---|---|---|
| **1 · MVP** | 1 grado UC3M + 1 universidad destino | ~8 semanas a tiempo parcial (`plan_trabajo.md`) |
| **2** | Todos los grados UC3M + misma universidad | +3-4 semanas |
| **3** | Nuevas universidades, una a una | ~1-2 semanas por universidad (más si el catálogo es SPA o PDF) |
| **4** | Grafo de convalidaciones, inferencia transitiva y crowdsourcing de contratos | Tiene sentido a partir de ≥ 2 universidades |

La línea paralela de Erasmus queda descartada para no dispersar al equipo mientras se construye MNE.

---

## 3. Fuentes de datos

### 3.1. UC3M (backbone)
- Guías docentes en `aplicaciones.uc3m.es/cpa`: HTML estático, versiones ES y EN, con histórico por curso académico desde 2006.
- Formato único para todas las asignaturas; se refresca en cada curso académico.

#### Piloto: códigos que hay que usar

El piloto es **Grado en Ingeniería Biomédica × Georgia Tech** (`docs/candidatas.md`). En la BD:

| Qué | Valor | Notas |
|---|---|---|
| Estudio UC3M (`est`) | **`257`** | Lo que identifica el grado. Usarlo para filtrar |
| Plan vigente | **`522`** | 129 asignaturas en 2026/2027 |
| Plan anterior | `419` | Sigue con fichas en 2026/2027 (75, 73 compartidas con el 522) |
| Universidad destino | `GATECH` | `dest_subjects.universidad` y `config/scrapers/gatech.yaml` |

- Las asignaturas del grado se sacan de **`subject_plans`** (`estudio = '257' AND curso_academico = '2026/2027'`): 131 asignaturas entre los dos planes. **No** se filtra por `subjects.estudio`, porque guarda el estudio del plan con el que se descargó la ficha. Las asignaturas compartidas (Humanidades, transversales, `14528` Habilidades Profesionales…) tienen ahí otro estudio, y se perderían.
- **El plan `456` no es el piloto.** Es el *Doble Grado Ciencia e Ingeniería de Datos - Ingeniería en Tecnologías de Telecomunicación* (estudio `371`). Aparece en este documento y en `esquema_bd.md` solo porque se usó para comprobar el scraper.

### 3.2. Históricos oficiales MNE
- Página oficial: https://www.uc3m.es/secretaria-virtual/convocatoria-movilidad-no-europea
- EPS: https://www.uc3m.es/secretaria-virtual/media/secretaria-virtual/doc/archivo/doc_mne_listado-de-asignaturas-reconocidas-en-mne-eps/asignaturas_eps.xls
- CCSSJJ: https://www.uc3m.es/secretaria-virtual/media/secretaria-virtual/doc/archivo/doc_mne_listado-de-asignaturas-reconocidas-en-mne-ccssjj/asignaturas_ccssjj.xls
- Humanidades: https://www.uc3m.es/secretaria-virtual/media/secretaria-virtual/doc/archivo/doc_mne_listado-de-asignaturas-reconocidas-en-mne-fachcd/asignaturas_hcd.xls
- Cursos 2024-25 a 2026-27, **14.522 filas brutas** (con duplicados entre cursos; XLS comprobados el 26/10/2026): 4.991 de 2024-25, 5.198 de 2025-26 y 4.333 de 2026-27. Solo 2025-26 tiene 5.198 equivalencias de 25 países, 111 universidades y 41 titulaciones; 2.494 son de la EPS.
- Campos: país, universidad, titulación, código y nombre UC3M, ECTS, curso, tipo, y código y nombre de la asignatura destino.
- La UC3M avisa de que son **orientativas y no vinculantes**.
- Los `.xls` son formato Excel 97: `pandas.read_excel` necesita `xlrd`.

El XLS **no trae temarios del destino**, solo nombres y códigos. Para comparar por contenido hay que scrapear el catálogo del destino y **enlazar** cada fila del XLS con una asignatura de ese catálogo (Paso 1). Solo los pares enlazados sirven para calibrar con embeddings de contenido.

### 3.3. Universidades de destino
- Un conector por universidad (YAML de configuración) y normalización a un esquema común: asignatura, créditos, **créditos convertidos a ECTS**, contenidos, idioma y semestre.

### 3.4. Plataformas existentes (competencia, no fuentes)
- **Erappmus** (https://erappmus.com/): prepara el Learning Agreement para 425 destinos (Erasmus, fuera de Europa y SICUE) y cobra 20, 30 o 50 € por propuesta. No expone su banco de equivalencias ni tiene API: competidor de producto.
- **Uvora** (https://www.uvorasoftware.com/): matching semántico B2B de guías docentes, con API solo en el plan grande. Competidor técnico.
- El MVP no depende de ninguna plataforma externa.

---

## 4. Pipeline end-to-end

Cada paso es un **script independiente** que se puede ejecutar y testear por separado.

```mermaid
flowchart TD
    subgraph PASO1["Paso 1 · Ingesta"]
        A1["Scraper UC3M\n(guías docentes)"]
        A2["Scraper destino\n(catálogo + syllabi\n+ conversión ECTS)"]
        A3["Loader XLS\nhistórico"]
        A4["Enlace XLS ↔ catálogo\ndestino (código / fuzzy)"]
    end

    subgraph PASO2["Paso 2 · Reconciliación"]
        B1["Plan viejo → plan nuevo\n(código → nombre exacto\n→ embedding)"]
    end

    subgraph PASO3["Paso 3 · Embeddings"]
        C1["Encode (e5-small,\nchunking, L2)"]
        C2["Índice\n(numpy / FAISS)"]
    end

    subgraph PASO4["Paso 4 · Calibración + Matching"]
        D1["Calibrar umbral\ncon pares enlazados"]
        D2["Top-K coseno"]
        D3["Etiquetado\nPrecedente vs IA"]
    end

    subgraph PASO5["Paso 5 · Publicación + Interfaz"]
        E1["Export precalculado\n(resultados en la BD)"]
        E2["UI Streamlit\n(Community Cloud)"]
        E3["PDF (reportlab)"]
    end

    A1 --> B1
    A3 --> B1
    A2 --> A4
    A3 --> A4
    A1 --> C1
    A2 --> C1
    C1 --> C2
    B1 --> D1
    A4 --> D1
    C2 --> D1
    C2 --> D2
    D1 --> D2
    D2 --> D3
    A4 --> D3
    D3 --> E1
    E1 --> E2
    E2 --> E3
```

**Offline vs. producción**: los Pasos 1-4 y el export (E1) se ejecutan **offline** en un portátil o en GitHub Actions. Producción (E2-E3) solo lee de la MySQL los resultados ya calculados: no carga el modelo, no necesita `torch` y cabe en un plan gratuito. El nodo **A4** (enlace XLS ↔ catálogo destino) es del que dependen tanto la calibración como la etiqueta `PRECEDENTE_APROBADO`.

### Almacenamiento

| Componente | Dónde vive | Tamaño estimado |
|---|---|---|
| SQLite (asignaturas + histórico) | Local (`data/processed/`) | < 50 MB |
| MySQL con el catálogo (copia de los SQLite) | Servidor (Coolify), ver abajo | ~33 MB de SQL |
| Embeddings (10K × 384 × float32) | Local / artefacto de Actions | ~15 MB |
| Caché HTML de scraping | Solo local (no se sube al repo) | ~200 MB |
| Modelo `multilingual-e5-small` | Caché local / caché de Actions | ~470 MB |
| + Chromium de Playwright (solo si el destino es SPA) | Local / Actions | +~300 MB |
| **Resultados (`combinaciones` + `resultados`, lo único que lee la web)** | `data/processed/resultados.sqlite` → MySQL del servidor | **< 10 MB** en el MVP |

Las dependencias Python (`torch` CPU ronda 1 GB instalado) solo van en las máquinas que ejecutan el pipeline, no en producción.

### Base de datos del servidor (MySQL)

El catálogo ya no se reparte por los Releases del repo privado: vive en una MySQL del servidor (Coolify), con phpMyAdmin al lado. Las variables de conexión son las `MYSQL_*` de `.env.example` (los secretos, nunca en el repo). La web de `web/` se conecta a esa MySQL usando el usuario de solo lectura. La MySQL solo es accesible dentro del servidor salvo que se active "Make it publicly available" en Coolify. Los Releases de `AISC-Madrid/aisc-convalidaciones-data` quedan como copia de seguridad de los SQLite y de la caché HTML (`python -m src.sync.datos descargar`).

**Cómo llegan los datos.** El pipeline sigue escribiendo SQLite en `data/processed/` (`uc3m.sqlite` e `historico.sqlite`). Para pasarlos a la MySQL:

| Comando | Qué hace | Cuándo |
|---|---|---|
| `python -m src.sync.volcar_mysql exportar` | Escribe `data/processed/convalidaciones-1.sql.gz`, `-2`… (no se suben al repo), cada uno por debajo del límite de 8 MB de phpMyAdmin | Siempre funciona; luego se importan **en orden** en phpMyAdmin → `convalidaciones_db` → **Importar** |
| `python -m src.sync.volcar_mysql subir` | Conecta con las variables `MYSQL_*` y vuelca sin fichero | Solo si la MySQL es alcanzable desde donde se ejecuta |

Los dos **borran y recrean** cada tabla (`subjects`, `subject_plans`, `descargas`, `dest_subjects`, `old_to_new`, `historical_matches` y, de `resultados.sqlite`, `combinaciones` y `resultados`). Con `--solo-resultados` solo van las dos de resultados, a `data/processed/resultados-1.sql.gz`, sin tocar el catálogo ni sus `.sql.gz`. La parte 1 empieza por las tablas del principio y las siguientes continúan donde lo dejó la anterior: importar una sola deja tablas a medias.

**Dónde está la verdad de cada dato.**

- **Datos que produce el pipeline** (las tablas de arriba): la fuente es el pipeline. Una corrección se hace en el código o en sus entradas y se vuelve a exportar. Si se edita a mano en phpMyAdmin, se pierde en la siguiente importación.
- **Datos que crean personas** (correcciones manuales, aprobaciones del tutor, propuestas guardadas): van en tablas propias que el volcado no toca. Ahí la MySQL es la copia buena y se edita directamente (phpMyAdmin o `UPDATE`/`INSERT`).

**Acceso del equipo.** Nadie usa la contraseña de administración ni la de la aplicación: cada persona tiene su propio usuario MySQL con los permisos justos, creado en phpMyAdmin (**Cuentas de usuarios → Agregar cuenta de usuario**) o con SQL:

```sql
-- Solo lectura
CREATE USER 'nombre'@'%' IDENTIFIED BY '<contraseña larga>';
GRANT SELECT ON convalidaciones_db.* TO 'nombre'@'%';

-- Lectura y edición de filas (sin borrar tablas ni gestionar usuarios)
GRANT SELECT, INSERT, UPDATE, DELETE ON convalidaciones_db.* TO 'nombre'@'%';

-- Quitar el acceso
DROP USER 'nombre'@'%';
```

- **Ver o editar datos**: entrar en phpMyAdmin con su usuario. No hace falta nada más.
- **Desde código o un cliente (DBeaver, VS Code…)**: la MySQL tiene que estar publicada en Coolify. Con el puerto abierto, contraseñas largas y un usuario por persona.
- El usuario de la web (`convalidaciones_user`) solo necesita `SELECT`.
- phpMyAdmin debe servirse por `https://` (dominio con `https://` en Coolify): por `http://` las contraseñas viajan sin cifrar.

---

## 5. Detalle técnico por paso

### Paso 1 · Ingesta

#### Scraper UC3M (estructura verificada)

Comprobado sobre fichas reales (Álgebra Lineal 15363 y un curso de Humanidades 11692 del plan 456, Ficheros y bases de datos 13881 del plan 489, Fundamentos de producción de software 17631 del plan 486, y Constitución y sistema de fuentes 13565 de Derecho, plan 557), en ES y EN y en años distintos.

**Enumeración (sin scrapear las webs de grado)**: la aplicación pública de programas (`aplicaciones.uc3m.es/cpa/`) tiene tres endpoints JSON (POST), que son los que usa su propio formulario:

| Endpoint | Parámetros | Devuelve |
|---|---|---|
| `/cpa/findAnos.ajax` | — | Cursos disponibles (2006 → 2026) |
| `/cpa/findPlanes.ajax` | — | ~386 planes (318 activos), con `codigo` (plan) y `estudio.codigo` (est) |
| `/cpa/findAsignaturas.ajax` | `codPlan`, `ano` | Código y nombre de cada asignatura del plan (p. ej. 135 en el plan 456, el doble grado de Datos y Teleco, que no es el piloto). **Sin** tipo, créditos ni curso: esos datos salen de la ficha |

**Ficha**: `GET /cpa/generaFicha?est={est}&plan={plan}&asig={asig}&anio={año}&idioma={1=ES|2=EN}`. Es HTML estático renderizado en servidor (~14-20 KB), **en UTF-8** (algunos acentos vienen como entidades HTML, p. ej. `&Aacute;`): basta con `requests` + `BeautifulSoup4`, sin Playwright. Hay que pedirla con un `plan`/`est` que contenga la asignatura ese curso (los que devuelve `findAsignaturas`): con otro plan, la web devuelve una página vacía de ~2,8 KB sin código, que el parser rechaza y la carga cuenta como `sin_ficha`.

| Dato | Dónde está en el HTML |
|---|---|
| Nombre y código | 1.º y 2.º `div.asignatura` ("Álgebra Lineal", "(15363)") |
| Curso académico | `div.anio` |
| Titulación, plan y estudio | Línea centrada "… (Plan: 456 - Estudio: 371)" |
| Coordinador, departamento, tipo, créditos, curso, cuatrimestre, rama | Patrón `<strong>Etiqueta: </strong>valor`. La rama solo aparece en FB |
| Fecha de última actualización | `<strong>Última actualización: </strong>` / `Checking date:` |
| Secciones | `div.panel.apartado`: el título va en `div.panel-heading` y el texto en `div.tarea` (texto con saltos de línea), `<textarea>` (con entidades HTML) o `<ul><li>` |

**Secciones**: sus títulos cambian con el idioma y **no todas existen en todas las fichas**:

| ES | EN | Presencia observada | ¿Se embebe? |
|---|---|---|---|
| Requisitos (Asignaturas o materias cuyo conocimiento se presupone) | Requirements | Opcional | No (se guarda) |
| Objetivos | Objectives | **Opcional** (falta en 2 de 5) | **Sí** |
| Resultados del proceso de formación y aprendizaje | Learning Outcomes | Opcional | No: suelen ser códigos genéricos del plan (p. ej. `S3FB10`) |
| Descripción de contenidos: Programa | Description of contents: programme | **Siempre** | **Sí (campo principal)** |
| Actividades formativas… / Sistema de evaluación | Learning activities… / Assessment System | Siempre | No (ruido) |
| Bibliografía básica / complementaria | Basic / Additional Bibliography | Casi siempre | No se embebe; se guarda como señal secundaria (Paso 4) |

**Decisiones**:
- Las secciones se identifican por un **diccionario de títulos ES/EN**, no por su posición. Si falta una sección, el campo queda vacío y no rompe el parser.
- Tipo normalizado: `Formación Básica`→FB, `Obligatoria`→OB, `Optativa`→OP, `Cursos de Humanidades`→HUM. Los cursos HUM (3 ECTS) aparecen en el listado de **todos** los planes: se scrapean una vez y quedan fuera del matching del MVP salvo que el XLS tenga pares con ellos.
- Se scrapea **EN (`idioma=2`) y ES**, y se embebe la versión EN cuando exista. Si la EN viene vacía, se usa la ES.
- El código `asig` se **comparte entre planes** (p. ej. 13881 aparece en varios dobles grados): se deduplica por `asig`.
- **Parámetro `anio`**: da la ficha de cualquier curso desde 2006. Permite obtener el temario de la asignatura UC3M **del año en que se aprobó cada fila del XLS** (Pasos 2 y 4).
- **Volumen y cortesía**: `robots.txt` no restringe `/cpa/`. Para un grado son ~130 asignaturas (131 en Biomédica, el piloto) × 2 idiomas ≈ 270 peticiones, unos 7 minutos a 1,5 s por petición y ~5 MB de caché. Todos los grados, deduplicando por `asig`, suman unos pocos miles de peticiones: una ejecución nocturna en GitHub Actions.
- **Detección de cambios**: primero se compara la fecha de "Última actualización"; si ha cambiado, se calcula el hash SHA-256 del texto extraído (no del HTML en bruto).
- **Longitud real**: Objetivos (~850 caracteres) + Programa (~1.400-1.700) ≈ 600-700 tokens, **por encima de 512**: hace falta trocear (Paso 3).

#### Scraper destino
- `requests` + `BS4` si el HTML es estático; `Playwright` si es SPA. Clase `BaseScraper` + un YAML por universidad:

```yaml
# config/scrapers/<uni>.yaml (ejemplo ilustrativo)
university_code: GATECH
university_name: Georgia Institute of Technology
country: USA
catalog_url: https://catalog.gatech.edu/courses/cs/
render: static            # static | playwright
selectors:
  course_list: "div.course-listing"
  course_name: "h3.course-title"
  course_code: "span.course-code"
  description: "div.course-desc"
  syllabus_link: "a.syllabus-link"
  credits: "span.credits"
credits_to_ects: 2.0      # factor de conversión documentado por la uni o la ORI
code_normalization: "remove_spaces_upper"
rate_limit_seconds: 2
```

**Asimetría de textos**: muchos catálogos de destino solo publican una descripción de 3-5 líneas, mientras que la guía UC3M trae el temario completo. Si se comparan textos tan desiguales, el coseno baja de forma sistemática. Por eso se embebe el **mismo tipo de campo en ambos lados** (descripción/objetivos frente a descripción) y el temario completo solo entra cuando el destino también lo publica (Paso 3).

#### Loader XLS histórico
- `pandas` + `xlrd`, validación con Pydantic, normalización (tildes, mayúsculas, espacios, códigos) y deduplicación entre cursos.
- Conserva las relaciones **n:m** (una asignatura UC3M convalidada por dos del destino, o al revés) con un `grupo`.
- Salida: tabla `historical_matches`.

#### Enlace XLS ↔ catálogo destino
1. Coincidencia por **código normalizado** (`CS 1332` = `CS1332`).
2. Si falla, **fuzzy match** del nombre con `rapidfuzz` (≥ 90) limitado a la misma universidad.
3. Lo que no enlace se marca `unlinked`: cuenta en el EDA pero no calibra ni etiqueta.

Salida: `historical_matches.dest_subject_id`. La **tasa de enlace** es un criterio más para elegir la universidad piloto.

---

### Paso 2 · Reconciliación plan viejo → plan nuevo

Se hace en cascada, de más barato y fiable a menos:

```
1. Mismo código en el plan vigente            → match directo
   (findAsignaturas.ajax con el año actual)
2. Nombre normalizado idéntico                → match directo
3. Embedding del CONTENIDO: ficha del código viejo en el año del XLS
   (generaFicha?anio=2023…) vs fichas del plan vigente:
     sim ≥ τ_alto  → match automático
     τ_bajo ≤ sim < τ_alto → revisión manual
     sim < τ_bajo  → asignatura eliminada / sin equivalente
4. Desdoblamientos y fusiones (1→2, 2→1) → siempre revisión manual
```

- **τ_alto / τ_bajo** (0.85 / 0.65 como punto de partida) se ajustan con la revisión manual del Bloque B, no se dejan fijos.
- Como la aplicación `cpa` guarda las fichas de años anteriores, el nivel 3 compara **temarios** en lugar de solo nombres. Si la ficha antigua no existe, se compara solo por nombre.
- Salida: tabla `old_code → new_code` con el campo `method` (code / exact / embedding / manual).

Es un paso crítico: sin él, los registros históricos de asignaturas que han cambiado de código no se pueden usar ni para calibrar ni para etiquetar precedentes.

---

### Paso 3 · Embeddings

| Decisión | Elección | Por qué |
|---|---|---|
| **Modelo base** | `intfloat/multilingual-e5-small` | Multilingüe, 384 dims, **512 tokens** y rápido en CPU |
| **Alternativas del benchmark** | `paraphrase-multilingual-MiniLM-L12-v2` (128 tokens), `multilingual-e5-base` (768 dims) | Se elige con datos (Recall@5 en el hold-out), no a priori |
| **Input UC3M** | `"query: {nombre}. {Objetivos}. {Programa}"` (EN si existe). Sin Resultados/competencias, actividades, evaluación ni bibliografía | Los modelos e5 necesitan el prefijo `query:` en tareas simétricas; las competencias son códigos genéricos del plan que harían parecidas asignaturas distintas |
| **Textos largos** | Chunks de ~400 tokens → media de los embeddings → normalización | Evita truncar el temario |
| **Normalización** | L2 antes de indexar (`normalize_embeddings=True`) | Así el producto escalar es coseno real |
| **Índice** | Producto matricial `numpy` en el MVP; FAISS `IndexFlatIP` desde la Fase 3 | Con cientos de asignaturas FAISS no aporta nada; con miles sí |
| **Tiempo** | Pocos minutos para ~1.000 asignaturas en CPU | No hace falta GPU |

Un modelo con ventana de 128 tokens solo leería el nombre y el principio del temario (~una quinta parte del texto). El benchmark debe confirmar que `e5-small` con chunking mejora Recall@5; si no, se vuelve a MiniLM con chunking.

Los vectores locales se guardan en `data/processed/embeddings_{uc3m,gatech}.npy`, con sus códigos y nombres alineados en los JSON correspondientes. La opción explícita `--simular` escribe en `data/processed/simulados/`; esos vectores reproducibles sirven para probar el flujo, pero no para evaluar similitudes.

#### Consulta adicional de Estructuras de Datos

Desde la raíz del proyecto, ejecutar con el entorno del proyecto:

```powershell
.\.venv\Scripts\python.exe -m src.embeddings.consulta_adicional
```

El comando lee en solo lectura la ficha UC3M `20605`, curso `2026/2027`, idioma `EN`, y calcula una consulta contra los embeddings de Georgia Tech ya guardados. Es una consulta adicional: esta ficha no pertenece al corpus del piloto, que se mantiene intacto. No modifica ni regenera el corpus ni los vectores.

Top-5 observado:

| Código | Asignatura Georgia Tech | Score | Valoración por contenido |
|---|---|---:|---|
| CS 1332 | Data Structures and Algorithms for Applications | 0.915515 | Fuerte |
| CS 7295 | GPU Hardware and Software | 0.897392 | Poco relacionada |
| CS 1371 | Computing for Engineers | 0.895784 | Parcial |
| ECE 2028 | AI Foundations | 0.895480 | Parcial |
| CS 6550 | Design and Analysis of Algorithms | 0.894434 | Parcial |

Estas valoraciones son una revisión orientativa del contenido descrito, no equivalencias de convalidación ni precedentes aprobados.

---

### Paso 4 · Calibración, evaluación y matching

#### Datos de calibración
Pares `(asignatura UC3M del grado piloto, asignatura destino)` del XLS que estén **reconciliados** (Paso 2) y **enlazados** con el catálogo scrapeado (Paso 1). Solo en esos pares se conoce el contenido de los dos lados.

No se puede calibrar con todo el histórico: las asignaturas destino de las otras ~110 universidades no tienen temario scrapeado, y calibrar con embeddings *solo de nombre* da una distribución que no se puede comparar con la del matching por contenido. En el MVP el umbral es **del grado piloto con la universidad piloto**. En la Fase 2 será por grado con esa misma universidad, y solo tendrá umbral propio el grado con ≥ 20 pares enlazados; el resto usará el umbral global de esa universidad.

#### Procedimiento

```mermaid
flowchart TD
    A["Pares enlazados\n(grado piloto × uni piloto)"] --> B["Split 80/20\npor asignatura UC3M"]
    B --> C["Coseno de cada par\n(train)"]
    C --> D["Filtro de outliers robusto\n(mediana − 3·MAD)"]
    D --> E["Umbral = percentil 5-10\n(OB/OP por separado solo si N ≥ 20 en cada uno)"]
    E --> F["Evaluación en hold-out:\nRecall@1/5, MRR"]
    F --> G["Precisión estimada:\n50 sugerencias revisadas a mano"]
```

- **Split por asignatura UC3M**, no por fila, para que la misma asignatura no aparezca en train y test (fuga de información). Se deduplican los cursos antes de partir.
- **Outliers**: mediana − 3·MAD aguanta mejor que la media ± N·σ con muestras pequeñas. Los pares descartados se listan en el notebook para revisarlos a mano: pueden ser errores del XLS o convalidaciones legítimas con descripciones pobres.
- **Por qué no "precision" sobre el hold-out**: el histórico solo contiene positivos, y que un par no esté en el XLS **no significa que sea negativo** (simplemente nadie lo pidió). La precisión se estima revisando a mano una muestra de sugerencias por encima del umbral; el tutor la valida si es posible.

**Objetivos de calidad (hito del Bloque C)**, iniciales y revisables tras el EDA:
- Recall@5 ≥ 0.80 en el hold-out: la asignatura destino aprobada aparece en el top-5 de su asignatura UC3M.
- Precisión estimada ≥ 0.70 en la muestra manual de `SUGERENCIA_IA` por encima del umbral.
- Se informa del tamaño de muestra. Si hay < 30 pares enlazados en el hold-out, las métricas se presentan como orientativas.

#### Matching
Para cada asignatura UC3M del grado:
1. Se emiten siempre todos los precedentes reconciliados y enlazados con la etiqueta `PRECEDENTE_APROBADO`, aunque su score quede por debajo del umbral.
2. Se ordenan los candidatos del destino por similitud coseno. Para las sugerencias se toman los pares que alcanzan el umbral calibrado y se excluyen los pares ya aprobados.
3. Se emiten como máximo las tres mejores sugerencias válidas por asignatura UC3M con la etiqueta `SUGERENCIA_IA`. El límite se aplica solo a las sugerencias.
4. Cada resultado muestra ECTS UC3M frente a ECTS convertidos del destino, y un aviso si la diferencia supera el 25 %.
5. **Señal secundaria (opcional, se valida en el benchmark)**: si la bibliografía básica UC3M y el syllabus del destino citan el **mismo libro de texto** (coincidencia aproximada de título y autor con `rapidfuzz`), se muestra como indicio ("mismo libro de referencia"). Solo pasa a modificar el score si mejora Recall@5 en el hold-out.

El MVP propone pares 1:1. Las convalidaciones n:m del histórico se muestran agrupadas como precedente, pero la IA no propone combinaciones del tipo "2 asignaturas destino → 1 UC3M" (línea futura).

---

### Paso 5 · Publicación + Interfaz

Como el espacio de consultas es finito (grado × universidad), **no hace falta calcular nada cuando el alumno busca**: el pipeline guarda los resultados de cada combinación en la base de datos y la interfaz solo los lee. **La web no lee ningún JSON**: su única fuente es la MySQL del servidor.

| Componente | Tecnología | Coste |
|---|---|---|
| Export | `src/export/resultados_bd.py` (`guardar`) → tablas `combinaciones` y `resultados` de `data/processed/resultados.sqlite` → MySQL con `python -m src.sync.volcar_mysql exportar --solo-resultados` | 0 € |
| Frontend MVP | Streamlit en el servidor (Coolify) que lee esas tablas con el usuario de solo lectura (`web/bd_resultados.py`) | 0 € |
| PDF | `reportlab` dentro de la app de Streamlit (en Windows no necesita dependencias nativas, a diferencia de `weasyprint`) | 0 € |

El generador `generar_pdf(datos_alumno, convalidaciones_seleccionadas)` de `web/pdf.py` devuelve el documento en bytes. `datos_alumno` contiene `nombre`, `grado` y `universidad`; las convalidaciones son las filas seleccionadas de los resultados de la combinación.

**Contrato de los resultados.** Lo valida `src.models.Resultados`, y `guardar` no escribe nada que no lo cumpla. Hay un ejemplo pequeño en `tests/fixtures/resultados/ejemplo.json`, que solo usan los tests. Esta es la forma en que `web/bd_resultados.cargar()` se lo da a la pantalla:

```python
{
  "grado": "...", "universidad": "...", "generado": "2026-10-20", "modelo": "multilingual-e5-small",
  "umbral": 0.71,
  "resultados": [
    {"origen": {"codigo": "...", "nombre": "...", "ects": 6, "tipo": "OB", "url": "..."},
     "destino": {"codigo": "...", "nombre": "...", "ects": 6.0, "url": "..."},
     "score": 0.87, "etiqueta": "PRECEDENTE_APROBADO", "aviso_ects": False, "grupo": None}
  ]
}
```

- `origen` es la asignatura UC3M; `tipo` (`FB`/`OB`/`OP`/`HUM`) y `url` (ficha UC3M) son opcionales.
- `etiqueta`: `PRECEDENTE_APROBADO` o `SUGERENCIA_IA`.
- `aviso_ects` es verdadero si los ECTS del destino difieren más del 25 % de los de origen; en las n:m se comparan los totales del grupo (cada asignatura cuenta una vez) y todas sus filas llevan el mismo aviso. El modelo rechaza un valor incoherente. La tabla de la web y el PDF lo muestran como «ECTS dispares».
- `grupo`: las filas de una misma convalidación n:m llevan el mismo número; `NULL` en las 1:1.

**Tablas.**

| Tabla | Una fila por | Columnas |
|---|---|---|
| `combinaciones` | grado × universidad | `id`, `grado`, `universidad` (únicos juntos), `generado` (fecha ISO), `modelo`, `umbral` |
| `resultados` | propuesta | `id`, `combinacion_id` (con índice), `origen_codigo`, `origen_nombre`, `origen_ects`, `origen_tipo`, `origen_url`, `destino_codigo`, `destino_nombre`, `destino_ects`, `destino_url`, `score`, `etiqueta`, `aviso_ects` (0/1), `grupo` |

- Los desplegables de grado y universidad salen de `combinaciones`: solo aparecen las combinaciones que tienen resultados.
- Nombres y créditos se guardan tal como estaban al calcular, para que un resultado no cambie si se vuelve a scrapear el catálogo. Ningún temario.
- Volver a guardar una combinación sustituye sus filas, sin duplicar. Añadir una combinación es guardarla y volcarla: la pantalla no se toca.
- El export de 6B (`matcher.py`) llama a `guardar`: no crea tablas propias.
- La imagen de la web no lleva `src/`, así que `web/bd_resultados.py` repite la lista de columnas; un test comprueba que coincide con la de `src/export/resultados_bd.py`.
- La web cachea las lecturas 10 minutos: tras importar un volcado nuevo, los cambios tardan como mucho eso en verse.

**Publicar resultados nuevos**: `python -m src.export.exportar --umbral <calibrado en 6A>` (o `python scripts/generar_ejemplo_200.py` para datos inventados) → `python -m src.sync.volcar_mysql exportar --solo-resultados` → importar `data/processed/resultados-1.sql.gz` en phpMyAdmin → `convalidaciones_db` → **Importar**. No hace falta redesplegar la web.

**Por qué no hay API**: una API solo tiene sentido si hay cálculo en tiempo de consulta, y aquí no lo hay. Quitarla ahorra un servidor y trabajo en la parte web. Si en el futuro hace falta búsqueda libre ("pega el temario de tu asignatura"), entonces sí habría que servir el modelo. Esa funcionalidad queda fuera del alcance.

**Límites del hosting**: Streamlit Community Cloud tiene recursos limitados (unos 2,7 GB de RAM como máximo según Streamlit, sujetos a cambios) y duerme las apps inactivas. Con JSON precalculados sobra con creces, pero **no se debe cargar el modelo en la app**. Hugging Face Spaces no sirve como alternativa gratuita para apps con cómputo (solo los Spaces estáticos son gratis).

```
┌────────────────────────────────────────────────────────────┐
│  Grado: Ing. Informática  │  Destino: <uni piloto>          │
├────────────────────────────────────────────────────────────┤
│  UC3M                    Destino      ECTS    Score  Tag    │
│  ☑ Estructuras de Datos  CS 1332      6 / 6   0.87   ✅     │
│  ☑ Sistemas Operativos   CS 2200      6 / 8⚠  0.83   ✅     │
│  ☐ Redes                 CS 3251      6 / 6   0.79   🤖     │
│  ✅ Precedente aprobado   🤖 Sugerencia IA   ⚠ ECTS dispares  │
│  ECTS seleccionados: 12/30                  [Generar PDF]  │
└────────────────────────────────────────────────────────────┘
```

---

## 6. Estructura del repositorio

```
convalidaciones-aisc/
├── README.md
├── AGENTS.md                  # contexto del proyecto para los asistentes de IA
├── pyproject.toml
├── .gitignore                 # excluye data/raw (caché HTML) y data/processed
├── .github/workflows/
│   ├── ci.yml                 # lint + pytest
│   └── refresh.yml            # re-scraping + regeneración de resultados (Fase 2)
├── config/
│   ├── settings.yaml
│   └── scrapers/<uni>.yaml
├── docs/                      # candidatas.md, architecture.md, feedback.md, hojas de revisión
├── src/
│   ├── models/            # Pydantic: subject.py, historical.py, match.py
│   ├── scrapers/          # base.py, uc3m.py, destination.py
│   ├── loaders/           # historical_xls.py, link_catalog.py
│   ├── reconciliation/    # old_to_new.py
│   ├── embeddings/        # encoder.py (chunking + L2), index.py
│   ├── matching/          # calibration.py, evaluation.py, matcher.py
│   ├── export/            # resultados_bd.py (resultados por grado × uni a la BD)
│   └── ui/                # app.py (Streamlit), pdf.py (reportlab)
├── data/
│   ├── historical/  raw/  processed/
├── tests/
│   ├── fixtures/uc3m/     # fichas HTML guardadas
│   ├── test_scrapers/ test_loaders/ test_reconciliation/
│   ├── test_embeddings/ test_matching/ test_export/
│   └── test_e2e.py
└── notebooks/
    ├── 01_eda_historical.ipynb
    ├── 02_reconciliation.ipynb
    ├── 03_model_benchmark.ipynb
    └── 04_calibration.ipynb
```

El módulo `matching/graph.py` (NetworkX) se añade en la Fase 4.

---

## 7. Post-MVP

### Fase 2 · Todos los grados, misma universidad
| Tarea | Detalle |
|---|---|
| Scraper UC3M para todos los grados | Mismo scraper con más planes; deduplicar por `asig` |
| Reconciliación + enlace para todos los grados | Revisión manual de la franja dudosa |
| Recalibrar por grado (≥ 20 pares enlazados) o fallback global de la universidad | Mismo notebook, parametrizado |
| Selector multi-grado en la UI | Lee la tabla `combinaciones` |
| Workflow `refresh.yml` (GitHub Actions, `schedule`) | Re-scraping + regeneración de los resultados en la BD; 0 € |

### Fase 3 · Más universidades
| Tarea | Detalle |
|---|---|
| YAML del nuevo destino + conversión ECTS | Selectores + URLs |
| Scraper + enlace + embeddings | Pipeline reutilizado |
| Calibración propia si hay ≥ 20 pares enlazados; si no, umbral global | — |
| Índice FAISS | Cuando el volumen lo justifique (solo offline) |
| Web estática en GitHub Pages o dentro de la web de AISC | Lee los mismos JSON; sin servidor |

### Fase 4 · Grafo, inferencia transitiva y crowdsourcing

**Grafo transitivo**
- `NetworkX` DiGraph. Aristas: precedentes aprobados (peso 1.0) y similitudes por encima del umbral.
- Score transitivo = producto de los scores del camino, **máximo 2 saltos**.
- Las inferencias se muestran siempre como **"sugeridas"**, con la **cadena de relaciones** que las origina. La decisión es del tutor.

**Crowdsourcing de contratos de estudios**
- Pedir a los estudiantes que aporten sus contratos de estudios (learning agreements), con acceso anticipado a nuevas universidades como incentivo. Aporta precedentes de universidades que todavía no están en el sistema y de cursos posteriores a los XLS oficiales.
- Formulario con la cuenta UC3M (Google Forms / Microsoft Forms), 0 €.
- Hay que **anonimizar** los datos personales antes de usarlos y registrar el **consentimiento** (RGPD). Los contratos se cargan como una fuente más de `historical_matches`, con un campo `source = crowdsourcing`, y pasan por el mismo enlace y reconciliación.
- Tiene sentido en esta fase porque su valor crece con el número de universidades y porque exige un flujo de consentimiento que no queremos abordar en el MVP.

---

## 8. Costes (presupuesto 0 €)

| Necesidad | Solución gratuita | Coste | Límites a vigilar |
|---|---|---|---|
| Software | Todo open source (Python, sentence-transformers, pandas, Streamlit, reportlab…) | 0 € | — |
| Modelo de embeddings | `multilingual-e5-small` descargado de Hugging Face Hub y ejecutado en CPU local | 0 € | Sin APIs de pago |
| Cómputo del pipeline | Portátiles del equipo (≥ 8 GB de RAM recomendados) | 0 € | El benchmark con `e5-base` es el paso más pesado; Google Colab o Kaggle (gratis) como plan B |
| Asistentes de IA para programar | GitHub Copilot Student (modo Auto) en OpenCode, modelos Free de OpenCode Zen, Google Antigravity (Claude Opus/Sonnet 4.6, Gemini 3.1 Pro) y Google AI Plus para estudiantes | 0 € | Créditos mensuales de Copilot y cuota semanal de Antigravity; detalle en la guía de IA gratis |
| Repo, CI y refresco periódico | GitHub (organización gratuita) + GitHub Actions | 0 € | Ilimitado en repos públicos; 2.000 min/mes en privados |
| Hosting MVP | Streamlit Community Cloud | 0 € | RAM limitada y apps que duermen si no se usan; no cargar el modelo en la app |
| Hosting Fase 3 | GitHub Pages o la web de AISC (estático) | 0 € | Sitios de hasta 1 GB y 100 GB/mes de tráfico (límites orientativos) |
| Dominio | Subdominio gratuito (`*.streamlit.app`, `*.github.io`) o la web de AISC | 0 € | Dominio propio opcional (~10 €/año) |
| Crowdsourcing (Fase 4) | Formulario con la cuenta UC3M | 0 € | RGPD: consentimiento + anonimización |
| **Total** | | **0 €** | |

Lo único que haría falta pagar es lo que queda fuera a propósito: una API con el modelo cargado para búsquedas libres, GPUs o APIs de LLM de pago.

---

## 9. Riesgos

| Riesgo | Impacto | Mitigación |
|---|---|---|
| Pocos pares enlazados en el piloto | Umbral poco fiable | Elegir el piloto por pares enlazables, no solo por pares brutos; métricas marcadas como orientativas si N < 30 |
| Catálogo destino sin descripciones o en PDF | Matching pobre | Criterio de elección en el Bloque A; parser PDF (`pdfplumber`) como plan B |
| Asimetría de longitud de textos | Coseno sesgado a la baja | Embeber campos comparables en los dos lados |
| Idiomas distintos | Similitud cruzada más baja | Modelo multilingüe + guía UC3M en EN |
| Conversión ECTS ↔ créditos locales | Propuestas con créditos incoherentes | Factor por universidad en el YAML + aviso en la UI |
| Histórico "orientativo" con errores | Umbral descolocado | Filtro MAD + revisión de los outliers |
| Cambios en la web de destino / bloqueo | Scraper roto | Caché, hashing, rate limit, `robots.txt` |
| Cambian los endpoints `cpa/*.ajax` o el HTML de la ficha (no están documentados) | Scraper UC3M roto | Tests con fichas guardadas como fixtures; plan B: enlaces del apartado "Programa" de las webs de grado de uc3m.es, o el PDF de la ficha (`generaFichaPDF`) |
| Equipo junior y a tiempo parcial | Tareas que se alargan o se quedan a medias | Tareas pequeñas con "hecho cuando"; las grandes en pareja; semana de buffer; revisión semanal |
| Código generado con IA que nadie entiende | Errores difíciles de arreglar; nadie aprende | PR revisada por otra persona; tests obligatorios; regla "no mergees lo que no entiendes" |
| Cambian o desaparecen los planes gratuitos | App caída | La producción son JSON estáticos: se pueden mover a cualquier hosting estático en minutos |
| Portátil del equipo con poca RAM | Pipeline lento o que no corre | Ejecutar en GitHub Actions o en Colab; `e5-small` necesita poca memoria |

---

## 10. Preguntas abiertas

- ~~**¿Qué grado y universidad piloto?**~~ Resuelto: Ingeniería Biomédica (estudio `257`, plan vigente `522`) × Georgia Tech (`GATECH`). Ver `docs/candidatas.md` y §3.1.
- **Factor de conversión de créditos del destino**: confirmarlo con la Oficina de Relaciones Internacionales (ORI) de la UC3M o con la universidad destino.
- **¿Repo público o privado?** Público da Actions ilimitado y encaja con una asociación, pero **no se deben publicar los temarios scrapeados** (tienen derechos de sus autores): el repo y los JSON solo llevan nombres, códigos, créditos, scores y enlaces a la fuente. La caché HTML queda en local (`.gitignore`).
- **Hosting de la Fase 3**: preguntar a AISC qué hosting tiene su web y si admite páginas estáticas.
- **División del equipo**: en la Fase 1 se trabaja sin roles fijos; cuándo y cómo se divide en subequipos se decide al terminar el MVP.
