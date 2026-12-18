"""
Módulo de Perfilamiento y Controles de Calidad de Datos (Data Profile)
======================================================================
Evalúa la calidad de un dataset de tickets antes y después de limpieza
en seis dimensiones: Completitud, Unicidad, Validez/Formato, Consistencia
Taxonómica/Temporal, Calidad de Texto (outliers) y Privacidad (PII).
Genera además una lista priorizada de acciones recomendadas.
"""

import json
import logging
import re
from pathlib import Path
import numpy as np
import pandas as pd

try:
    from .config import (
        CATEGORIAS_DEFAULT,
        CATEGORIAS_OTROS,
        MAX_PALABRAS_DESC,
        MIN_PALABRAS_UTILES,
        configurar_logging,
    )
except ImportError:
    from modules.config import (
        CATEGORIAS_DEFAULT,
        CATEGORIAS_OTROS,
        MAX_PALABRAS_DESC,
        MIN_PALABRAS_UTILES,
        configurar_logging,
    )

configurar_logging()
logger = logging.getLogger("DATA_PROFILE")

# Patrones para auditoría de PII (Ley N.° 29733)
_PATRONES_PII = {
    "Correos electrónicos": re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"),
    "Direcciones IP": re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    "DNI / Códigos PE": re.compile(r"\b(?:DNI|CE|RUC|PE)\s*[:#\-]?\s*\d{7,12}\b", re.IGNORECASE),
    "Teléfonos (9 dígitos / +51)": re.compile(r"(?:\+?51[\s\-]?)?\b9\d{2}[\s\-]?\d{3}[\s\-]?\d{3}\b"),
    "AccountIDs Jira": re.compile(r"accountid:[a-zA-Z0-9:\-]+", re.IGNORECASE),
}

_RE_SOLO_ADJUNTO = re.compile(r"^\s*\[\^[^\]]+\]\s*$")
_RE_PALABRA = re.compile(r"[a-zA-ZáéíóúÁÉÍÓÚñÑüÜ]{2,}")
_RE_CLAVE_ITSM = re.compile(r"^[A-Z]+-\d+$")


def _buscar_col(df: pd.DataFrame, candidatos: list[str]) -> str | None:
    """Devuelve el nombre real de la primera columna que coincida (case-insensitive)."""
    cols_lower = {c.strip().lower(): c for c in df.columns}
    for cand in candidatos:
        if cand.lower() in cols_lower:
            return cols_lower[cand.lower()]
    return None


def _contar_pii_df(df: pd.DataFrame, columnas_texto: list[str]) -> dict[str, int]:
    """Cuenta cuántos registros contienen cada tipo de dato sensible (PII)."""
    conteos = {nombre: 0 for nombre in _PATRONES_PII}
    cols_exist = [c for c in columnas_texto if c in df.columns]
    if not cols_exist or df.empty:
        return conteos

    texto_combinado = df[cols_exist].fillna("").astype(str).agg(" ".join, axis=1)
    for nombre, patron in _PATRONES_PII.items():
        conteos[nombre] = int(texto_combinado.str.contains(patron, regex=True).sum())
    return conteos


def _cargar_taxonomia_json(ruta_categorias: str = None) -> tuple[set[str], dict[str, str]]:
    ruta = Path(ruta_categorias) if ruta_categorias else CATEGORIAS_DEFAULT
    if not ruta.exists():
        return set(), {}
    with open(ruta, "r", encoding="utf-8") as f:
        datos = json.load(f)
    cats = set(datos.get("categorias", []))
    equiv = {k.strip().lower(): v for k, v in datos.get("equivalencias", {}).items()}
    return cats, equiv


def _estado_completitud(pct: float) -> str:
    if pct >= 95.0:
        return "Óptimo"
    if pct >= 70.0:
        return "Aceptable"
    return "Crítico"


def _parsear_fechas(serie: pd.Series) -> pd.Series:
    """Parsea fechas de Jira DD/MM/YYYY HH:MM con fallback ISO/flexible."""
    parsed = pd.to_datetime(serie, format="%d/%m/%Y %H:%M", errors="coerce")
    mask_nat = parsed.isna() & serie.notna()
    if mask_nat.any():
        parsed.loc[mask_nat] = pd.to_datetime(serie.loc[mask_nat], dayfirst=True, errors="coerce")
    return parsed


