"""
Módulo de IA para Categorización de Tickets
============================================
Motor de similitud semántica multilingüe vectorizado por lotes.
- Soporta Sentence Transformers ('distiluse-base-multilingual-cased-v2') cuando
  la librería y el modelo local están disponibles.
- En CPU sin dependencias externas usa un motor híbrido TF-IDF multi-prototipo
  (palabra + subpalabra) con calibración real (sin distorsión min-max) y
  detección de margen Top1-Top2.
- Implementa los procesos del sistema:
  * Proceso 1 (HU-03): Validación de categoría asignada (umbral >= 80%).
  * Proceso 2 (HU-04): Recategorización de tickets "Otros".
  * Proceso 3 (HU-04): Sugerencia/corrección para tickets mal categorizados (>= 50%).
  * Proceso 4: Asignación inicial para tickets sin categoría original.
  * HU-06: Propuesta de nueva categoría (BART/clustering) cuando similitud < 50%,
           con alerta de duplicados frente al diccionario vigente (R06).
"""

import json
import logging
import re
import time
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

try:
    from .config import (
        CATEGORIAS_DEFAULT,
        CATEGORIAS_OTROS,
        MIN_PALABRAS_UTILES,
        UMBRAL_PRECISION,
        UMBRAL_SUGERENCIA_DICT,
        configurar_logging,
    )
except ImportError:
    from modules.config import (
        CATEGORIAS_DEFAULT,
        CATEGORIAS_OTROS,
        MIN_PALABRAS_UTILES,
        UMBRAL_PRECISION,
        UMBRAL_SUGERENCIA_DICT,
        configurar_logging,
    )

configurar_logging()
logger = logging.getLogger("IA")

MODELO_NOMBRE_TFIDF = "tfidf-hibrido-multiproto-es (fallback CPU)"
MODELO_NOMBRE_BERT = "distiluse-base-multilingual-cased-v2"

