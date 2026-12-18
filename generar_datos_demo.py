"""
Generador de Datos de Demostración Sintéticos
==============================================
Genera un CSV sintético de tickets de Service Desk incluyendo
'Grupo resolutor (etiqueta)' y 'Persona asignada' con datos ficticios
(sin exponer información real de usuarios o técnicos).
"""

import argparse
import random
from pathlib import Path
import pandas as pd

GRUPOS_RESOLUTORES_DEMO = [
    "MDA-N01-DEMO",
    "MDA-N02-DEMO",
    "PD-N01-DEMO",
    "OPE-N02-DEMO",
    "CYBERSOC-N02-DEMO",
    "INFRA-N02-DEMO",
]

TECNICOS_DEMO = [
    "Ana Torres (Demo)",
    "Carlos Mendoza (Demo)",
    "Lucía Paredes (Demo)",
    "Diego Quispe (Demo)",
    "Valeria Rojas (Demo)",
    "Soporte Nivel 1 (Demo)",
]

PLANTILLAS_TICKETS = [
    ("Virus detectado en laptop corporativa", "El antivirus Windows Defender detectó archivo malicioso y malware en carpeta descargas.", "Se ejecutó escaneo y cuarentena.", "Antivirus", "Endpoint"),
    ("Error al abrir sistema ERP", "El sistema ERP SAP no carga el módulo de facturación y muestra error de conexión.", "Se reinició servicio aplicativo.", "Aplicaciones", "ERP"),
    ("No puedo enviar correos en Outlook", "Outlook no sincroniza bandeja de entrada ni permite enviar archivos adjuntos por correo electrónico.", "Se reconfiguró perfil Exchange.", "Correo Electrónico", "Outlook"),
    ("Solicitud de nueva funcionalidad en reporte", "Crear reporte personalizado y nueva funcionalidad en dashboard con integración API.", "Se derivó a desarrollo.", "Crear/Modificar Funcionalidad", "Mejora"),
    ("Cuenta bloqueada y reseteo de contraseña", "Usuario bloqueado tras intentos fallidos de inicio de sesión, solicita reseteo de contraseña y MFA.", "Se desbloqueó en Active Directory.", "Cuenta de red y correo", "Reseteo"),
    ("Laptop no enciende y falla batería", "La computadora portátil no enciende, pantalla en negro y el cargador parpadea.", "Se reemplazó batería.", "Equipos y accesorios microinformáticos", "Laptop"),
    ("Alerta de phishing en correo", "Evento de seguridad por correo sospechoso de phishing e intento de acceso no autorizado desde IP externa.", "Se bloqueó remitente en SIEM.", "Eventos de Seguridad", "Phishing"),
    ("Página web corporativa bloqueada por proxy", "El filtro de contenido web bloquea acceso a sitio web de proveedor requerido, agregar a whitelist.", "Se habilitó URL.", "Filtro y contenido Web", "Proxy"),
    ("Servidor de archivos sin espacio en disco", "Servidor virtual VMware en datacenter presenta disco lleno y fallo en backup nocturno.", "Se amplió volumen RAID.", "Infraestructura", "Servidores"),
    ("Máquina virtual en Azure no responde", "Instancia cloud VM en Azure y contenedor Kubernetes fuera de línea.", "Se reinició instancia IaaS.", "IaaS", "Cloud"),
    ("Alta de nuevo usuario ingreso lunes", "Onboarding nuevo empleado, provisionar cuenta, accesos iniciales y asignación de laptop.", "Accesos provisionados.", "Nuevo usuario Orygen", "Onboarding"),
    ("OneDrive no sincroniza documentos", "Carpeta compartida en OneDrive muestra error de sincronización en nube Microsoft.", "Se reinició cliente OneDrive.", "OneDrive", "Sincronización"),
    ("Sin conexión a red cableada en piso 2", "El puerto ethernet RJ45 no detecta cable de red ni conectividad al switch.", "Se cambió patch cord.", "Red Cableada", "Cableado"),
    ("Wifi lento y desconexiones frecuentes", "La red inalámbrica wifi se desconecta constantemente en sala de reuniones, señal débil.", "Se reinició Access Point.", "Red Wifi", "Cobertura"),
    ("Permisos en sitio Sharepoint", "No puedo editar documentos en portal intranet Sharepoint, aparece acceso denegado.", "Se asignaron permisos.", "Sharepoint", "Permisos"),
    ("Instalación de licencia Office y Adobe", "Solicito instalar software Microsoft Office y actualización de licencia Adobe.", "Software instalado.", "Software", "Ofimática"),
    ("Audio y cámara no funcionan en Teams", "En videollamada Microsoft Teams no detecta micrófono ni cámara durante conferencia.", "Se actualizaron drivers.", "Teams", "Videoconferencia"),
    ("Teléfono IP sin tono de marcación", "Extensión telefónica VoIP Cisco no tiene tono para llamadas externas ni internas.", "Se reconfiguró anexo PBX.", "Telefonía", "Telefonía fija"),
]


