import psycopg2
from faker import Faker
import random

# Параметри підключення до сервера PostgreSQL
DB_CONFIG = {
    "dbname": "postgres",
    "user": "postgres",
    "password": "1234",  
    "host": "localhost",
    "port": "5432"
}

fake = Faker("uk_UA")


def get_connection():
    return psycopg2.connect(**DB_CONFIG)


def init_db(conn):
    """Етап 2: Створення таблиці students."""
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS students (
                id SERIAL PRIMARY KEY,
                full_name VARCHAR(120) NOT NULL,
                email VARCHAR(120) UNIQUE NOT NULL,
                major VARCHAR(80) NOT NULL,
                gpa NUMERIC(3, 2) CHECK (gpa >= 0.0 AND gpa <= 5.0),
                enrolled_at DATE NOT NULL
            );
        """)
    conn.commit()
    print("✓ Таблицю 'students' створено / перевірено.")


def seed_data(conn, count=15):
    """Генерація та вставка тестових даних."""
    majors = [
        "Прикладна математика",
        "Комп'ютерні науки",
        "Кібербезпека",
        "Системний аналіз"
    ]
    with conn.cursor() as cur:
        for _ in range(count):
            cur.execute("""
                INSERT INTO students (full_name, email, major, gpa, enrolled_at)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (email) DO NOTHING;
            """, (
                fake.name(),
                fake.unique.email(),
                random.choice(majors),
                round(random.uniform(3.0, 5.0), 2),
                fake.date_between(start_date="-3y", end_date="today")
            ))
    conn.commit()
    print(f"✓ Додано {count} згенерованих записів.")


def read_students(conn, min_gpa=3.5):
    """Вибірка даних (SELECT)."""
    with conn.cursor() as cur:
        cur.execute("""
            SELECT id, full_name, major, gpa, enrolled_at 
            FROM students 
            WHERE gpa >= %s 
            ORDER BY gpa DESC;
        """, (min_gpa,))
        rows = cur.fetchall()

    print(f"\n Студенти з GPA >= {min_gpa}")
    for r in rows:
        print(f"ID: {r[0]} | {r[1]} | {r[2]} | Сер. бал: {r[3]} | Вступ: {r[4]}")
    return rows


def update_student(conn, student_id, new_gpa):
    """Оновлення даних (UPDATE)."""
    with conn.cursor() as cur:
        cur.execute("""
            UPDATE students
            SET gpa = %s
            WHERE id = %s;
        """, (new_gpa, student_id))
    conn.commit()
    print(f"\n✓ Оновлено GPA для студента з ID {student_id} на {new_gpa}.")


def delete_student(conn, student_id):
    """Видалення даних (DELETE)."""
    with conn.cursor() as cur:
        cur.execute("DELETE FROM students WHERE id = %s;", (student_id,))
    conn.commit()
    print(f"✓ Видалено студента з ID {student_id}.")


def main():
    try:
        conn = get_connection()
        print("Успішне підключення до PostgreSQL!")

        init_db(conn)
        seed_data(conn, count=8)

        students = read_students(conn, min_gpa=3.5)

        if students:
            first_id = students[0][0]
            update_student(conn, student_id=first_id, new_gpa=5.0)
            delete_student(conn, student_id=first_id)

        conn.close()
        print("\nРоботу скрипта успішно завершено.")

    except Exception as e:
        print(f"Помилка виконання: {e}")


if __name__ == "__main__":
    main()