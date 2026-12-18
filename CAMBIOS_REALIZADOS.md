# Registro Detallado de Cambios e Implementación Técnica

**Proyecto:** Sistema para Mejora de la Calidad de Datos en Service Desk  
**Documento de referencia:** Informe del Proyecto Integrador (Cibertec — Mesa de Ayuda Indra)  

Este documento detalla los cambios realizados en el código del proyecto, la justificación técnica de cada mejora y su trazabilidad directa frente a los objetivos, riesgos, criterios de aceptación (HU-01 a HU-09) y normas del informe del proyecto, así como la incorporación de las columnas operativas **`Grupo resolutor (etiqueta)`** y **`Persona asignada`**.

---

## 1. Matriz de Trazabilidad: Informe del Proyecto vs. Cambios Realizados

| Referencia en el Informe | Criterio / Hallazgo | Cambio Implementado | Archivo(s) |
|---|---|---|---|
| **Objetivo 1** (pág. 7) | Detectar mal categorizaciones con ≥ 80 % de precisión frente a 500 tickets etiquetados y **< 0.5 s por ticket en CPU**. | Se corrigió la calibración inflada del modelo, se vectorizó el procesamiento por lotes, se instrumentó la latencia por ticket (`Tiempo_Proceso_ms`) y se añadió `evaluar_contra_ground_truth`. | `modules/ia_categorizacion.py`, `modules/kpis.py` |
| **Objetivo 2** (pág. 7) | Reducir al menos 20 % el uso de `"Otros"` aplicando la fórmula $\frac{\%\text{ antes} - \%\text{ después}}{\%\text{ antes}} \times 100$. | Se corrigió `reduccion_uso_categoria_otros` en `kpis.py` para usar exactamente esta fórmula y se habilitó recategorización desde `"Otros"`. | `modules/kpis.py`, `modules/ia_categorizacion.py` |
| **Riesgo R01 / HU-01** (págs. 12, 17) | CSVs con duplicados, columnas faltantes o nulos. | Validación estructural de columnas, rechazo de duplicados y registros sin texto, y exportación de log descargable de filas rechazadas (`tickets_rechazados.csv`). | `modules/limpieza.py`, `dashboard.py` |
| **Riesgo R02 / Ley N.° 29733 / HU-02** (págs. 5, 12, 17-18) | Enmascarar correos, teléfonos y DNI de usuarios finales antes de la IA, **manteniendo visibles nombre y grupo resolutor de técnicos N1/N2**. | Se implementó `enmascarar_pii` (`[EMAIL]`, `[TELEFONO]`, `[DOC_ID]`, `[IP]`, `[USUARIO_SISTEMA]`) en texto libre y se conservaron `Grupo resolutor` y `Persona asignada` para gestión del Supervisor de TI. | `modules/limpieza.py`, `modules/base_datos.py` |
| **Riesgo R03 / HU-02 / HU-03** (págs. 12, 17-18) | Descripciones muy cortas (< 3 palabras) o vacías distorsionan la clasificación. | Conteo de palabras útiles (`contar_palabras_utiles`), marcado `Texto_Insuficiente` (< 3 palabras) y clasificación como `NO_PROCESABLE` en el motor IA. | `modules/limpieza.py`, `modules/ia_categorizacion.py` |
| **HU-02 — Equivalencias** (pág. 17) | Unificar categorías con diccionario de equivalencias y detectar no mapeadas. | Se añadió `"equivalencias"` en `categorias.json` (ej. `laaS` → `IaaS`, `Inconvenientes en aplicaciones` → `Aplicaciones`) y reporte de `categorias_sin_equivalencia`. | `data/categorias.json`, `modules/limpieza.py` |
| **Riesgo R05** (pág. 12) | Lentitud (> 0.5 s/ticket) o alto consumo de RAM en CPU. | Pre-vectorización única de prototipos, inferencia matricial por lotes (`_similitudes_por_lote`) y activación de HU-06 solo si similitud < 50 %. | `modules/ia_categorizacion.py` |
| **HU-04 / HU-06 / Riesgo R06** (págs. 12, 19-20) | Sugerir categoría del diccionario (≥ 50 %) o proponer nueva categoría (< 50 %) evitando categorías redundantes. | Se implementó `GeneradorCategorias` para similitud < 50 % con verificación de similitud frente al diccionario actual (`alerta_duplicado`). | `modules/ia_categorizacion.py`, `modules/base_datos.py` |
| **Riesgo R07** (pág. 12) | Diferencias entre cálculo de KPIs en dashboard y criterios de negocio. | Alineación matemática de `reduccion_uso_categoria_otros` y separación de tickets sin categoría original (`PROCESO_4_ASIGNACION_INICIAL`) respecto a errores humanos (`PROCESO_3_CORRECCION`). | `modules/kpis.py`, `modules/ia_categorizacion.py` |
| **HU-08** (págs. 20-21) | Dashboard Streamlit con precisión, `% < 0.5s`, reducción de `"Otros"`, cobertura generativa y filtros por fecha y estado. | Se agregaron tarjetas/KPIs de latencia y cobertura generativa, caché `@st.cache_data`, filtros por rango de fechas, estado, grupo resolutor y persona asignada. | `dashboard.py`, `modules/kpis.py` |
| **HU-09** (pág. 21) | Pantalla de revisión para Aprobar, Rechazar o Posponer nuevas categorías, con alerta de duplicados y log de cambios. | Tabla `sugerencias_categorias` en SQLite y nueva pestaña **Revisar Sugerencias** en Streamlit que actualiza `categorias.json` al aprobar. | `modules/base_datos.py`, `dashboard.py` |
| **Retroalimentación N1/N2 + Requerimiento adicional** (págs. 3-4, 10, 12) | Incorporar `Grupo resolutor (etiqueta)` y `Persona asignada` en BD, análisis y datos de prueba. | Limpieza preservando siglas, migración segura en SQLite, análisis por grupo/técnico en KPIs/Dashboard y generador sintético `generar_datos_demo.py`. | `modules/limpieza.py`, `modules/base_datos.py`, `modules/kpis.py`, `dashboard.py`, `generar_datos_demo.py` |
| **DoD HU-02 / HU-03 / HU-08** (págs. 18, 20) | Exigencia de pruebas unitarias automatizadas. | Creación de suite de pruebas unitarias e integración (`unittest` / compatible con `pytest`). | `tests/test_sistema.py` |