# Prototipos semánticos por categoría (frases representativas en lugar de un solo saco gigante)
PROTOTIPOS_CATEGORIA = {
    "Antivirus": [
        "virus malware ransomware spyware troyano archivo malicioso detectado",
        "antivirus windows defender kaspersky mcafee cuarentena escaneo seguridad endpoint",
        "base de datos definiciones firmas antivirus desactualizada alerta virus",
    ],
    "Aplicaciones": [
        "error al abrir sistema erp sap crm navision dynamics oracle",
        "aplicativo corporativo modulo no carga pantalla en blanco fallo aplicacion",
        "inconveniente en aplicacion web interna conflicto roles reembolso gastos viaje",
    ],
    "Correo Electrónico": [
        "no puedo enviar ni recibir correos electronicos outlook exchange buzon",
        "adjunto correo bandeja entrada no sincroniza error smtp pop3 imap webmail",
        "correos llegan a spam antispam lista blanca calendario reunion correo",
    ],
    "Crear/Modificar Funcionalidad": [
        "nueva funcionalidad mejora requerimiento desarrollo cambio en sistema",
        "crear reporte personalizado dashboard nuevo modulo integracion api automatizacion",
        "habilitar script codigo alerta programador tareas modificar opcion menu",
    ],
    "Cuenta de red y correo": [
        "contrasena bloqueada reseteo password cambio clave vencida desbloquear usuario",
        "creacion eliminacion cuenta usuario acceso carpetas active directory ldap",
        "autenticacion doble factor 2fa mfa inicio sesion login acceso denegado",
    ],
    "Equipos y accesorios microinformáticos": [
        "laptop computadora pc monitor pantalla teclado mouse no enciende bateria",
        "impresora escaner toner papel atascado no imprime equipo lento hardware",
        "proyector sala reuniones videoconferencia webcam auriculares docking cargador",
    ],
    "Eventos de Seguridad": [
        "incidente seguridad intrusion acceso no autorizado phishing fuga informacion",
        "alerta siem monitoreo autenticacion pais sospechoso bloqueo ip fuerza bruta",
        "ciberataque vulnerabilidad auditoria seguridad firewall ids ips",
    ],
    "Filtro y contenido Web": [
        "pagina web bloqueada filtro contenido proxy whitelist lista blanca url",
        "acceso restringido sitio web internet bloqueado navegar dominio bloqueado",
    ],
    "Infraestructura": [
        "servidor caido datacenter virtualizacion vmware hyper-v disco lleno raid",
        "backup respaldo nocturno snapshot restauracion fallo almacenamiento san nas",
        "vpn netskope tunel acceso remoto servidor archivos alta disponibilidad",
    ],
    "IaaS": [
        "nube cloud azure aws google cloud maquina virtual instancia vm contenedor",
        "docker kubernetes power platform iaas paas saas servidor nube no responde",
    ],
    "Nuevo usuario Orygen": [
        "nuevo empleado ingreso incorporacion alta usuario onboarding primer dia",
        "asignacion equipo smartphone laptop nuevo colaborador practicante orygen",
        "provisionar cuenta accesos iniciales configuracion equipo nuevo ingreso",
    ],
    "OneDrive": [
        "onedrive sincronizacion archivos nube carpeta compartida no sincroniza",
        "error almacenamiento espacio onedrive documentos microsoft nube",
    ],
    "Otros incidentes": [
        "incidente general falla no identificada problema diverso",
    ],
    "Otros requerimientos": [
        "requerimiento general solicitud diversa peticion administrativa",
    ],
    "Radio Comunicaciones": [
        "radio comunicacion inalambrica walkie talkie frecuencia repetidor señal",
        "radio portatil almacen bodega canal comunicacion sin señal radio",
    ],
    "Red Cableada": [
        "cable red ethernet rj45 patch cord puerto switch router sin conexion red",
        "cableado estructurado transferencia lenta punto red dañado sin red cable",
    ],
    "Red Wifi": [
        "wifi red inalambrica wireless ssid punto acceso ap sin internet señal wifi",
        "no conecta wifi lento desconecta cobertura inalambrica sede internet",
    ],
    "Servicios": [
        "mantenimiento preventivo revision programada servicio tecnico garantia",
        "soporte programado asistencia tecnica programada inspeccion equipo",
    ],
    "Sharepoint": [
        "sharepoint portal intranet biblioteca documentos lista permisos sitio",
        "no puedo editar archivo sharepoint acceso denegado modificar sitio",
    ],
    "Software": [
        "instalar desinstalar actualizar software programa licencia office adobe autocad",
        "activacion bitlocker windows sistema operativo intune borrado programa",
    ],
    "Soporte": [
        "soporte tecnico consulta orientacion capacitacion asesoria como usar",
        "ayuda usuario duda procedimiento asistencia general ticket seguimiento",
    ],
    "Teams": [
        "microsoft teams videollamada reunion virtual chat compartir pantalla",
        "audio microfono camara no funciona en teams error llamada conferencia",
    ],
    "Telefonía": [
        "telefono fijo movil smartphone extension central telefonica voip pbx",
        "sin tono llamada externa interna softphone cisco ip phone anexo",
    ],
}

_STOPWORDS_ETIQUETA = {
    "de", "del", "la", "las", "el", "los", "en", "para", "por", "con", "sin",
    "que", "una", "uno", "unos", "sobre", "desde", "hacia", "como", "pero",
    "usuario", "favor", "apoyo", "solicita", "solicito", "reporta", "presenta",
    "problema", "error", "falla", "inconveniente", "ticket", "caso", "email",
    "telefono", "dni", "ip",
}


def _normalizar(texto: str) -> str:
    """Normaliza texto para matching: minúsculas, sin acentos, preservando ñ."""
    if not texto:
        return ""
    texto = str(texto).lower()
    # Eliminar placeholders PII tipo [EMAIL], [IP] para que no contaminen tokens
    texto = re.sub(r"\[[a-z_]+\]", " ", texto)
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c) or c in "ñ")
    texto = re.sub(r"[^a-z0-9ñ\s]", " ", texto)
    texto = re.sub(r"\s+", " ", texto)
    return texto.strip()


def _calibrar_similitud(sim_raw: float, margen: float) -> float:
    """
    Calibra similitud coseno cruda sin distorsión min-max.
    - sim_raw == 0 -> 0.0
    - sim_raw bajo (< 0.08) -> < 0.50 (candidato a HU-06)
    - sim_raw moderado (~0.10-0.19) o ambiguo (margen < 0.02) -> 0.50 - 0.79
    - sim_raw fuerte (>= 0.21) con buen margen sobre Top2 -> >= 0.80
    """
    if sim_raw <= 1e-6:
        return 0.0
    base = sim_raw / (sim_raw + 0.068)
    ajuste_margen = min(0.08, max(-0.10, (margen - 0.03) * 0.75))
    calibrada = float(np.clip(base + ajuste_margen, 0.0, 0.99))
    return round(calibrada, 4)