def generar_data_profile(
    df_raw: pd.DataFrame,
    df_limpio: pd.DataFrame = None,
    ruta_categorias: str = None,
) -> dict:
    """
    Genera un Data Profile completo del dataset (y comparativa post-limpieza si se provee df_limpio)
    junto con una lista priorizada de acciones recomendadas.
    """
    n_filas = len(df_raw)
    n_cols = len(df_raw.columns)

    if n_filas == 0:
        return {
            "resumen_general": {"total_filas": 0, "total_columnas": n_cols, "quality_score": 0.0},
            "perfil_columnas": [],
            "controles_formato": {},
            "taxonomia": {},
            "calidad_texto": {},
            "auditoria_pii": {},
            "tabla_cruzada_tipo": [],
            "acciones_recomendadas": [],
        }

    # ── 1. Unicidad y Resumen General ────────────────────────────────────────
    col_clave = _buscar_col(df_raw, ["Clave de incidencia", "clave", "id_ticket", "ticket", "id"])
    col_resumen = _buscar_col(df_raw, ["Resumen", "summary", "titulo", "título", "asunto"])
    col_desc = _buscar_col(df_raw, ["Descripción", "descripcion", "description", "detalle"])
    col_sol = _buscar_col(df_raw, ["Solución", "solucion", "solution"])
    col_cat = _buscar_col(df_raw, ["Categoría.1", "categoria.1", "Categoría", "Categoria", "category"])
    col_subcat = _buscar_col(df_raw, ["Subcategoría", "Subcategoria", "subcategoria", "subcategory"])
    col_tipo = _buscar_col(df_raw, ["Tipo de Incidencia", "tipo de incidencia", "tipo"])
    col_estado = _buscar_col(df_raw, ["Estado", "status"])
    col_prio = _buscar_col(df_raw, ["Prioridad", "priority"])
    col_creada = _buscar_col(df_raw, ["Creada", "fecha_creacion", "created"])
    col_resuelta = _buscar_col(df_raw, ["Resuelta", "fecha_resolucion", "resolved"])

    filas_dup_exactas = int(df_raw.duplicated().sum())
    claves_dup = int(df_raw[col_clave].duplicated().sum()) if col_clave else 0
    claves_unicas = int(df_raw[col_clave].nunique(dropna=True)) if col_clave else 0
    claves_nulas = int(df_raw[col_clave].isna().sum()) if col_clave else 0

    # ── 2. Perfil por columna ────────────────────────────────────────────────
    perfil_columnas = []
    pct_completitud_list = []
    cols_gt_50_nulos = 0
    cols_gt_80_nulos = 0

    for col in df_raw.columns:
        s = df_raw[col]
        vacios_mask = s.isna() | (s.astype(str).str.strip() == "")
        nulos_vacios = int(vacios_mask.sum())
        no_nulos = n_filas - nulos_vacios
        pct_comp = round(no_nulos / n_filas * 100, 2)
        unicos = int(s[~vacios_mask].nunique()) if no_nulos > 0 else 0
        pct_unic = round(unicos / no_nulos * 100, 2) if no_nulos > 0 else 0.0

        if no_nulos > 0:
            vc = s[~vacios_mask].astype(str).value_counts()
            top_val = str(vc.index[0])[:60]
            top_frec = int(vc.iloc[0])
        else:
            top_val, top_frec = "", 0

        if (100 - pct_comp) > 50:
            cols_gt_50_nulos += 1
        if (100 - pct_comp) > 80:
            cols_gt_80_nulos += 1

        pct_completitud_list.append(pct_comp)
        perfil_columnas.append({
            "columna": col,
            "tipo_dato": str(s.dtype),
            "no_nulos": no_nulos,
            "nulos_vacios": nulos_vacios,
            "pct_completitud": pct_comp,
            "valores_unicos": unicos,
            "pct_unicidad": pct_unic,
            "valor_frecuente": top_val,
            "frecuencia_top": top_frec,
            "estado_calidad": _estado_completitud(pct_comp),
        })

    # Completitud promedio en columnas operativas clave
    cols_clave_comp = [
        p["pct_completitud"] for p in perfil_columnas
        if p["columna"] in {c for c in [col_clave, col_resumen, col_desc, col_cat, col_estado, col_prio] if c}
    ]
    completitud_clave_media = round(float(np.mean(cols_clave_comp)), 2) if cols_clave_comp else 0.0

    # ── 3. Controles de Validez, Formato y Consistencia Temporal ─────────────
    claves_invalidas = 0
    if col_clave:
        claves_invalidas = int((~df_raw[col_clave].fillna("").astype(str).str.strip().str.match(_RE_CLAVE_ITSM)).sum())

    prioridades_atipicas = {}
    if col_prio:
        vc_prio = df_raw[col_prio].fillna("NULO").astype(str).str.strip().value_counts()
        patron_prio = {"P1", "P2", "P3", "P4"}
        if any(k in patron_prio for k in vc_prio.index):
            prioridades_atipicas = {k: int(v) for k, v in vc_prio.items() if k not in patron_prio}

    estados_inconsistentes_case = []
    if col_estado:
        estados_unicos = [str(e).strip() for e in df_raw[col_estado].dropna().unique()]
        estados_inconsistentes_case = sorted([e for e in estados_unicos if e and e[0].islower()])

    fechas_info = {
        "creada_parseables": 0,
        "resuelta_parseables": 0,
        "rango_creada": "",
        "inconsistencias_resuelta_menor_creada": 0,
    }
    if col_creada:
        s_creada = _parsear_fechas(df_raw[col_creada])
        fechas_info["creada_parseables"] = int(s_creada.notna().sum())
        if s_creada.notna().any():
            fechas_info["rango_creada"] = f"{s_creada.min().strftime('%Y-%m-%d')} → {s_creada.max().strftime('%Y-%m-%d')}"
        if col_resuelta:
            s_resuelta = _parsear_fechas(df_raw[col_resuelta])
            fechas_info["resuelta_parseables"] = int(s_resuelta.notna().sum())
            fechas_info["inconsistencias_resuelta_menor_creada"] = int(
                (s_creada.notna() & s_resuelta.notna() & (s_resuelta < s_creada)).sum()
            )

    controles_formato = {
        "claves_formato_invalido": claves_invalidas,
        "prioridades_atipicas": prioridades_atipicas,
        "estados_minuscula_inicial": estados_inconsistentes_case,
        "fechas": fechas_info,
    }

    # ── 4. Consistencia Taxonómica y Tabla Cruzada por Tipo de Incidencia ────
    cats_validas, equiv_lower = _cargar_taxonomia_json(ruta_categorias)
    no_canonicas = []
    total_otros = 0
    pct_otros_total = 0.0
    pct_otros_categorizados = 0.0
    sin_cat_total = 0
    subcat_no_aplica = 0
    subcat_otros = 0

    if col_cat:
        s_cat = df_raw[col_cat].fillna("").astype(str).str.strip()
        sin_cat_total = int((s_cat == "").sum())
        s_cat_llena = s_cat[s_cat != ""]
        if cats_validas:
            vc_no_canon = s_cat_llena[~s_cat_llena.isin(cats_validas)].value_counts()
            for cat_nom, cnt in vc_no_canon.items():
                no_canonicas.append({
                    "categoria_origen": cat_nom,
                    "cantidad": int(cnt),
                    "equivalencia": equiv_lower.get(cat_nom.lower(), "SIN EQUIVALENCIA"),
                })
        total_otros = int(s_cat.isin(CATEGORIAS_OTROS).sum())
        pct_otros_total = round(total_otros / n_filas * 100, 2)
        pct_otros_categorizados = round(total_otros / len(s_cat_llena) * 100, 2) if len(s_cat_llena) > 0 else 0.0

    if col_subcat:
        s_sub = df_raw[col_subcat].fillna("").astype(str).str.strip()
        subcat_no_aplica = int((s_sub.str.lower() == "no aplica").sum())
        subcat_otros = int((s_sub.str.lower() == "otros").sum())

    taxonomia = {
        "sin_categoria": sin_cat_total,
        "pct_sin_categoria": round(sin_cat_total / n_filas * 100, 2),
        "tickets_otros": total_otros,
        "pct_otros_total": pct_otros_total,
        "pct_otros_categorizados": pct_otros_categorizados,
        "categorias_no_canonicas": no_canonicas,
        "total_no_canonicas": sum(x["cantidad"] for x in no_canonicas),
        "sin_equivalencia_count": sum(1 for x in no_canonicas if x["equivalencia"] == "SIN EQUIVALENCIA"),
        "subcat_no_aplica": subcat_no_aplica,
        "subcat_otros": subcat_otros,
    }

    tabla_cruzada_tipo = []
    sin_cat_incidentes_req = sin_cat_total
    if col_tipo and col_cat and col_desc:
        tmp = pd.DataFrame({
            "tipo": df_raw[col_tipo].fillna("NULO").astype(str),
            "sin_cat": df_raw[col_cat].fillna("").astype(str).str.strip() == "",
            "sin_desc": df_raw[col_desc].fillna("").astype(str).str.strip() == "",
        })
        grp = tmp.groupby("tipo", as_index=False).agg(
            total=("sin_cat", "count"),
            sin_categoria=("sin_cat", "sum"),
            sin_descripcion=("sin_desc", "sum"),
        )
        grp["con_categoria"] = grp["total"] - grp["sin_categoria"]
        grp["pct_sin_categoria"] = (grp["sin_categoria"] / grp["total"] * 100).round(1)
        tabla_cruzada_tipo = grp.sort_values("total", ascending=False).to_dict("records")

        mask_real = tmp["tipo"].str.lower().str.contains("incident|service request|incidente|requerimiento", regex=True)
        sin_cat_incidentes_req = int((mask_real & tmp["sin_cat"]).sum())
    taxonomia["sin_categoria_en_incident_o_request"] = sin_cat_incidentes_req

    # ── 5. Calidad de Texto y Outliers ───────────────────────────────────────
    s_desc = df_raw[col_desc].fillna("").astype(str) if col_desc else pd.Series([""] * n_filas)
    s_res = df_raw[col_resumen].fillna("").astype(str) if col_resumen else pd.Series([""] * n_filas)

    ambos_vacios = int(((s_desc.str.strip() == "") & (s_res.str.strip() == "")).sum())
    solo_adjunto = int(s_desc.str.match(_RE_SOLO_ADJUNTO).sum())
    wc_desc = s_desc.apply(lambda t: len(_RE_PALABRA.findall(t)))
    wc_desc_pos = wc_desc[wc_desc > 0]
    cortas_lt3 = int(((wc_desc > 0) & (wc_desc < MIN_PALABRAS_UTILES)).sum())
    outliers_largos = int((wc_desc > MAX_PALABRAS_DESC).sum())

    if len(wc_desc_pos) > 0:
        q = np.quantile(wc_desc_pos, [0.25, 0.50, 0.75, 0.95, 1.0])
        desc_stats = {
            "p25": int(q[0]),
            "mediana": int(q[1]),
            "p75": int(q[2]),
            "p95": int(q[3]),
            "max": int(q[4]),
        }
    else:
        desc_stats = {"p25": 0, "mediana": 0, "p75": 0, "p95": 0, "max": 0}

    calidad_texto = {
        "ambos_vacios": ambos_vacios,
        "solo_adjunto": solo_adjunto,
        "descripciones_cortas_lt3": cortas_lt3,
        "outliers_mayores_max_palabras": outliers_largos,
        "umbral_outlier_palabras": MAX_PALABRAS_DESC,
        "estadisticos_desc_palabras": desc_stats,
    }

    # ── 6. Auditoría de Privacidad / PII (Antes vs Después) ──────────────────
    cols_texto_raw = [c for c in [col_resumen, col_desc, col_sol] if c]
    pii_antes = _contar_pii_df(df_raw, cols_texto_raw)

    pii_despues = None
    if df_limpio is not None and not df_limpio.empty:
        cols_texto_limpio = [c for c in ["Resumen", "Descripción", "Solución"] if c in df_limpio.columns]
        pii_despues = _contar_pii_df(df_limpio, cols_texto_limpio)

    total_pii_antes = sum(pii_antes.values())
    total_pii_despues = sum(pii_despues.values()) if pii_despues is not None else None
    auditoria_pii = {
        "antes": pii_antes,
        "despues": pii_despues,
        "total_hallazgos_antes": total_pii_antes,
        "total_hallazgos_despues": total_pii_despues,
    }

    # ── 7. Data Quality Score (0 - 100) ──────────────────────────────────────
    score_completitud = completitud_clave_media  # 0 - 100
    score_unicidad = max(0.0, 100.0 - (claves_dup + filas_dup_exactas) / n_filas * 100.0)
    anomalias_validez = (
        claves_invalidas
        + sum(prioridades_atipicas.values())
        + fechas_info["inconsistencias_resuelta_menor_creada"]
        + taxonomia["sin_equivalencia_count"]
    )
    score_validez = max(0.0, 100.0 - (anomalias_validez / n_filas * 100.0) * 5.0)
    score_taxonomia = max(0.0, 100.0 - pct_otros_total * 0.8)
    # Si se midió post-limpieza, premia eliminación total de PII
    if total_pii_despues is not None and total_pii_antes > 0:
        score_privacidad = max(0.0, 100.0 - (total_pii_despues / total_pii_antes) * 100.0)
    elif total_pii_antes == 0:
        score_privacidad = 100.0
    else:
        score_privacidad = max(0.0, 100.0 - min(100.0, (total_pii_antes / n_filas) * 100.0))

    quality_score = round(
        0.30 * score_completitud
        + 0.20 * score_unicidad
        + 0.20 * score_validez
        + 0.15 * score_taxonomia
        + 0.15 * score_privacidad,
        2,
    )

    resumen_general = {
        "total_filas": n_filas,
        "total_columnas": n_cols,
        "filas_duplicadas_exactas": filas_dup_exactas,
        "claves_unicas": claves_unicas,
        "claves_duplicadas": claves_dup,
        "claves_nulas": claves_nulas,
        "columnas_gt_50_nulos": cols_gt_50_nulos,
        "columnas_gt_80_nulos": cols_gt_80_nulos,
        "completitud_clave_media_pct": completitud_clave_media,
        "quality_score": quality_score,
        "dimensiones_score": {
            "Completitud": round(score_completitud, 1),
            "Unicidad": round(score_unicidad, 1),
            "Validez": round(score_validez, 1),
            "Taxonomía": round(score_taxonomia, 1),
            "Privacidad": round(score_privacidad, 1),
        },
        "total_filas_limpias": int(len(df_limpio)) if df_limpio is not None else None,
    }

    # ── 8. Acciones Recomendadas Dinámicas ───────────────────────────────────
    acciones = []
    if total_pii_antes > 0:
        estado_pii = (
            f"mitigado ({total_pii_antes:,} → {total_pii_despues:,} hallazgos tras limpieza)"
            if total_pii_despues is not None
            else f"{total_pii_antes:,} hallazgos detectados en texto libre"
        )
        acciones.append({
            "severidad": "Alta" if (total_pii_despues is None or total_pii_despues > 0) else "Controlada",
            "dimension": "Privacidad (Ley N.° 29733)",
            "hallazgo": f"Exposición de PII en texto crudo: {estado_pii}.",
            "accion_recomendada": (
                "Mantener activo el enmascaramiento automático antes de la IA y evitar subir CSVs crudos "
                "al repositorio Git (mantenerlos en .gitignore)."
            ),
            "impacto": "Cumplimiento legal y protección de usuarios finales (R02).",
        })

    if pct_otros_total >= 15.0:
        acciones.append({
            "severidad": "Alta",
            "dimension": "Taxonomía",
            "hallazgo": (
                f"{total_otros:,} tickets ({pct_otros_total}% del total; {pct_otros_categorizados}% de categorizados) "
                "usan 'Otros incidentes' u 'Otros requerimientos'."
            ),
            "accion_recomendada": (
                "Ejecutar recategorización automática (HU-04), capacitar a técnicos N1 con los KPIs por "
                "grupo resolutor y restringir 'Otros' en la herramienta ITSM."
            ),
            "impacto": "Cumplimiento del Objetivo 2 (reducción ≥ 20%) y mejora de SLA.",
        })

    if sin_cat_total > 0:
        if tabla_cruzada_tipo and sin_cat_incidentes_req < sin_cat_total:
            no_aud = sin_cat_total - sin_cat_incidentes_req
            acciones.append({
                "severidad": "Alta",
                "dimension": "Completitud",
                "hallazgo": (
                    f"{sin_cat_total:,} registros sin categoría; {no_aud:,} corresponden a Subtarea/Change/Tarea "
                    f"y {sin_cat_incidentes_req:,} a Incident/Service request."
                ),
                "accion_recomendada": (
                    "Separar o excluir Subtarea/Change/Tarea en los reportes de auditoría y hacer obligatorio "
                    "el campo Categoría para Incident y Service request en Jira."
                ),
                "impacto": "Evita falsos errores de categorización en los KPIs del Supervisor.",
            })
        else:
            acciones.append({
                "severidad": "Media",
                "dimension": "Completitud",
                "hallazgo": f"{sin_cat_total:,} tickets ({taxonomia['pct_sin_categoria']}%) no tienen categoría original.",
                "accion_recomendada": "Enrutarlos al flujo de asignación inicial (Proceso 4) y validar obligatoriedad en origen.",
                "impacto": "Mejora la trazabilidad de la línea base.",
            })

    if no_canonicas:
        detalle = ", ".join(f"'{x['categoria_origen']}' ({x['cantidad']})" for x in no_canonicas[:5])
        sev = "Alta" if taxonomia["sin_equivalencia_count"] > 0 else "Media"
        acciones.append({
            "severidad": sev,
            "dimension": "Consistencia Taxonómica",
            "hallazgo": f"{taxonomia['total_no_canonicas']:,} registros usan nombres fuera del catálogo oficial: {detalle}.",
            "accion_recomendada": (
                "Homologar los valores en Jira (ej. 'laaS' → 'IaaS') y mantener actualizado el diccionario "
                "'equivalencias' en data/categorias.json (HU-02)."
            ),
            "impacto": "Elimina falsos NO_MATCH en la auditoría automática.",
        })

    if outliers_largos > 0:
        acciones.append({
            "severidad": "Media",
            "dimension": "Calidad de Texto",
            "hallazgo": (
                f"{outliers_largos:,} descripciones superan {MAX_PALABRAS_DESC} palabras "
                f"(máximo: {desc_stats['max']:,} palabras)."
            ),
            "accion_recomendada": (
                f"Aplicar truncado automático a {MAX_PALABRAS_DESC} palabras útiles en limpieza.py y "
                "limpiar hilos/logs pegados en los tickets."
            ),
            "impacto": "Reduce ruido léxico y estabiliza el tiempo de inferencia.",
        })

    if cortas_lt3 > 0 or solo_adjunto > 0 or ambos_vacios > 0:
        acciones.append({
            "severidad": "Media",
            "dimension": "Calidad de Texto",
            "hallazgo": (
                f"{ambos_vacios} vacíos totales, {solo_adjunto} con solo adjunto y "
                f"{cortas_lt3} descripciones < {MIN_PALABRAS_UTILES} palabras."
            ),
            "accion_recomendada": (
                "Combinar Resumen + Descripción en la evaluación y marcar los insuficientes como "
                "NO_PROCESABLE (R03)."
            ),
            "impacto": "Previene clasificaciones con baja evidencia textual.",
        })

    if claves_dup > 0 or filas_dup_exactas > 0:
        acciones.append({
            "severidad": "Alta",
            "dimension": "Unicidad",
            "hallazgo": f"{claves_dup:,} claves duplicadas y {filas_dup_exactas:,} filas idénticas.",
            "accion_recomendada": "Deduplicar por 'Clave de incidencia' y registrar exclusiones en tickets_rechazados.csv (HU-01).",
            "impacto": "Evita doble conteo en los KPIs.",
        })

    if claves_invalidas > 0 or prioridades_atipicas or estados_inconsistentes_case:
        partes = []
        if claves_invalidas > 0:
            partes.append(f"{claves_invalidas} clave(s) con formato no estándar")
        if prioridades_atipicas:
            partes.append(f"prioridades atípicas {prioridades_atipicas}")
        if estados_inconsistentes_case:
            partes.append(f"estados sin capitalizar {estados_inconsistentes_case}")
        acciones.append({
            "severidad": "Baja",
            "dimension": "Validez y Formato",
            "hallazgo": "Anomalías de formato detectadas: " + "; ".join(partes) + ".",
            "accion_recomendada": "Estandarizar listas desplegables y validaciones de formato en el formulario ITSM.",
            "impacto": "Consistencia en filtros, reportes y agregaciones.",
        })

    if fechas_info["inconsistencias_resuelta_menor_creada"] > 0:
        acciones.append({
            "severidad": "Alta",
            "dimension": "Consistencia Temporal",
            "hallazgo": f"{fechas_info['inconsistencias_resuelta_menor_creada']} registros con fecha Resuelta < Creada.",
            "accion_recomendada": "Revisar zona horaria y reglas de cierre en la exportación de Jira.",
            "impacto": "Confiabilidad en métricas de SLA.",
        })

    return {
        "resumen_general": resumen_general,
        "perfil_columnas": perfil_columnas,
        "controles_formato": controles_formato,
        "taxonomia": taxonomia,
        "calidad_texto": calidad_texto,
        "auditoria_pii": auditoria_pii,
        "tabla_cruzada_tipo": tabla_cruzada_tipo,
        "acciones_recomendadas": acciones,
    }


def perfil_a_dataframes(profile: dict) -> dict[str, pd.DataFrame]:
    """Convierte las secciones principales del Data Profile a DataFrames."""
    return {
        "columnas": pd.DataFrame(profile.get("perfil_columnas", [])),
        "acciones": pd.DataFrame(profile.get("acciones_recomendadas", [])),
        "no_canonicas": pd.DataFrame(profile.get("taxonomia", {}).get("categorias_no_canonicas", [])),
        "tabla_cruzada": pd.DataFrame(profile.get("tabla_cruzada_tipo", [])),
    }
