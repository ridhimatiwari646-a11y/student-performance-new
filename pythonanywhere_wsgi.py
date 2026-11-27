"""WSGI entry point for PythonAnywhere (see DEPLOY_PYTHONANYWHERE.md).

Copy this file's contents into the WSGI configuration file on the Web tab,
replacing YOUR_USERNAME and the folder name if yours differs.
"""
import os
import sys

PROJECT_DIR = "/home/YOUR_USERNAME/student-performance-new"

if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)
os.chdir(PROJECT_DIR)

from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(PROJECT_DIR, ".env"))
os.environ.setdefault("FLASK_ENV", "production")

from app import create_app  # noqa: E402

application = create_app()
