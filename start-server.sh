#!/usr/bin/env sh
# Starts Student Performance Analytics on Linux/macOS.
cd "$(dirname "$0")"
. .venv/bin/activate
flask db upgrade
exec python serve.py
