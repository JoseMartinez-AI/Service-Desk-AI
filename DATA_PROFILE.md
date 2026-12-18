# Controles de Calidad de Datos y Data Profile Formal

**Proyecto:** Sistema para Mejora de la Calidad de Datos en Service Desk  
**Dataset perfilado:** `data/input_tickets.csv` (`10,000` filas × `52` columnas, `8.82 MB`)  
**Módulo automatizado:** [modules/data_profile.py](modules/data_profile.py) · Vista en vivo: **🩺 Calidad de Datos** en [dashboard.py](dashboard.py)

---

## 1. Índice Global de Calidad (Data Quality Score)

| Dimensión | Puntaje | Evaluación |
|---|---:|---|
| **Completitud** (columnas clave) | **86.0%** | Alta en clave/resumen/estado/prioridad/persona; brecha en `Descripción` y `Categoría.1`. |
| **Unicidad** | **100.0%** | `0` filas idénticas, `0` claves duplicadas (`10,000` únicas). |
| **Validez / Formato** | **100.0%** | `0` fechas `Resuelta < Creada`; anomalías menores (`1` prioridad `"Medium"`, `1` clave no-ITSM, `"pendiente"` en minúscula). |
| **Taxonomía** | **82.8%** | `21.44%` de tickets en `"Otros"` y `530` con nombres fuera del catálogo oficial (homologados por equivalencias). |
| **Privacidad (post-limpieza)** | **100.0%** | **`3,594 → 0` hallazgos PII** tras `enmascarar_pii` (Ley N.° 29733). |
| **Data Quality Score Global** | **93.22 / 100** | Calidad global sólida tras aplicar los controles automatizados. |

---

## 2. Perfil de Completitud y Cardinalidad (columnas clave)

| Columna | Completos | % Completo | Nulos / Vacíos | Únicos | Estado |
|---|---:|---:|---:|---:|---|
| `Clave de incidencia` | 10,000 | 100.0% | 0 | 10,000 | Óptimo |
| `Resumen` | 10,000 | 100.0% | 0 | 6,401 | Óptimo |
| `Descripción` | 5,383 | 53.8% | 4,617 | 4,791 | Crítico |
| `Solución` | 5,968 | 59.7% | 4,032 | 4,462 | Crítico |
| `Estado` | 10,000 | 100.0% | 0 | 12 | Óptimo |
| `Prioridad` | 10,000 | 100.0% | 0 | 5 | Óptimo |
| `Tipo de Incidencia` | 10,000 | 100.0% | 0 | 5 | Óptimo |
| `Categoría.1` | 6,227 | 62.3% | 3,773 | 27 | Crítico |
| `Subcategoría` | 4,642 | 46.4% | 5,358 | 63 | Crítico |
| `Grupo resolutor (etiqueta)` | 9,423 | 94.2% | 577 | 60 | Aceptable |
| `Persona asignada` | 9,972 | 99.7% | 28 | 48 | Óptimo |
| `Creada` | 10,000 | 100.0% | 0 | 8,311 | Óptimo |
| `Resuelta` | 9,197 | 92.0% | 803 | 6,994 | Aceptable |

---

## 3. Hallazgo Cruzado: `Tipo de Incidencia` vs Vacíos en `Categoría.1` y `Descripción`

| `Tipo de Incidencia` | Total | Con `Categoría.1` | Sin `Categoría.1` | Sin `Descripción` |
|---|---:|---:|---:|---:|
| `[System] Service request` | 4,057 | 4,008 | 49 | 2,456 |
| `Subtarea` | 3,466 | 0 | **3,466** | 2,134 |
| `[System] Incident` | 2,465 | 2,219 | 246 | 27 |
| `[System] Change` | 11 | 0 | **11** | 0 |
| `Tarea` | 1 | 0 | **1** | 0 |

El **92.2% (`3,478 / 3,773`)** de los registros sin `Categoría.1` corresponde a `Subtarea`, `[System] Change` y `Tarea`; únicamente **`295`** son incidentes o requerimientos reales sin categoría.

---

## 4. Auditoría de Privacidad / PII (Antes vs Después de `limpieza.py`)

| Tipo de dato sensible | Antes (CSV crudo) | Después (limpieza) | Reducción |
|---|---:|---:|---:|
| Correos electrónicos | 1,490 | **0** | 100% |
| Direcciones IP | 1,164 | **0** | 100% |
| DNI / Códigos PE | 577 | **0** | 100% |
| Teléfonos (9 dígitos / `+51`) | 198 | **0** | 100% |
| AccountIDs Jira | 165 | **0** | 100% |
| **Total hallazgos PII** | **3,594** | **0** | **100%** |