def generar_dataset_demo(n_tickets: int = 120, seed: int = 42, ruta_salida: str = None) -> pd.DataFrame:
    """Genera un DataFrame sintético realista con Grupo resolutor y Persona asignada."""
    rng = random.Random(seed)
    filas = []

    for i in range(1, n_tickets + 1):
        resumen, desc, sol, cat_real, subcat = rng.choice(PLANTILLAS_TICKETS)
        grupo = rng.choice(GRUPOS_RESOLUTORES_DEMO)
        persona = rng.choice(TECNICOS_DEMO)
        estado = rng.choice(["Resuelto", "Cerrado", "En Proceso", "Asignado"])
        prioridad = rng.choice(["P1", "P2", "P3", "P4"])

        # Simular casos reales de mala calidad de datos
        r = rng.random()
        if r < 0.22:
            # Uso excesivo de "Otros" principalmente en N1
            cat_asignada = rng.choice(["Otros incidentes", "Otros requerimientos"])
            if rng.random() < 0.7:
                grupo = "MDA-N01-DEMO"
        elif r < 0.38:
            # Error de categorización manual
            cat_asignada = rng.choice(["Soporte", "Aplicaciones", "Equipos y accesorios microinformáticos"])
        elif r < 0.48:
            # Ticket sin categoría original
            cat_asignada = ""
        else:
            cat_asignada = cat_real

        # Simular datos PII en algunos textos para validar enmascaramiento (Ley 29733)
        if i % 10 == 0:
            desc = f"{desc} Contacto: usuario.demo{i}@ejemplo.com Tel: 987654321 DNI: 45678912."

        # Simular nulos ocasionales en columnas operativas
        if i % 25 == 0:
            grupo = None
        if i % 30 == 0:
            persona = None

        # Simular un caso fuera de diccionario para activar HU-06
        if i % 29 == 0:
            resumen = "Calibración de sensor biométrico vehicular"
            desc = "Dispositivo telemático de telemetría vehicular requiere recalibración de firmware satelital."
            cat_asignada = "Otros incidentes"

        filas.append({
            "Clave de incidencia": f"DEMO-{1000 + i}",
            "Resumen": resumen,
            "Descripción": desc,
            "Solución": sol,
            "Estado": estado,
            "Prioridad": prioridad,
            "Categoría.1": cat_asignada,
            "Subcategoría": subcat,
            "Grupo resolutor (etiqueta)": grupo,
            "Persona asignada": persona,
            "Categoria_Real_Esperada": cat_real,
        })

    df = pd.DataFrame(filas)
    if ruta_salida:
        Path(ruta_salida).parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(ruta_salida, index=False, encoding="utf-8-sig")
    return df


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Genera CSV sintético de tickets Service Desk")
    parser.add_argument("--n", type=int, default=120, help="Cantidad de tickets a generar")
    parser.add_argument(
        "--out",
        type=str,
        default="data/tickets_demo_sintetico.csv",
        help="Ruta del CSV de salida",
    )
    args = parser.parse_args()
    df_gen = generar_dataset_demo(n_tickets=args.n, ruta_salida=args.out)
    print(f"Dataset sintético generado: {len(df_gen)} filas en '{args.out}'")
