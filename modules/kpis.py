"""
Módulo de Cálculo de KPIs
==========================
Calcula todos los indicadores clave de desempeño del sistema de categorización,
incluyendo rendimiento (<0.5s), reducción real de 'Otros', cobertura generativa,
desempeño por Grupo resolutor / Persona asignada y evaluación vs Golden Set.
"""

import logging
import numpy as np
import pandas as pd

try:
    from .config import (
        CATEGORIAS_OTROS,
        LATENCIA_OBJETIVO_MS,
        UMBRAL_PRECISION,
        configurar_logging,
    )
except ImportError:
    from modules.config import (
        CATEGORIAS_OTROS,
        LATENCIA_OBJETIVO_MS,
        UMBRAL_PRECISION,
        configurar_logging,
    )

configurar_logging()
logger = logging.getLogger("KPI")


def calcular_todos_kpis(df: pd.DataFrame) -> list[dict]:
    """
    Calcula todos los KPIs del sistema sobre un DataFrame procesado.
    """
    kpis: list[dict] = []
    total = len(df)

    if total == 0:
        return kpis

    # -------------------------------------------------------
    # CATEGORÍA 1: KPIs de Precisión / Confianza del Modelo
    # -------------------------------------------------------
    precision_promedio = df["Precision"].mean() * 100
    kpis.append({
        "nombre": "precision_promedio_modelo",
        "valor": round(float(precision_promedio), 2),
        "descripcion": "Confianza promedio calibrada del modelo en todos los tickets (%)",
        "categoria": "Precision",
    })

    sobre_umbral = int((df["Precision"] >= UMBRAL_PRECISION).sum())
    kpis.append({
        "nombre": "pct_tickets_sobre_umbral_80",
        "valor": round(float(sobre_umbral / total * 100), 2),
        "descripcion": "% de tickets con confianza ≥ 80%",
        "categoria": "Precision",
    })

    # -------------------------------------------------------
    # CATEGORÍA 2: KPIs de Validación (Proceso 1)
    # -------------------------------------------------------
    p1_mask = df["Proceso"] == "PROCESO_1_VALIDACION"
    p1_total = int(p1_mask.sum())
    match_count = int((df["Match"] == "MATCH").sum())

    kpis.append({
        "nombre": "tasa_match_categorias",
        "valor": round(float(match_count / total * 100), 2),
        "descripcion": "% de tickets donde la categoría original coincide con el modelo",
        "categoria": "Validacion",
    })

    kpis.append({
        "nombre": "total_tickets_validados",
        "valor": p1_total,
        "descripcion": "Cantidad de tickets validados correctamente en Proceso 1",
        "categoria": "Validacion",
    })

    precision_match = df[df["Match"] == "MATCH"]["Precision"].mean() * 100 if match_count > 0 else 0.0
    kpis.append({
        "nombre": "precision_promedio_tickets_match",
        "valor": round(float(precision_match), 2),
        "descripcion": "Confianza promedio en tickets con match correcto (%)",
        "categoria": "Validacion",
    })

    # -------------------------------------------------------
    # CATEGORÍA 3: KPIs de Recategorización "Otros" (Proceso 2)
    # -------------------------------------------------------
    otros_mask = df["Categoria"].isin(CATEGORIAS_OTROS)
    total_otros = int(otros_mask.sum())
    pct_otros_antes = (total_otros / total * 100) if total > 0 else 0.0

    kpis.append({
        "nombre": "total_tickets_otros",
        "valor": total_otros,
        "descripcion": "Total de tickets categorizados originalmente como 'Otros'",
        "categoria": "Recategorizacion_Otros",
    })

    kpis.append({
        "nombre": "pct_otros_sobre_total",
        "valor": round(float(pct_otros_antes), 2),
        "descripcion": "% de tickets en categorías 'Otros' sobre el total inicial",
        "categoria": "Recategorizacion_Otros",
    })

    recateg_mask = df["Match"].isin(["RECATEGORIZADO", "RECATEGORIZADO_BAJO_CONF"])
    recateg_de_otros = int((otros_mask & recateg_mask).sum())
    kpis.append({
        "nombre": "total_otros_recategorizados",
        "valor": recateg_de_otros,
        "descripcion": "Tickets 'Otros' recategorizados hacia una categoría específica",
        "categoria": "Recategorizacion_Otros",
    })

    tasa_exito_otros = float(recateg_de_otros / total_otros * 100) if total_otros > 0 else 0.0
    kpis.append({
        "nombre": "tasa_exito_recategorizacion_otros",
        "valor": round(tasa_exito_otros, 2),
        "descripcion": "% de tickets 'Otros' que el modelo logró reclasificar",
        "categoria": "Recategorizacion_Otros",
    })

    if "Categoria_Sugerida" in df.columns:
        destinos_otros = df[otros_mask & recateg_mask]["Categoria_Sugerida"].value_counts()
        for cat, cnt in destinos_otros.items():
            kpis.append({
                "nombre": f"recateg_otros_a_{cat.lower().replace(' ','_').replace('/','_')[:30]}",
                "valor": int(cnt),
                "descripcion": f"Tickets 'Otros' recategorizados hacia '{cat}'",
                "categoria": "Recategorizacion_Otros_Destino",
            })

    # -------------------------------------------------------
    # CATEGORÍA 4: KPIs de Corrección (Proceso 3) y Asignación Inicial (Proceso 4)
    # -------------------------------------------------------
    p3_mask = df["Proceso"] == "PROCESO_3_CORRECCION"
    p3_total = int(p3_mask.sum())

    kpis.append({
        "nombre": "total_tickets_error_categoria",
        "valor": p3_total,
        "descripcion": "Tickets con categoría previa incorrecta o por revisar (Proceso 3)",
        "categoria": "Correccion",
    })

    kpis.append({
        "nombre": "pct_error_categorizacion",
        "valor": round(float(p3_total / total * 100), 2),
        "descripcion": "% de tickets con categoría incorrecta detectada (excluye vacíos)",
        "categoria": "Correccion",
    })

    corregidos = int((df["Match"] == "NO_MATCH_CORREGIDO").sum())
    kpis.append({
        "nombre": "total_categorias_corregidas",
        "valor": corregidos,
        "descripcion": "Tickets con categoría corregida automáticamente (confianza ≥ 80%)",
        "categoria": "Correccion",
    })

    revisar = int(df["Match"].isin(["NO_MATCH_REVISAR", "ASIGNACION_BAJO_CONF"]).sum())
    kpis.append({
        "nombre": "total_para_revision_manual",
        "valor": revisar,
        "descripcion": "Tickets que requieren revisión manual (confianza 50% - 79%)",
        "categoria": "Correccion",
    })

    sin_cat_total = int((df["Proceso"] == "PROCESO_4_ASIGNACION_INICIAL").sum())
    kpis.append({
        "nombre": "total_tickets_sin_categoria_inicial",
        "valor": sin_cat_total,
        "descripcion": "Tickets sin categoría original procesados en asignación inicial",
        "categoria": "Correccion",
    })

    no_procesables = int((df["Proceso"] == "NO_PROCESABLE").sum())
    kpis.append({
        "nombre": "total_tickets_no_procesables",
        "valor": no_procesables,
        "descripcion": "Tickets no procesables por descripción vacía o < 3 palabras útiles",
        "categoria": "Correccion",
    })

    # -------------------------------------------------------
    # CATEGORÍA 5: KPIs de Calidad General (Fórmula oficial del proyecto)
    # -------------------------------------------------------
    asignados_ok = int((df["Match"] == "ASIGNACION_SUGERIDA").sum())
    correctamente_cat = match_count + recateg_de_otros + corregidos + asignados_ok
    kpis.append({
        "nombre": "tasa_correcta_categorizacion_final",
        "valor": round(float(correctamente_cat / total * 100), 2),
        "descripcion": "% de tickets validados, recategorizados o asignados al final del proceso",
        "categoria": "Calidad",
    })

    if "Categoria_Sugerida" in df.columns:
        otros_finales = int(df["Categoria_Sugerida"].isin(CATEGORIAS_OTROS).sum())
        pct_otros_post = (otros_finales / total * 100) if total > 0 else 0.0
        reduccion_relativa = (
            ((pct_otros_antes - pct_otros_post) / pct_otros_antes * 100)
            if pct_otros_antes > 0
            else 0.0
        )
        reduccion_abs = total_otros - otros_finales
    else:
        pct_otros_post = pct_otros_antes
        reduccion_relativa = 0.0
        reduccion_abs = 0

    kpis.append({
        "nombre": "reduccion_uso_categoria_otros",
        "valor": round(float(reduccion_relativa), 2),
        "descripcion": "Reducción relativa de 'Otros': ((% antes - % después) / % antes) × 100",
        "categoria": "Calidad",
    })

    kpis.append({
        "nombre": "pct_otros_post_modelo",
        "valor": round(float(pct_otros_post), 2),
        "descripcion": "% de tickets en categorías 'Otros' después del procesamiento",
        "categoria": "Calidad",
    })

    kpis.append({
        "nombre": "reduccion_absoluta_otros",
        "valor": int(reduccion_abs),
        "descripcion": "Reducción absoluta de tickets en 'Otros' tras aplicar el modelo",
        "categoria": "Calidad",
    })

    # -------------------------------------------------------
    # CATEGORÍA 6: KPIs de Rendimiento (< 0.5s) y Modelo Generativo (HU-06)
    # -------------------------------------------------------
    if "Tiempo_Proceso_ms" in df.columns:
        tiempos = pd.to_numeric(df["Tiempo_Proceso_ms"], errors="coerce").fillna(0.0)
        lat_media = float(tiempos.mean())
        pct_bajo_500 = float((tiempos < LATENCIA_OBJETIVO_MS).sum() / total * 100)
    else:
        lat_media = 0.0
        pct_bajo_500 = 0.0

    kpis.append({
        "nombre": "tiempo_promedio_ticket_ms",
        "valor": round(lat_media, 3),
        "descripcion": "Tiempo promedio de procesamiento por ticket en CPU (ms)",
        "categoria": "Rendimiento",
    })

    kpis.append({
        "nombre": "pct_tickets_menor_500ms",
        "valor": round(pct_bajo_500, 2),
        "descripcion": "% de tickets procesados en menos de 0.5 segundos (meta ≥ 95%)",
        "categoria": "Rendimiento",
    })

    nuevas_sug = int((df["Match"] == "NUEVA_CATEGORIA_SUGERIDA").sum())
    kpis.append({
        "nombre": "total_nuevas_categorias_sugeridas",
        "valor": nuevas_sug,
        "descripcion": "Tickets con similitud < 50% derivados a propuesta de nueva categoría (HU-06)",
        "categoria": "Generativo",
    })

    cobertura_gen = float(nuevas_sug / total * 100) if total > 0 else 0.0
    kpis.append({
        "nombre": "cobertura_modelo_generativo",
        "valor": round(cobertura_gen, 2),
        "descripcion": "% de tickets cubiertos por sugerencia de nueva categoría (HU-06)",
        "categoria": "Generativo",
    })

    # -------------------------------------------------------
    # CATEGORÍA 7: KPIs por categoría original
    # -------------------------------------------------------
    dist_original = df["Categoria"].replace({"": "Sin categoría"}).value_counts()
    for cat, cnt in dist_original.items():
        clave = f"vol_original_{cat.lower().replace(' ','_').replace('/','_')[:25]}"
        kpis.append({
            "nombre": clave,
            "valor": int(cnt),
            "descripcion": f"Volumen de tickets con categoría original '{cat}'",
            "categoria": "Distribucion_Original",
        })

    logger.info(f"KPIs calculados: {len(kpis)} indicadores")
    return kpis


