# Buscador de Convalidaciones · AISC Madrid

Buscador de equivalencias de asignaturas para alumnos de la UC3M que se van de **movilidad no europea (MNE)**. Dado un grado y una universidad de destino, propone las asignaturas que probablemente convalidan, marca cuáles ya se aprobaron antes y cuáles sugiere la IA, y genera una propuesta en PDF para el tutor. Presupuesto: 0 €.

**Web:** http://nrgpabvjso4mfw01d3cyuvgu.178.104.232.178.sslip.io/

¿Eres alumno y quieres usar la web? Lee la **[guía para alumnos](docs/README_usuario.md)**.

Tareas de cada semana: [issues](../../issues), ya asignadas a cada pareja.

## Qué leer, en este orden

1. **[`docs/plan_trabajo.md`](docs/plan_trabajo.md)** — qué construimos, cómo trabajamos y qué hace cada pareja cada semana. **Empieza por aquí.**
2. **[`docs/Presentacion - Plan de trabajo.pdf`](docs/Presentacion%20-%20Plan%20de%20trabajo.pdf)** — lo mismo en 12 slides, para la reunión de arranque.
3. **[`docs/Guia - IA gratis para estudiantes.pdf`](docs/Guia%20-%20IA%20gratis%20para%20estudiantes.pdf)** — cómo instalar y usar OpenCode, Copilot Student, Antigravity y Google AI Plus, que son las herramientas con las que programamos.
4. **[`docs/referencia_tecnica.md`](docs/referencia_tecnica.md)** — para consultar cuando te toque una tarea: endpoints de la UC3M, tablas de resultados, decisiones técnicas.

## Equipo

Tres parejas fijas, una tarea por semana. Fran coordina además del trabajo de su pareja.