---

## 2. Detalle de Cambios por Archivo y Justificación

### 2.1. Configuración Centralizada — `modules/config.py`
* **Qué se hizo:** Se creó un módulo único con las rutas base (`ROOT_DIR`, `DATA_DIR`, `DB_DEFAULT`, `CATEGORIAS_DEFAULT`), los umbrales del negocio (`UMBRAL_PRECISION = 0.80`, `UMBRAL_SUGERENCIA_DICT = 0.50`, `MIN_PALABRAS_UTILES = 3`, `LATENCIA_OBJETIVO_MS = 500.0`) y `configurar_logging()`.
* **Por qué:** Antes existían rutas duplicadas (`modules/data/` en `pipeline.py` vs `data/` en `dashboard.py` y `base_datos.py`) y llamadas repetidas a `logging.basicConfig()` en cada archivo. Centralizar la configuración garantiza que todo el pipeline y el dashboard lean y escriban en la misma base SQLite y usen los mismos umbrales.

### 2.2. Diccionario Taxonómico y Equivalencias — `data/categorias.json`
* **Qué se hizo:** Se mantuvo la lista oficial de 23 categorías y `categorias_otros`, y se agregó la sección `"equivalencias"` mapeando variantes detectadas en `data/input_tickets.csv`:
  * `"laaS"` / `"laas"` / `"iaas"` → `"IaaS"`
  * `"PaaS"` / `"paas"` → `"IaaS"`
  * `"Inconvenientes en aplicaciones"` → `"Aplicaciones"`
  * `"Equipos de Salas de Reuniones"` → `"Equipos y accesorios microinformáticos"`
  * `"Internet"` → `"Red Wifi"`
* **Por qué:** Al analizar `data/input_tickets.csv` (10,000 filas), se detectaron categorías escritas con errores tipográficos (`laaS` con `l` minúscula) o nombres no homologados (`Inconvenientes en aplicaciones` con 424 registros) que provocaban falsos errores en la auditoría. Esto da cumplimiento directo a **HU-02**.

