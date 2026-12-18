"""
Dashboard de Categorización de Tickets - Service Desk
======================================================
Interfaz Streamlit con visualizaciones, análisis por Grupo Resolutor y Técnico,
caché de consultas SQLite y pantalla de revisión HU-09.
"""

import io
import sys
import tempfile
from pathlib import Path
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# ── Path setup ───────────────────────────────────────────────────────────────
ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from modules.base_datos import GestorDB
from modules.config import DATA_DIR, DB_DEFAULT, UMBRAL_PRECISION
from modules.kpis import (
    calcular_todos_kpis,
    kpis_por_grupo_y_persona,
)
from modules.pipeline import ejecutar_pipeline

DATA_DIR.mkdir(exist_ok=True)
DB_PATH = str(DB_DEFAULT)

# ── Paleta de colores ─────────────────────────────────────────────────────────
COLORS = {
    "primary":   "#1E3A5F",
    "secondary": "#2980B9",
    "accent":    "#27AE60",
    "warning":   "#E67E22",
    "danger":    "#C0392B",
    "otros":     "#E74C3C",
    "match":     "#27AE60",
    "no_match":  "#E67E22",
    "recateg":   "#3498DB",
    "bg":        "#F0F4F8",
    "card_bg":   "#FFFFFF",
    "text":      "#2C3E50",
}

MATCH_COLORS = {
    "MATCH":                    "#27AE60",
    "RECATEGORIZADO":           "#3498DB",
    "RECATEGORIZADO_BAJO_CONF": "#5DADE2",
    "NO_MATCH_CORREGIDO":       "#E67E22",
    "NO_MATCH_REVISAR":         "#E74C3C",
    "ASIGNACION_SUGERIDA":      "#16A085",
    "ASIGNACION_BAJO_CONF":     "#F39C12",
    "NUEVA_CATEGORIA_SUGERIDA": "#8E44AD",
    "NO_PROCESABLE":            "#7F8C8D",
    "SIN_CAMBIO":               "#95A5A6",
}

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Service Desk AI | Categorización",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Custom CSS ────────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;600;700;800&display=swap');

html, body, [class*="css"] { font-family: 'Inter', sans-serif; }

