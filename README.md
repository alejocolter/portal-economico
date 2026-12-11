# Portal Económico

Portal personal de información y consulta sobre la economía argentina. Centraliza series
del BCRA, INDEC/Ministerio de Economía (vía datos.gob.ar) y mercado (dólares y riesgo país),
las actualiza solo y permite explorarlas, compararlas y entender qué mide cada una.

## Estructura

```
catalog/series.yaml        Catálogo: qué series hay, de dónde salen y qué significan
catalog/secciones.yaml     Menú del portal: secciones, subtemas, orden y textos de introducción
etl/
  common.py                Rutas, lectura del catálogo, cliente HTTP con reintentos
  sources/bcra.py          API Estadísticas Monetarias v4.0 del BCRA
  sources/datos_gob.py     API Series de Tiempo de datos.gob.ar
  sources/argentinadatos.py  Dólares MEP/CCL/blue y riesgo país
  db.py                    Esquema DuckDB (observaciones, metadatos, corridas, estado)
  run.py                   Corrida del ETL
  estado.py                Reporte de salud de los datos (usado para alertas)
  buscar.py                Buscador de series para sumar al catálogo
app/
  streamlit_app.py         Entrada: encabezado, buscador, menú lateral y navegación
  paginas.py               Inicio, secciones con subtemas, explorador, glosario, estado, internacional
  data.py                  Acceso a la base y al catálogo
  ui.py                    Estilos (diseño institucional) y componentes visuales
  transform.py             Transformaciones (variaciones, base 100), funciones puras
.streamlit/config.toml     Colores del tema
.github/workflows/actualizar-datos.yml   Actualización automática
```

## Uso local

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m etl.run                 # primera vez: baja toda la historia (~1 minuto)
streamlit run app/streamlit_app.py
```

## Cómo se actualiza todo automáticamente

La actualización corre en **GitHub Actions**, sin servidor propio y sin que tengas que tener
la compu prendida:

1. **Cuándo**: días hábiles a las 07:17 y 17:47 (hora argentina) y los sábados a la mañana.
   La corrida de la tarde captura lo que el BCRA publica durante el día; la de la mañana,
   lo que haya quedado. Se puede disparar a mano desde la pestaña *Actions → Actualizar datos
   → Run workflow* (con la opción de recargar toda la historia).
2. **Qué hace**: baja la base publicada en la corrida anterior, pide a cada fuente solo lo
   nuevo (releyendo las últimas semanas o meses por si la fuente corrigió datos) y vuelve a
   publicar la base en un *release* del repo llamado `data-latest`.
3. **Cómo llega a la app**: la app descarga esa base al arrancar y la refresca cada 3 horas.
4. **Qué pasa si algo falla**: cada serie se procesa por separado, así que si una fuente se
   cae el resto se actualiza igual. Además se controlan tres cosas:
   - que la fuente responda (con reintentos ante cortes momentáneos),
   - que el BCRA no haya renumerado una variable (cada serie tiene una palabra de control
     que debe aparecer en la descripción oficial),
   - que ninguna serie lleve más días sin dato nuevo que su tolerancia.

   Si algo de eso falla, el workflow **abre un issue** en el repo con el detalle (GitHub te
   avisa por mail) y lo cierra solo cuando todo vuelve a estar en orden. El mismo diagnóstico
   se ve en la pestaña *Estado de los datos* de la app.

Lo que sí requiere intervención manual: que una fuente cambie de formato o desaparezca
(pasó con las versiones 1 a 3 de la API del BCRA). En ese caso el aviso te dice qué serie
falló y alcanza con ajustar el conector o el `fuente_id` en el catálogo.

## Puesta en marcha

1. Subir este proyecto a un repo público de GitHub. En repos públicos GitHub pausa los
   workflows programados tras 60 días sin commits; para evitarlo, el workflow guarda cada
   sábado un `ESTADO.md` con el reporte de salud de los datos.
2. En *Actions*, correr **Actualizar datos** a mano una vez. Crea el release `data-latest`.
3. Publicar la app en Streamlit Community Cloud apuntando a `app/streamlit_app.py`, con este
   *secret*:
   ```toml
   GITHUB_REPO = "tu-usuario/portal-economico"
   ```
   Si el repo fuera privado, agregar además `GITHUB_TOKEN` (token fine-grained con lectura
   de Contents del repo).

## Agregar series

```bash
python -m etl.buscar "salario real"
```

Copiá el `fuente_id` que te interese, sumá una entrada en `catalog/series.yaml` con su
descripción, su `categoria` (sección) y su `subtema`, y en la próxima corrida se carga con
toda su historia y aparece sola en el menú. Para crear una sección o un subtema nuevo,
agregalo en `catalog/secciones.yaml`.

## Próximas etapas

- Calculadoras (tasa real, ajuste por CER/UVA/IPC, pesos constantes, carry trade, TIR).
- Asistente en lenguaje natural (API de Claude con acceso a la base y a las calculadoras).
- Series de INDEC sin API (scraping de planillas) y bloque global (FRED, BCE, commodities).