> En cumplimiento de **R02** y la **Ley N.° 29733**, los datos sensibles del usuario final se enmascaran antes del procesamiento IA, mientras que `Grupo resolutor (etiqueta)` y `Persona asignada` (técnicos N1/N2) permanecen visibles para gestión del Supervisor de TI.

---

## 5. Controles de Calidad de Datos Implementados en el Código

1. **Validación de entrada (`modules/limpieza.py` — HU-01):** solo admite `.csv`, detecta encoding (`utf-8`, `utf-8-sig`, `latin-1`, `cp1252`), verifica columnas obligatorias, deduplica por `Clave de incidencia`, rechaza registros sin `Resumen` ni `Descripción` y exporta `tickets_rechazados.csv`.
2. **Normalización y truncado de outliers (`modules/limpieza.py` — HU-02):** conserva tildes/`ñ`, unifica categorías vía `"equivalencias"` en `data/categorias.json`, trunca descripciones extremas a `500` palabras (`10` outliers detectados/truncados en `input_tickets.csv`) y marca textos `< 3` palabras útiles como `Texto_Insuficiente` (`43` tickets → `NO_PROCESABLE`).
3. **Enmascaramiento PII (`enmascarar_pii` — R02):** normaliza símbolos y aplica regex compilados reemplazando datos sensibles por `[EMAIL]`, `[IP]`, `[DOC_ID]`, `[TELEFONO]` y `[USUARIO_SISTEMA]`.
4. **Perfilamiento automatizado y persistente (`modules/data_profile.py`, `modules/base_datos.py`, `modules/pipeline.py`):** cada ejecución del pipeline calcula y guarda `data_profile_json` en SQLite (`sesiones`).
5. **Visualización y exportación (`dashboard.py`):** nueva sección **🩺 Calidad de Datos** con gauge de *Quality Score*, puntaje por dimensión, perfil por columna, controles de formato/taxonomía, tabla cruzada por `Tipo de Incidencia`, comparativa PII antes/después, acciones recomendadas dinámicas y descarga en CSV/JSON.

---

## 6. Acciones Recomendadas Priorizadas

| Severidad | Dimensión | Hallazgo | Acción Recomendada | Impacto |
|---|---|---|---|---|
| **Alta (Controlada)** | Privacidad (Ley N.° 29733) | `3,594` hallazgos PII en CSV crudo (`0` tras limpieza). | Mantener activo el enmascaramiento antes de IA y conservar `input_tickets.csv` y `servicedesk.db` en `.gitignore`. | Cumplimiento legal y protección de datos personales (R02). |
| **Alta** | Taxonomía | `2,144` tickets (`21.44%` total; `34.43%` categorizados) usan `"Otros"`. | Ejecutar recategorización automática (HU-04), retroalimentar a técnicos N1 usando los KPIs por `Grupo resolutor` y restringir `"Otros"` en Jira. | Cumplimiento Objetivo 2 (reducción ≥ 20%) y mejora SLA. |
| **Alta** | Completitud | `3,773` sin categoría (`3,478` Subtarea/Change/Tarea; `295` Incident/Service request). | Excluir `Subtarea`/`Change`/`Tarea` de reportes de auditoría y hacer obligatorio `Categoría.1` en Jira para Incident/Service request. | Elimina falsos errores en KPIs del Supervisor. |
| **Media** | Consistencia Taxonómica | `530` registros fuera de catálogo (`Inconvenientes en aplicaciones` 424, `Equipos de Salas de Reuniones` 40, `Internet` 38, `laaS` 24, `PaaS` 4). | Homologar valores en Jira (ej. `laaS` → `IaaS`) y mantener `"equivalencias"` en `data/categorias.json`. | Evita falsos `NO_MATCH`. |
| **Media** | Calidad de Texto | Descripciones extremas > 500 palabras (máx. `3,925`). | Mantener truncado automático (`MAX_PALABRAS_DESC = 500`) y depurar logs/hilos pegados en origen. | Reduce ruido y estabiliza latencia. |
| **Media** | Calidad de Texto | `50` solo adjunto `[^...]` y `41` descripciones `< 3` palabras. | Combinar `Resumen + Descripción` y marcar insuficientes como `NO_PROCESABLE` (R03). | Previene clasificaciones sin evidencia textual. |
| **Baja** | Validez y Formato | `1` prioridad `"Medium"`, `1` clave fuera de patrón `ITSM-\d+`, `"pendiente"` en minúscula. | Estandarizar listas desplegables y validaciones de formulario en Jira. | Consistencia en filtros y reportes. |
