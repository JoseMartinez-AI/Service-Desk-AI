"""
Módulo de Base de Datos SQLite
================================
Gestiona el almacenamiento persistente de tickets procesados (incluyendo
Grupo resolutor y Persona asignada), sesiones, KPIs y sugerencias HU-06/HU-09.
"""

import json
import logging
import sqlite3
from datetime import datetime
from pathlib import Path
import pandas as pd

try:
    from .config import CATEGORIAS_DEFAULT, DB_DEFAULT, NO_ASIGNADO, configurar_logging
except ImportError:
    from modules.config import CATEGORIAS_DEFAULT, DB_DEFAULT, NO_ASIGNADO, configurar_logging

configurar_logging()
logger = logging.getLogger("DB")


class GestorDB:
    """Gestor de base de datos SQLite para el sistema de categorización."""

    def __init__(self, ruta_db: str = None):
        self.ruta_db = str(ruta_db or DB_DEFAULT)
        Path(self.ruta_db).parent.mkdir(parents=True, exist_ok=True)
        self._inicializar_tablas()

    def _conectar(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.ruta_db)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _migrar_columnas_tickets(self, conn: sqlite3.Connection) -> None:
        """Agrega columnas nuevas de forma segura si la tabla ya existía."""
        cols_existentes = {
            row["name"] for row in conn.execute("PRAGMA table_info(tickets)").fetchall()
        }
        nuevas_columnas = {
            "subcategoria_original": "TEXT DEFAULT ''",
            "grupo_resolutor": f"TEXT DEFAULT '{NO_ASIGNADO}'",
            "persona_asignada": f"TEXT DEFAULT '{NO_ASIGNADO}'",
            "tiempo_proceso_ms": "REAL DEFAULT 0.0",
            "origen_sugerencia": "TEXT DEFAULT 'diccionario'",
        }
        for col, tipo in nuevas_columnas.items():
            if col not in cols_existentes:
                conn.execute(f"ALTER TABLE tickets ADD COLUMN {col} {tipo}")
                logger.info(f"Migración DB: columna '{col}' agregada a 'tickets'")

    def _migrar_columnas_sesiones(self, conn: sqlite3.Connection) -> None:
        """Agrega columna data_profile_json a sesiones si la tabla ya existía."""
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(sesiones)").fetchall()}
        if "data_profile_json" not in cols:
            conn.execute("ALTER TABLE sesiones ADD COLUMN data_profile_json TEXT DEFAULT '{}'")
            logger.info("Migración DB: columna 'data_profile_json' agregada a 'sesiones'")

    def _inicializar_tablas(self):
        """Crea todas las tablas si no existen y ejecuta migraciones seguras."""
        with self._conectar() as conn:
            conn.executescript("""
                -- Sesiones de procesamiento
                CREATE TABLE IF NOT EXISTS sesiones (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fecha_procesamiento TEXT NOT NULL,
                    archivo_origen TEXT,
                    total_tickets INTEGER,
                    modelo_usado TEXT,
                    umbral_precision REAL,
                    resumen_json TEXT,
                    data_profile_json TEXT DEFAULT '{}'
                );

                -- Tickets procesados
                CREATE TABLE IF NOT EXISTS tickets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sesion_id INTEGER REFERENCES sesiones(id),
                    clave_incidencia TEXT,
                    resumen TEXT,
                    descripcion TEXT,
                    solucion TEXT,
                    estado TEXT,
                    prioridad TEXT,
                    categoria_original TEXT,
                    subcategoria_original TEXT DEFAULT '',
                    grupo_resolutor TEXT DEFAULT 'No asignado',
                    persona_asignada TEXT DEFAULT 'No asignado',
                    categoria_modelo TEXT,
                    categoria_sugerida TEXT,
                    match_resultado TEXT,
                    precision_valor REAL,
                    proceso TEXT,
                    accion TEXT,
                    top1 TEXT,
                    top2 TEXT,
                    top3 TEXT,
                    origen_sugerencia TEXT DEFAULT 'diccionario',
                    tiempo_proceso_ms REAL DEFAULT 0.0,
                    fecha_registro TEXT DEFAULT (datetime('now'))
                );

                -- KPIs por sesión
                CREATE TABLE IF NOT EXISTS kpis (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sesion_id INTEGER REFERENCES sesiones(id),
                    fecha_calculo TEXT,
                    kpi_nombre TEXT,
                    kpi_valor REAL,
                    kpi_descripcion TEXT,
                    kpi_categoria TEXT
                );

                -- Sugerencias de nuevas categorías (HU-06 / HU-09)
                CREATE TABLE IF NOT EXISTS sugerencias_categorias (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sesion_id INTEGER REFERENCES sesiones(id),
                    clave_incidencia TEXT,
                    descripcion TEXT,
                    categoria_original TEXT,
                    categoria_propuesta TEXT NOT NULL,
                    puntaje_confianza REAL,
                    origen TEXT DEFAULT 'generativo',
                    estado TEXT DEFAULT 'Pendiente de aprobación',
                    alerta_duplicado INTEGER DEFAULT 0,
                    categoria_similar TEXT DEFAULT '',
                    responsable_revision TEXT DEFAULT '',
                    fecha_sugerencia TEXT DEFAULT (datetime('now')),
                    fecha_revision TEXT DEFAULT ''
                );
            """)

            self._migrar_columnas_sesiones(conn)
            self._migrar_columnas_tickets(conn)

            conn.executescript("""
                CREATE INDEX IF NOT EXISTS idx_tickets_sesion ON tickets(sesion_id);
                CREATE INDEX IF NOT EXISTS idx_tickets_match ON tickets(match_resultado);
                CREATE INDEX IF NOT EXISTS idx_tickets_categoria ON tickets(categoria_original);
                CREATE INDEX IF NOT EXISTS idx_tickets_grupo ON tickets(grupo_resolutor);
                CREATE INDEX IF NOT EXISTS idx_tickets_persona ON tickets(persona_asignada);
                CREATE INDEX IF NOT EXISTS idx_kpis_sesion ON kpis(sesion_id);
                CREATE INDEX IF NOT EXISTS idx_kpis_nombre ON kpis(kpi_nombre);
                CREATE INDEX IF NOT EXISTS idx_sug_sesion ON sugerencias_categorias(sesion_id);
                CREATE INDEX IF NOT EXISTS idx_sug_estado ON sugerencias_categorias(estado);
            """)
        logger.info(f"Base de datos inicializada: {self.ruta_db}")

    def guardar_sesion(
        self,
        archivo_origen: str,
        df: pd.DataFrame,
        resumen: dict,
        modelo: str = None,
        umbral: float = 0.80,
        data_profile: dict = None,
    ) -> int:
        """Guarda una sesión completa de procesamiento de forma masiva."""
        fecha = datetime.now().isoformat()
        modelo_real = modelo or resumen.get("modelo_usado", "tfidf-hibrido-multiproto-es")

        with self._conectar() as conn:
            cur = conn.execute(
                """INSERT INTO sesiones
                   (fecha_procesamiento, archivo_origen, total_tickets, modelo_usado,
                    umbral_precision, resumen_json, data_profile_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    fecha,
                    archivo_origen,
                    len(df),
                    modelo_real,
                    umbral,
                    json.dumps(resumen, ensure_ascii=False),
                    json.dumps(data_profile or {}, ensure_ascii=False),
                ),
            )
            sesion_id = cur.lastrowid

            registros = [
                (
                    sesion_id,
                    str(row.get("Clave de incidencia", "")),
                    str(row.get("Resumen", ""))[:500],
                    str(row.get("Descripción", ""))[:2000],
                    str(row.get("Solución", ""))[:1000],
                    str(row.get("Estado", "")),
                    str(row.get("Prioridad", "")),
                    str(row.get("Categoria", "")),
                    str(row.get("Subcategoria", "")),
                    str(row.get("Grupo resolutor", NO_ASIGNADO) or NO_ASIGNADO),
                    str(row.get("Persona asignada", NO_ASIGNADO) or NO_ASIGNADO),
                    str(row.get("Categoria_Modelo", "")),
                    str(row.get("Categoria_Sugerida", "")),
                    str(row.get("Match", "")),
                    float(row.get("Precision", 0.0)),
                    str(row.get("Proceso", "")),
                    str(row.get("Accion", ""))[:500],
                    str(row.get("Top1", "")),
                    str(row.get("Top2", "")),
                    str(row.get("Top3", "")),
                    str(row.get("Origen_Sugerencia", "diccionario")),
                    float(row.get("Tiempo_Proceso_ms", 0.0)),
                )
                for row in df.to_dict("records")
            ]

            conn.executemany(
                """INSERT INTO tickets
                   (sesion_id, clave_incidencia, resumen, descripcion, solucion,
                    estado, prioridad, categoria_original, subcategoria_original,
                    grupo_resolutor, persona_asignada, categoria_modelo,
                    categoria_sugerida, match_resultado, precision_valor,
                    proceso, accion, top1, top2, top3, origen_sugerencia,
                    tiempo_proceso_ms)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                registros,
            )

        logger.info(f"Sesión {sesion_id} guardada con {len(df)} tickets.")
        return sesion_id

    def guardar_kpis(self, sesion_id: int, kpis: list[dict]):
        """Guarda lista de KPIs para una sesión."""
        fecha = datetime.now().isoformat()
        with self._conectar() as conn:
            conn.executemany(
                """INSERT INTO kpis (sesion_id, fecha_calculo, kpi_nombre,
                   kpi_valor, kpi_descripcion, kpi_categoria)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                [
                    (
                        sesion_id,
                        fecha,
                        k["nombre"],
                        k["valor"],
                        k.get("descripcion", ""),
                        k.get("categoria", "General"),
                    )
                    for k in kpis
                ],
            )
        logger.info(f"KPIs guardados para sesión {sesion_id}: {len(kpis)} indicadores.")

    def guardar_sugerencias(self, sesion_id: int, sugerencias: list[dict]) -> int:
        """Guarda propuestas de nuevas categorías (HU-06) para revisión (HU-09)."""
        if not sugerencias:
            return 0
        with self._conectar() as conn:
            conn.executemany(
                """INSERT INTO sugerencias_categorias
                   (sesion_id, clave_incidencia, descripcion, categoria_original,
                    categoria_propuesta, puntaje_confianza, origen, estado,
                    alerta_duplicado, categoria_similar)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (
                        sesion_id,
                        s.get("clave_incidencia", ""),
                        s.get("descripcion", ""),
                        s.get("categoria_original", ""),
                        s.get("categoria_propuesta", ""),
                        float(s.get("puntaje_confianza", 0.0)),
                        s.get("origen", "generativo"),
                        s.get("estado", "Pendiente de aprobación"),
                        int(s.get("alerta_duplicado", 0)),
                        s.get("categoria_similar", ""),
                    )
                    for s in sugerencias
                ],
            )
        logger.info(f"Sugerencias HU-06 guardadas para sesión {sesion_id}: {len(sugerencias)}")
        return len(sugerencias)

    def obtener_sugerencias(self, sesion_id: int = None, estado: str = None) -> pd.DataFrame:
        """Lista sugerencias de nuevas categorías para revisión del Supervisor (HU-09)."""
        query = "SELECT * FROM sugerencias_categorias WHERE 1=1"
        params: list = []
        if sesion_id is not None:
            query += " AND sesion_id = ?"
            params.append(sesion_id)
        if estado:
            query += " AND estado = ?"
            params.append(estado)
        query += " ORDER BY id DESC"
        with self._conectar() as conn:
            return pd.read_sql(query, conn, params=params)

    def actualizar_estado_sugerencia(
        self,
        sugerencia_id: int,
        nuevo_estado: str,
        responsable: str,
        ruta_categorias: str = None,
    ) -> dict:
        """
        Actualiza el estado de una sugerencia (Aprobada / Rechazada / Pospuesta).
        Si se aprueba, incorpora la categoría al diccionario JSON si no existe.
        """
        fecha_rev = datetime.now().isoformat()
        agregada_al_diccionario = False

        with self._conectar() as conn:
            row = conn.execute(
                "SELECT categoria_propuesta FROM sugerencias_categorias WHERE id = ?",
                (sugerencia_id,),
            ).fetchone()
            if not row:
                raise ValueError(f"Sugerencia ID {sugerencia_id} no encontrada.")

            cat_propuesta = row["categoria_propuesta"]
            conn.execute(
                """UPDATE sugerencias_categorias
                   SET estado = ?, responsable_revision = ?, fecha_revision = ?
                   WHERE id = ?""",
                (nuevo_estado, responsable, fecha_rev, sugerencia_id),
            )

        if nuevo_estado == "Aprobada" and cat_propuesta:
            ruta = Path(ruta_categorias) if ruta_categorias else CATEGORIAS_DEFAULT
            if ruta.exists():
                with open(ruta, "r", encoding="utf-8") as f:
                    datos = json.load(f)
                cats = datos.get("categorias", [])
                if cat_propuesta not in cats:
                    cats.append(cat_propuesta)
                    datos["categorias"] = sorted(cats, key=lambda s: s.lower())
                    with open(ruta, "w", encoding="utf-8") as f:
                        json.dump(datos, f, ensure_ascii=False, indent=2)
                    agregada_al_diccionario = True

        return {
            "sugerencia_id": sugerencia_id,
            "nuevo_estado": nuevo_estado,
            "categoria_propuesta": cat_propuesta,
            "agregada_al_diccionario": agregada_al_diccionario,
        }

    def obtener_sesiones(self) -> pd.DataFrame:
        """Retorna todas las sesiones de procesamiento."""
        with self._conectar() as conn:
            return pd.read_sql("SELECT * FROM sesiones ORDER BY id DESC", conn)

    def obtener_tickets_sesion(self, sesion_id: int) -> pd.DataFrame:
        """Retorna todos los tickets de una sesión."""
        with self._conectar() as conn:
            return pd.read_sql(
                "SELECT * FROM tickets WHERE sesion_id = ?", conn, params=(sesion_id,)
            )

    def obtener_kpis_sesion(self, sesion_id: int) -> pd.DataFrame:
        """Retorna los KPIs de una sesión."""
        with self._conectar() as conn:
            return pd.read_sql(
                "SELECT * FROM kpis WHERE sesion_id = ?", conn, params=(sesion_id,)
            )

    def obtener_data_profile_sesion(self, sesion_id: int) -> dict:
        """Retorna el Data Profile JSON almacenado para una sesión."""
        with self._conectar() as conn:
            row = conn.execute(
                "SELECT data_profile_json FROM sesiones WHERE id = ?",
                (sesion_id,),
            ).fetchone()
        if not row or not row["data_profile_json"]:
            return {}
        try:
            return json.loads(row["data_profile_json"])
        except Exception:
            return {}

    def obtener_evolucion_kpis(self, kpi_nombre: str) -> pd.DataFrame:
        """Retorna la evolución temporal de un KPI específico."""
        with self._conectar() as conn:
            return pd.read_sql(
                """SELECT k.*, s.fecha_procesamiento FROM kpis k
                   JOIN sesiones s ON k.sesion_id = s.id
                   WHERE k.kpi_nombre = ?
                   ORDER BY s.id ASC""",
                conn,
                params=(kpi_nombre,),
            )

    def eliminar_sesion(self, sesion_id: int) -> dict:
        """
        Elimina una sesión y todos sus registros asociados (sugerencias HU-06,
        KPIs y tickets), ajustando el autoincremento para reutilizar el ID
        cuando se elimina la última sesión.
        """
        with self._conectar() as conn:
            c_sug = conn.execute(
                "DELETE FROM sugerencias_categorias WHERE sesion_id = ?", (sesion_id,)
            ).rowcount
            c_kpi = conn.execute("DELETE FROM kpis WHERE sesion_id = ?", (sesion_id,)).rowcount
            c_tkt = conn.execute("DELETE FROM tickets WHERE sesion_id = ?", (sesion_id,)).rowcount
            c_ses = conn.execute("DELETE FROM sesiones WHERE id = ?", (sesion_id,)).rowcount

            # Ajustar sqlite_sequence al MAX(id) actual de cada tabla
            for tabla in ("sesiones", "tickets", "kpis", "sugerencias_categorias"):
                max_id = conn.execute(f"SELECT COALESCE(MAX(id), 0) FROM {tabla}").fetchone()[0]
                conn.execute(
                    "UPDATE sqlite_sequence SET seq = ? WHERE name = ?",
                    (max_id, tabla),
                )

        logger.info(
            f"Sesión {sesion_id} eliminada ({c_tkt} tickets, {c_kpi} KPIs, {c_sug} sugerencias)."
        )
        return {
            "sesion_id": sesion_id,
            "sesion_eliminada": c_ses,
            "tickets_eliminados": c_tkt,
            "kpis_eliminados": c_kpi,
            "sugerencias_eliminadas": c_sug,
        }
