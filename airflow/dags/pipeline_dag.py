from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.operators.bash import BashOperator
from datetime import datetime, timedelta

default_args = {
    'owner': 'airflow',
    'retries': 2,
    'retry_delay': timedelta(minutes=5),
}

def verificar_config():
    """Verifica que el config.json existe en Drive"""
    import sys
    sys.path.insert(0, '/opt/airflow/dags')
    from extractor.drive_client import read_config
    import os

    folder_id = os.getenv('DRIVE_FOLDER_ID')
    config = read_config(folder_id)
    repos = config.get('repositories', [])
    print(f"Repositorios encontrados: {repos}")
    if not repos:
        raise Exception("No hay repositorios en config.json")
    return repos

def generar_reporte():
    """Genera el reporte CSV y lo sube a Drive"""
    import sys
    sys.path.insert(0, '/opt/airflow/dags')
    from extractor.db_client import generate_report
    from extractor.drive_client import upload_report
    import csv
    import os

    folder_id = os.getenv('DRIVE_FOLDER_ID')
    rows = generate_report()
    report_path = '/tmp/report.csv'

    with open(report_path, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['repository', 'total_issues', 'total_commits'])
        writer.writerows(rows)

    print("Reporte generado ✅")
    upload_report(folder_id, report_path, 'report.csv')

with DAG(
    dag_id='github_pipeline',
    default_args=default_args,
    description='Pipeline de extracción de datos de GitHub',
    schedule_interval='@daily',
    start_date=datetime(2026, 1, 1),
    catchup=False,
    tags=['github', 'pipeline']
) as dag:

    t1_verificar_config = PythonOperator(
        task_id='verificar_config_drive',
        python_callable=verificar_config
    )

    t2_extraccion = BashOperator(
        task_id='ejecutar_extractor_docker',
        bash_command='docker run --rm --network github_pipeline_default --env-file /opt/airflow/.env github_pipeline-extractor python main.py'
    )

    t3_reporte = PythonOperator(
        task_id='generar_reporte',
        python_callable=generar_reporte
    )

    t1_verificar_config >> t2_extraccion >> t3_reporte