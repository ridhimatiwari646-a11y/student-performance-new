"""Entry point for `flask` commands and development.

Development:  flask run              (FLASK_APP=wsgi.py is set in .env)
Production:   python serve.py        (see DEPLOYMENT.md)
"""
from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run()
