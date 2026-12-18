"""
Suite de pruebas automatizadas del sistema Service Desk AI.
Compatible con unittest y pytest.
"""

import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
import pandas as pd

from generar_datos_demo import generar_dataset_demo
from modules.base_datos import GestorDB
from modules.data_profile import generar_data_profile, perfil_a_dataframes
from modules.ia_categorizacion import CategorizadorIA, procesar_dataset
from modules.kpis import (
    calcular_todos_kpis,
    evaluar_contra_ground_truth,
    kpis_por_grupo_y_persona,
)
from modules.limpieza import enmascarar_pii, limpiar_csv, limpiar_dataframe
from modules.pipeline import ejecutar_pipeline


class TestLimpiezaYPII(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_enmascaramiento_pii_ley_29733(self):
        texto = (
            "Estimado [~accountid:712020:abc-123], el correo [juan@empresa.com|mailto:juan@empresa.com] "
            "desde IP 192.168.10.25 con DNI 44556677 y tel 987654321 falló."
        )
        limpio = enmascarar_pii(texto)
        self.assertNotIn("juan@empresa.com", limpio)
        self.assertNotIn("192.168.10.25", limpio)
        self.assertNotIn("44556677", limpio)
        self.assertNotIn("987654321", limpio)
        self.assertNotIn("712020", limpio)
        self.assertIn("[EMAIL]", limpio)
        self.assertIn("[IP]", limpio)
        self.assertIn("[DOC_ID]", limpio)
        self.assertIn("[TELEFONO]", limpio)

    def test_limpiar_csv_preserva_grupo_y_persona_y_equivalencias(self):
        csv_path = self.tmp_dir / "test.csv"
        pd.DataFrame([
            {
                "Clave de incidencia": "T-1",
                "Resumen": "Falla en nube Azure",
                "Descripción": "Máquina virtual no responde en servidor cloud Azure.",
                "Solución": "",
                "Estado": "resuelto",
                "Prioridad": "alta",
                "Categoría.1": "laaS",
                "Grupo resolutor (etiqueta)": "MDA-N01-DEMO",
                "Persona asignada": "Carlos Mendoza (Demo)",
            },
            {
                "Clave de incidencia": "T-1",  # duplicado
                "Resumen": "Duplicado",
                "Descripción": "Texto duplicado para prueba.",
                "Solución": "",
                "Estado": "resuelto",
                "Prioridad": "baja",
                "Categoría.1": "Software",
                "Grupo resolutor (etiqueta)": "MDA-N02-DEMO",
                "Persona asignada": "Ana Torres (Demo)",
            },
            {
                "Clave de incidencia": "T-2",
                "Resumen": "",
                "Descripción": "",
                "Solución": "",
                "Estado": "abierto",
                "Prioridad": "media",
                "Categoría.1": "Soporte",
                "Grupo resolutor (etiqueta)": None,
                "Persona asignada": None,
            },
            {
                "Clave de incidencia": "T-3",
                "Resumen": "Ok",
                "Descripción": "Ayuda",
                "Solución": "",
                "Estado": "abierto",
                "Prioridad": "baja",
                "Categoría.1": "Soporte",
                "Grupo resolutor (etiqueta)": None,
                "Persona asignada": None,
            },
        ]).to_csv(csv_path, index=False, encoding="utf-8-sig")

        df_limpio = limpiar_csv(str(csv_path))
        self.assertEqual(len(df_limpio), 2)
        # Equivalencia laaS -> IaaS
        self.assertEqual(df_limpio.loc[0, "Categoria"], "IaaS")
        # Grupo resolutor preserva mayúsculas y siglas
        self.assertEqual(df_limpio.loc[0, "Grupo resolutor"], "MDA-N01-DEMO")
        self.assertEqual(df_limpio.loc[0, "Persona asignada"], "Carlos Mendoza (Demo)")
        # Nulos en T-3 se normalizan a No asignado y se marca Texto_Insuficiente
        self.assertEqual(df_limpio.loc[1, "Grupo resolutor"], "No asignado")
        self.assertEqual(df_limpio.loc[1, "Persona asignada"], "No asignado")
        self.assertTrue(bool(df_limpio.loc[1, "Texto_Insuficiente"]))
        # Registro de rechazados (HU-01)
        rechazados = df_limpio.attrs["rechazados"]
        self.assertEqual(len(rechazados), 2)


class TestIACategorizacion(unittest.TestCase):
    def test_no_infla_texto_sin_coincidencia_y_activa_hu06(self):
        motor = CategorizadorIA()
        df = pd.DataFrame([
            {
                "Clave de incidencia": "X-1",
                "Resumen": "Calibración de sensor biométrico vehicular",
                "Descripción": "Telemetría satelital vehicular requiere recalibración de firmware.",
                "Categoria": "Otros incidentes",
                "Grupo resolutor": "MDA-N01-DEMO",
                "Persona asignada": "Técnico Demo",
                "Texto_Insuficiente": False,
            },
            {
                "Clave de incidencia": "X-2",
                "Resumen": "No puedo enviar correos Outlook",
                "Descripción": "Outlook no sincroniza bandeja de entrada ni permite enviar archivos adjuntos por correo electrónico.",
                "Categoria": "Correo Electrónico",
                "Grupo resolutor": "MDA-N01-DEMO",
                "Persona asignada": "Técnico Demo",
                "Texto_Insuficiente": False,
            },
            {
                "Clave de incidencia": "X-3",
                "Resumen": "Virus detectado en laptop",
                "Descripción": "El antivirus Windows Defender detectó malware y ransomware en carpeta descargas.",
                "Categoria": "",
                "Grupo resolutor": "MDA-N02-DEMO",
                "Persona asignada": "Otro Técnico",
                "Texto_Insuficiente": False,
            },
        ])
        df_res, sugerencias = motor.evaluar_lote(df)
        self.assertEqual(df_res.loc[0, "Match"], "NUEVA_CATEGORIA_SUGERIDA")
        self.assertLess(df_res.loc[0, "Precision"], 0.50)
        self.assertEqual(len(sugerencias), 1)
        self.assertEqual(df_res.loc[1, "Match"], "MATCH")
        self.assertGreaterEqual(df_res.loc[1, "Precision"], 0.80)
        # Ticket sin categoría original va a Proceso 4, no a Proceso 3
        self.assertEqual(df_res.loc[2, "Proceso"], "PROCESO_4_ASIGNACION_INICIAL")
        # Latencia medida
        self.assertTrue((df_res["Tiempo_Proceso_ms"] > 0).all())
        self.assertTrue((df_res["Tiempo_Proceso_ms"] < 500).all())

    def test_grupo_y_persona_no_sesgan_ia(self):
        df_a = pd.DataFrame([{
            "Clave de incidencia": "S-1",
            "Resumen": "Impresora no imprime",
            "Descripción": "La impresora tiene papel atascado y falta toner.",
            "Categoria": "Software",
            "Grupo resolutor": "MDA-N01-DEMO",
            "Persona asignada": "Ana Torres (Demo)",
            "Texto_Insuficiente": False,
        }])
        df_b = df_a.copy()
        df_b["Grupo resolutor"] = "INFRA-N02-DEMO"
        df_b["Persona asignada"] = "Carlos Mendoza (Demo)"

        res_a = procesar_dataset(df_a)
        res_b = procesar_dataset(df_b)
        self.assertEqual(res_a.loc[0, "Categoria_Modelo"], res_b.loc[0, "Categoria_Modelo"])
        self.assertEqual(res_a.loc[0, "Precision"], res_b.loc[0, "Precision"])


class TestBaseDatosYMigracion(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_migracion_segura_tabla_existente_y_hu09(self):
        db_path = self.tmp_dir / "legacy.db"
        # Crear esquema antiguo sin grupo_resolutor ni persona_asignada
        with sqlite3.connect(db_path) as conn:
            conn.executescript("""
                CREATE TABLE sesiones (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fecha_procesamiento TEXT NOT NULL,
                    archivo_origen TEXT,
                    total_tickets INTEGER,
                    modelo_usado TEXT,
                    umbral_precision REAL,
                    resumen_json TEXT
                );
                CREATE TABLE tickets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sesion_id INTEGER REFERENCES sesiones(id),
                    clave_incidencia TEXT,
                    resumen TEXT,
                    descripcion TEXT,
                    solucion TEXT,
                    estado TEXT,
                    prioridad TEXT,
                    categoria_original TEXT,
                    categoria_modelo TEXT,
                    categoria_sugerida TEXT,
                    match_resultado TEXT,
                    precision_valor REAL,
                    proceso TEXT,
                    accion TEXT,
                    top1 TEXT,
                    top2 TEXT,
                    top3 TEXT,
                    fecha_registro TEXT DEFAULT (datetime('now'))
                );
            """)

        db = GestorDB(str(db_path))
        with sqlite3.connect(db_path) as conn:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(tickets)").fetchall()}
            cols_ses = {r[1] for r in conn.execute("PRAGMA table_info(sesiones)").fetchall()}
        self.assertIn("grupo_resolutor", cols)
        self.assertIn("persona_asignada", cols)
        self.assertIn("tiempo_proceso_ms", cols)
        self.assertIn("data_profile_json", cols_ses)

        # Probar HU-09 con copia temporal de categorias.json
        cat_tmp = self.tmp_dir / "categorias.json"
        shutil.copy("data/categorias.json", cat_tmp)
        with sqlite3.connect(db_path) as conn:
            cur = conn.execute(
                "INSERT INTO sesiones (fecha_procesamiento, archivo_origen, total_tickets) VALUES ('2026-01-01', 'legacy.csv', 0)"
            )
            sesion_id = cur.lastrowid
        db.guardar_sugerencias(
            sesion_id=sesion_id,
            sugerencias=[{
                "clave_incidencia": "T-99",
                "descripcion": "Sensor telemático",
                "categoria_original": "Otros incidentes",
                "categoria_propuesta": "Telemetría Vehicular",
                "puntaje_confianza": 0.42,
                "origen": "generativo",
                "estado": "Pendiente de aprobación",
                "alerta_duplicado": 0,
                "categoria_similar": "",
            }],
        )
        sug_df = db.obtener_sugerencias()
        self.assertEqual(len(sug_df), 1)
        res = db.actualizar_estado_sugerencia(
            int(sug_df.iloc[0]["id"]),
            "Aprobada",
            "Supervisor Test",
            ruta_categorias=str(cat_tmp),
        )
        self.assertTrue(res["agregada_al_diccionario"])
        cats_updated = json.loads(cat_tmp.read_text(encoding="utf-8"))["categorias"]
        self.assertIn("Telemetría Vehicular", cats_updated)


class TestKPIsYPipelineEndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_formula_reduccion_otros_y_metricas_grupo(self):
        df = pd.DataFrame([
            {"Categoria": "Otros incidentes", "Categoria_Sugerida": "Antivirus", "Match": "RECATEGORIZADO", "Precision": 0.90, "Proceso": "PROCESO_2_RECATEGORIZACION", "Grupo resolutor": "MDA-N01-DEMO", "Persona asignada": "Ana", "Tiempo_Proceso_ms": 1.2},
            {"Categoria": "Otros requerimientos", "Categoria_Sugerida": "Otros requerimientos", "Match": "SIN_CAMBIO", "Precision": 0.40, "Proceso": "PROCESO_2_RECATEGORIZACION", "Grupo resolutor": "MDA-N01-DEMO", "Persona asignada": "Ana", "Tiempo_Proceso_ms": 1.0},
            {"Categoria": "Antivirus", "Categoria_Sugerida": "Antivirus", "Match": "MATCH", "Precision": 0.92, "Proceso": "PROCESO_1_VALIDACION", "Grupo resolutor": "MDA-N02-DEMO", "Persona asignada": "Luis", "Tiempo_Proceso_ms": 0.8},
            {"Categoria": "Software", "Categoria_Sugerida": "Red Wifi", "Match": "NO_MATCH_CORREGIDO", "Precision": 0.85, "Proceso": "PROCESO_3_CORRECCION", "Grupo resolutor": "MDA-N02-DEMO", "Persona asignada": "Luis", "Tiempo_Proceso_ms": 0.9},
        ])
        kpis = {k["nombre"]: k["valor"] for k in calcular_todos_kpis(df)}
        # Antes: 2/4 = 50% | Después: 1/4 = 25% -> reducción = (50 - 25) / 50 * 100 = 50.0%
        self.assertEqual(kpis["reduccion_uso_categoria_otros"], 50.0)
        self.assertEqual(kpis["pct_tickets_menor_500ms"], 100.0)

        df_grp = kpis_por_grupo_y_persona(df, "Grupo resolutor")
        self.assertEqual(len(df_grp), 2)
        self.assertEqual(int(df_grp[df_grp["Grupo resolutor"] == "MDA-N01-DEMO"]["Tickets_Otros"].iloc[0]), 2)

    def test_pipeline_completo_con_datos_demo(self):
        csv_in = self.tmp_dir / "demo.csv"
        db_out = self.tmp_dir / "demo.db"
        csv_out = self.tmp_dir / "demo_res.csv"

        df_demo = generar_dataset_demo(n_tickets=60, seed=7, ruta_salida=str(csv_in))
        res = ejecutar_pipeline(
            ruta_csv_entrada=str(csv_in),
            ruta_db=str(db_out),
            ruta_csv_salida=str(csv_out),
        )
        self.assertEqual(len(res["df_final"]), 60)
        self.assertTrue(csv_out.exists())

        db = GestorDB(str(db_out))
        df_db = db.obtener_tickets_sesion(res["sesion_id"])
        self.assertIn("grupo_resolutor", df_db.columns)
        self.assertIn("persona_asignada", df_db.columns)
        self.assertGreater((df_db["grupo_resolutor"] != "").sum(), 0)

        # Validar helper de evaluación contra ground truth usando la columna esperada del generador
        eval_gt = evaluar_contra_ground_truth(
            res["df_final"],
            df_demo,
            col_clave="Clave de incidencia",
            col_real="Categoria_Real_Esperada",
        )
        self.assertEqual(eval_gt["total_evaluados"], 60)
        self.assertIn("precision_validador_obj1_pct", eval_gt)

        # Validar persistencia del Data Profile en sesiones
        dp_db = db.obtener_data_profile_sesion(res["sesion_id"])
        self.assertEqual(dp_db["resumen_general"]["total_filas"], 60)
        self.assertEqual(dp_db["auditoria_pii"]["total_hallazgos_despues"], 0)

        # Validar eliminación en cascada de la sesión y reinicio del contador
        borrado = db.eliminar_sesion(res["sesion_id"])
        self.assertEqual(borrado["sesion_eliminada"], 1)
        self.assertEqual(borrado["tickets_eliminados"], 60)
        self.assertTrue(db.obtener_sesiones().empty)
        self.assertTrue(db.obtener_tickets_sesion(res["sesion_id"]).empty)
        self.assertTrue(db.obtener_kpis_sesion(res["sesion_id"]).empty)
        self.assertTrue(db.obtener_sugerencias(sesion_id=res["sesion_id"]).empty)


class TestDataProfile(unittest.TestCase):
    def test_detecta_anomalias_pii_outliers_y_acciones(self):
        texto_largo = " ".join(["servidor"] * 520)
        df_raw = pd.DataFrame([
            {
                "Clave de incidencia": "ITSM-100",
                "Resumen": "Falla en acceso",
                "Descripción": f"Correo test@empresa.com Tel 987654321 DNI 44556677 IP 10.0.0.1 {texto_largo}",
                "Solución": "",
                "Estado": "pendiente",
                "Prioridad": "Medium",
                "Tipo de Incidencia": "[System] Incident",
                "Categoría.1": "laaS",
                "Subcategoría": "No aplica",
                "Grupo resolutor (etiqueta)": "MDA-N01-DEMO",
                "Persona asignada": "Ana Torres (Demo)",
                "Creada": "10/05/2026 10:00",
                "Resuelta": "09/05/2026 09:00",  # inconsistencia temporal
            },
            {
                "Clave de incidencia": "BADKEY",
                "Resumen": "Subtarea",
                "Descripción": "Ticket de subtarea sin categoría asignada.",
                "Solución": "",
                "Estado": "Cerrado",
                "Prioridad": "P2",
                "Tipo de Incidencia": "Subtarea",
                "Categoría.1": None,
                "Subcategoría": None,
                "Grupo resolutor (etiqueta)": None,
                "Persona asignada": "Carlos Mendoza (Demo)",
                "Creada": "10/05/2026 10:00",
                "Resuelta": "10/05/2026 12:00",
            },
        ])
        df_limpio = limpiar_dataframe(df_raw)
        self.assertEqual(df_limpio.attrs["outliers_truncados"], 1)
        self.assertLessEqual(len(df_limpio.loc[0, "Descripción"].split()), 500)

        profile = generar_data_profile(df_raw, df_limpio=df_limpio)
        res = profile["resumen_general"]
        self.assertGreaterEqual(res["quality_score"], 0.0)
        self.assertLessEqual(res["quality_score"], 100.0)
        self.assertEqual(profile["controles_formato"]["claves_formato_invalido"], 1)
        self.assertEqual(profile["controles_formato"]["prioridades_atipicas"], {"Medium": 1})
        self.assertEqual(profile["controles_formato"]["fechas"]["inconsistencias_resuelta_menor_creada"], 1)
        self.assertEqual(profile["calidad_texto"]["outliers_mayores_max_palabras"], 1)
        self.assertGreater(profile["auditoria_pii"]["total_hallazgos_antes"], 0)
        self.assertEqual(profile["auditoria_pii"]["total_hallazgos_despues"], 0)
        self.assertEqual(len(profile["tabla_cruzada_tipo"]), 2)
        self.assertGreater(len(profile["acciones_recomendadas"]), 0)

        dfs = perfil_a_dataframes(profile)
        self.assertFalse(dfs["columnas"].empty)
        self.assertFalse(dfs["acciones"].empty)


if __name__ == "__main__":
    unittest.main()
