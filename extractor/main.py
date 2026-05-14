import os
import csv
from datetime import datetime
from dotenv import load_dotenv

from drive_client import read_config, update_config, upload_report
from github_client import extract_repository
from db_client import (create_tables, upsert_repository, upsert_issues, 
                        upsert_commits, generate_report, get_current_counts,
                        get_last_extraction, save_extraction_log, save_extraction_progress)
load_dotenv()

DRIVE_FOLDER_ID = os.getenv('DRIVE_FOLDER_ID')

def run_pipeline():
    print("=" * 50)
    print("Iniciando pipeline...")
    print("=" * 50)

    # ─── Paso 1: Leer configuración desde Drive ───
    print("\n📂 Leyendo config.json desde Drive...")
    config = read_config(DRIVE_FOLDER_ID)
    repositories = config.get('repositories', [])

    if not repositories:
        print("No hay repositorios en el config.json")
        return

    print(f"Repositorios a procesar: {repositories}")

    # ─── Paso 2: Crear tablas si no existen ───
    print("\n🗄️  Verificando tablas en PostgreSQL...")
    create_tables()

    # ─── Paso 3: Extraer datos de GitHub y guardar en DB ───
    print("\n🐙 Extrayendo datos de GitHub...")
    for repo_name in repositories:
        try:
            # Mostrar lo que ya hay en la DB
            issues_db, commits_db = get_current_counts(repo_name)
            print(f"\n📊 {repo_name} en DB actualmente:")
            print(f"  → Issues guardados:  {issues_db}")
            print(f"  → Commits guardados: {commits_db}")

            # Registrar el repo y obtener su ID
            repo_data_temp = {
                'full_name': repo_name,
                'name': repo_name.split('/')[1],
                'owner': repo_name.split('/')[0],
                'description': None,
                'private': False,
                'url': f"https://github.com/{repo_name}"
            }
            repo_id = upsert_repository(repo_data_temp)

            # Obtener last_extraction desde la DB
            last_extraction = get_last_extraction(repo_id)
            print(f"  → Última extracción: {last_extraction or 'Nunca (extracción total)'}")

            # Extraer y guardar en lotes
            repo_data, total_issues, total_commits = extract_repository(
                repo_name,
                repo_id,
                last_extraction,
                upsert_issues_fn=upsert_issues,
                upsert_commits_fn=upsert_commits,
                save_progress_fn=save_extraction_progress
            )

            # Actualizar repo con datos reales de GitHub
            upsert_repository(repo_data)

            # Guardar log de extracción exitosa
            save_extraction_log(repo_id, 'success')

            print(f"✅ {repo_name} procesado correctamente")
        except Exception as e:
            save_extraction_log(repo_id, 'failed')
            print(f"❌ Error procesando {repo_name}: {e}")

    # ─── Paso 5: Generar reporte CSV ───
    print("\n📊 Generando reporte CSV...")
    rows = generate_report()
    report_path = '/tmp/report.csv'

    with open(report_path, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['repository', 'total_issues', 'total_commits'])
        writer.writerows(rows)

    print("Reporte generado ✅")

    # ─── Paso 6: Subir reporte a Drive ───
    print("\n☁️  Subiendo reporte a Drive...")
    upload_report(DRIVE_FOLDER_ID, report_path, 'report.csv')

    print("\n" + "=" * 50)
    print("Pipeline finalizado exitosamente 🎉")
    print("=" * 50)

if __name__ == '__main__':
    try:
        run_pipeline()
    except Exception as e:
        print(f"❌ Error fatal: {e}")
        import traceback
        traceback.print_exc()
        exit(1)