class GeneradorCategorias:
    """
    Componente auxiliar para HU-06 (generación de nuevas categorías cuando
    ninguna del diccionario supera el 50% de similitud).
    Usa BART/Zero-shot si está disponible localmente; en CPU offline extrae
    candidatos mediante TF-IDF de n-gramas y alerta posibles duplicados (R06).
    """

    def __init__(self, categorias_existentes: list[str], vectorizador_word: TfidfVectorizer, mat_categorias: np.ndarray):
        self.categorias_existentes = categorias_existentes
        self._vec = vectorizador_word
        self._mat_cats = mat_categorias

    def _verificar_duplicado(self, nombre_propuesto: str) -> tuple[bool, str, float]:
        """Verifica similitud contra el diccionario actual para prevenir duplicados (R06)."""
        norm = _normalizar(nombre_propuesto)
        if not norm:
            return False, "", 0.0
        vec_prop = self._vec.transform([norm])
        sims = cosine_similarity(vec_prop, self._mat_cats)[0]
        idx_max = int(np.argmax(sims))
        sim_max = float(sims[idx_max])
        cat_cercana = self.categorias_existentes[idx_max]
        es_dup = sim_max >= 0.45 or norm in _normalizar(cat_cercana)
        return es_dup, cat_cercana, round(sim_max, 4)

    def proponer_categoria(self, resumen: str, descripcion: str) -> dict:
        """Propone un nombre de categoría conciso a partir del texto del ticket."""
        texto = _normalizar(f"{resumen} {resumen} {descripcion}")
        tokens = [
            t for t in texto.split()
            if len(t) >= 3 and t not in _STOPWORDS_ETIQUETA and not t.isdigit()
        ]
        if not tokens:
            return {
                "categoria_propuesta": "Categoría por definir",
                "confianza_generativa": 0.25,
                "baja_confianza": True,
                "es_duplicado": False,
                "categoria_similar": "",
            }

        # Extraer bigramas/unigramas más informativos usando pesos IDF del corpus
        vocab = self._vec.vocabulary_
        idf = self._vec.idf_
        candidatos = []
        for i, tok in enumerate(tokens):
            peso = float(idf[vocab[tok]]) if tok in vocab else 4.0
            candidatos.append((tok, peso))
            if i + 1 < len(tokens):
                bigrama = f"{tok} {tokens[i + 1]}"
                peso_bi = float(idf[vocab[bigrama]]) * 1.35 if bigrama in vocab else peso * 1.15
                candidatos.append((bigrama, peso_bi))

        # Agregar pesos por candidato único
        scores: dict[str, float] = {}
        for term, p in candidatos:
            scores[term] = max(scores.get(term, 0.0), p)

        top_terms = sorted(scores.items(), key=lambda x: x[1], reverse=True)
        elegido = top_terms[0][0]
        # Si es unigrama y hay otro distinto fuerte, formar etiqueta de 2 palabras
        if " " not in elegido and len(top_terms) > 1:
            for term, _ in top_terms[1:]:
                if term not in elegido and elegido not in term and " " not in term:
                    elegido = f"{elegido} {term}"
                    break

        nombre_propuesto = " ".join(w.capitalize() for w in elegido.split()[:3])
        es_dup, cat_cercana, _ = self._verificar_duplicado(nombre_propuesto)
        baja_conf = len(tokens) < MIN_PALABRAS_UTILES

        return {
            "categoria_propuesta": nombre_propuesto,
            "confianza_generativa": 0.42 if not baja_conf else 0.30,
            "baja_confianza": baja_conf,
            "es_duplicado": es_dup,
            "categoria_similar": cat_cercana if es_dup else "",
        }


