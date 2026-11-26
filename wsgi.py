"""Entry point.

Development:  flask run            (FLASK_APP=wsgi.py is set in .env)
Production:   gunicorn -w 4 -b 0.0.0.0:8000 wsgi:app
"""
from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run()
