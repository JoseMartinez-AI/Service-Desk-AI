"""
Módulo de Limpieza y Preprocesamiento de CSV
============================================
Limpia el CSV de entrada, valida esquema, enmascara PII (Ley N.° 29733),
aplica diccionario de equivalencias taxonómicas y conserva metadatos
operativos de Grupo resolutor y Persona asignada.
"""

import json
import logging
import re
import unicodedata
from pathlib import Path
import pandas as pd

try:
    from .config import (
        CATEGORIAS_DEFAULT,
        CATEGORIAS_OTROS,
        MAX_PALABRAS_DESC,
        MIN_PALABRAS_UTILES,
        NO_ASIGNADO,
        configurar_logging,
    )
except ImportError:
    from modules.config import (
        CATEGORIAS_DEFAULT,
        CATEGORIAS_OTROS,
        MAX_PALABRAS_DESC,
        MIN_PALABRAS_UTILES,
        NO_ASIGNADO,
        configurar_logging,
    )

configurar_logging()
logger = logging.getLogger("LIMPIEZA")

# Columnas obligatorias para validar estructura del CSV (HU-01)
COLUMNAS_OBLIGATORIAS = [
    "Clave de incidencia",
    "Descripción",
    "Categoría.1",
]

# Columnas requeridas / esperadas en el dataset limpio
COLUMNAS_REQUERIDAS = [
    "Clave de incidencia",
    "Resumen",
    "Descripción",
    "Solución",
    "Estado",
    "Prioridad",
    "Categoría.1",
    "Subcategoría",
    "Grupo resolutor (etiqueta)",
    "Persona asignada",
]

# Mapeo de nombres finales estandarizados
COLUMNAS_RENAME = {
    "Categoría.1": "Categoria",
    "Subcategoría": "Subcategoria",
    "Grupo resolutor (etiqueta)": "Grupo resolutor",
}

# Stopwords básicas en español para contar palabras útiles (HU-02 / R03)
_STOPWORDS_ES = {
    "a", "al", "algo", "ante", "con", "contra", "de", "del", "desde", "el",
    "ella", "en", "entre", "es", "esa", "ese", "eso", "esta", "este", "esto",
    "favor", "gracias", "hola", "la", "las", "le", "les", "lo", "los", "me",
    "mi", "muy", "no", "nos", "o", "para", "pero", "por", "que", "se", "sin",
    "sobre", "su", "sus", "te", "tengo", "ti", "tu", "un", "una", "uno", "unos",
    "y", "ya", "buenos", "dias", "tardes", "noches", "estimado", "estimada",
    "saludos", "cordiales", "apoyo", "solicito", "atentamente",
}

# Patrones compilados para enmascaramiento de PII (Ley N.° 29733 - R02)
_RE_JIRA_LINK_MAIL = re.compile(r"\[[^\]]*\|mailto:[^\]]+\]", re.IGNORECASE)
_RE_JIRA_ACCOUNT = re.compile(r"\[~?accountid:[^\]]+\]|accountid:[a-zA-Z0-9:\-]+", re.IGNORECASE)
_RE_JIRA_ATTACH = re.compile(r"\[\^([^\]]+)\]")
_RE_MAILTO = re.compile(r"\[?mailto:[^\s,;>\]]+\]?", re.IGNORECASE)
_RE_EMAIL = re.compile(r"\[?[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\]?")
_RE_IP = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_RE_DNI_ETIQUETADO = re.compile(r"\b(?:DNI|CE|RUC|DOC|ID)\s*[:#\-]?\s*[A-Z]{0,2}\d{7,12}\b", re.IGNORECASE)
_RE_COD_PE = re.compile(r"\bPE\s*[:#\-]?\s*\d{7,12}\b", re.IGNORECASE)
_RE_TELEFONO = re.compile(r"(?:\+?51[\s\-]?)?\b9\d{2}[\s\-]?\d{3}[\s\-]?\d{3}\b|\b\d{9,11}\b")
_RE_SALUDOS = re.compile(
    r"\b(?:buenos\s+d[ií]as|buenas\s+tardes|buenas\s+noches|estimad[oa]s?|saludos\s+cordiales|muchas\s+gracias|gracias\s+de\s+antemano)\b[,.:;]*",
    re.IGNORECASE,
)