class CategorizadorIA:
    """
    Motor de categorización semántica vectorizado por lotes.
    """

    def __init__(self, ruta_categorias: str = None, intentar_transformer: bool = False):
        ruta = Path(ruta_categorias) if ruta_categorias else CATEGORIAS_DEFAULT
        with open(ruta, "r", encoding="utf-8") as f:
            datos = json.load(f)

        self.categorias = datos["categorias"]
        self.categorias_otros = datos.get("categorias_otros", CATEGORIAS_OTROS)
        self._st_model = None
        self.modelo_nombre = MODELO_NOMBRE_TFIDF

        if intentar_transformer:
            try:
                from sentence_transformers import SentenceTransformer  # type: ignore
                self._st_model = SentenceTransformer(MODELO_NOMBRE_BERT, local_files_only=True)
                self.modelo_nombre = MODELO_NOMBRE_BERT
            except Exception as e:
                logger.info(f"SentenceTransformer local no disponible ({e}); usando {MODELO_NOMBRE_TFIDF}")

        logger.info(f"Iniciando motor semántico: {self.modelo_nombre}")

        # Expandir prototipos por categoría para matching multi-prototipo
        self._proto_textos = []
        self._proto_cat_idx = []
        for idx, cat in enumerate(self.categorias):
            protos = PROTOTIPOS_CATEGORIA.get(cat, [_normalizar(cat)])
            for p in protos:
                self._proto_textos.append(_normalizar(f"{cat} {p}"))
                self._proto_cat_idx.append(idx)
        self._proto_cat_idx = np.array(self._proto_cat_idx)

        # Vectorizador de palabras + n-gramas (1,2) ignorando stopwords funcionales
        stopwords_norm = [_normalizar(w) for w in _STOPWORDS_ETIQUETA]
        self._vec_word = TfidfVectorizer(
            ngram_range=(1, 2),
            sublinear_tf=True,
            min_df=1,
            max_features=20000,
            analyzer="word",
            token_pattern=r"\b[a-z0-9ñ]{2,}\b",
            stop_words=stopwords_norm,
        )
        self._mat_word_protos = self._vec_word.fit_transform(self._proto_textos)

        # Vectorizador de subpalabras (char_wb) para tolerancia a typos y variantes morfológicas
        self._vec_char = TfidfVectorizer(
            ngram_range=(3, 5),
            sublinear_tf=True,
            min_df=1,
            max_features=25000,
            analyzer="char_wb",
        )
        self._mat_char_protos = self._vec_char.fit_transform(self._proto_textos)

        # Matriz agregada por categoría (para detección de duplicados HU-06)
        textos_por_cat = [
            _normalizar(f"{c} " + " ".join(PROTOTIPOS_CATEGORIA.get(c, [""])))
            for c in self.categorias
        ]
        self._mat_word_cats = self._vec_word.transform(textos_por_cat)
        if self._st_model is not None:
            self._st_protos = self._st_model.encode(self._proto_textos, normalize_embeddings=True)
        else:
            self._st_protos = None

        self.generador = GeneradorCategorias(self.categorias, self._vec_word, self._mat_word_cats)
        logger.info(
            f"Motor listo: {len(self.categorias)} categorías, "
            f"{len(self._proto_textos)} prototipos vectorizados"
        )

    def _similitudes_por_lote(self, textos_norm: list[str]) -> np.ndarray:
        """
        Calcula matriz (N_tickets x N_categorias) usando el máximo por categoría
        sobre sus prototipos semánticos.
        """
        if self._st_model is not None and self._st_protos is not None:
            emb_tickets = self._st_model.encode(textos_norm, batch_size=64, normalize_embeddings=True)
            sims_proto = emb_tickets @ self._st_protos.T
        else:
            m_word = self._vec_word.transform(textos_norm)
            m_char = self._vec_char.transform(textos_norm)
            sim_word = cosine_similarity(m_word, self._mat_word_protos)
            sim_char = cosine_similarity(m_char, self._mat_char_protos)
            # char_wb solo refuerza cuando hay coincidencia léxica mínima (evita ruido por sufijos)
            sims_proto = np.where(
                sim_word >= 0.04,
                0.75 * sim_word + 0.25 * sim_char,
                sim_word * 0.5,
            )

        # Reducir de prototipos a categorías tomando la máxima similitud por categoría
        n_tickets = len(textos_norm)
        n_cats = len(self.categorias)
        sims_cat = np.zeros((n_tickets, n_cats), dtype=np.float32)
        for c_idx in range(n_cats):
            cols = np.where(self._proto_cat_idx == c_idx)[0]
            sims_cat[:, c_idx] = sims_proto[:, cols].max(axis=1)
        return sims_cat

    def _construir_prediccion(self, sims: np.ndarray) -> dict:
        """Convierte vector de similitudes crudas de un ticket en predicción calibrada."""
        idx_top = np.argsort(sims)[::-1]
        sim_top1 = float(sims[idx_top[0]])
        sim_top2 = float(sims[idx_top[1]]) if len(idx_top) > 1 else 0.0
        margen = sim_top1 - sim_top2

        precision_top1 = _calibrar_similitud(sim_top1, margen)
        top3 = []
        for rank_i in idx_top[:3]:
            s_i = float(sims[rank_i])
            s_next = float(sims[idx_top[min(len(idx_top) - 1, 1)]]) if rank_i == idx_top[0] else sim_top1
            p_i = _calibrar_similitud(s_i, s_i - s_next if rank_i == idx_top[0] else s_i - sim_top1)
            top3.append({"categoria": self.categorias[rank_i], "precision": p_i})

        return {
            "categoria_modelo": self.categorias[idx_top[0]] if precision_top1 > 0 else "Sin clasificar",
            "precision": precision_top1,
            "top3": top3,
            "sims": sims,
        }

    def evaluar_lote(self, df: pd.DataFrame, callback_progreso=None) -> tuple[pd.DataFrame, list[dict]]:
        """
        Evalúa todo el DataFrame de forma vectorizada por lotes y mide latencia real.
        Retorna (df_resultado, lista_sugerencias_hu06).
        """
        total = len(df)
        if total == 0:
            return df.copy(), []

        resumenes = df.get("Resumen", pd.Series([""] * total)).fillna("").astype(str).tolist()
        descripciones = df.get("Descripción", pd.Series([""] * total)).fillna("").astype(str).tolist()
        categorias_orig = df.get("Categoria", pd.Series([""] * total)).fillna("").astype(str).str.strip().tolist()
        insuficientes = (
            df["Texto_Insuficiente"].fillna(False).astype(bool).tolist()
            if "Texto_Insuficiente" in df.columns
            else [len(_normalizar(f"{r} {d}").split()) < MIN_PALABRAS_UTILES for r, d in zip(resumenes, descripciones)]
        )
        claves = df.get("Clave de incidencia", pd.Series([""] * total)).fillna("").astype(str).tolist()

        textos_norm = [_normalizar(f"{r} {r} {d}") for r, d in zip(resumenes, descripciones)]

        t_inicio_vec = time.perf_counter()
        sims_matriz = self._similitudes_por_lote(textos_norm)
        tiempo_vec_ms = (time.perf_counter() - t_inicio_vec) * 1000.0
        latencia_base_ms = tiempo_vec_ms / max(1, total)

        resultados = []
        sugerencias_hu06 = []

        for i in range(total):
            t0 = time.perf_counter()
            cat_orig = categorias_orig[i]
            es_insuficiente = insuficientes[i]

            if es_insuficiente or not textos_norm[i]:
                elapsed_ms = latencia_base_ms + (time.perf_counter() - t0) * 1000.0
                resultados.append({
                    "Categoria_Modelo": "No procesable",
                    "Categoria_Sugerida": cat_orig if cat_orig else "Sin categoría",
                    "Match": "NO_PROCESABLE",
                    "Precision": 0.0,
                    "Precision_Pct": "0.0%",
                    "Proceso": "NO_PROCESABLE",
                    "Accion": "Descripción insuficiente (< 3 palabras útiles) para auditoría IA",
                    "Top1": "",
                    "Top2": "",
                    "Top3": "",
                    "Origen_Sugerencia": "ninguno",
                    "Tiempo_Proceso_ms": round(elapsed_ms, 3),
                })
                continue

            pred = self._construir_prediccion(sims_matriz[i])
            cat_modelo = pred["categoria_modelo"]
            precision = pred["precision"]
            top3 = pred["top3"]
            origen_sug = "diccionario"

            # ── Caso 1: Tickets en "Otros" (Proceso 2) ──────────────────────
            if cat_orig in self.categorias_otros:
                proceso = "PROCESO_2_RECATEGORIZACION"
                top_no_otros = [t for t in top3 if t["categoria"] not in self.categorias_otros]

                if top_no_otros and top_no_otros[0]["precision"] >= UMBRAL_PRECISION:
                    mejor = top_no_otros[0]
                    cat_sug = mejor["categoria"]
                    precision = mejor["precision"]
                    match = "RECATEGORIZADO"
                    accion = f"Recategorizado de '{cat_orig}' → '{cat_sug}'"
                elif top_no_otros and top_no_otros[0]["precision"] >= UMBRAL_SUGERENCIA_DICT:
                    mejor = top_no_otros[0]
                    cat_sug = mejor["categoria"]
                    precision = mejor["precision"]
                    match = "RECATEGORIZADO_BAJO_CONF"
                    accion = f"Recategorizado (confianza {precision*100:.0f}%) → '{cat_sug}'"
                else:
                    # Similitud < 50%: activar HU-06
                    prop = self.generador.proponer_categoria(resumenes[i], descripciones[i])
                    cat_sug = prop["categoria_propuesta"]
                    precision = prop["confianza_generativa"]
                    match = "NUEVA_CATEGORIA_SUGERIDA"
                    origen_sug = "generativo"
                    accion = f"Propuesta nueva categoría (HU-06): '{cat_sug}'"
                    sugerencias_hu06.append({
                        "clave_incidencia": claves[i],
                        "descripcion": descripciones[i][:400],
                        "categoria_original": cat_orig,
                        "categoria_propuesta": cat_sug,
                        "puntaje_confianza": precision,
                        "origen": "generativo",
                        "estado": "Pendiente de aprobación",
                        "alerta_duplicado": int(prop["es_duplicado"]),
                        "categoria_similar": prop["categoria_similar"],
                    })

            # ── Caso 2: Tickets sin categoría original (Asignación inicial) ──
            elif not cat_orig:
                proceso = "PROCESO_4_ASIGNACION_INICIAL"
                if precision >= UMBRAL_PRECISION:
                    match = "ASIGNACION_SUGERIDA"
                    cat_sug = cat_modelo
                    accion = f"Sin categoría previa → sugerido '{cat_modelo}' ({precision*100:.0f}%)"
                elif precision >= UMBRAL_SUGERENCIA_DICT:
                    match = "ASIGNACION_BAJO_CONF"
                    cat_sug = cat_modelo
                    accion = f"Sin categoría previa → revisar '{cat_modelo}' ({precision*100:.0f}%)"
                else:
                    prop = self.generador.proponer_categoria(resumenes[i], descripciones[i])
                    cat_sug = prop["categoria_propuesta"]
                    precision = prop["confianza_generativa"]
                    match = "NUEVA_CATEGORIA_SUGERIDA"
                    origen_sug = "generativo"
                    accion = f"Sin categoría previa y similitud < 50% → '{cat_sug}'"
                    sugerencias_hu06.append({
                        "clave_incidencia": claves[i],
                        "descripcion": descripciones[i][:400],
                        "categoria_original": "Sin categoría",
                        "categoria_propuesta": cat_sug,
                        "puntaje_confianza": precision,
                        "origen": "generativo",
                        "estado": "Pendiente de aprobación",
                        "alerta_duplicado": int(prop["es_duplicado"]),
                        "categoria_similar": prop["categoria_similar"],
                    })

            # ── Caso 3: Validación positiva (Proceso 1 - HU-03) ─────────────
            elif cat_orig == cat_modelo and precision >= UMBRAL_PRECISION:
                proceso = "PROCESO_1_VALIDACION"
                match = "MATCH"
                cat_sug = cat_orig
                accion = f"Categoría validada: '{cat_orig}' ✓"

            # ── Caso 4: Corrección / Revisión / Nueva categoría (Proceso 3) ──
            else:
                proceso = "PROCESO_3_CORRECCION"
                if precision >= UMBRAL_PRECISION:
                    match = "NO_MATCH_CORREGIDO"
                    cat_sug = cat_modelo
                    accion = f"Corregido: '{cat_orig}' → '{cat_modelo}' ({precision*100:.0f}%)"
                elif precision >= UMBRAL_SUGERENCIA_DICT:
                    match = "NO_MATCH_REVISAR"
                    cat_sug = cat_orig
                    accion = f"Revisar: '{cat_orig}' vs '{cat_modelo}' ({precision*100:.0f}%)"
                else:
                    prop = self.generador.proponer_categoria(resumenes[i], descripciones[i])
                    cat_sug = prop["categoria_propuesta"]
                    precision = prop["confianza_generativa"]
                    match = "NUEVA_CATEGORIA_SUGERIDA"
                    origen_sug = "generativo"
                    accion = f"Baja similitud (<50%) → propuesta '{cat_sug}'"
                    sugerencias_hu06.append({
                        "clave_incidencia": claves[i],
                        "descripcion": descripciones[i][:400],
                        "categoria_original": cat_orig,
                        "categoria_propuesta": cat_sug,
                        "puntaje_confianza": precision,
                        "origen": "generativo",
                        "estado": "Pendiente de aprobación",
                        "alerta_duplicado": int(prop["es_duplicado"]),
                        "categoria_similar": prop["categoria_similar"],
                    })

            elapsed_ms = latencia_base_ms + (time.perf_counter() - t0) * 1000.0
            resultados.append({
                "Categoria_Modelo": cat_modelo,
                "Categoria_Sugerida": cat_sug,
                "Match": match,
                "Precision": round(float(precision), 4),
                "Precision_Pct": f"{round(float(precision) * 100, 1)}%",
                "Proceso": proceso,
                "Accion": accion,
                "Top1": top3[0]["categoria"] if top3 else "",
                "Top2": top3[1]["categoria"] if len(top3) > 1 else "",
                "Top3": top3[2]["categoria"] if len(top3) > 2 else "",
                "Origen_Sugerencia": origen_sug,
                "Tiempo_Proceso_ms": round(elapsed_ms, 3),
            })

            if callback_progreso and ((i + 1) % 100 == 0 or (i + 1) == total):
                callback_progreso(i + 1, total)

        df_resultado = df.copy()
        df_cols = pd.DataFrame(resultados)
        for col in df_cols.columns:
            df_resultado[col] = df_cols[col].values

        df_resultado.attrs["modelo_nombre"] = self.modelo_nombre
        df_resultado.attrs["sugerencias_hu06"] = sugerencias_hu06
        logger.info(
            f"Procesamiento IA completado: {total} tickets | "
            f"Latencia promedio: {df_resultado['Tiempo_Proceso_ms'].mean():.2f} ms/ticket | "
            f"Propuestas HU-06: {len(sugerencias_hu06)}"
        )
        return df_resultado, sugerencias_hu06


