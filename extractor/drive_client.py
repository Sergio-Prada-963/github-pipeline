from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload, MediaFileUpload, MediaIoBaseUpload
from google.oauth2 import service_account
import json
import io
import os

SCOPES = ['https://www.googleapis.com/auth/drive']

def get_drive_service():
    credentials_path = os.getenv('GOOGLE_CREDENTIALS_PATH')
    
    if not credentials_path or not os.path.exists(credentials_path):
        credentials_path = os.getenv('GOOGLE_CREDENTIALS_PATH_AIRFLOW')
    
    credentials = service_account.Credentials.from_service_account_file(
        credentials_path, scopes=SCOPES
    )
    return build('drive', 'v3', credentials=credentials)

def read_config(folder_id):
    service = get_drive_service()
    
    # Buscar config.json en la carpeta
    results = service.files().list(
        q=f"'{folder_id}' in parents and name='config.json'",
        fields="files(id, name)"
    ).execute()
    
    files = results.get('files', [])
    if not files:
        raise Exception("No se encontró config.json en Drive")
    
    # Descargar y leer el archivo
    file_id = files[0]['id']
    request = service.files().get_media(fileId=file_id)
    buffer = io.BytesIO()
    downloader = MediaIoBaseDownload(buffer, request)
    done = False
    while not done:
        _, done = downloader.next_chunk()
    
    buffer.seek(0)
    return json.loads(buffer.read().decode('utf-8'))

def update_config(folder_id, config_data):
    service = get_drive_service()
    
    # Buscar el archivo existente
    results = service.files().list(
        q=f"'{folder_id}' in parents and name='config.json'",
        fields="files(id, name)"
    ).execute()
    
    files = results.get('files', [])
    if not files:
        raise Exception("No se encontró config.json en Drive")
    
    # Sobreescribir el archivo con los nuevos datos
    file_id = files[0]['id']
    buffer = io.BytesIO(json.dumps(config_data, indent=2).encode('utf-8'))
    media = MediaIoBaseUpload(buffer, mimetype='application/json')
    service.files().update(fileId=file_id, media_body=media).execute()

def upload_report(folder_id, file_path, file_name):
    service = get_drive_service()
    
    # Buscar si ya existe en Drive
    results = service.files().list(
        q=f"'{folder_id}' in parents and name='{file_name}'",
        fields="files(id)"
    ).execute()
    
    files = results.get('files', [])
    
    if files:
        # Si existe lo actualiza
        file_id = files[0]['id']
        media = MediaFileUpload(file_path, mimetype='text/csv')
        service.files().update(
            fileId=file_id,
            media_body=media
        ).execute()
        print(f"Reporte {file_name} actualizado en Drive ✅")
    else:
        # Si no existe lo copia a una carpeta local accesible
        import shutil
        local_output = f"/app/output/{file_name}"
        os.makedirs("/app/output", exist_ok=True)
        shutil.copy(file_path, local_output)
        print(f"⚠️  No se pudo subir a Drive (cuenta de servicio sin cuota)")
        print(f"✅ Reporte guardado localmente en: extractor/output/{file_name}")
        print(f"💡 Súbelo manualmente a Drive o comparte la carpeta como 'Shared Drive'")
