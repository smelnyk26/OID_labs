import time
import random
import psycopg2
from faker import Faker

DB_CONFIG = {
    "dbname": "postgres",
    "user": "postgres",
    "password": "1234", 
    "host": "localhost",
    "port": "5432"
}

fake = Faker("uk_UA")


def get_connection():
    conn = psycopg2.connect(client_encoding="UTF8", **DB_CONFIG)
    return conn


def init_schemas(conn):
    """Створення структури таблиць для схем Зірка та Сніжинка."""
    with conn.cursor() as cur:
        # Очищення попередніх сутностей
        cur.execute("""
            DROP TABLE IF EXISTS star_fact_sales CASCADE;
            DROP TABLE IF EXISTS star_dim_product CASCADE;
            DROP TABLE IF EXISTS star_dim_customer CASCADE;
            DROP TABLE IF EXISTS star_dim_date CASCADE;

            DROP TABLE IF EXISTS snow_fact_sales CASCADE;
            DROP TABLE IF EXISTS snow_dim_product CASCADE;
            DROP TABLE IF EXISTS snow_dim_subcategory CASCADE;
            DROP TABLE IF EXISTS snow_dim_category CASCADE;
            DROP TABLE IF EXISTS snow_dim_customer CASCADE;
            DROP TABLE IF EXISTS snow_dim_city CASCADE;
            DROP TABLE IF EXISTS snow_dim_country CASCADE;
            DROP TABLE IF EXISTS snow_dim_date CASCADE;
        """)

        # 1. Схема «Зірка»
        cur.execute("""
            CREATE TABLE star_dim_date (
                date_id INT PRIMARY KEY,
                full_date DATE NOT NULL,
                day INT NOT NULL,
                month INT NOT NULL,
                quarter INT NOT NULL,
                year INT NOT NULL
            );

            CREATE TABLE star_dim_customer (
                customer_id INT PRIMARY KEY,
                name VARCHAR(100) NOT NULL,
                city VARCHAR(100) NOT NULL,
                country VARCHAR(100) NOT NULL
            );

            CREATE TABLE star_dim_product (
                product_id INT PRIMARY KEY,
                product_name VARCHAR(120) NOT NULL,
                subcategory_name VARCHAR(100) NOT NULL,
                category_name VARCHAR(100) NOT NULL,
                price NUMERIC(10, 2) NOT NULL
            );

            CREATE TABLE star_fact_sales (
                sale_id SERIAL PRIMARY KEY,
                date_id INT REFERENCES star_dim_date(date_id),
                customer_id INT REFERENCES star_dim_customer(customer_id),
                product_id INT REFERENCES star_dim_product(product_id),
                quantity INT NOT NULL,
                total_amount NUMERIC(12, 2) NOT NULL
            );
        """)

        # 2. Схема «Сніжинка»
        cur.execute("""
            CREATE TABLE snow_dim_date (
                date_id INT PRIMARY KEY,
                full_date DATE NOT NULL,
                day INT NOT NULL,
                month INT NOT NULL,
                quarter INT NOT NULL,
                year INT NOT NULL
            );

            CREATE TABLE snow_dim_country (
                country_id SERIAL PRIMARY KEY,
                country_name VARCHAR(100) UNIQUE NOT NULL
            );

            CREATE TABLE snow_dim_city (
                city_id SERIAL PRIMARY KEY,
                city_name VARCHAR(100) NOT NULL,
                country_id INT REFERENCES snow_dim_country(country_id)
            );

            CREATE TABLE snow_dim_customer (
                customer_id INT PRIMARY KEY,
                name VARCHAR(100) NOT NULL,
                city_id INT REFERENCES snow_dim_city(city_id)
            );

            CREATE TABLE snow_dim_category (
                category_id SERIAL PRIMARY KEY,
                category_name VARCHAR(100) UNIQUE NOT NULL
            );

            CREATE TABLE snow_dim_subcategory (
                subcategory_id SERIAL PRIMARY KEY,
                subcategory_name VARCHAR(100) NOT NULL,
                category_id INT REFERENCES snow_dim_category(category_id)
            );

            CREATE TABLE snow_dim_product (
                product_id INT PRIMARY KEY,
                product_name VARCHAR(120) NOT NULL,
                subcategory_id INT REFERENCES snow_dim_subcategory(subcategory_id),
                price NUMERIC(10, 2) NOT NULL
            );

            CREATE TABLE snow_fact_sales (
                sale_id SERIAL PRIMARY KEY,
                date_id INT REFERENCES snow_dim_date(date_id),
                customer_id INT REFERENCES snow_dim_customer(customer_id),
                product_id INT REFERENCES snow_dim_product(product_id),
                quantity INT NOT NULL,
                total_amount NUMERIC(12, 2) NOT NULL
            );
        """)
    conn.commit()
    print("✓ Схеми 'Зірка' та 'Сніжинка' успішно згенеровані в PostgreSQL.")