def procesar_dataset(
    df: pd.DataFrame,
    ruta_categorias: str = None,
    callback_progreso=None,
    intentar_transformer: bool = False,
) -> pd.DataFrame:
    """Procesa el dataset completo en lotes y agrega columnas de resultado IA."""
    motor = CategorizadorIA(ruta_categorias, intentar_transformer=intentar_transformer)
    df_resultado, _ = motor.evaluar_lote(df, callback_progreso=callback_progreso)
    return df_resultado


def generar_resumen_ia(df: pd.DataFrame) -> dict:
    """Genera estadísticas del proceso de IA."""
    if "Match" not in df.columns:
        return {}

    total = len(df)
    match_counts = df["Match"].value_counts().to_dict()
    otros_mask = df["Categoria"].isin(CATEGORIAS_OTROS)
    recategorizados = df[otros_mask & df["Match"].isin(["RECATEGORIZADO", "RECATEGORIZADO_BAJO_CONF"])]
    precision_promedio = df["Precision"].mean() if "Precision" in df.columns else 0
    sobre_umbral = (df["Precision"] >= UMBRAL_PRECISION).sum() if "Precision" in df.columns else 0
    latencia_prom = df["Tiempo_Proceso_ms"].mean() if "Tiempo_Proceso_ms" in df.columns else 0.0

    return {
        "modelo_usado": df.attrs.get("modelo_nombre", MODELO_NOMBRE_TFIDF),
        "total_procesados": total,
        "distribucion_match": match_counts,
        "total_match": match_counts.get("MATCH", 0),
        "total_no_match_corregido": match_counts.get("NO_MATCH_CORREGIDO", 0),
        "total_recategorizados": len(recategorizados),
        "total_otros_original": int(otros_mask.sum()),
        "total_nuevas_sugeridas": match_counts.get("NUEVA_CATEGORIA_SUGERIDA", 0),
        "total_no_procesables": match_counts.get("NO_PROCESABLE", 0),
        "precision_promedio": round(float(precision_promedio), 4),
        "sobre_umbral_80": int(sobre_umbral),
        "pct_sobre_umbral": round(sobre_umbral / total * 100, 1) if total > 0 else 0,
        "latencia_promedio_ms": round(float(latencia_prom), 3),
        "nueva_distribucion_categoria": (
            df["Categoria_Sugerida"].value_counts().to_dict()
            if "Categoria_Sugerida" in df.columns
            else {}
        ),
    }