### 2.3. Limpieza, Privacidad (Ley N.° 29733) y Columnas Operativas — `modules/limpieza.py`
* **Qué se hizo:**
  1. **Enmascaramiento PII (`enmascarar_pii`):** antes de guardar `tickets_limpios.csv` o enviar textos al modelo, se reemplazan correos electrónicos y enlaces `mailto:` por `[EMAIL]`, direcciones IPv4 por `[IP]`, identificadores `accountid` de Jira por `[USUARIO_SISTEMA]`, DNIs/códigos `PE...` por `[DOC_ID]` y números telefónicos por `[TELEFONO]`. También se limpian etiquetas de adjuntos `[^archivo]` y saludos repetitivos.
  2. **Soporte para `Grupo resolutor (etiqueta)` y `Persona asignada`:** se agregaron a `COLUMNAS_REQUERIDAS` y `_detectar_columnas` con alias tolerantes, además de `Subcategoría`. Se creó `_limpiar_campo_asignacion` para limpiar espacios y rellenar nulos con `"No asignado"`, **sin aplicar `.str.title()`**.
  3. **Homologación y control de texto corto:** se aplica `"equivalencias"` de `categorias.json`, se registra `categorias_sin_equivalencia` para revisión del Product Owner, y se calcula `Palabras_Utiles` marcando `Texto_Insuficiente = True` cuando hay `< 3` palabras útiles.
  4. **Validación estructural y log de rechazados:** se valida extensión `.csv`, opcionalmente `validar_estricto` sobre columnas obligatorias, y se registran filas sin clave, duplicadas o sin `Resumen` ni `Descripción` en `df.attrs["rechazados"]` y `tickets_rechazados.csv`.
* **Por qué:**
  * En la versión previa, `tickets_limpios.csv` almacenaba correos, teléfonos e IPs reales sin enmascarar, incumpliendo **R02** y la **Ley N.° 29733**.
  * Aplicar `.str.title()` a `Grupo resolutor (etiqueta)` habría deformado códigos operativos como `MDA-N01-INDRA` a `Mda-N01-Indra`.
  * Conservar `Grupo resolutor` y `Persona asignada` visibles responde exactamente a la mitigación de **R02** (*"manteniendo visibles únicamente nombre y grupo resolutor de técnicos N1/N2 para gestión del Supervisor de TI"*).

### 2.4. Motor IA Semántico, Calibración, Latencia y HU-06 — `modules/ia_categorizacion.py`
* **Qué se hizo:**
  1. **Corrección del sesgo de calibración:** se eliminó la normalización min-max por ticket `(similitudes - sim_min) / (sim_max - sim_min)` y el desplazamiento `0.60 + 0.40 * x`, sustituyéndolo por `_calibrar_similitud(sim_raw, margen)` con curva racional anclada en `0.0` y ajuste por margen `Top1 - Top2`.
  2. **Motor híbrido multi-prototipo por lotes (`evaluar_lote`):** cada categoría usa prototipos semánticos específicos (`PROTOTIPOS_CATEGORIA`) con TF-IDF de palabra `(1, 2)` (filtrando stopwords funcionales) + refuerzo de subpalabras `char_wb (3, 5)` condicionado a coincidencia léxica mínima (`sim_word >= 0.04`). Mantiene soporte opcional de `SentenceTransformer` local si está disponible, registrando en BD el nombre real del motor ejecutado.
  3. **Medición real de latencia:** reemplaza `df.iterrows()` por transformación matricial por lotes y mide `Tiempo_Proceso_ms` por ticket.
  4. **Separación de flujos y exclusión de sesgo:**
     * `NO_PROCESABLE` para tickets con `Texto_Insuficiente` (R03, HU-03).
     * `PROCESO_4_ASIGNACION_INICIAL` para tickets con `Categoria` vacía (evitando contar 1,626 vacíos como errores humanos en Proceso 3).
     * `GeneradorCategorias` (**HU-06**) para tickets con similitud `< 50 %`, proponiendo nueva categoría y verificando similitud contra el diccionario actual (`es_duplicado`, `categoria_similar`) para mitigar **R06**.
     * `Grupo resolutor` y `Persona asignada` **no** ingresan a `_similitudes_por_lote` para evitar *data leakage* o sesgos por técnico.
