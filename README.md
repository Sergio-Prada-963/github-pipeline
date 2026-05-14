# GitHub Data Pipeline

Pipeline automatizado que extrae issues y commits de repositorios de GitHub, los almacena en PostgreSQL y genera reportes en Google Drive. Orquestado con Apache Airflow.

---

## Arquitectura

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                        Apache Airflow                                       │
│                                                                             │
│  [verificar_config_drive] → [ejecutar_extractor_docker] → [generar_reporte] │
└────────────┬───────────────────────┬──────────────────────────────┬─────────┘
             │                       │                              │
             ▼                       ▼                              ▼
    ┌─────────────────┐    ┌──────────────────────┐        ┌─────────────────┐  
    │  Google Drive   │    │   Docker Container   │        │    PostgreSQL   │
    │                 │    │   (Python Extractor) │        │                 │
    │  config.json    │    │                      │        │  Consulta datos │
    │  report.csv     │    │      GitHub API      │        │   y edita CSV   │
    └─────────────────┘    │          ↓           │        │        ↓        │
                           │      PostgreSQL      │        │   Google Drive  │
                           └──────────────────────┘        │   (report.csv)  │
                                                           └─────────────────┘     
``` 

### Flujo de datos

```
1. Airflow lee config.json desde Google Drive
2. Airflow lanza el contenedor Docker del extractor
3. El extractor lee los repositorios del config.json
4. Para cada repo: extrae issues y commits desde GitHub API
5. Los datos se guardan en PostgreSQL en lotes (idempotente)
6. Se genera un reporte CSV y se sube a Google Drive
```

### Tablas en PostgreSQL

```
repositories        issues              commits
────────────        ──────              ───────
id (PK)             id (PK)             id (PK)
full_name           github_id (UNIQUE)  sha (UNIQUE)
name                repo_id (FK)        repo_id (FK)
owner               number              message
description         title               author
private             state               author_email
url                 author              committed_at
                    created_at
                    updated_at          extraction_log
                    closed_at           ──────────────
                                        id (PK)
                                        repo_id (FK, UNIQUE)
                                        last_extraction
                                        status
                                        updated_at
```

---

## Requisitos previos

- Docker y Docker Compose instalados
- Cuenta de Google Cloud con Google Drive API habilitada
- Personal Access Token de GitHub con permisos `repo`

---

## Configuración inicial

### 1. Credenciales de Google Cloud

1. Ve a [console.cloud.google.com](https://console.cloud.google.com)
2. Crea un proyecto nuevo
3. Habilita la **Google Drive API**
4. Ve a **Credenciales → Crear credenciales → Cuenta de servicio**
5. Descarga el archivo JSON de la cuenta de servicio
6. Renómbralo a `credentials.json` y colócalo en `extractor/`

### 2. Google Drive

1. Crea una carpeta llamada `github_pipeline` en Google Drive
2. Comparte la carpeta con el correo de la cuenta de servicio (rol Editor)
3. Crea el archivo `config.json` con los repositorios a monitorear:

```json
{
  "repositories": [
    "pandas-dev/pandas",
    "microsoft/vscode",
    "tu-usuario/tu-repo-privado"
  ]
}
```

4. Crea un archivo vacío `report.csv` en la misma carpeta (necesario para que la cuenta de servicio pueda actualizarlo)

### 3. Personal Access Token de GitHub

1. Ve a GitHub → **Settings → Developer settings → Personal access tokens → Tokens (classic)**
2. Genera un token con permiso `repo`
3. Guarda el token

### 4. Variables de entorno

Crea el archivo `.env` en la raíz del proyecto:

```env
# GitHub
GITHUB_TOKEN=ghp_xxxxxxxxxxxxxxxxxxxxxxxxxxxx

# Google Drive
GOOGLE_CREDENTIALS_PATH=/app/credentials.json
GOOGLE_CREDENTIALS_PATH_AIRFLOW=/opt/airflow/dags/extractor/credentials.json
DRIVE_FOLDER_ID=tu_folder_id_de_drive

# PostgreSQL
POSTGRES_HOST=postgres
POSTGRES_PORT=5432
POSTGRES_DB=github_data
POSTGRES_USER=admin
POSTGRES_PASSWORD=admin123
```

El `DRIVE_FOLDER_ID` es el string largo al final de la URL de la carpeta en Drive:
```
https://drive.google.com/drive/folders/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs
                                        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