def enmascarar_pii(texto: str) -> str:
    """
    Enmascara datos personales (correos, teléfonos, DNI, IPs y cuentas Jira)
    antes de almacenar o enviar el texto al motor de IA (Ley N.° 29733).
    """
    if not texto:
        return ""
    texto = _RE_JIRA_LINK_MAIL.sub("[EMAIL]", texto)
    texto = _RE_JIRA_ACCOUNT.sub("[USUARIO_SISTEMA]", texto)
    texto = _RE_JIRA_ATTACH.sub(r" \1 ", texto)
    texto = _RE_MAILTO.sub(" ", texto)
    texto = _RE_EMAIL.sub("[EMAIL]", texto)
    texto = _RE_IP.sub("[IP]", texto)
    texto = _RE_DNI_ETIQUETADO.sub("[DOC_ID]", texto)
    texto = _RE_COD_PE.sub("[DOC_ID]", texto)
    texto = _RE_TELEFONO.sub("[TELEFONO]", texto)
    return texto


def _limpiar_texto(texto: str, aplicar_pii: bool = True) -> str:
    """Limpia un string: normaliza unicode, enmascara PII y colapsa espacios."""
    if pd.isna(texto) or texto is None:
        return ""
    texto = str(texto)
    if texto.strip().lower() in {"nan", "none", "null"}:
        return ""
    texto = unicodedata.normalize("NFKC", texto)
    texto = re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", texto)
    if aplicar_pii:
        # Primero enlaces Jira que usan '|', luego normalizar símbolos y aplicar regex PII
        texto = _RE_JIRA_LINK_MAIL.sub("[EMAIL]", texto)
        texto = re.sub(r"[^\w\sáéíóúÁÉÍÓÚñÑüÜ.,;:()\-\/@#%&¿?¡!\[\]]", " ", texto)
        texto = re.sub(r"\s+", " ", texto)
        texto = enmascarar_pii(texto)
        texto = _RE_SALUDOS.sub(" ", texto)
    else:
        texto = re.sub(r"[^\w\sáéíóúÁÉÍÓÚñÑüÜ.,;:()\-\/@#%&¿?¡!\[\]]", " ", texto)
    texto = re.sub(r"\s+", " ", texto)
    return texto.strip()


def _limpiar_campo_asignacion(valor) -> str:
    """Limpia valores de Grupo resolutor o Persona asignada preservando siglas."""
    if pd.isna(valor) or valor is None:
        return NO_ASIGNADO
    texto = unicodedata.normalize("NFKC", str(valor)).strip()
    if not texto or texto.lower() in {"nan", "none", "null", "sin asignar"}:
        return NO_ASIGNADO
    return re.sub(r"\s+", " ", texto)


def contar_palabras_utiles(texto: str) -> int:
    """Cuenta palabras alfabéticas útiles excluyendo stopwords y placeholders PII."""
    if not texto:
        return 0
    sin_placeholders = re.sub(r"\[[A-Z_]+\]", " ", texto)
    tokens = re.findall(r"[a-zA-ZáéíóúÁÉÍÓÚñÑüÜ]{2,}", sin_placeholders.lower())
    utiles = [t for t in tokens if t not in _STOPWORDS_ES]
    return len(utiles)


def _detectar_columnas(df: pd.DataFrame) -> dict:
    """
    Detecta las columnas requeridas con tolerancia a variaciones de nombre.
    Retorna un mapeo {nombre_canonico: nombre_real_en_df}.
    """
    columnas_df = {col.strip().lower(): col for col in df.columns}
    mapeo = {}

    variaciones = {
        "Clave de incidencia": [
            "clave de incidencia", "clave", "id", "ticket", "id_ticket", "número", "numero"
        ],
        "Resumen": ["resumen", "summary", "título", "titulo", "asunto"],
        "Descripción": ["descripción", "descripcion", "description", "detalle", "detalle del caso"],
        "Solución": ["solución", "solucion", "solution", "resolución", "resolucion"],
        "Estado": ["estado", "status", "estatus"],
        "Prioridad": ["prioridad", "priority"],
        "Categoría.1": [
            "categoría.1", "categoria.1", "categoría 1", "categoria 1",
            "categoría", "categoria", "category", "cat"
        ],
        "Subcategoría": ["subcategoría", "subcategoria", "subcategory", "subcat"],
        "Grupo resolutor (etiqueta)": [
            "grupo resolutor (etiqueta)", "grupo resolutor", "grupo_resolutor",
            "grupo", "resolver group", "equipo resolutor"
        ],
        "Persona asignada": [
            "persona asignada", "persona_asignada", "asignado a", "asignado",
            "tecnico", "técnico", "assignee"
        ],
    }

    for col_canon, aliases in variaciones.items():
        for alias in aliases:
            if alias in columnas_df:
                mapeo[col_canon] = columnas_df[alias]
                break

    return mapeo


