import os
import time
import random
import pandas as pd
from faker import Faker

fake = Faker("uk_UA")

CSV_FILE = "transactions.csv"
PARQUET_SNAPPY = "transactions_snappy.parquet"
PARQUET_GZIP = "transactions_gzip.parquet"
PARQUET_NONE = "transactions_none.parquet"

NUM_ROWS = 300_000


def generate_csv_data(filepath, n_rows):
    """Генерація синтетичного набору фінансових транзакцій у CSV."""
    print(f"Генерація {n_rows:,} записів у {filepath}...")
    categories = ["Продукти", "Комунальні", "Освіта", "Транспорт", "Розваги", "Одяг"]
    currencies = ["UAH", "USD", "EUR"]
    
    start_time = time.time()
    data = {
        "transaction_id": range(1, n_rows + 1),
        "user_id": [random.randint(1000, 9999) for _ in range(n_rows)],
        "category": [random.choice(categories) for _ in range(n_rows)],
        "amount": [round(random.uniform(10.0, 5000.0), 2) for _ in range(n_rows)],
        "currency": [random.choice(currencies) for _ in range(n_rows)],
        "is_fraud": [random.random() < 0.02 for _ in range(n_rows)],
        "timestamp": [fake.date_time_between(start_date="-1y", end_date="now") for _ in range(n_rows)]
    }
    df = pd.DataFrame(data)
    df.to_csv(filepath, index=False)
    print(f"✓ CSV згенеровано за {time.time() - start_time:.2f} с.\n")


def convert_formats():
    """Конвертація CSV у Parquet з різними алгоритмами стиснення."""
    print("Конвертація CSV -> Parquet...")
    df = pd.read_csv(CSV_FILE)

    # 1. Parquet зі стисненням Snappy (баланс між швидкістю та стисненням за замовчуванням)
    t0 = time.time()
    df.to_parquet(PARQUET_SNAPPY, engine="pyarrow", compression="snappy", index=False)
    print(f"✓ Parquet (Snappy) записано за {time.time() - t0:.2f} с.")

    # 2. Parquet зі стисненням GZIP (вищий коефіцієнт стиснення)
    t0 = time.time()
    df.to_parquet(PARQUET_GZIP, engine="pyarrow", compression="gzip", index=False)
    print(f"✓ Parquet (Gzip) записано за {time.time() - t0:.2f} с.")

    # 3. Parquet без стиснення
    t0 = time.time()
    df.to_parquet(PARQUET_NONE, engine="pyarrow", compression=None, index=False)
    print(f"✓ Parquet (None) записано за {time.time() - t0:.2f} с.\n")


def compare_file_sizes():
    """Порівняння обсягу пам'яті на диску."""
    files = {
        "CSV (без стиснення)": CSV_FILE,
        "Parquet (без стиснення)": PARQUET_NONE,
        "Parquet (Snappy)": PARQUET_SNAPPY,
        "Parquet (Gzip)": PARQUET_GZIP
    }

    print("=" * 50)
    print(f"{'Формат файлу':<25} | {'Розмір (МБ)':<10} | {'Коефіцієнт':<10}")
    print("-" * 50)

    base_size = os.path.getsize(CSV_FILE)
    for name, path in files.items():
        size_bytes = os.path.getsize(path)
        size_mb = size_bytes / (1024 * 1024)
        ratio = (size_bytes / base_size) * 100
        print(f"{name:<25} | {size_mb:>8.2f} МБ | {ratio:>8.1f}%")
    print("=" * 50 + "\n")


def benchmark_queries():
    """Порівняння продуктивності аналітичних операцій."""
    print("Тестування продуктивності запитів:")

    # Запит 1: Читання окремого стовпця та обчислення середнього чека (Агрегація)
    print("\nЗапит 1: Розрахунок середньої суми транзакції (стовпець 'amount')")
    
    t0 = time.time()
    csv_mean = pd.read_csv(CSV_FILE, usecols=["amount"])["amount"].mean()
    t_csv = time.time() - t0
    print(f"CSV     : {t_csv:.4f} с (Результат: {csv_mean:.2f})")

    t0 = time.time()
    pq_mean = pd.read_parquet(PARQUET_SNAPPY, columns=["amount"])["amount"].mean()
    t_pq = time.time() - t0
    print(f"Parquet : {t_pq:.4f} с (Результат: {pq_mean:.2f})")
    print(f"Прискорення: у {t_csv / t_pq:.1f} разів")

    # Запит 2: Фільтрація за категорією та групування (Group By)
    print("\nЗапит 2: Сумарні витрати за валютами у категорії 'Освіта'")
    
    t0 = time.time()
    df_csv = pd.read_csv(CSV_FILE)
    res_csv = df_csv[df_csv["category"] == "Освіта"].groupby("currency")["amount"].sum()
    t_csv_query = time.time() - t0
    print(f"CSV     : {t_csv_query:.4f} с")

    t0 = time.time()
    # Parquet дозволяє зчитати лише необхідні для фільтрації стовпці
    df_pq = pd.read_parquet(PARQUET_SNAPPY, columns=["category", "currency", "amount"])
    res_pq = df_pq[df_pq["category"] == "Освіта"].groupby("currency")["amount"].sum()
    t_pq_query = time.time() - t0
    print(f"Parquet : {t_pq_query:.4f} с")
    print(f"Прискорення: у {t_csv_query / t_pq_query:.1f} разів")


def main():
    if not os.path.exists(CSV_FILE):
        generate_csv_data(CSV_FILE, NUM_ROWS)
    else:
        print(f"Файл {CSV_FILE} уже існує, пропускаємо генерацію.")

    convert_formats()
    compare_file_sizes()
    benchmark_queries()


if __name__ == "__main__":
    main()