```

---

## Estructura del proyecto

```
github_pipeline/
├── extractor/
│   ├── credentials.json      ← credenciales de Google Cloud (no subir a Git)
│   ├── Dockerfile
│   ├── main.py               ← punto de entrada del pipeline
│   ├── drive_client.py       ← comunicación con Google Drive
│   ├── github_client.py      ← comunicación con GitHub API
│   ├── db_client.py          ← comunicación con PostgreSQL
│   └── requirements.txt
├── airflow/
│   ├── dags/
│   │   └── pipeline_dag.py   ← DAG de Airflow
│   ├── logs/
│   └── start.sh
├── output/                   ← reporte CSV local (backup)
├── .env                      ← variables de entorno (no subir a Git)
├── .gitignore
└── docker-compose.yml
```

---

## Despliegue

### 1. Clona el repositorio

```bash
git clone https://github.com/tu-usuario/github-pipeline.git
cd github-pipeline
```

### 2. Configura los archivos necesarios

- Coloca `credentials.json` en `extractor/`
- Crea el archivo `.env` con tus variables (ver sección anterior)

### 3. Da permisos a la carpeta de logs de Airflow

```bash
chmod -R 777 airflow/logs
```

### 4. Levanta todos los servicios

```bash
sudo docker compose up --build
```

Esto levanta:
- **PostgreSQL** (puerto 5432) — base de datos del pipeline
- **PostgreSQL Airflow** — base de datos interna de Airflow
- **Airflow** (puerto 8080) — orquestador

### 5. Accede a Airflow

Abre [http://localhost:8080](http://localhost:8080) en tu navegador.

```
Usuario:    admin
Contraseña: admin123
```

### 6. Ejecuta el pipeline

En la interfaz de Airflow activa el DAG `github_pipeline` y haz clic en **▶ Trigger DAG** para ejecutarlo manualmente, o espera a que corra automáticamente cada día (`@daily`).

---

## Comportamiento del pipeline

### Primera ejecución
Descarga **todos** los issues y commits de cada repositorio. Para repos grandes como `pandas-dev/pandas` o `microsoft/vscode` esto puede tomar varias horas debido a los límites de la API de GitHub (5000 peticiones/hora). El pipeline espera automáticamente cuando se acerca al límite y retoma solo.

### Ejecuciones siguientes
Solo descarga datos **nuevos** desde la última extracción exitosa. Esto tarda minutos.

### Idempotencia
Si el pipeline se ejecuta dos veces, no genera duplicados. Usa `UPSERT` (INSERT ON CONFLICT) en todas las tablas.

### Recuperación ante fallos
El progreso se guarda en la tabla `extraction_log` después de cada lote de 200 registros. Si el proceso falla a mitad, la próxima ejecución retoma desde el último punto guardado.

### Nuevos repositorios
Si agregas un repositorio al `config.json` en Drive, el pipeline detecta automáticamente que no tiene datos y hace la extracción total de ese repo.

---

## Comandos útiles

```bash
# Levantar servicios
sudo docker compose up --build

# Parar sin borrar datos
sudo docker compose down

# Parar y borrar todos los datos (empezar de cero)
sudo docker compose down -v

# Ver logs del extractor
sudo docker logs -f github_extractor

# Conectarse a PostgreSQL
sudo docker exec -it github_postgres psql -U admin -d github_data

# Ver datos en PostgreSQL
sudo docker exec -it github_postgres psql -U admin -d github_data -c "SELECT full_name FROM repositories;"
sudo docker exec -it github_postgres psql -U admin -d github_data -c "SELECT r.full_name, COUNT(DISTINCT i.id) issues, COUNT(DISTINCT c.id) commits FROM repositories r LEFT JOIN issues i ON i.repo_id = r.id LEFT JOIN commits c ON c.repo_id = r.id GROUP BY r.full_name;"

# Ejecutar el pipeline manualmente desde Airflow
sudo docker exec -it github_airflow airflow dags trigger github_pipeline
```

---

## Archivos a excluir de Git

Asegúrate de tener un `.gitignore` con:

```
.env
extractor/credentials.json
airflow/logs/
output/
__pycache__/
*.pyc
```