# 🎯 Service Desk AI — Sistema de Mejora de Calidad de Datos

Sistema de auditoría automática, validación y sugerencia de categorías para tickets de Service Desk en Python, alineado a las historias de usuario del proyecto (HU-01 a HU-09).

## 📁 Estructura del Proyecto

```text
entregable/
├── dashboard.py                     # Dashboard principal Streamlit (HU-08, HU-09)
├── generar_datos_demo.py            # Generador de CSV sintético con Grupo resolutor y Persona asignada
├── requirements.txt                 # Dependencias del proyecto
├── data/
│   ├── categorias.json              # Diccionario de categorías, "Otros" y equivalencias
│   ├── input_tickets.csv            # Dataset histórico de tickets
│   ├── tickets_demo_sintetico.csv   # Dataset sintético de prueba
│   └── servicedesk.db               # Base de datos SQLite
├── modules/
│   ├── __init__.py
│   ├── config.py                    # Rutas, umbrales y configuración de logging
│   ├── data_profile.py              # Data Profile formal, Quality Score y acciones recomendadas
│   ├── limpieza.py                  # HU-01 / HU-02: validación CSV, enmascaramiento PII, truncado y equivalencias
│   ├── ia_categorizacion.py         # HU-03 / HU-04 / HU-06: motor semántico, latencia y nuevas categorías
│   ├── base_datos.py                # Persistencia SQLite, migración segura, Data Profile y gestión HU-09
│   ├── kpis.py                      # Cálculo de KPIs, rendimiento (<0.5s) y métricas por Grupo/Técnico
│   └── pipeline.py                  # Orquestador del pipeline completo
└── tests/
    └── test_sistema.py              # Pruebas unitarias e integración
```

## 🚀 Comandos de Ejecución (Windows PowerShell)

### 1. Ejecutar el Dashboard Streamlit
```powershell
.\my_env\Scripts\python.exe -m streamlit run dashboard.py
```

### 2. Ejecutar las Pruebas Unitarias e Integración
```powershell
.\my_env\Scripts\python.exe -m unittest discover -s tests -v
```

### 3. Generar Datos Sintéticos de Demostración
```powershell
.\my_env\Scripts\python.exe generar_datos_demo.py --n 150 --out data/tickets_demo_sintetico.csv
```

### 4. Ejecutar el Pipeline por Consola
```powershell
.\my_env\Scripts\python.exe -c "from modules.pipeline import ejecutar_pipeline; r = ejecutar_pipeline('data/tickets_demo_sintetico.csv'); print('Sesión:', r['sesion_id'], '| Tickets:', len(r['df_final']))"
```