| Pareja | Quiénes | Qué lleva |
|---|---|---|
| **Datos históricos** | **Alejandra** [@kalejandra-dev](https://github.com/kalejandra-dev) (3º Datos) · **Ángela** [@angelacea](https://github.com/angelacea) (2º Datos y Teleco) | Los Excel de convalidaciones: EDA, carga, reconciliación, enlace, calibración |
| **Scraping y matching** | **Fran** [@franjifer](https://github.com/franjifer) (5º Teleco y Datos) · **Mercedes** [@MercedesCaballero](https://github.com/MercedesCaballero) (2º Datos y Teleco) | Fichas de la UC3M, catálogo del destino, embeddings, matcher, export |
| **Web** | **Héctor** [@Toriomg](https://github.com/Toriomg) (4º Informática) · **Víctor** [@victornegueruelag](https://github.com/victornegueruelag) (2º Sonido e Imagen) | Bocetos, Streamlit, PDF, prueba con usuarios |

**Piloto (grado + universidad):** universidad recomendada en `docs/candidatas.md`: **Georgia Tech** × **Ingeniería Biomédica**.

## Instalar el proyecto

Usa Git y Python 3.11. Clona el repositorio y crea un entorno virtual desde su raíz.

```bash
git clone https://github.com/AISC-Madrid/aisc-convalidaciones.git
cd aisc-convalidaciones
python -m venv .venv
```

Actívalo con `.\.venv\Scripts\Activate.ps1` en PowerShell o con `source .venv/bin/activate` en macOS/Linux. Instala el proyecto y las herramientas de desarrollo en ese entorno.

```bash
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check .
```

Si vas a calcular embeddings en esta máquina, instala también el extra con `python -m pip install -e ".[embeddings]"`.

## Ejecutar el piloto

La [arquitectura de datos](docs/architecture.md) explica cómo se combinan los catálogos y el histórico para calcular las propuestas.

Ejecuta los comandos en orden desde la raíz del repositorio, con el entorno virtual activo. Si ya tienes las dos bases preparadas y enlazadas, empieza por [generar los textos](#generar-los-textos-de-las-asignaturas).

### Descargar los datos del piloto

Usa GitHub CLI (`gh`) con una cuenta que tenga acceso al repositorio privado `AISC-Madrid/aisc-convalidaciones-data`. La primera vez, inicia sesión con `gh auth login`. Descarga la copia del equipo con este comando.

```bash
python -m src.sync.datos descargar
```

El comando recupera del último release el catálogo (`data/processed/uc3m.sqlite`) y el histórico de convalidaciones (`data/processed/historico.sqlite`). Para reproducir un release concreto, añade `--tag NOMBRE_DEL_RELEASE`.

La calibración necesita la tabla `old_to_new` y los enlaces de `historical_matches` con el catálogo de destino. Si la copia es anterior a esos pasos, sigue el apartado [Preparar los datos de origen](#preparar-los-datos-de-origen).

### Generar los textos de las asignaturas

Los dos comandos leen los catálogos de `data/processed/uc3m.sqlite`.

```bash
python -m src.embeddings.generar_corpus_uc3m
python -m src.embeddings.generar_corpus_destino
```

Cada comando escribe un archivo en `data/processed/` con una ficha por línea en formato JSON. El campo `texto` es la entrada para calcular los embeddings.

| Archivo | Fichas y contenido |
|---|---|
| `corpus_uc3m.jsonl` | Ingeniería Biomédica, planes 522 y 419, curso 2026/2027. Combina el nombre, los objetivos y el programa de las fichas en inglés. |
| `corpus_gatech.jsonl` | Asignaturas de Georgia Tech. Combina el nombre y la descripción limpia del catálogo. |

Al terminar, cada comando muestra la ruta del archivo y el número de fichas exportadas. Si repites un comando, se vuelve a escribir su JSONL con el catálogo local.

### Calcular los embeddings

Con los dos corpus generados y el extra `embeddings` instalado, ejecuta el generador.

```bash
python -m src.embeddings.generar_embeddings
```

La primera ejecución necesita conexión para descargar `intfloat/multilingual-e5-small` si el modelo aún no está en la caché local. El programa lee el campo `texto` de cada ficha y genera un vector normalizado de 384 componentes por asignatura.

El generador guarda estos archivos en `data/processed/`.

| Catálogo | Vectores | Código y nombre de la asignatura de cada fila |
|---|---|---|
| UC3M | `embeddings_uc3m.npy` | `embeddings_uc3m.json` |
| Georgia Tech | `embeddings_gatech.npy` | `embeddings_gatech.json` |

Para comprobar solo la lectura de los corpus y la escritura de los archivos, puedes añadir `--simular` al comando. Esta opción funciona sin descargar el modelo y guarda vectores aleatorios en `data/processed/simulados/`. Para calibrar el umbral y buscar equivalencias, usa los vectores reales.

### Calibrar el umbral de similitud

Con las dos bases SQLite y los cuatro archivos de embeddings reales en `data/processed/`, abre el [notebook de calibración](notebooks/04_calibration.ipynb) desde la raíz del proyecto.

```bash
python -m jupyterlab notebooks/04_calibration.ipynb
```

Selecciona el kernel del entorno virtual y ejecuta todas las celdas en orden (**Run All**). El notebook reserva algunas asignaturas de la UC3M para evaluar el buscador. Con las demás, calcula la similitud de los pares aprobados, descarta los valores atípicos bajos y toma el percentil 5 de los restantes como umbral.

Busca `Umbral` en el resumen final. En el piloto de Biomédica y Georgia Tech se obtuvo `0.8699` con 29 pares. Para la exportación, pasa el valor de tu ejecución con `--umbral` y usa el punto decimal.

Si aparece `La muestra ha cambiado`, el notebook se detiene para proteger la revisión anterior. Para revisar la nueva muestra, cambia el nombre de `docs/sugerencias_6a.csv` en tu copia local y vuelve a ejecutar las celdas. El notebook creará una hoja nueva.

### Calcular las equivalencias y guardarlas en SQLite

Usa el umbral del notebook. Este ejemplo reproduce el piloto con el valor redondeado a cuatro decimales.

```bash
python -m src.export.exportar --umbral 0.8699
```

El comando calcula las propuestas y escribe `data/processed/resultados.sqlite`. La terminal muestra cuántos precedentes y sugerencias se guardaron, qué destinos carecen de ECTS válidos y qué filas del histórico se descartaron. Al repetirlo se sustituyen las propuestas de esa combinación de grado y universidad.

Con los datos del piloto obtuvimos 38 filas de precedentes y 1.080 de sugerencias. Los recuentos pueden variar si cambian los catálogos, el histórico o el umbral.

### Preparar los resultados para MySQL

Para generar los archivos de importación a partir de la base local, ejecuta este comando.

```bash
python -m src.sync.volcar_mysql exportar --solo-resultados
```

Comprueba que el recuento de `resultados` coincide con el paso anterior. Los archivos quedan en `data/processed/`, empezando por `resultados-1.sql.gz`. El flujo local termina aquí.

### Publicar los resultados en la web

Este paso necesita un usuario de MySQL con permiso para importar, es decir, para borrar y crear tablas. (usando URL de phpMyAdmin y tu usuario.)

1. Entra en phpMyAdmin y abre la base `convalidaciones_db`.
2. En **Importar**, sube `data/processed/resultados-1.sql.gz`. Si el comando anterior generó más partes (`-2`, `-3`…), impórtalas en orden. Importar solo una deja las tablas a medias.
3. Abre la [web](http://nrgpabvjso4mfw01d3cyuvgu.178.104.232.178.sslip.io/), elige el grado y la universidad y comprueba que aparecen las propuestas.

La importación borra y vuelve a crear las tablas `combinaciones` y `resultados`. No hace falta redesplegar la web. La web guarda las consultas en caché 10 minutos, así que los cambios pueden tardar ese tiempo en verse.

### Actualizarlo todo con un comando

Con las dos bases en `data/processed/` y el extra `embeddings` instalado, este comando ejecuta todos los pasos: scraping del piloto, histórico, reconciliación, enlace, textos, embeddings y exportación.

```bash
make refresh
```

En Windows, si no tienes `make`, usa `python -m src.refresco --umbral 0.8699`. Para cambiar el umbral, `make refresh UMBRAL=0.87`.

- Si falla alguna descarga, se detiene y no exporta. Al repetirlo, la caché de `data/raw/` evita pedir lo ya descargado. Para volver a bajar una ficha, borra su HTML de la caché.
- El histórico se recarga solo si hay Excel en `data/raw/`. Si no, se usa `historico.sqlite` como está.
- Reescribe `docs/reconciliacion_pendiente.md` y `docs/enlace_pendiente.md`: revisa los cambios antes de subirlos.
- No recalibra el umbral ni publica nada. Si cambian los textos, repite la [calibración](#calibrar-el-umbral-de-similitud).

## Preparar los datos de origen

Este apartado sirve para reconstruir o actualizar la copia local. Trabaja sobre una copia de las bases y conserva los informes revisados. La carga de Excel rehace `historical_matches` y la reconciliación sustituye `old_to_new`.

1. Para actualizar los catálogos, descarga las fichas UC3M y después el destino. El segundo comando necesita que ya exista `uc3m.sqlite`. Las descargas reutilizan la caché de `data/raw/`.

   ```bash
   python -m src.scrapers.uc3m --anio 2023 2024 2025 2026
   python -m src.scrapers.destination --uni gatech
   ```

2. Si partes de los Excel oficiales, coloca los tres `.xls` de convalidaciones en `data/raw/` y ejecuta `python -m src.loaders.historical_xls`. Si ya tienes el histórico cargado, continúa con el paso 3.
3. Actualiza los códigos UC3M, enlaza las asignaturas de destino y comprueba la cobertura.

   ```bash
   python -m src.reconciliation.old_to_new
   python -m src.loaders.link_catalog
   python -m src.loaders.link_report
   ```

Revisa los casos pendientes en `docs/reconciliacion_pendiente.md` y `docs/enlace_pendiente.md`. Comprueba en `docs/tasas_enlace.md` que hay pares para calibrar y vuelve a [generar los textos](#generar-los-textos-de-las-asignaturas). Consulta el [esquema de las bases](docs/esquema_bd.md) para ver las columnas de cada tabla.

## Añadir una universidad de destino

El descargador admite varios catálogos mediante YAML. Para que el buscador calcule equivalencias de otro destino, también hay que adaptar los módulos del piloto.

1. Copia [gatech.yaml](config/scrapers/gatech.yaml) como `config/scrapers/nueva.yaml`. Asigna un `university_code` único y usa en `university_name` el nombre del histórico. Ajusta la edición, la URL con `{prefix}`, los departamentos, los selectores, el patrón del título y la conversión de créditos a ECTS.
2. Prueba `parse_catalog` con una página del nuevo destino. El lector actual trabaja con HTML estático y espera códigos como `BMED 2110` y los grupos `code`, `name`, `cmin` y `cmax` en el patrón. Si cambia el formato, adapta [destination.py](src/scrapers/destination.py) y añade casos en [test_destination.py](tests/test_destination.py). Respeta `robots.txt` y la pausa entre peticiones.
3. Con una copia del catálogo local, prueba la descarga y el enlace. Sustituye `nueva` por el nombre del YAML sin extensión. El segundo comando requiere filas de esa universidad en el histórico.

   ```bash
   python -m src.scrapers.destination --uni nueva
   python -c "from src.loaders.link_catalog import ejecutar, resumen; print(resumen(ejecutar(uni='nueva', pendientes_path='docs/enlace_nueva.md')))"
   ```

4. Comprueba en `dest_subjects` los códigos, nombres y ECTS de varias asignaturas. Revisa los alias de [link_catalog.py](src/loaders/link_catalog.py) y filtra por universidad en [link_report.py](src/loaders/link_report.py) antes de calibrar. Actualmente la consulta recoge todas las filas con `link_method` informado y podría mezclar destinos.
5. Adapta el filtro `GATECH` de [generar_corpus_destino.py](src/embeddings/generar_corpus_destino.py) y usa rutas propias para el corpus, los vectores y la hoja de revisión en el [generador](src/embeddings/generar_embeddings.py) y el [notebook](notebooks/04_calibration.ipynb). En [exportar.py](src/export/exportar.py) actualiza el nombre del destino, las consultas y las rutas de los embeddings. Conserva el piloto como opción.
6. Repite la generación, la calibración y la exportación con los datos del nuevo destino. Verifica que ambas universidades aparecen por separado en `combinaciones` y que cada propuesta corresponde al catálogo seleccionado.

## Incorporación al equipo (semana 1)

Abre una rama, añade una línea con tu nombre al final de este README y abre una **Pull Request**. Cuando te la mergeen, tu setup está hecho (tienes una [issue de setup](../../issues) asignada).

Instala también OpenCode con Copilot Student y Antigravity siguiendo la guía de `docs/`.

## Estructura del repo

```
docs/            plan de trabajo, referencia técnica, arquitectura, esquema de las bases
src/
  models/        clases Pydantic: subject.py, historical.py, match.py
  scrapers/      uc3m.py (con uc3m_client.py y uc3m_parser.py), destination.py
  loaders/       historical_xls.py, link_catalog.py, link_report.py
  reconciliation/ old_to_new.py
  embeddings/    generar_corpus_uc3m.py, generar_corpus_destino.py, texts.py,
                 generar_embeddings.py, encoder.py, index.py, consulta_adicional.py
  matching/      matcher.py, evaluation.py (la calibración está en notebooks/)
  export/        exportar.py, resultados_bd.py → tablas combinaciones y resultados
  db/            lectura.py: consultas de catálogo contra la MySQL (sin temarios)
  sync/          datos.py (bases del repo privado), volcar_mysql.py (SQL para phpMyAdmin)
web/             la web (Streamlit) y su Dockerfile; no importa nada de src/
  app.py         punto de entrada
  catalogo.py    conexión a la MySQL y pantalla Catálogo
  bd_resultados.py  lectura de combinaciones y resultados
  resultados.py     lógica de la tabla de resultados, sin Streamlit (grupos n:m como bloques)
  pdf.py         propuesta en PDF (reportlab)
  tests/
scripts/         generar_ejemplo_200.py: 200 resultados inventados para probar la web
config/scrapers/ un YAML por universidad de destino
data/            Excel, caché HTML y bases de datos: solo en local, no se sube
                 (python -m src.sync.datos descargar: BD + histórico; --todo añade caché y fichas)
tests/           pytest; fixtures en tests/fixtures/
notebooks/       EDA, reconciliación, benchmark, calibración
```
## Despliegue de la web

La web (Streamlit) está en `web/`, con un `Dockerfile` que la construye y la arranca. La imagen se construye **desde la raíz del repo** y solo lleva el código de `web/`: el catálogo y los resultados los lee de la MySQL del servidor.

| Dato | Valor |
|---|---|
| Base directory en Coolify | `/` (raíz del repo) |
| Dockerfile en Coolify | `/web/Dockerfile` |
| Puerto | `8501` |
| Variables de entorno | `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_DATABASE`, `MYSQL_USER`, `MYSQL_PASSWORD` |
| Base de datos | MySQL del servidor; usuario de solo lectura |

- Un push a la rama del webhook vuelve a desplegar.
- Los secretos MySQL se configuran en Coolify y no van en git ni en la imagen. Si la MySQL no está disponible, la web arranca igual y las pantallas Resultados y Catálogo muestran un aviso.
- Los desplegables de grado y universidad salen de la tabla `combinaciones` de la MySQL, y los resultados, de la tabla `resultados`. No hay JSON. Para publicar resultados nuevos se importan en phpMyAdmin (`python -m src.sync.volcar_mysql exportar --solo-resultados`): no hace falta redesplegar.
- Qué entra en la imagen lo decide `web/Dockerfile.dockerignore`: solo `web/` (sin tests). Nunca entran la BD, `.env` ni `data/`.
- No hace falta ninguna API key; la conexión usa el usuario de solo lectura de MySQL.

### Probar en local

Sirve para comprobar que la web arranca después de cambiar su código. Desde la raíz del repo, crea tu `.env` a partir de la plantilla. El archivo `.env` está en `.gitignore`: no lo subas nunca.

```bash
cp .env.example .env
```

Con Docker (fíjate en el `.` del final del primer comando: es el contexto):

```bash
docker build -f web/Dockerfile -t aisc-web .
docker run --rm -p 8501:8501 --env-file .env aisc-web
```

Sin Docker, con el entorno virtual del proyecto activo, que ya incluye Streamlit. La web lee las variables del entorno y no del archivo, así que hay que cargarlas antes. En macOS/Linux:

```bash
set -a; source .env; set +a
cd web
streamlit run app.py
```

En PowerShell:

```powershell
Get-Content .env | Where-Object { $_ -match '^[A-Z_]+=' } | ForEach-Object { $n, $v = $_ -split '=', 2; Set-Item "env:$n" $v }
cd web
streamlit run app.py
```

Abre http://localhost:8501. En local, Resultados y Catálogo muestran un aviso de que los datos no están disponibles, y es lo esperado: `MYSQL_HOST` es un nombre interno del servidor y la MySQL solo la alcanza la web desplegada. Si el aviso menciona `Falta configurar`, esa variable está vacía en tu `.env`. Para ver resultados reales, usa la web del servidor ([Publicar los resultados en la web](#publicar-los-resultados-en-la-web)).

Los tests de la web están en `web/tests/` y se ejecutan con el mismo `python -m pytest` de la instalación.

## Reglas cortas

- Una tarea = una rama = una Pull Request con la CI en verde, que revisa Fran o la pareja que toque.
- Toda tarea de código lleva tests. **No se mergea lo que no se entiende.**
- Dentro de la semana nadie depende de otro grupo: lo que haga falta de otros está hecho la semana anterior.
- Si te atascas más de dos días, cuéntalo en el grupo.

Setup personal: Víctor Negueruela — Python 3.11 instalado, pytest y Ruff pasan.
Setup personal: Ángela (@angelacea) — completado.
Setup perosnal: ALejandra (kalejandra-dev) - completado. 