* **Por qué:** La fórmula anterior garantizaba `>= 88 %` de confianza a cualquier ticket con una sola palabra coincidente (`94.95 %` promedio artificial en Sesión 4), impidiendo detectar casos ambiguos (`50 % - 79 %`) o fuera de diccionario (`< 50 %`).

### 2.5. Base de Datos SQLite y Flujo HU-09 — `modules/base_datos.py`
* **Qué se hizo:**
  1. **Migración segura (`_migrar_columnas_tickets`):** inspecciona `PRAGMA table_info(tickets)` al inicializar `GestorDB` y agrega mediante `ALTER TABLE` las columnas `subcategoria_original`, `grupo_resolutor`, `persona_asignada`, `tiempo_proceso_ms` y `origen_sugerencia`, más índices por grupo y persona.
  2. **Inserción masiva optimizada:** `guardar_sesion` reemplaza `df.iterrows()` por `df.to_dict("records")` y guarda el nombre real del modelo usado.
  3. **Persistencia HU-06 / HU-09:** se creó la tabla `sugerencias_categorias` y los métodos `guardar_sugerencias`, `obtener_sugerencias` y `actualizar_estado_sugerencia` (que al aprobar una propuesta la incorpora a `data/categorias.json`).
  4. Se eliminaron métodos sin uso (`obtener_todos_tickets`, `obtener_ultima_sesion_id`, `estadisticas_globales`).
* **Por qué:** La base `data/servicedesk.db` ya contenía 4 sesiones previas; sin migración por `ALTER TABLE`, las inserciones con las nuevas columnas habrían fallado. Además, la tabla de sugerencias cierra el ciclo **HU-06 → HU-09** descrito en el informe.

### 2.6. Indicadores Clave y Evaluación — `modules/kpis.py`
* **Qué se hizo:**
  1. **Fórmula oficial de reducción de `"Otros"`:** `reduccion_uso_categoria_otros` ahora calcula `((pct_otros_antes - pct_otros_post) / pct_otros_antes) * 100`, en lugar de copiar `tasa_exito_recategorizacion_otros`.
  2. **KPIs nuevos del informe:** categoría `Rendimiento` (`tiempo_promedio_ticket_ms`, `pct_tickets_menor_500ms`), categoría `Generativo` (`total_nuevas_categorias_sugeridas`, `cobertura_modelo_generativo`) y conteo explícito de `total_tickets_sin_categoria_inicial` y `total_tickets_no_procesables`.
  3. **Desempeño operativo:** función `kpis_por_grupo_y_persona` para medir `Total_Tickets`, `Tasa_Match_%`, `Pct_Otros_%`, `Tasa_Error_%` y `Precision_Media_%` por `Grupo resolutor` y `Persona asignada`.
  4. **Validación frente a Golden Set:** función `evaluar_contra_ground_truth` para calcular la fórmula del Objetivo 1 ($\frac{\text{Mal categorizados bien detectados}}{\text{Total real}} \times 100$) frente a tickets etiquetados manualmente.
  5. Se eliminó `resumen_ejecutivo` por no utilizarse.
* **Por qué:** Evita discrepancias con los criterios de negocio del informe (**R07**), habilita la medición pendiente de `< 0.5 s` (pág. 22 del informe) y entrega métricas accionables por grupo resolutor y técnico.

### 2.7. Orquestación del Pipeline — `modules/pipeline.py`
* **Qué se hizo:** Se unificó `RUTA_DATOS` hacia `DATA_DIR`, se integró `CategorizadorIA.evaluar_lote`, se persisten las sugerencias HU-06 en SQLite, se incluyeron `Grupo resolutor`, `Persona asignada`, `Subcategoria`, `Origen_Sugerencia` y `Tiempo_Proceso_ms` en el CSV exportado, y se retornan `df_rechazados` y `sugerencias_hu06`.
* **Por qué:** Elimina la escritura dispersa en `modules/data/` y asegura trazabilidad completa desde la ingesta hasta la exportación y revisión humana.