.main { background: #F0F4F8; }
.block-container { padding-top: 1.5rem; padding-bottom: 2rem; }

.kpi-card {
    background: white;
    border-radius: 16px;
    padding: 1.2rem 1rem;
    text-align: center;
    border-left: 5px solid #2980B9;
    box-shadow: 0 2px 12px rgba(0,0,0,0.07);
    margin-bottom: 0.5rem;
    transition: transform 0.2s;
}
.kpi-card:hover { transform: translateY(-2px); }
.kpi-value {
    font-size: 2.0rem;
    font-weight: 800;
    line-height: 1.1;
    margin: 0.3rem 0;
}
.kpi-label {
    font-size: 0.75rem;
    font-weight: 600;
    color: #7F8C8D;
    text-transform: uppercase;
    letter-spacing: 0.5px;
}
.kpi-sub { font-size: 0.72rem; color: #95A5A6; margin-top: 0.3rem; }

.section-header {
    font-size: 1.1rem;
    font-weight: 700;
    color: #1E3A5F;
    margin: 1rem 0 0.5rem 0;
    padding-bottom: 0.3rem;
    border-bottom: 2px solid #2980B9;
}

.alert-info {
    background: #EBF5FB;
    border-left: 4px solid #2980B9;
    padding: 0.8rem 1rem;
    border-radius: 0 8px 8px 0;
    margin: 0.5rem 0;
    font-size: 0.85rem;
}

.stMetric > div { background: white; border-radius: 12px; padding: 0.8rem; }
.stProgress > div > div { background: #2980B9 !important; }
section[data-testid="stSidebar"] { background-color: #1E3A5F !important; }
section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"],
section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] *,
section[data-testid="stSidebar"] .stRadio label,
section[data-testid="stSidebar"] .stRadio p,
section[data-testid="stSidebar"] .stSelectbox label,
section[data-testid="stSidebar"] .stCaption { color: #FFFFFF !important; }
section[data-testid="stSidebar"] div[data-baseweb="select"] * { color: #1E3A5F !important; }
</style>
""", unsafe_allow_html=True)


# ══════════════════════════════════════════════════════════════════════════════
# HELPERS & CACHÉ
# ══════════════════════════════════════════════════════════════════════════════

@st.cache_resource
def get_db():
    return GestorDB(DB_PATH)


@st.cache_data(ttl=300)
def cargar_sesiones() -> pd.DataFrame:
    return get_db().obtener_sesiones()


@st.cache_data(ttl=300)
def cargar_tickets_sesion(sesion_id: int) -> pd.DataFrame:
    return get_db().obtener_tickets_sesion(sesion_id)


@st.cache_data(ttl=300)
def cargar_kpis_sesion(sesion_id: int) -> pd.DataFrame:
    return get_db().obtener_kpis_sesion(sesion_id)


@st.cache_data(ttl=300)
def cargar_sugerencias(sesion_id: int = None, estado: str = None) -> pd.DataFrame:
    return get_db().obtener_sugerencias(sesion_id=sesion_id, estado=estado)


def kpi_card(valor, label, sub="", color=COLORS["secondary"], icon="📊"):
    st.markdown(f"""
    <div class="kpi-card" style="border-left-color:{color}">
        <div style="font-size:1.4rem">{icon}</div>
        <div class="kpi-value" style="color:{color}">{valor}</div>
        <div class="kpi-label">{label}</div>
        <div class="kpi-sub">{sub}</div>
    </div>""", unsafe_allow_html=True)


def seccion(titulo: str):
    st.markdown(f'<div class="section-header">🔹 {titulo}</div>', unsafe_allow_html=True)


def gauge_chart(valor, titulo, max_val=100, color="#2980B9"):
    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=valor,
        title={"text": titulo, "font": {"size": 13, "color": "#2C3E50"}},
        number={"suffix": "%", "font": {"size": 26, "color": color}},
        gauge={
            "axis": {"range": [0, max_val], "tickwidth": 1},
            "bar": {"color": color, "thickness": 0.3},
            "bgcolor": "white",
            "borderwidth": 2,
            "bordercolor": "#ECF0F1",
            "steps": [
                {"range": [0, 60],   "color": "#FADBD8"},
                {"range": [60, 80],  "color": "#FDEBD0"},
                {"range": [80, 100], "color": "#D5F5E3"},
            ],
            "threshold": {
                "line": {"color": "#E74C3C", "width": 3},
                "thickness": 0.75,
                "value": 80,
            },
        },
    ))
    fig.update_layout(
        margin=dict(t=55, b=15, l=20, r=20),
        height=200,
        paper_bgcolor="rgba(0,0,0,0)",
        font={"family": "Inter"},
    )
    return fig


# ══════════════════════════════════════════════════════════════════════════════
# SIDEBAR
# ══════════════════════════════════════════════════════════════════════════════

def render_sidebar():
    with st.sidebar:
        st.markdown("""
        <div style="text-align:center; padding:1rem 0 1.2rem 0">
            <div style="font-size:2.4rem">🎯</div>
            <div style="font-size:1.1rem; font-weight:800; color:white">Service Desk AI</div>
            <div style="font-size:0.75rem; color:#85C1E9; margin-top:0.2rem">
                Auditoría y Calidad de Datos
            </div>
        </div>
        <hr style="border-color:#2980B9; margin: 0.5rem 0">
        """, unsafe_allow_html=True)

        nav = st.radio(
            "Navegación",
            [
                "🏠 Dashboard Principal",
                "📤 Procesar CSV",
                "🔍 Explorar Tickets",
                "🏷️ Revisar Sugerencias",
                "📊 KPIs Detallados",
                "📈 Evolución Histórica",
            ],
            label_visibility="collapsed",
        )

        st.markdown("<hr style='border-color:#2980B9'>", unsafe_allow_html=True)

        sesiones = cargar_sesiones()
        sesion_id = None
        modelo_activo = "N/A"
        umbral_activo = int(UMBRAL_PRECISION * 100)

        if not sesiones.empty:
            opciones = sesiones["id"].astype(str) + " | " + sesiones["fecha_procesamiento"].str[:16]
            sel = st.selectbox("📋 Sesión activa", opciones, index=0)
            sesion_id = int(sel.split(" | ")[0])
            fila_sel = sesiones[sesiones["id"] == sesion_id].iloc[0]
            modelo_activo = fila_sel.get("modelo_usado", "N/A")
            umbral_activo = int(float(fila_sel.get("umbral_precision", UMBRAL_PRECISION)) * 100)
            st.caption(f"Archivo: {Path(str(fila_sel.get('archivo_origen', ''))).name}")

        st.markdown("<hr style='border-color:#2980B9'>", unsafe_allow_html=True)
        st.caption(f"🤖 Motor: {modelo_activo}\n🎯 Umbral: {umbral_activo}%")

    return nav.split(" ", 1)[1].strip(), sesion_id, modelo_activo


# ══════════════════════════════════════════════════════════════════════════════
# PÁGINA: PROCESAR CSV
# ══════════════════════════════════════════════════════════════════════════════

def page_procesar():
    st.title("📤 Cargar y Procesar CSV")
    st.markdown(
        "Sube el archivo CSV de tickets para ejecutar limpieza, enmascaramiento PII (Ley 29733), "
        "auditoría IA y cálculo de KPIs."
    )

    col1, col2 = st.columns([2, 1])
    with col1:
        archivo = st.file_uploader(
            "Selecciona el archivo CSV",
            type=["csv"],
            help="Incluye Clave de incidencia, Resumen, Descripción, Categoría.1, Grupo resolutor (etiqueta) y Persona asignada",
        )
    with col2:
        st.markdown("""
        <div class="alert-info">
            <b>Columnas soportadas:</b><br>
            • Clave de incidencia<br>
            • Resumen / Descripción / Solución<br>
            • Estado / Prioridad<br>
            • Categoría.1 / Subcategoría<br>
            • <b>Grupo resolutor (etiqueta)</b><br>
            • <b>Persona asignada</b>
        </div>
        """, unsafe_allow_html=True)

    if archivo:
        raw_bytes = archivo.getvalue()
        df_preview = None
        for enc in ["utf-8", "utf-8-sig", "latin-1", "cp1252"]:
            try:
                df_preview = pd.read_csv(io.BytesIO(raw_bytes), nrows=5, encoding=enc, on_bad_lines="skip")
                break
            except Exception:
                continue

        if df_preview is not None:
            st.markdown("**Vista previa del archivo:**")
            st.dataframe(df_preview, use_container_width=True)

        if st.button("🚀 Iniciar Análisis IA", type="primary", use_container_width=True):
            barra_prog = st.progress(0, text="Iniciando pipeline...")
            status_txt = st.empty()
            log_box = st.empty()
            logs = []

            def cb(paso, total, msg):
                pct = int(paso / total * 100)
                barra_prog.progress(pct / 100, text=f"Paso {paso}/{total}: {msg}")
                status_txt.markdown(f"**Estado:** {msg}")
                logs.append(f"✅ [{paso}/{total}] {msg}")
                log_box.markdown("\n".join(logs[-5:]))

            try:
                with tempfile.TemporaryDirectory() as tmp_dir:
                    ruta_entrada = str(Path(tmp_dir) / archivo.name)
                    with open(ruta_entrada, "wb") as f:
                        f.write(raw_bytes)
                    resultado = ejecutar_pipeline(
                        ruta_csv_entrada=ruta_entrada,
                        ruta_db=DB_PATH,
                        callback_progreso=cb,
                    )
                st.cache_data.clear()
                barra_prog.progress(1.0, text="✅ Completado")
                st.success(
                    f"✅ Pipeline completado en {resultado['duracion_segundos']:.1f}s | "
                    f"Sesión ID: {resultado['sesion_id']} | "
                    f"{len(resultado['df_final']):,} tickets procesados"
                )

                res = resultado["resumen"]
                c1, c2, c3, c4, c5 = st.columns(5)
                c1.metric("Tickets procesados", f"{len(resultado['df_final']):,}")
                c2.metric("Confianza media", f"{res.get('precision_promedio', 0)*100:.1f}%")
                c3.metric("Con Match ✓", f"{res.get('total_match', 0):,}")
                c4.metric("Latencia media", f"{res.get('latencia_promedio_ms', 0):.2f} ms")
                c5.metric("Propuestas HU-06", f"{len(resultado.get('sugerencias_hu06', []))}")

                df_out = resultado["df_final"]
                csv_bytes = df_out.to_csv(index=False).encode("utf-8-sig")
                st.download_button(
                    "📥 Descargar CSV con resultados",
                    csv_bytes,
                    file_name=f"tickets_categorizados_sesion{resultado['sesion_id']}.csv",
                    mime="text/csv",
                    use_container_width=True,
                )

                df_rej = resultado.get("df_rechazados", pd.DataFrame())
                if not df_rej.empty:
                    st.warning(f"⚠️ Se rechazaron {len(df_rej)} filas durante la validación estructural (HU-01).")
                    st.download_button(
                        "📥 Descargar log de filas rechazadas",
                        df_rej.to_csv(index=False).encode("utf-8-sig"),
                        file_name=f"tickets_rechazados_sesion{resultado['sesion_id']}.csv",
                        mime="text/csv",
                    )

            except Exception as e:
                st.error(f"❌ Error durante el pipeline: {e}")
                st.exception(e)


# ══════════════════════════════════════════════════════════════════════════════
# PÁGINA: DASHBOARD PRINCIPAL
# ══════════════════════════════════════════════════════════════════════════════

def page_dashboard(sesion_id, modelo_activo):
    if sesion_id is None:
        st.info("👋 Aún no hay datos. Ve a **Procesar CSV** para cargar tu primer archivo.")
        return

    df = cargar_tickets_sesion(sesion_id)
    kpis_df = cargar_kpis_sesion(sesion_id)

    if df.empty:
        st.warning("La sesión no contiene tickets.")
        return

    # Asegurar compatibilidad con sesiones antiguas
    for col, default in [("grupo_resolutor", "No asignado"), ("persona_asignada", "No asignado"), ("tiempo_proceso_ms", 0.0)]:
        if col not in df.columns:
            df[col] = default
        else:
            df[col] = df[col].fillna(default).replace({"": default})

    # ── Header ─────────────────────────────────────────────────────────────
    st.markdown(f"""
    <div style="background:linear-gradient(135deg,#1E3A5F,#2980B9);
                border-radius:16px;padding:1.4rem 2rem;margin-bottom:1.2rem;color:white">
        <h2 style="margin:0;font-size:1.55rem">🎯 Dashboard de Categorización Inteligente</h2>
        <p style="margin:0.3rem 0 0 0;opacity:0.88;font-size:0.88rem">
            Sesión #{sesion_id} · {len(df):,} tickets analizados · Motor: {modelo_activo}
        </p>
    </div>
    """, unsafe_allow_html=True)

    # ── Filtros globales del Dashboard (HU-08 + Grupo/Persona) ─────────────
    fechas_series = pd.to_datetime(df.get("fecha_registro"), errors="coerce").dt.date
    fecha_min = fechas_series.dropna().min() if not fechas_series.dropna().empty else None
    fecha_max = fechas_series.dropna().max() if not fechas_series.dropna().empty else None

    with st.expander("🎛️ Filtros de análisis (Fechas, Estado, Grupo Resolutor, Técnico)", expanded=False):
        f1, f2, f3, f4 = st.columns(4)
        estados_disp = sorted(df["estado"].fillna("Desconocido").unique().tolist())
        grupos_disp = sorted(df["grupo_resolutor"].unique().tolist())
        personas_disp = sorted(df["persona_asignada"].unique().tolist())
        with f1:
            if fecha_min and fecha_max:
                rango_fechas = st.date_input(
                    "Rango de fechas",
                    value=(fecha_min, fecha_max),
                    min_value=fecha_min,
                    max_value=fecha_max,
                )
            else:
                rango_fechas = None
        with f2:
            sel_estado = st.multiselect("Estado del ticket", estados_disp, default=estados_disp)
        with f3:
            sel_grupo = st.multiselect("Grupo resolutor", grupos_disp, default=[])
        with f4:
            sel_persona = st.multiselect("Persona asignada", personas_disp, default=[])

    df_view = df[df["estado"].fillna("Desconocido").isin(sel_estado)] if sel_estado else df.copy()
    filtro_fecha_activo = False
    if isinstance(rango_fechas, tuple) and len(rango_fechas) == 2 and fecha_min and fecha_max:
        f_ini, f_fin = rango_fechas
        if f_ini > fecha_min or f_fin < fecha_max:
            filtro_fecha_activo = True
            df_view = df_view[(fechas_series.loc[df_view.index] >= f_ini) & (fechas_series.loc[df_view.index] <= f_fin)]
    if sel_grupo:
        df_view = df_view[df_view["grupo_resolutor"].isin(sel_grupo)]
    if sel_persona:
        df_view = df_view[df_view["persona_asignada"].isin(sel_persona)]

    if df_view.empty:
        st.warning("No hay tickets que coincidan con los filtros seleccionados.")
        return

    # Recalcular métricas si hay filtro activo; si no, leer de kpis_df (cuando existan)
    hay_filtro = bool(filtro_fecha_activo or sel_grupo or sel_persona or (len(sel_estado) < len(estados_disp)))
    if hay_filtro or kpis_df.empty:
        df_calc = df_view.rename(columns={
            "categoria_original": "Categoria",
            "categoria_sugerida": "Categoria_Sugerida",
            "match_resultado": "Match",
            "precision_valor": "Precision",
            "proceso": "Proceso",
            "tiempo_proceso_ms": "Tiempo_Proceso_ms",
        })
        kpis_filtrados = {k["nombre"]: k["valor"] for k in calcular_todos_kpis(df_calc)}
        def kv(nombre, default=0.0):
            return float(kpis_filtrados.get(nombre, default))
    else:
        def kv(nombre, default=0.0):
            r = kpis_df[kpis_df["kpi_nombre"] == nombre]
            return float(r["kpi_valor"].iloc[0]) if not r.empty else default

    total = len(df_view)
    precision_prom = kv("precision_promedio_modelo")
    tasa_match = kv("tasa_match_categorias")
    reduccion_rel_otros = kv("reduccion_uso_categoria_otros")
    pct_otros_orig = kv("pct_otros_sobre_total")
    pct_otros_post = kv("pct_otros_post_modelo")
    pct_correcta = kv("tasa_correcta_categorizacion_final")
    reduccion_abs = kv("reduccion_absoluta_otros")
    pct_rapidos = kv("pct_tickets_menor_500ms")

    # ── KPI Row ────────────────────────────────────────────────────────────
    seccion("Métricas Clave")
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    with c1: kpi_card(f"{total:,}", "Total Tickets", "en vista actual", COLORS["primary"], "🎫")
    with c2: kpi_card(f"{precision_prom:.1f}%", "Confianza Modelo", "umbral ≥ 80%", COLORS["accent"], "🎯")
    with c3: kpi_card(f"{tasa_match:.1f}%", "Tasa de Match", "cat. validada", COLORS["secondary"], "✅")
    with c4: kpi_card(f"{reduccion_rel_otros:.1f}%", "Reducción 'Otros'", f"{int(reduccion_abs)} reclasificados", COLORS["warning"], "🔄")
    with c5: kpi_card(f"{pct_correcta:.1f}%", "Correcta Final", "tras correcciones", COLORS["accent"], "📈")
    with c6: kpi_card(f"{pct_rapidos:.1f}%", "Tickets < 0.5s", "meta CPU ≥ 95%", COLORS["primary"], "⚡")

    st.markdown("<br>", unsafe_allow_html=True)

    # ── Gauge Row ──────────────────────────────────────────────────────────
    seccion("Indicadores de Rendimiento")
    g1, g2, g3 = st.columns(3)
    with g1:
        st.plotly_chart(gauge_chart(precision_prom, "Confianza Promedio", color="#27AE60"),
                        use_container_width=True, key="g1")
    with g2:
        st.plotly_chart(gauge_chart(tasa_match, "Tasa de Match", color="#2980B9"),
                        use_container_width=True, key="g2")
    with g3:
        st.plotly_chart(gauge_chart(reduccion_rel_otros, "Reducción Relativa 'Otros'", color="#E67E22"),
                        use_container_width=True, key="g3")

    # ── Row: Distribución Match + Reducción Otros ─────────────────────────
    seccion("Análisis de Resultados")
    col_left, col_right = st.columns([1.2, 1])

    with col_left:
        match_counts = df_view["match_resultado"].value_counts().reset_index()
        match_counts.columns = ["Resultado", "Cantidad"]
        fig_match = px.bar(
            match_counts, x="Cantidad", y="Resultado", orientation="h",
            color="Resultado", color_discrete_map=MATCH_COLORS,
            title="Distribución por Resultado de Validación", text="Cantidad",
        )
        fig_match.update_traces(textposition="outside", textfont_size=12)
        fig_match.update_layout(
            showlegend=False, height=330,
            plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
            margin=dict(t=40, b=10, l=10, r=30), font={"family": "Inter"}, title_font_size=13,
        )
        st.plotly_chart(fig_match, use_container_width=True)

    with col_right:
        otros_data = pd.DataFrame({
            "Momento": ["Antes (original)", "Después (modelo)"],
            "% en Otros": [round(pct_otros_orig, 1), round(pct_otros_post, 1)],
        })
        fig_otros = px.bar(
            otros_data, x="Momento", y="% en Otros", color="Momento",
            color_discrete_map={"Antes (original)": COLORS["otros"], "Después (modelo)": COLORS["accent"]},
            title="Reducción del uso de categorías 'Otros'", text="% en Otros",
        )
        fig_otros.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
        fig_otros.update_layout(
            showlegend=False, height=330,
            plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
            margin=dict(t=40, b=10, l=10, r=10), yaxis_title="% del Total",
            font={"family": "Inter"}, title_font_size=13,
        )
        st.plotly_chart(fig_otros, use_container_width=True)

    # ── Desempeño por Grupo Resolutor y Técnico N1/N2 ──────────────────────
    seccion("Desempeño por Grupo Resolutor y Técnico Asignado (Gestión Supervisor TI)")
    tab_grp, tab_tec = st.tabs(["🏢 Por Grupo Resolutor", "👤 Por Persona Asignada (N1/N2)"])

    with tab_grp:
        df_grp = kpis_por_grupo_y_persona(df_view, "grupo_resolutor")
        if not df_grp.empty:
            top_grp = df_grp.head(12).sort_values("Total_Tickets", ascending=True)
            fig_grp = px.bar(
                top_grp, x=["Match_Correcto", "Errores_Detectados", "Tickets_Otros"],
                y="grupo_resolutor", orientation="h",
                title="Top 12 Grupos Resolutores: Match vs Errores vs 'Otros'",
                labels={"value": "Tickets", "grupo_resolutor": "Grupo Resolutor", "variable": "Indicador"},
                color_discrete_map={
                    "Match_Correcto": COLORS["accent"],
                    "Errores_Detectados": COLORS["warning"],
                    "Tickets_Otros": COLORS["danger"],
                },
            )
            fig_grp.update_layout(
                height=380, plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                margin=dict(t=40, b=20, l=10, r=20), font={"family": "Inter"},
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            )
            st.plotly_chart(fig_grp, use_container_width=True)
            st.dataframe(df_grp, use_container_width=True, hide_index=True)

    with tab_tec:
        df_tec = kpis_por_grupo_y_persona(df_view, "persona_asignada")
        if not df_tec.empty:
            top_tec = df_tec.head(15).sort_values("Tasa_Error_%", ascending=True)
            fig_tec = px.bar(
                top_tec, x="Tasa_Error_%", y="persona_asignada", orientation="h",
                color="Pct_Otros_%", color_continuous_scale="YlOrRd",
                text="Tasa_Error_%",
                title="Top 15 Técnicos por Volumen: % Errores de Categorización (color = % 'Otros')",
                hover_data=["Total_Tickets", "Tasa_Match_%", "Pct_Otros_%"],
            )
            fig_tec.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
            fig_tec.update_layout(
                height=420, plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                margin=dict(t=40, b=20, l=10, r=40), font={"family": "Inter"},
                yaxis_title="Persona Asignada", xaxis_title="% Errores Detectados",
            )
            st.plotly_chart(fig_tec, use_container_width=True)
            st.dataframe(df_tec, use_container_width=True, hide_index=True)

    # ── Top categorías + Precision histogram ──────────────────────────────
    seccion("Distribución de Categorías y Confianza")
    col_a, col_b = st.columns([1.2, 1])

    with col_a:
        orig_dist = df_view["categoria_original"].replace({"": "Sin categoría"}).value_counts().head(10).reset_index()
        orig_dist.columns = ["Categoria", "Original"]
        sug_dist = df_view["categoria_sugerida"].value_counts().head(10).reset_index()
        sug_dist.columns = ["Categoria", "Sugerida"]
        merged = orig_dist.merge(sug_dist, on="Categoria", how="outer").fillna(0)

        fig_cat = go.Figure()
        fig_cat.add_trace(go.Bar(name="Original", x=merged["Categoria"], y=merged["Original"],
                                 marker_color=COLORS["danger"], opacity=0.8))
        fig_cat.add_trace(go.Bar(name="Post-Modelo", x=merged["Categoria"], y=merged["Sugerida"],
                                 marker_color=COLORS["accent"], opacity=0.8))
        fig_cat.update_layout(
            barmode="group", title="Distribución: Original vs Post-Modelo (Top 10)",
            height=340, plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
            margin=dict(t=40, b=80, l=10, r=10), xaxis_tickangle=-35,
            font={"family": "Inter"}, title_font_size=13,
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        )
        st.plotly_chart(fig_cat, use_container_width=True)

    with col_b:
        fig_hist = px.histogram(
            df_view, x="precision_valor", nbins=20,
            color_discrete_sequence=[COLORS["secondary"]],
            title="Distribución de Confianza del Modelo",
        )
        fig_hist.add_vline(x=0.80, line_dash="dash", line_color=COLORS["danger"],
                           annotation_text="Umbral 80%", annotation_position="top right")
        fig_hist.add_vline(x=0.50, line_dash="dot", line_color="#8E44AD",
                           annotation_text="Umbral HU-06 (50%)", annotation_position="top left")
        fig_hist.update_layout(
            height=340, plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
            margin=dict(t=40, b=20, l=10, r=10),
            xaxis_title="Confianza", yaxis_title="Cantidad de Tickets",
            font={"family": "Inter"}, title_font_size=13,
        )
        st.plotly_chart(fig_hist, use_container_width=True)

    # ── Resumen por proceso ────────────────────────────────────────────────
    seccion("Resumen por Proceso")
    proc_summary = df_view.groupby("proceso").agg(
        Tickets=("clave_incidencia", "count"),
        Precision_Media=("precision_valor", "mean"),
    ).reset_index()
    proc_summary["Precision_Media"] = (proc_summary["Precision_Media"] * 100).round(1)
    proc_summary["Proceso"] = proc_summary["proceso"].map({
        "PROCESO_1_VALIDACION":         "✅ Proceso 1: Validación",
        "PROCESO_2_RECATEGORIZACION":   "🔄 Proceso 2: Recategorización Otros",
        "PROCESO_3_CORRECCION":         "🔧 Proceso 3: Corrección",
        "PROCESO_4_ASIGNACION_INICIAL": "🆕 Proceso 4: Asignación Inicial (sin categoría)",
        "NO_PROCESABLE":                "⚪ No procesable (< 3 palabras útiles)",
    }).fillna(proc_summary["proceso"])
    st.dataframe(
        proc_summary[["Proceso", "Tickets", "Precision_Media"]].rename(
            columns={"Precision_Media": "Confianza Media (%)"}
        ),
        use_container_width=True, hide_index=True,
    )


# ══════════════════════════════════════════════════════════════════════════════
# PÁGINA: EXPLORAR TICKETS
# ══════════════════════════════════════════════════════════════════════════════

def page_explorar(sesion_id):
    st.title("🔍 Explorar Tickets")
    if sesion_id is None:
        st.info("Carga datos primero en Procesar CSV.")
        return

    df = cargar_tickets_sesion(sesion_id)
    if df.empty:
        st.warning("No hay tickets en esta sesión.")
        return

    for col in ["grupo_resolutor", "persona_asignada"]:
        if col not in df.columns:
            df[col] = "No asignado"
        else:
            df[col] = df[col].fillna("No asignado").replace({"": "No asignado"})

    # Filtros fila 1
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        match_opts = df["match_resultado"].unique().tolist()
        match_filter = st.multiselect("Resultado Match", match_opts, default=match_opts)
    with c2:
        cats_opts = sorted(df["categoria_original"].fillna("").replace({"": "Sin categoría"}).unique().tolist())
        cat_filter = st.multiselect("Categoría Original", cats_opts, default=cats_opts)
    with c3:
        proc_opts = df["proceso"].unique().tolist()
        proc_filter = st.multiselect("Proceso", proc_opts, default=proc_opts)
    with c4:
        prec_min = st.slider("Confianza mínima (%)", 0, 100, 0, 5)

    # Filtros fila 2 (Grupo resolutor, Persona asignada, Estado, Búsqueda texto)
    f1, f2, f3, f4 = st.columns(4)
    with f1:
        grp_opts = sorted(df["grupo_resolutor"].unique().tolist())
        grp_filter = st.multiselect("Grupo resolutor", grp_opts, default=[])
    with f2:
        per_opts = sorted(df["persona_asignada"].unique().tolist())
        per_filter = st.multiselect("Persona asignada", per_opts, default=[])
    with f3:
        est_opts = sorted(df["estado"].fillna("Desconocido").unique().tolist())
        est_filter = st.multiselect("Estado", est_opts, default=est_opts)
    with f4:
        texto_busq = st.text_input("Buscar en clave o resumen", "")

    cat_series = df["categoria_original"].fillna("").replace({"": "Sin categoría"})
    mask = (
        df["match_resultado"].isin(match_filter)
        & cat_series.isin(cat_filter)
        & df["proceso"].isin(proc_filter)
        & df["estado"].fillna("Desconocido").isin(est_filter)
        & (df["precision_valor"] >= prec_min / 100)
    )
    if grp_filter:
        mask &= df["grupo_resolutor"].isin(grp_filter)
    if per_filter:
        mask &= df["persona_asignada"].isin(per_filter)
    if texto_busq.strip():
        q = texto_busq.strip().lower()
        mask &= (
            df["clave_incidencia"].fillna("").str.lower().str.contains(q, regex=False)
            | df["resumen"].fillna("").str.lower().str.contains(q, regex=False)
        )

    df_filtrado = df[mask]
    st.caption(f"Mostrando {len(df_filtrado):,} de {len(df):,} tickets")

    cols_show = [
        "clave_incidencia", "resumen", "grupo_resolutor", "persona_asignada",
        "categoria_original", "categoria_modelo", "categoria_sugerida",
        "match_resultado", "precision_valor", "proceso", "accion",
    ]
    cols_disp = [c for c in cols_show if c in df_filtrado.columns]

    df_display = df_filtrado[cols_disp].copy()
    df_display["precision_valor"] = (df_display["precision_valor"] * 100).round(1).astype(str) + "%"
    rename_map = {
        "clave_incidencia": "Clave",
        "resumen": "Resumen",
        "grupo_resolutor": "Grupo Resolutor",
        "persona_asignada": "Persona Asignada",
        "categoria_original": "Cat. Original",
        "categoria_modelo": "Cat. Modelo",
        "categoria_sugerida": "Cat. Sugerida",
        "match_resultado": "Match",
        "precision_valor": "Confianza",
        "proceso": "Proceso",
        "accion": "Acción",
    }
    df_display = df_display.rename(columns=rename_map)

    st.dataframe(df_display, use_container_width=True, height=500, hide_index=True)

    csv = df_filtrado.to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        "📥 Descargar filtro actual",
        csv,
        "tickets_filtrados.csv",
        mime="text/csv",
        use_container_width=True,
    )


# ══════════════════════════════════════════════════════════════════════════════
# PÁGINA: REVISAR SUGERENCIAS (HU-09)
# ══════════════════════════════════════════════════════════════════════════════

def page_sugerencias(sesion_id):
    st.title("🏷️ Revisión de Nuevas Categorías (HU-09)")
    st.markdown(
        "Revisa las categorías propuestas por el módulo generativo/clustering (HU-06) para tickets "
        "con similitud < 50%. Al **Aprobar**, la categoría se incorpora al diccionario oficial."
    )

    if sesion_id is None:
        st.info("Carga datos primero en Procesar CSV.")
        return

    db = get_db()
    col_f1, col_f2 = st.columns([1, 1])
    with col_f1:
        filtro_estado = st.selectbox(
            "Filtrar por estado",
            ["Pendiente de aprobación", "Aprobada", "Rechazada", "Pospuesta", "Todas"],
        )
    with col_f2:
        responsable = st.text_input("Responsable (Supervisor TI)", value="Supervisor TI")

    estado_q = None if filtro_estado == "Todas" else filtro_estado
    df_sug = cargar_sugerencias(sesion_id=sesion_id, estado=estado_q)

    if df_sug.empty:
        st.info(f"No hay sugerencias con estado '{filtro_estado}' en la sesión #{sesion_id}.")
        return

    st.caption(f"Mostrando {len(df_sug)} sugerencias")

    for _, row in df_sug.head(30).iterrows():
        sid = int(row["id"])
        dup_badge = (
            f" ⚠️ Posible duplicado de '{row['categoria_similar']}'"
            if row["alerta_duplicado"]
            else ""
        )
        titulo = (
            f"#{sid} · {row['clave_incidencia']} → **{row['categoria_propuesta']}** "
            f"({float(row['puntaje_confianza'])*100:.0f}%) [{row['estado']}]{dup_badge}"
        )
        with st.expander(titulo, expanded=(row["estado"] == "Pendiente de aprobación")):
            st.write(f"**Categoría original:** {row['categoria_original'] or 'Sin categoría'}")
            st.write(f"**Descripción (anonimizada):** {row['descripcion']}")
            if row["alerta_duplicado"]:
                st.warning(
                    f"⚠️ Alerta R06: esta propuesta es similar a la categoría existente "
                    f"**'{row['categoria_similar']}'**. Verifica antes de aprobar."
                )

            b1, b2, b3 = st.columns(3)
            if b1.button("✅ Aprobar", key=f"apr_{sid}", use_container_width=True):
                res = db.actualizar_estado_sugerencia(sid, "Aprobada", responsable)
                st.cache_data.clear()
                msg = "Categoría aprobada y agregada al diccionario." if res["agregada_al_diccionario"] else "Categoría aprobada (ya existía en diccionario)."
                st.success(msg)
                st.rerun()
            if b2.button("❌ Rechazar", key=f"rec_{sid}", use_container_width=True):
                db.actualizar_estado_sugerencia(sid, "Rechazada", responsable)
                st.cache_data.clear()
                st.info("Sugerencia rechazada.")
                st.rerun()
            if b3.button("⏸️ Posponer", key=f"pos_{sid}", use_container_width=True):
                db.actualizar_estado_sugerencia(sid, "Pospuesta", responsable)
                st.cache_data.clear()
                st.info("Sugerencia pospuesta.")
                st.rerun()


# ══════════════════════════════════════════════════════════════════════════════
# PÁGINA: KPIs DETALLADOS
# ══════════════════════════════════════════════════════════════════════════════

def page_kpis(sesion_id):
    st.title("📊 KPIs Detallados")
    if sesion_id is None:
        st.info("Carga datos primero.")
        return

    kpis_df = cargar_kpis_sesion(sesion_id)
    if kpis_df.empty:
        st.warning("No hay KPIs para esta sesión.")
        return

    categorias = kpis_df["kpi_categoria"].unique().tolist()
    tabs = st.tabs([f"📂 {c}" for c in categorias])

    for tab, cat in zip(tabs, categorias):
        with tab:
            df_cat = kpis_df[kpis_df["kpi_categoria"] == cat].copy()
            df_cat["kpi_valor"] = pd.to_numeric(df_cat["kpi_valor"], errors="coerce")

            if len(df_cat) <= 8:
                fig = px.bar(
                    df_cat.sort_values("kpi_valor", ascending=True),
                    x="kpi_valor", y="kpi_nombre", orientation="h",
                    color="kpi_valor",
                    color_continuous_scale=["#E74C3C", "#E67E22", "#27AE60"],
                    text="kpi_valor", title=f"KPIs: {cat}",
                )
                fig.update_traces(texttemplate="%{text:.2f}", textposition="outside")
                fig.update_layout(
                    height=max(250, len(df_cat) * 50), coloraxis_showscale=False,
                    plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                    margin=dict(t=40, b=10), font={"family": "Inter"},
                )
                st.plotly_chart(fig, use_container_width=True)

            st.dataframe(
                df_cat[["kpi_nombre", "kpi_valor", "kpi_descripcion"]].rename(
                    columns={"kpi_nombre": "KPI", "kpi_valor": "Valor", "kpi_descripcion": "Descripción"}
                ),
                use_container_width=True, hide_index=True,
            )


# ══════════════════════════════════════════════════════════════════════════════
# PÁGINA: EVOLUCIÓN HISTÓRICA
# ══════════════════════════════════════════════════════════════════════════════

def page_evolucion():
    st.title("📈 Evolución Histórica de KPIs")
    db = get_db()
    sesiones = cargar_sesiones()

    if len(sesiones) < 2:
        st.info("Se necesitan al menos 2 sesiones para ver evolución temporal.")
        if not sesiones.empty:
            st.dataframe(
                sesiones[["id", "fecha_procesamiento", "total_tickets", "modelo_usado", "archivo_origen"]],
                use_container_width=True, hide_index=True,
            )
        return

    kpis_seguimiento = [
        ("precision_promedio_modelo", "Confianza Promedio (%)", COLORS["accent"]),
        ("tasa_match_categorias", "Tasa de Match (%)", COLORS["secondary"]),
        ("reduccion_uso_categoria_otros", "Reducción Relativa 'Otros' (%)", COLORS["warning"]),
        ("pct_otros_sobre_total", "% Tickets en Otros (Orig.)", COLORS["danger"]),
        ("pct_otros_post_modelo", "% Tickets en Otros (Post)", COLORS["accent"]),
        ("tasa_correcta_categorizacion_final", "Tasa Categorización Correcta Final (%)", COLORS["primary"]),
        ("pct_tickets_menor_500ms", "% Tickets < 0.5s", "#16A085"),
    ]

    selected = st.multiselect(
        "Selecciona KPIs a comparar",
        [k[1] for k in kpis_seguimiento],
        default=[k[1] for k in kpis_seguimiento[:3]],
    )

    kpis_sel = [k for k in kpis_seguimiento if k[1] in selected]
    fig = go.Figure()

    for nombre_db, label, color in kpis_sel:
        df_kpi = db.obtener_evolucion_kpis(nombre_db)
        if not df_kpi.empty:
            fig.add_trace(go.Scatter(
                x=df_kpi["fecha_procesamiento"].str[:16],
                y=df_kpi["kpi_valor"],
                name=label, mode="lines+markers",
                line=dict(color=color, width=2), marker=dict(size=8),
            ))

    fig.add_hline(y=80, line_dash="dash", line_color=COLORS["danger"],
                  annotation_text="Umbral 80%", annotation_position="right")
    fig.update_layout(
        title="Evolución Temporal de KPIs", height=450,
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        xaxis_title="Sesión / Fecha", yaxis_title="Valor (%)", font={"family": "Inter"},
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        margin=dict(t=50, b=40, l=10, r=10),
    )
    st.plotly_chart(fig, use_container_width=True)

    st.markdown("**Comparativa entre sesiones:**")
    rows = []
    for nombre_db, label, _ in kpis_seguimiento:
        df_kpi = db.obtener_evolucion_kpis(nombre_db)
        if not df_kpi.empty:
            row = {"KPI": label}
            for _, r in df_kpi.iterrows():
                row[f"Sesión {r['sesion_id']}"] = f"{r['kpi_valor']:.1f}%"
            rows.append(row)
    if rows:
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


# ══════════════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════════════

def main():
    pagina, sesion_id, modelo_activo = render_sidebar()

    if pagina == "Dashboard Principal":
        page_dashboard(sesion_id, modelo_activo)
    elif pagina == "Procesar CSV":
        page_procesar()
    elif pagina == "Explorar Tickets":
        page_explorar(sesion_id)
    elif pagina == "Revisar Sugerencias":
        page_sugerencias(sesion_id)
    elif pagina == "KPIs Detallados":
        page_kpis(sesion_id)
    elif pagina == "Evolución Histórica":
        page_evolucion()


if __name__ == "__main__":
    main()