def seed_data(conn, n_sales=100_000):
    """Генерація збалансованих тестових даних в обидві моделі."""
    print(f"Генерація вимірів та {n_sales:,} фактів продажу...")
    with conn.cursor() as cur:
        # Дати
        dates = []
        for i in range(1, 366):
            d = fake.date_between(start_date="-1y", end_date="today")
            dates.append((i, d, d.day, d.month, (d.month - 1) // 3 + 1, d.year))

        cur.executemany("INSERT INTO star_dim_date VALUES (%s, %s, %s, %s, %s, %s);", dates)
        cur.executemany("INSERT INTO snow_dim_date VALUES (%s, %s, %s, %s, %s, %s);", dates)

        # Географія та Клієнти
        countries = ["Україна", "Польща", "Німеччина"]
        for c in countries:
            cur.execute("INSERT INTO snow_dim_country (country_name) VALUES (%s);", (c,))

        cities = [
            ("Київ", 1), ("Львів", 1), ("Одеса", 1),
            ("Варшава", 2), ("Краків", 2),
            ("Берлін", 3), ("Мюнхен", 3)
        ]
        city_lookup = {}
        for idx, (city_name, c_id) in enumerate(cities, start=1):
            cur.execute("INSERT INTO snow_dim_city (city_name, country_id) VALUES (%s, %s) RETURNING city_id;", (city_name, c_id))
            city_lookup[idx] = (city_name, countries[c_id - 1])

        customers_star = []
        customers_snow = []
        for cid in range(1, 1001):
            name = fake.name()
            city_idx = random.randint(1, len(cities))
            city_name, country_name = city_lookup[city_idx]
            customers_star.append((cid, name, city_name, country_name))
            customers_snow.append((cid, name, city_idx))

        cur.executemany("INSERT INTO star_dim_customer VALUES (%s, %s, %s, %s);", customers_star)
        cur.executemany("INSERT INTO snow_dim_customer VALUES (%s, %s, %s);", customers_snow)

        # Ієрархія товарів
        cat_hierarchy = {
            "Електроніка": ["Смартфони", "Ноутбуки", "Планшети"],
            "Одяг": ["Чоловічий", "Жіночий", "Дитячий"],
            "Дім": ["Меблі", "Освітлення", "Декор"]
        }

        subcat_lookup = {}
        subcat_id = 1
        for cat_id, (cat_name, subcats) in enumerate(cat_hierarchy.items(), start=1):
            cur.execute("INSERT INTO snow_dim_category (category_name) VALUES (%s);", (cat_name,))
            for sub_name in subcats:
                cur.execute("INSERT INTO snow_dim_subcategory (subcategory_name, category_id) VALUES (%s, %s);", (sub_name, cat_id))
                subcat_lookup[subcat_id] = (sub_name, cat_name)
                subcat_id += 1

        products_star = []
        products_snow = []
        for pid in range(1, 251):
            p_name = f"Товар {pid}"
            sub_id = random.randint(1, len(subcat_lookup))
            s_name, c_name = subcat_lookup[sub_id]
            price = round(random.uniform(50.0, 10000.0), 2)
            products_star.append((pid, p_name, s_name, c_name, price))
            products_snow.append((pid, p_name, sub_id, price))

        cur.executemany("INSERT INTO star_dim_product VALUES (%s, %s, %s, %s, %s);", products_star)
        cur.executemany("INSERT INTO snow_dim_product VALUES (%s, %s, %s, %s);", products_snow)

        # Транзакції (однакові значення для чистоти бенчмарку)
        sales = []
        for _ in range(n_sales):
            d_id = random.randint(1, 365)
            c_id = random.randint(1, 1000)
            p_id = random.randint(1, 250)
            qty = random.randint(1, 5)
            total = round(qty * random.uniform(50.0, 3000.0), 2)
            sales.append((d_id, c_id, p_id, qty, total))

        cur.executemany("""
            INSERT INTO star_fact_sales (date_id, customer_id, product_id, quantity, total_amount)
            VALUES (%s, %s, %s, %s, %s);
        """, sales)

        cur.executemany("""
            INSERT INTO snow_fact_sales (date_id, customer_id, product_id, quantity, total_amount)
            VALUES (%s, %s, %s, %s, %s);
        """, sales)

    conn.commit()
    print("✓ Бази даних наповнено тестовими наборами.")


def run_benchmark(conn):
    """Тестування часу виконання аналітичних запитів."""
    print("\n" + "=" * 65)
    print("БЕНЧМАРК: СХЕМА «ЗІРКА» ПРОТИ СХЕМИ «СНІЖИНКА»")
    print("=" * 65)

    with conn.cursor() as cur:
        # Запит 1: Агрегація доходів за категоріями та кварталами
        query_star_1 = """
            SELECT p.category_name, d.year, d.quarter, SUM(f.total_amount) AS revenue
            FROM star_fact_sales f
            JOIN star_dim_product p ON f.product_id = p.product_id
            JOIN star_dim_date d ON f.date_id = d.date_id
            GROUP BY p.category_name, d.year, d.quarter
            ORDER BY revenue DESC;
        """

        query_snow_1 = """
            SELECT cat.category_name, d.year, d.quarter, SUM(f.total_amount) AS revenue
            FROM snow_fact_sales f
            JOIN snow_dim_product p ON f.product_id = p.product_id
            JOIN snow_dim_subcategory sub ON p.subcategory_id = sub.subcategory_id
            JOIN snow_dim_category cat ON sub.category_id = cat.category_id
            JOIN snow_dim_date d ON f.date_id = d.date_id
            GROUP BY cat.category_name, d.year, d.quarter
            ORDER BY revenue DESC;
        """

        print("\n--- Запит 1: Дохід за категоріями та кварталами ---")
        t0 = time.time()
        cur.execute(query_star_1)
        _ = cur.fetchall()
        t_star_1 = time.time() - t0
        print(f"«Зірка»     (2 JOIN) : {t_star_1:.4f} с")

        t0 = time.time()
        cur.execute(query_snow_1)
        _ = cur.fetchall()
        t_snow_1 = time.time() - t0
        print(f"«Сніжинка»  (4 JOIN) : {t_snow_1:.4f} с")
        if t_snow_1 > t_star_1:
            diff = ((t_snow_1 - t_star_1) / t_snow_1) * 100
            print(f"Результат: «Зірка» швидша на {diff:.1f}%")

        # Запит 2: Глибокий географічний та продуктовий зріз
        query_star_2 = """
            SELECT c.country, p.category_name, SUM(f.quantity) AS total_qty, SUM(f.total_amount) AS revenue
            FROM star_fact_sales f
            JOIN star_dim_customer c ON f.customer_id = c.customer_id
            JOIN star_dim_product p ON f.product_id = p.product_id
            GROUP BY c.country, p.category_name
            ORDER BY revenue DESC;
        """

        query_snow_2 = """
            SELECT ctry.country_name, cat.category_name, SUM(f.quantity) AS total_qty, SUM(f.total_amount) AS revenue
            FROM snow_fact_sales f
            JOIN snow_dim_customer c ON f.customer_id = c.customer_id
            JOIN snow_dim_city ct ON c.city_id = ct.city_id
            JOIN snow_dim_country ctry ON ct.country_id = ctry.country_id
            JOIN snow_dim_product p ON f.product_id = p.product_id
            JOIN snow_dim_subcategory sub ON p.subcategory_id = sub.subcategory_id
            JOIN snow_dim_category cat ON sub.category_id = cat.category_id
            GROUP BY ctry.country_name, cat.category_name
            ORDER BY revenue DESC;
        """

        print("\n--- Запит 2: Виручка та обсяг продажів за країнами та категоріями ---")
        t0 = time.time()
        cur.execute(query_star_2)
        _ = cur.fetchall()
        t_star_2 = time.time() - t0
        print(f"«Зірка»     (2 JOIN) : {t_star_2:.4f} с")

        t0 = time.time()
        cur.execute(query_snow_2)
        _ = cur.fetchall()
        t_snow_2 = time.time() - t0
        print(f"«Сніжинка»  (6 JOIN) : {t_snow_2:.4f} с")
        if t_snow_2 > t_star_2:
            diff = ((t_snow_2 - t_star_2) / t_snow_2) * 100
            print(f"Результат: «Зірка» швидша на {diff:.1f}%")
        print("=" * 65 + "\n")


def main():
    try:
        conn = get_connection()
        print("Підключено до PostgreSQL.")

        init_schemas(conn)
        seed_data(conn, n_sales=100_000)
        run_benchmark(conn)

        conn.close()
        print("Лабораторну роботу №2 успішно завершено.")
    except Exception as e:
        print(f"Помилка: {e}")


if __name__ == "__main__":
    main()