def kpis_por_grupo_y_persona(df: pd.DataFrame, columna: str) -> pd.DataFrame:
    """
    Calcula KPIs agregados por 'Grupo resolutor' o 'Persona asignada'
    (soporta tanto nombres del DataFrame como nombres de columnas SQLite).
    """
    if df.empty or columna not in df.columns:
        return pd.DataFrame()

    col_cat = "Categoria" if "Categoria" in df.columns else "categoria_original"
    col_match = "Match" if "Match" in df.columns else "match_resultado"
    col_prec = "Precision" if "Precision" in df.columns else "precision_valor"
    col_proc = "Proceso" if "Proceso" in df.columns else "proceso"

    tmp = df.copy()
    tmp[columna] = tmp[columna].fillna("No asignado").replace({"": "No asignado"})
    tmp["_es_match"] = (tmp[col_match] == "MATCH").astype(int)
    tmp["_es_otros"] = tmp[col_cat].isin(CATEGORIAS_OTROS).astype(int)
    tmp["_es_error"] = (tmp[col_proc] == "PROCESO_3_CORRECCION").astype(int)
    tmp["_es_revisar"] = tmp[col_match].isin(["NO_MATCH_REVISAR", "ASIGNACION_BAJO_CONF"]).astype(int)

    res = (
        tmp.groupby(columna, as_index=False)
        .agg(
            Total_Tickets=(col_match, "count"),
            Match_Correcto=("_es_match", "sum"),
            Tickets_Otros=("_es_otros", "sum"),
            Errores_Detectados=("_es_error", "sum"),
            Para_Revision=("_es_revisar", "sum"),
            Precision_Media=(col_prec, "mean"),
        )
    )
    res["Tasa_Match_%"] = (res["Match_Correcto"] / res["Total_Tickets"] * 100).round(1)
    res["Pct_Otros_%"] = (res["Tickets_Otros"] / res["Total_Tickets"] * 100).round(1)
    res["Tasa_Error_%"] = (res["Errores_Detectados"] / res["Total_Tickets"] * 100).round(1)
    res["Precision_Media_%"] = (res["Precision_Media"] * 100).round(1)
    res = res.drop(columns=["Precision_Media"]).sort_values("Total_Tickets", ascending=False)
    return res.reset_index(drop=True)


