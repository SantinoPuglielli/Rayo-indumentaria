#!/usr/bin/env bash
# Script de build para Render (y cualquier host Linux).
set -o errexit

pip install --upgrade pip
pip install -r requirements.txt

python manage.py collectstatic --no-input
python manage.py migrate --no-input
python manage.py crear_admin
# Carga el catálogo de ejemplo sólo si la base no tiene productos.
if [ "${CARGAR_DEMO:-true}" = "true" ]; then
  python manage.py cargar_demo
fi