def _cargar_taxonomia(ruta_categorias: str = None) -> tuple[set[str], dict[str, str]]:
    """Carga categorías válidas y diccionario de equivalencias desde JSON."""
    ruta = Path(ruta_categorias) if ruta_categorias else CATEGORIAS_DEFAULT
    if not ruta.exists():
        return set(), {}
    with open(ruta, "r", encoding="utf-8") as f:
        datos = json.load(f)
    categorias_validas = set(datos.get("categorias", []))
    equivalencias = datos.get("equivalencias", {})
    equivalencias_lower = {k.strip().lower(): v for k, v in equivalencias.items()}
    return categorias_validas, equivalencias_lower


def _truncar_palabras(texto: str, max_palabras: int = MAX_PALABRAS_DESC) -> tuple[str, bool]:
    """Trunca descripciones extremadamente largas (logs/hilos pegados) a max_palabras."""
    if not texto:
        return "", False
    palabras = texto.split()
    if len(palabras) > max_palabras:
        return " ".join(palabras[:max_palabras]), True
    return texto, False


def cargar_csv_raw(ruta_csv: str) -> pd.DataFrame:
    """Valida extensión .csv, detecta encoding y carga el DataFrame crudo."""
    ruta_path = Path(ruta_csv)
    if ruta_path.suffix.lower() != ".csv":
        raise ValueError(f"Formato no soportado '{ruta_path.suffix}'. Solo se aceptan archivos .csv")

    logger.info(f"Cargando CSV: {ruta_csv}")
    for encoding in ["utf-8", "utf-8-sig", "latin-1", "cp1252"]:
        try:
            df_raw = pd.read_csv(ruta_csv, encoding=encoding, low_memory=False)
            logger.info(
                f"CSV cargado con encoding '{encoding}': {len(df_raw)} filas, {len(df_raw.columns)} columnas"
            )
            break
        except (UnicodeDecodeError, Exception) as e:
            logger.warning(f"Encoding '{encoding}' falló: {e}")
    else:
        raise ValueError("No se pudo leer el CSV con ningún encoding disponible.")

    if df_raw.empty:
        raise ValueError("El archivo CSV está vacío.")
    return df_raw


