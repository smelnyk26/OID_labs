import time
import random
import json
import psycopg2
from datetime import datetime

# Налаштування підключення до вашого сервера PostgreSQL
DB_CONFIG = {
    "dbname": "postgres",
    "user": "postgres",
    "password": "1234",  # вкажіть ваш пароль
    "host": "localhost",
    "port": "5432"  # або 5433
}

VALID_SENSORS = [f"sensor_node_{i:02d}" for i in range(1, 6)]


def get_connection():
    return psycopg2.connect(client_encoding="UTF8", **DB_CONFIG)


def init_db(conn):
    """Ініціалізація цільової таблиці та таблиці помилок (Dead Letter Queue)."""
    with conn.cursor() as cur:
        # Цільове ідемпотентне сховище валідних метрик
        cur.execute("""
            CREATE TABLE IF NOT EXISTS clean_sensor_readings (
                reading_id VARCHAR(64) PRIMARY KEY,
                sensor_id VARCHAR(32) NOT NULL,
                temperature NUMERIC(5, 2) NOT NULL,
                humidity NUMERIC(5, 2) NOT NULL,
                pressure NUMERIC(6, 2) NOT NULL,
                recorded_at TIMESTAMP NOT NULL,
                processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)

        # Dead Letter Queue (DLQ) для аудиту та повторного аналізу помилок
        cur.execute("""
            CREATE TABLE IF NOT EXISTS dead_letter_queue (
                id SERIAL PRIMARY KEY,
                raw_payload TEXT NOT NULL,
                error_type VARCHAR(64) NOT NULL,
                error_message TEXT NOT NULL,
                failed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
    conn.commit()
    print("✓ Таблиці 'clean_sensor_readings' та 'dead_letter_queue' ініціалізовано.")


def generate_faulty_stream(n_events=300, error_rate=0.25):
    """
    Генератор синтетичного потоку IoT-датчиків.
    Вносить дублікати, некоректні типи, фізичні викиди та пропуски полів.
    """
    stream = []
    generated_ids = []

    for i in range(1, n_events + 1):
        is_error = random.random() < error_rate

        # Базове коректне повідомлення
        reading_id = f"evt_{i:05d}"
        sensor_id = random.choice(VALID_SENSORS)
        temperature = round(random.uniform(15.0, 32.0), 2)
        humidity = round(random.uniform(30.0, 80.0), 2)
        pressure = round(random.uniform(980.0, 1030.0), 2)
        recorded_at = datetime.now().isoformat()

        payload = {
            "reading_id": reading_id,
            "sensor_id": sensor_id,
            "temperature": temperature,
            "humidity": humidity,
            "pressure": pressure,
            "recorded_at": recorded_at
        }

        if is_error:
            error_mode = random.choice(["duplicate", "invalid_type", "out_of_range", "missing_field"])

            if error_mode == "duplicate" and generated_ids:
                # Повторна відправка вже згенерованого reading_id
                payload["reading_id"] = random.choice(generated_ids)
            elif error_mode == "invalid_type":
                # Передача рядка замість числа
                payload["temperature"] = "CORRUPTED_STRING_VALUE"
            elif error_mode == "out_of_range":
                # Фізично неможливі показники середовища
                payload["temperature"] = 850.0
                payload["humidity"] = -15.0
            elif error_mode == "missing_field":
                # Втрата ключового атрибута телеметрії
                payload.pop(random.choice(["sensor_id", "pressure"]))
        else:
            generated_ids.append(reading_id)

        stream.append(payload)

    return stream


def validate_payload(payload):
    """
    Валідація схеми, типів даних та меж допустимих значень (Data Contract).
    Повертає: (is_valid: bool, error_type: str, error_message: str)
    """
    required_keys = {"reading_id", "sensor_id", "temperature", "humidity", "pressure", "recorded_at"}

    # 1. Перевірка наявності всіх обов'язкових полів
    missing = required_keys - payload.keys()
    if missing:
        return False, "SCHEMA_VALIDATION_ERROR", f"Missing required fields: {list(missing)}"

    # 2. Перевірка типів даних
    try:
        temp = float(payload["temperature"])
        hum = float(payload["humidity"])
        press = float(payload["pressure"])
    except (ValueError, TypeError) as e:
        return False, "TYPE_COERCION_ERROR", f"Numeric conversion failed: {str(e)}"

    # 3. Перевірка допустимих меж фізичних показників
    if not (-40.0 <= temp <= 80.0):
        return False, "DOMAIN_CONSTRAINT_VIOLATION", f"Temperature {temp} C is out of acceptable bounds [-40; 80]"

    if not (0.0 <= hum <= 100.0):
        return False, "DOMAIN_CONSTRAINT_VIOLATION", f"Humidity {hum}% is out of acceptable bounds [0; 100]"

    if not (800.0 <= press <= 1200.0):
        return False, "DOMAIN_CONSTRAINT_VIOLATION", f"Pressure {press} hPa is out of acceptable bounds [800; 1200]"

    return True, "", ""


def process_stream(conn, stream):
    """
    Конвеєр обробки потоку з обробкою помилок, DLQ та ідемпотентним збереженням.
    """
    metrics = {
        "total_incoming": len(stream),
        "inserted_clean": 0,
        "deduplicated": 0,
        "routed_to_dlq": 0
    }

    print(f"\nЗапуск обробки потоку з {len(stream)} повідомлень...")
    start_time = time.time()

    with conn.cursor() as cur:
        for item in stream:
            payload_str = json.dumps(item, ensure_ascii=False)
            is_valid, err_type, err_msg = validate_payload(item)

            if not is_valid:
                # Відправка пошкодженого запису в Dead Letter Queue
                cur.execute("""
                    INSERT INTO dead_letter_queue (raw_payload, error_type, error_message)
                    VALUES (%s, %s, %s);
                """, (payload_str, err_type, err_msg))
                metrics["routed_to_dlq"] += 1
                continue

            # Ідемпотентна вставка валідних даних: при повторі ключа запис не дублюється
            cur.execute("""
                INSERT INTO clean_sensor_readings (reading_id, sensor_id, temperature, humidity, pressure, recorded_at)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (reading_id) DO NOTHING;
            """, (
                item["reading_id"],
                item["sensor_id"],
                float(item["temperature"]),
                float(item["humidity"]),
                float(item["pressure"]),
                item["recorded_at"]
            ))

            if cur.rowcount == 1:
                metrics["inserted_clean"] += 1
            else:
                metrics["deduplicated"] += 1

    conn.commit()
    elapsed = time.time() - start_time

    print(f"✓ Обробку завершено за {elapsed:.2f} с.")
    return metrics


def display_results(conn, metrics):
    """Вивід статистики роботи та аналіз черги DLQ."""
    print("\n" + "=" * 60)
    print("ПІДСУМКОВА СТАТИСТИКА РОБОТИ КОНВЕЄРА")
    print("=" * 60)
    print(f"Всього отримано повідомлень        : {metrics['total_incoming']}")
    print(f"Успішно збережено валідних записів : {metrics['inserted_clean']}")
    print(f"Відфільтровано дублікатів (ідempotent) : {metrics['deduplicated']}")
    print(f"Ізольовано в Dead Letter Queue (DLQ): {metrics['routed_to_dlq']}")
    print("=" * 60)

    # Вибірка прикладів помилок із DLQ
    with conn.cursor() as cur:
        cur.execute("""
            SELECT error_type, COUNT(*) 
            FROM dead_letter_queue 
            GROUP BY error_type;
        """)
        error_summary = cur.fetchall()

        print("\nРозподіл типів помилок у DLQ:")
        for err_type, count in error_summary:
            print(f" - {err_type:<28}: {count} шт.")

        cur.execute("""
            SELECT error_type, error_message, raw_payload 
            FROM dead_letter_queue 
            ORDER BY id DESC 
            LIMIT 2;
        """)
        samples = cur.fetchall()
        print("\nПриклади ізольованих пошкоджених повідомлень:")
        for s in samples:
            print(f"[{s[0]}] {s[1]}")
            print(f"Payload: {s[2]}\n")


def main():
    try:
        conn = get_connection()
        print("Успішне підключення до PostgreSQL!")

        init_db(conn)

        # Генерація 400 повідомлень з ~25% штучних аномалій
        stream = generate_faulty_stream(n_events=400, error_rate=0.25)
        metrics = process_stream(conn, stream)
        display_results(conn, metrics)

        conn.close()
        print("Лабораторну роботу №3 успішно завершено.")

    except Exception as e:
        print(f"Помилка конвеєра: {e}")


if __name__ == "__main__":
    main()