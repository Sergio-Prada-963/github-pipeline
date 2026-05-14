#!/bin/bash
airflow db init
airflow users create -u admin -p admin123 -f Admin -l User -r Admin -e admin@example.com || true
airflow scheduler &
airflow webserver