def limpiar_dataframe(
    df_raw: pd.DataFrame,
    ruta_salida: str = None,
    ruta_categorias: str = None,
    validar_estricto: bool = False,
) -> pd.DataFrame:
    """Aplica controles de calidad, enmascaramiento PII, equivalencias y truncado sobre df_raw."""
    # --- Detectar y validar columnas ---
    mapeo_columnas = _detectar_columnas(df_raw)
    faltantes_obligatorias = [c for c in COLUMNAS_OBLIGATORIAS if c not in mapeo_columnas]
    faltantes_todas = [c for c in COLUMNAS_REQUERIDAS if c not in mapeo_columnas]

    if faltantes_obligatorias:
        logger.warning(f"Columnas obligatorias faltantes: {faltantes_obligatorias}")
        if validar_estricto:
            raise ValueError(
                f"Faltan columnas obligatorias en el CSV: {', '.join(faltantes_obligatorias)}"
            )

    if faltantes_todas:
        logger.info(f"Columnas opcionales/ausentes completadas por defecto: {faltantes_todas}")
        for col in faltantes_todas:
            mapeo_columnas[col] = None

    # --- Seleccionar y renombrar columnas ---
    df_limpio = pd.DataFrame()
    for col_canon in COLUMNAS_REQUERIDAS:
        col_real = mapeo_columnas.get(col_canon)
        if col_real and col_real in df_raw.columns:
            df_limpio[col_canon] = df_raw[col_real]
        else:
            df_limpio[col_canon] = ""

    df_limpio.rename(columns=COLUMNAS_RENAME, inplace=True)
    df_limpio["_fila_origen"] = df_raw.index + 2  # +2 por cabecera (1) y base 0

    # --- Limpiar columnas de texto con enmascaramiento PII ---
    for col in ["Resumen", "Descripción", "Solución"]:
        if col in df_limpio.columns:
            df_limpio[col] = df_limpio[col].apply(lambda v: _limpiar_texto(v, aplicar_pii=True))

    # --- Control de outliers: truncar descripciones extremadamente largas ---
    truncados = df_limpio["Descripción"].apply(_truncar_palabras)
    df_limpio["Descripción"] = truncados.apply(lambda x: x[0])
    outliers_truncados = int(truncados.apply(lambda x: x[1]).sum())
    if outliers_truncados > 0:
        logger.info(f"Outliers de texto truncados a {MAX_PALABRAS_DESC} palabras: {outliers_truncados}")

    # Categoría y subcategoría (sin alterar texto con regex PII)
    for col in ["Categoria", "Subcategoria"]:
        if col in df_limpio.columns:
            df_limpio[col] = df_limpio[col].apply(lambda v: _limpiar_texto(v, aplicar_pii=False))

    # --- Aplicar diccionario de equivalencias taxonómicas (HU-02) ---
    categorias_validas, equivalencias_lower = _cargar_taxonomia(ruta_categorias)
    if equivalencias_lower:
        df_limpio["Categoria"] = df_limpio["Categoria"].apply(
            lambda c: equivalencias_lower.get(c.strip().lower(), c) if c else ""
        )

    categorias_sin_equivalencia = sorted(
        {
            c for c in df_limpio["Categoria"].unique()
            if c and categorias_validas and c not in categorias_validas
        }
    )
    if categorias_sin_equivalencia:
        logger.warning(f"Categorías sin equivalencia para revisión del PO: {categorias_sin_equivalencia}")

    # --- Limpiar columnas categóricas y operativas ---
    for col in ["Estado", "Prioridad"]:
        if col in df_limpio.columns:
            df_limpio[col] = (
                df_limpio[col]
                .fillna("Desconocido")
                .astype(str)
                .str.strip()
                .replace({"": "Desconocido", "nan": "Desconocido", "None": "Desconocido"})
                .str.title()
            )

    df_limpio["Grupo resolutor"] = df_limpio["Grupo resolutor"].apply(_limpiar_campo_asignacion)
    df_limpio["Persona asignada"] = df_limpio["Persona asignada"].apply(_limpiar_campo_asignacion)

    # --- Limpiar clave de incidencia ---
    df_limpio["Clave de incidencia"] = (
        df_limpio["Clave de incidencia"]
        .fillna("")
        .astype(str)
        .str.strip()
    )

    rechazados = []

    # --- Rechazar filas sin clave de incidencia ---
    sin_clave_mask = df_limpio["Clave de incidencia"].isin(["", "nan", "None"])
    if sin_clave_mask.any():
        for _, r in df_limpio[sin_clave_mask].iterrows():
            rechazados.append({
                "fila": int(r["_fila_origen"]),
                "clave_incidencia": "",
                "motivo": "Clave de incidencia nula o vacía",
            })
        df_limpio = df_limpio[~sin_clave_mask].reset_index(drop=True)

    # --- Rechazar filas sin Descripción ni Resumen ---
    sin_texto_mask = (df_limpio["Descripción"].str.len() == 0) & (df_limpio["Resumen"].str.len() == 0)
    if sin_texto_mask.any():
        for _, r in df_limpio[sin_texto_mask].iterrows():
            rechazados.append({
                "fila": int(r["_fila_origen"]),
                "clave_incidencia": r["Clave de incidencia"],
                "motivo": "Descripción y Resumen vacíos",
            })
        df_limpio = df_limpio[~sin_texto_mask].reset_index(drop=True)

    # --- Si Descripción está vacía pero Resumen tiene contenido, usar Resumen ---
    desc_vacia_con_resumen = (df_limpio["Descripción"].str.len() == 0) & (df_limpio["Resumen"].str.len() > 0)
    if desc_vacia_con_resumen.any():
        df_limpio.loc[desc_vacia_con_resumen, "Descripción"] = df_limpio.loc[desc_vacia_con_resumen, "Resumen"]

    # --- Eliminar duplicados por clave ---
    dup_mask = df_limpio.duplicated(subset=["Clave de incidencia"], keep="first")
    if dup_mask.any():
        for _, r in df_limpio[dup_mask].iterrows():
            rechazados.append({
                "fila": int(r["_fila_origen"]),
                "clave_incidencia": r["Clave de incidencia"],
                "motivo": "Clave de incidencia duplicada",
            })
        df_limpio = df_limpio[~dup_mask].reset_index(drop=True)

    # --- Marcar textos cortos (< 3 palabras útiles, HU-02 / R03) ---
    palabras_utiles = (df_limpio["Resumen"] + " " + df_limpio["Descripción"]).apply(contar_palabras_utiles)
    df_limpio["Palabras_Utiles"] = palabras_utiles
    df_limpio["Texto_Insuficiente"] = palabras_utiles < MIN_PALABRAS_UTILES

    df_limpio.drop(columns=["_fila_origen"], inplace=True)

    logger.info(
        f"Dataset limpio: {len(df_limpio)} filas | Rechazados: {len(rechazados)} | "
        f"Texto insuficiente (<{MIN_PALABRAS_UTILES} palabras útiles): {int(df_limpio['Texto_Insuficiente'].sum())}"
    )

    df_rechazados = pd.DataFrame(rechazados, columns=["fila", "clave_incidencia", "motivo"])
    df_limpio.attrs["total_leidas"] = len(df_raw)
    df_limpio.attrs["rechazados"] = df_rechazados
    df_limpio.attrs["categorias_sin_equivalencia"] = categorias_sin_equivalencia
    df_limpio.attrs["columnas_faltantes"] = faltantes_obligatorias
    df_limpio.attrs["outliers_truncados"] = outliers_truncados

    if ruta_salida:
        Path(ruta_salida).parent.mkdir(parents=True, exist_ok=True)
        df_limpio.to_csv(ruta_salida, index=False, encoding="utf-8-sig")
        logger.info(f"CSV limpio guardado en: {ruta_salida}")
        if not df_rechazados.empty:
            ruta_rej = Path(ruta_salida).with_name("tickets_rechazados.csv")
            df_rechazados.to_csv(ruta_rej, index=False, encoding="utf-8-sig")

    return df_limpio


