"""
Pipeline Principal de Categorización
=====================================
Orquesta todos los módulos: limpieza → IA → DB → Sugerencias HU-06 → KPIs → CSV salida
"""

import logging
from datetime import datetime
from pathlib import Path
import pandas as pd

try:
    from .base_datos import GestorDB
    from .config import DATA_DIR, DB_DEFAULT, UMBRAL_PRECISION, configurar_logging
    from .data_profile import generar_data_profile
    from .ia_categorizacion import CategorizadorIA, generar_resumen_ia
    from .kpis import calcular_todos_kpis, kpis_a_dataframe
    from .limpieza import cargar_csv_raw, generar_resumen_limpieza, limpiar_dataframe
except ImportError:
    from modules.base_datos import GestorDB
    from modules.config import DATA_DIR, DB_DEFAULT, UMBRAL_PRECISION, configurar_logging
    from modules.data_profile import generar_data_profile
    from modules.ia_categorizacion import CategorizadorIA, generar_resumen_ia
    from modules.kpis import calcular_todos_kpis, kpis_a_dataframe
    from modules.limpieza import cargar_csv_raw, generar_resumen_limpieza, limpiar_dataframe

configurar_logging()
logger = logging.getLogger("PIPELINE")

RUTA_DATOS = DATA_DIR
RUTA_DATOS.mkdir(parents=True, exist_ok=True)


def ejecutar_pipeline(
    ruta_csv_entrada: str,
    ruta_db: str = None,
    ruta_categorias: str = None,
    ruta_csv_salida: str = None,
    callback_progreso=None,
    intentar_transformer: bool = False,
) -> dict:
    """
    Ejecuta el pipeline completo de categorización.
    """
    inicio = datetime.now()
    pasos_total = 5

    def _progreso(paso, mensaje):
        logger.info(f"[{paso}/{pasos_total}] {mensaje}")
        if callback_progreso:
            callback_progreso(paso, pasos_total, mensaje)

    # ================================================================
    # PASO 1: Data Profile, Limpieza, Validación y Enmascaramiento PII
    # ================================================================
    _progreso(1, "Perfilando, limpiando, validando esquema y enmascarando PII...")
    dir_salida = Path(ruta_csv_salida).parent if ruta_csv_salida else RUTA_DATOS
    ruta_csv_limpio = str(dir_salida / "tickets_limpios.csv")
    df_raw = cargar_csv_raw(ruta_csv_entrada)
    df_limpio = limpiar_dataframe(
        df_raw,
        ruta_salida=ruta_csv_limpio,
        ruta_categorias=ruta_categorias,
    )
    data_profile = generar_data_profile(
        df_raw,
        df_limpio=df_limpio,
        ruta_categorias=ruta_categorias,
    )
    resumen_limpieza = generar_resumen_limpieza(df_limpio)
    resumen_limpieza["quality_score"] = data_profile["resumen_general"]["quality_score"]
    df_rechazados = df_limpio.attrs.get("rechazados", pd.DataFrame())
    logger.info(
        f"  → {len(df_limpio)} tickets listos | Quality Score: {resumen_limpieza['quality_score']}/100"
    )

    # ================================================================
    # PASO 2: Procesamiento IA por lotes
    # ================================================================
    _progreso(2, f"Procesando {len(df_limpio)} tickets con motor IA...")

    def _cb_ia(i, total):
        if callback_progreso and (i % 100 == 0 or i == total):
            pct = int(i / total * 100)
            callback_progreso(2, pasos_total, f"Procesando ticket {i}/{total} ({pct}%)")

    motor = CategorizadorIA(ruta_categorias, intentar_transformer=intentar_transformer)
    df_resultado, sugerencias_hu06 = motor.evaluar_lote(df_limpio, callback_progreso=_cb_ia)
    resumen_ia = generar_resumen_ia(df_resultado)

    # ================================================================
    # PASO 3: Guardar en base de datos SQLite
    # ================================================================
    _progreso(3, "Guardando resultados y sugerencias en SQLite...")
    db = GestorDB(ruta_db or str(DB_DEFAULT))
    resumen_completo = {**resumen_limpieza, **resumen_ia}
    sesion_id = db.guardar_sesion(
        archivo_origen=str(ruta_csv_entrada),
        df=df_resultado,
        resumen=resumen_completo,
        modelo=resumen_ia.get("modelo_usado"),
        umbral=UMBRAL_PRECISION,
        data_profile=data_profile,
    )
    db.guardar_sugerencias(sesion_id, sugerencias_hu06)

    # ================================================================
    # PASO 4: Calcular y guardar KPIs
    # ================================================================
    _progreso(4, "Calculando KPIs...")
    lista_kpis = calcular_todos_kpis(df_resultado)
    db.guardar_kpis(sesion_id, lista_kpis)
    df_kpis = kpis_a_dataframe(lista_kpis)

    # ================================================================
    # PASO 5: Exportar CSV de salida
    # ================================================================
    _progreso(5, "Exportando CSV de resultados...")

    if not ruta_csv_salida:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        ruta_csv_salida = str(RUTA_DATOS / f"tickets_categorizados_{ts}.csv")

    columnas_salida = [
        "Clave de incidencia",
        "Resumen",
        "Descripción",
        "Solución",
        "Estado",
        "Prioridad",
        "Grupo resolutor",
        "Persona asignada",
        "Categoria",
        "Subcategoria",
        "Categoria_Modelo",
        "Categoria_Sugerida",
        "Match",
        "Precision",
        "Precision_Pct",
        "Proceso",
        "Accion",
        "Origen_Sugerencia",
        "Tiempo_Proceso_ms",
        "Top1",
        "Top2",
        "Top3",
    ]
    cols_disponibles = [c for c in columnas_salida if c in df_resultado.columns]
    df_export = df_resultado[cols_disponibles]
    df_export.to_csv(ruta_csv_salida, index=False, encoding="utf-8-sig")
    logger.info(f"CSV exportado: {ruta_csv_salida}")

    duracion = (datetime.now() - inicio).total_seconds()
    logger.info(f"Pipeline completado en {duracion:.1f}s | Sesión ID: {sesion_id}")

    return {
        "df_final": df_resultado,
        "df_kpis": df_kpis,
        "df_rechazados": df_rechazados,
        "data_profile": data_profile,
        "sugerencias_hu06": sugerencias_hu06,
        "sesion_id": sesion_id,
        "kpis": lista_kpis,
        "resumen": resumen_completo,
        "ruta_csv_salida": ruta_csv_salida,
        "ruta_csv_limpio": ruta_csv_limpio,
        "duracion_segundos": duracion,
    }
