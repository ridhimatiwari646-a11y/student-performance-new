
import mysql.connector

DB_CONFIG = {
    "host": "localhost",
    "user": "root",
    "password": "idgaf!08",
    "database": "student_performance"
}


def get_db_connection():
    return mysql.connector.connect(**DB_CONFIG)


def fetch_all(query, params=()):
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(query, params)
        return cursor.fetchall()
    finally:
        cursor.close()
        connection.close()


def fetch_one(query, params=()):
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(query, params)
        return cursor.fetchone()
    finally:
        cursor.close()
        connection.close()


def execute_query(query, params=()):
    connection = get_db_connection()
    cursor = connection.cursor()

    try:
        cursor.execute(query, params)
        connection.commit()
        return cursor.lastrowid
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()