### 2.8. Interfaz Streamlit — `dashboard.py`
* **Qué se hizo:**
  1. **Caché y no sobrescritura:** decoradores `@st.cache_data` para lecturas de SQLite (invalidados al procesar CSV o revisar sugerencias) y almacenamiento de archivos subidos con timestamp.
  2. **Filtros HU-08 y operativos:** filtros en `Dashboard Principal` por rango de fechas, estado, `Grupo resolutor` y `Persona asignada`, además de filtros equivalentes y búsqueda de texto en `Explorar Tickets`.
  3. **Visualizaciones nuevas:** tarjetas de `% Tickets < 0.5s` y reducción relativa de `"Otros"`, y pestañas de **Desempeño por Grupo Resolutor** y **Persona Asignada (N1/N2)**.
  4. **Nueva página `🏷️ Revisar Sugerencias` (HU-09):** permite filtrar propuestas pendientes, visualizar alertas de duplicado (R06) y **Aprobar**, **Rechazar** o **Posponer** registrando responsable y fecha.
  5. **Log de rechazados (HU-01):** botón de descarga de `tickets_rechazados` al procesar un CSV cuando existan filas excluidas.
* **Por qué:** Completa las vistas pendientes del Sprint Backlog (HU-01, HU-08, HU-09) y optimiza el rendimiento de la interfaz.

### 2.9. Generador Sintético y Pruebas Automatizadas — `generar_datos_demo.py` y `tests/test_sistema.py`
* **Qué se hizo:**
  * Se implementó `generar_datos_demo.py` (referenciado en el `README.md` original pero inexistente), generando tickets ficticios con `Grupo resolutor (etiqueta)`, `Persona asignada`, casos `"Otros"`, errores manuales, sin categoría, casos fuera de diccionario (HU-06) y ejemplos con PII sintético.
  * Se creó `tests/test_sistema.py` con 7 pruebas que cubren: enmascaramiento PII, limpieza con preservación de grupo/persona y equivalencias, no-sesgo de IA y activación HU-06, migración segura de SQLite + aprobación HU-09, fórmulas KPI + métricas por grupo y ejecución end-to-end del pipeline.
* **Por qué:** Cumple el *Definition of Done* de pruebas unitarias (HU-02, HU-03) y garantiza que el sistema pueda probarse sin exponer datos reales de Indra o sus usuarios finales.

### 2.10. Limpieza de Archivos Innecesarios
* **Qué se eliminó:**
  * Carpeta duplicada `modules/data/` (`tickets_limpios.csv` con PII sin enmascarar y 2 CSVs antiguos de resultados).
  * CSVs residuales en `data/` (`tickets_categorizados_20260614_204355.csv` y `tickets_limpios.csv` de prueba).
  * Funciones muertas ya mencionadas en `base_datos.py`, `ia_categorizacion.py`, `kpis.py`, `limpieza.py` y `dashboard.py`.
* **Por qué:** Mantener el entregable limpio, sin archivos duplicados ni exposición accidental de datos personales en copias obsoletas.

---

## 3. Verificación Ejecutada

Tras el último cambio se verificó:
1. Compilación sin errores (`py_compile`) de `dashboard.py`, `generar_datos_demo.py` y todos los módulos en `modules/`.
2. Migración de `data/servicedesk.db` conservando intactas las 4 sesiones históricas existentes.
3. Ejecución completa de `.\my_env\Scripts\python.exe -m unittest discover -s tests -v`: **7/7 pruebas aprobadas (`OK`)**.

---

## 4. Comandos de Ejecución (Windows PowerShell)

```powershell
# 1. Iniciar el Dashboard Streamlit
.\my_env\Scripts\python.exe -m streamlit run dashboard.py

# 2. Ejecutar pruebas unitarias e integración
.\my_env\Scripts\python.exe -m unittest discover -s tests -v

# 3. Generar dataset sintético de demostración
.\my_env\Scripts\python.exe generar_datos_demo.py --n 150 --out data/tickets_demo_sintetico.csv

# 4. Ejecutar el pipeline por consola
.\my_env\Scripts\python.exe -c "from modules.pipeline import ejecutar_pipeline; r = ejecutar_pipeline('data/tickets_demo_sintetico.csv'); print('Sesión:', r['sesion_id'], '| Tickets:', len(r['df_final']))"
```
