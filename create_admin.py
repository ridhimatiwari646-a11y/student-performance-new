
from getpass import getpass
from werkzeug.security import generate_password_hash
from DATABASE import get_db_connection

print("INITIAL ADMIN ACCOUNT SETUP")

name = input("Admin name: ").strip()
email = input("Admin email: ").strip().lower()
password = getpass("Admin password: ")
employee_id = input("Admin employee ID: ").strip()
department = input("Department: ").strip()

if not all([name, email, password, employee_id, department]):
    print("All fields are required.")
    raise SystemExit

connection = get_db_connection()
cursor = connection.cursor()

try:
    cursor.execute("SELECT COUNT(*) FROM admins")
    admin_count = cursor.fetchone()[0]

    if admin_count > 0:
        print("An admin already exists. Setup stopped.")
        raise SystemExit

    cursor.execute("SELECT id FROM users WHERE email = %s", (email,))
    if cursor.fetchone():
        print("This email already exists.")
        raise SystemExit

    cursor.execute(
        """
        INSERT INTO users (name, email, password, role)
        VALUES (%s, %s, %s, 'admin')
        """,
        (name, email, generate_password_hash(password))
    )

    user_id = cursor.lastrowid

    cursor.execute(
        """
        INSERT INTO admins
        (user_id, employee_id, department, designation)
        VALUES (%s, %s, %s, 'Administrator')
        """,
        (user_id, employee_id, department)
    )

    connection.commit()
    print("Admin account created successfully.")

except Exception as error:
    connection.rollback()
    print("Setup failed:", error)

finally:
    cursor.close()
    connection.close()