def limpiar_csv(
    ruta_csv: str,
    ruta_salida: str = None,
    ruta_categorias: str = None,
    validar_estricto: bool = False,
) -> pd.DataFrame:
    """Carga un CSV y ejecuta limpieza, validación estructural, enmascaramiento PII y truncado."""
    df_raw = cargar_csv_raw(ruta_csv)
    return limpiar_dataframe(
        df_raw,
        ruta_salida=ruta_salida,
        ruta_categorias=ruta_categorias,
        validar_estricto=validar_estricto,
    )


def generar_resumen_limpieza(df: pd.DataFrame) -> dict:
    """Genera estadísticas del dataset limpio incluyendo trazabilidad de limpieza."""
    rechazados_df = df.attrs.get("rechazados", pd.DataFrame())
    return {
        "total_tickets": len(df),
        "total_leidas_raw": int(df.attrs.get("total_leidas", len(df))),
        "total_rechazados": int(len(rechazados_df)),
        "columnas": list(df.columns),
        "distribucion_categoria": df["Categoria"].value_counts().to_dict(),
        "distribucion_estado": df["Estado"].value_counts().to_dict() if "Estado" in df.columns else {},
        "distribucion_prioridad": df["Prioridad"].value_counts().to_dict() if "Prioridad" in df.columns else {},
        "distribucion_grupo_resolutor": (
            df["Grupo resolutor"].value_counts().to_dict() if "Grupo resolutor" in df.columns else {}
        ),
        "total_grupos_resolutores": (
            int(df["Grupo resolutor"].nunique()) if "Grupo resolutor" in df.columns else 0
        ),
        "total_personas_asignadas": (
            int(df["Persona asignada"].nunique()) if "Persona asignada" in df.columns else 0
        ),
        "tickets_otros": int(df["Categoria"].isin(CATEGORIAS_OTROS).sum()),
        "tickets_sin_categoria": int((df["Categoria"] == "").sum()),
        "tickets_texto_insuficiente": (
            int(df["Texto_Insuficiente"].sum()) if "Texto_Insuficiente" in df.columns else 0
        ),
        "categorias_sin_equivalencia": df.attrs.get("categorias_sin_equivalencia", []),
        "descripcion_vacia": int((df["Descripción"].str.len() == 0).sum()),
    }
