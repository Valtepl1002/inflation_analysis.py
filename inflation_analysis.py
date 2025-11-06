import io
import os
import zipfile
import requests
import pandas as pd

# URL який повертає zip з CSV (World Bank API для індикатора)
WB_ZIP_URL = "http://api.worldbank.org/v2/en/indicator/FP.CPI.TOTL.ZG?downloadformat=csv"
ZIP_LOCAL = "worldbank_inflation.zip"
OUTPUT_CSV = "inflation_2010_2019_min_max.csv"

def download_zip(url: str, out_path: str):
    print("Завантажую архів з World Bank...")
    try:
        r = requests.get(url, stream=True, timeout=60)
        r.raise_for_status()
    except requests.RequestException as e:
        raise RuntimeError(f"Помилка при завантаженні з {url}: {e}")
    with open(out_path, "wb") as f:
        for chunk in r.iter_content(chunk_size=8192):
            if chunk:
                f.write(chunk)
    print(f"Архів збережено як: {out_path}")

def find_api_csv_filename(zip_path: str):
    """Повертає ім'я файлу в zip, яке починається з 'API_FP.CPI.TOTL.ZG'."""
    with zipfile.ZipFile(zip_path, "r") as zf:
        for name in zf.namelist():
            # шукаємо файл з даними, зазвичай починається з API_FP.CPI.TOTL.ZG
            if os.path.basename(name).startswith("API_FP.CPI.TOTL.ZG"):
                return name
    return None

def read_worldbank_csv_from_zip(zip_path: str, csv_internal_name: str):
    """Читає CSV з zip і повертає DataFrame. Використовує автоматичний пошук заголовка."""
    with zipfile.ZipFile(zip_path, "r") as zf:
        with zf.open(csv_internal_name) as csvfile:
            # Спочатку прочитаємо кілька перших рядків, щоб визначити номер заголовка 'Country Name'
            sample = io.TextIOWrapper(csvfile, encoding="utf-8-sig")
            lines = []
            header_row_index = None
            for i in range(20):  # достатньо перевірити перші кілька рядків
                line = sample.readline()
                if not line:
                    break
                lines.append(line)
                if "Country Name" in line:
                    header_row_index = i
                    break
            # повернемося до початку файлу та зчитаємо з pandas, пропускаючи header_row_index рядків
            csvfile.seek(0)
            if header_row_index is None:
                # стандартне попереднє значення для World Bank файлової структури
                skiprows = 4
            else:
                skiprows = header_row_index
            df = pd.read_csv(csvfile, skiprows=skiprows)
    return df

def main():
    # 1) Завантажити zip (зробити це тільки якщо файл ще не існує)
    try:
        if not os.path.exists(ZIP_LOCAL):
            download_zip(WB_ZIP_URL, ZIP_LOCAL)
        else:
            print(f"Файл {ZIP_LOCAL} уже існує — пропускаю завантаження.")
    except Exception as e:
        print("Не вдалося завантажити архів:", e)
        return

    # 2) Знайти ім'я CSV усередині архіву
    csv_name = find_api_csv_filename(ZIP_LOCAL)
    if csv_name is None:
        print("Не знайдено файл API_FP.CPI.TOTL.ZG у завантаженому архіві.")
        return
    print("Знайдено файл у архіві:", csv_name)

    # 3) Спробувати відкрити CSV з обробкою помилок (try-except)
    try:
        df = read_worldbank_csv_from_zip(ZIP_LOCAL, csv_name)
    except Exception as e:
        print("Помилка при відкритті/читанні CSV з архіву:", e)
        return
    
    # 4) Показати інформацію про датафрейм (вивести кілька рядків на екран)
    pd.set_option('display.max_rows', 20)
    pd.set_option('display.width', 120)
    print("\n--- Перші 10 рядків CSV ---")
    print(df.head(10).to_string(index=False))
    print("\n--- Останні 10 рядків CSV ---")
    print(df.tail(10).to_string(index=False))

    # Переконаємося, що колонки років є, і виділимо 2010-2019
    years = [str(y) for y in range(2010, 2020)]
    missing_years = [y for y in years if y not in df.columns]
    if missing_years:
        print(f"\nУ файлі відсутні колонки для років: {missing_years}. Переконайтесь, що це правильний файл.")
        # все одно можна спробувати працювати з наявними роками, але тут повернемось.
        return

    # 5) Для кожного року знайдемо min та max (ігноруємо NaN)
    results = []
    # Зазвичай колонка з назвою країни має ім'я 'Country Name'
    country_col = None
    for candidate in ['Country Name', 'Country', 'country', 'CountryName']:
        if candidate in df.columns:
            country_col = candidate
            break
    if country_col is None:
        print("Не знайдено колонки з назвою країни (очікувані 'Country Name' тощо). Ось доступні колонки:")
        print(df.columns.tolist())
        return

    # Проходимо по роках
    for y in years:
        # витягуємо лише країни (іноді World Bank додає рядки агрегатів; тут ми беремо усе, де є назва країни)
        series = df[[country_col, y]].copy()
        # перетворимо значення на числові (помилки - NaN)
        series[y] = pd.to_numeric(series[y], errors='coerce')
        # відфільтруємо NaN
        series_valid = series.dropna(subset=[y])
        if series_valid.empty:
            # немає даних для цього року
            print(f"Немає даних для року {y}")
            continue
        # знаходимо мінімум та максимум
        idx_min = series_valid[y].idxmin()
        idx_max = series_valid[y].idxmax()
        min_country = df.loc[idx_min, country_col]
        min_value = df.loc[idx_min, y]
        max_country = df.loc[idx_max, country_col]
        max_value = df.loc[idx_max, y]
        results.append({
            "Year": int(y),
            "MinCountry": min_country,
            "MinValue": min_value,
            "MaxCountry": max_country,
            "MaxValue": max_value
        })

    # 6) Записати результати у новий CSV
    if results:
        out_df = pd.DataFrame(results, columns=["Year","MinCountry","MinValue","MaxCountry","MaxValue"])
        try:
            out_df.to_csv(OUTPUT_CSV, index=False, encoding='utf-8-sig')
            print(f"\nРезультати збережено у файл: {OUTPUT_CSV}")
        except Exception as e:
            print("Помилка при записі вихідного CSV:", e)
            return
        print("\n--- Результуюча таблиця ---")
        print(out_df.to_string(index=False))
    else:
        print("Не вдалося отримати жодного результату для вказаних років.")

if __name__ == "__main__":
    main()