def evaluar_contra_ground_truth(
    df_pred: pd.DataFrame,
    df_gt: pd.DataFrame,
    col_clave: str = "Clave de incidencia",
    col_real: str = "Categoria_Real",
) -> dict:
    """
    Evalúa predicciones reales frente a un Golden Dataset etiquetado manualmente
    (Objetivo 1 del proyecto: 500 tickets etiquetados).
    """
    col_pred_clave = col_clave if col_clave in df_pred.columns else "clave_incidencia"
    col_pred_orig = "Categoria" if "Categoria" in df_pred.columns else "categoria_original"
    col_pred_mod = "Categoria_Modelo" if "Categoria_Modelo" in df_pred.columns else "categoria_modelo"
    col_pred_proc = "Proceso" if "Proceso" in df_pred.columns else "proceso"

    merged = df_pred.merge(
        df_gt[[col_clave, col_real]],
        left_on=col_pred_clave,
        right_on=col_clave,
        how="inner",
    )
    if merged.empty:
        return {"total_evaluados": 0}

    mal_cat_real = merged[col_pred_orig] != merged[col_real]
    detectado_mal = merged[col_pred_proc].isin(["PROCESO_2_RECATEGORIZACION", "PROCESO_3_CORRECCION"])
    tp = int((mal_cat_real & detectado_mal).sum())
    fp = int((~mal_cat_real & detectado_mal).sum())
    fn = int((mal_cat_real & ~detectado_mal).sum())
    total_mal_real = int(mal_cat_real.sum())

    # Indicador Objetivo 1 del Word: Mal categorizados bien detectados / Total real * 100
    precision_validador_obj1 = (tp / total_mal_real * 100) if total_mal_real > 0 else 100.0
    precision_clasificacion = (tp / (tp + fp) * 100) if (tp + fp) > 0 else 0.0
    accuracy_modelo = float((merged[col_pred_mod] == merged[col_real]).mean() * 100)

    return {
        "total_evaluados": len(merged),
        "total_mal_categorizados_reales": total_mal_real,
        "mal_categorizados_bien_detectados": tp,
        "falsos_positivos_deteccion": fp,
        "falsos_negativos_deteccion": fn,
        "precision_validador_obj1_pct": round(precision_validador_obj1, 2),
        "precision_deteccion_pct": round(precision_clasificacion, 2),
        "accuracy_categoria_modelo_pct": round(accuracy_modelo, 2),
    }


def kpis_a_dataframe(kpis: list[dict]) -> pd.DataFrame:
    """Convierte la lista de KPIs a un DataFrame estructurado."""
    return pd.DataFrame(kpis)[["categoria", "nombre", "valor", "descripcion"]]
