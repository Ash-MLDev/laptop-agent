import logging
import re
from collections import Counter

import pandas as pd

from laptop_agent.config import DATA_DIR
from laptop_agent.db import connect

log = logging.getLogger(__name__)

WAREHOUSE_FILE = DATA_DIR / "laptops_warehouse.xlsx"

RAM_MIN_GB, RAM_MAX_GB = 4, 64
STORAGE_MIN_GB, STORAGE_MAX_GB = 64, 8192
MAX_WARRANTY_MONTHS = 60
MAX_DELIVERY_DAYS = 60
PREMIUM_MIN_PRICE = 5_000_000
PREMIUM_WORDS = ["rog", "strix", "scar", "macbook pro", "razer", "legion", "alienware", "omen", "predator"]
SHORT_BRANDS = ["HP", "MSI"]
LONG_BRANDS = ["Lenovo", "Asus", "Apple", "Acer", "Dell", "Gigabyte", "Razer", "Samsung"]
CYRILLIC_TO_LATIN = str.maketrans("АВЕНКМОРСТХаеорсх", "ABEHKMOPCTXaeopcx")

LAPTOP_UPSERT = """
    INSERT INTO laptops (
        offer_no, brand, model, cpu, ram_gb, ram_is_min, storage_gb, storage_is_min,
        screen_inch, screen_is_min, resolution, gpu, os, country, price_uzs, stock_qty,
        warranty_months, delivery_days, offer_valid_until, description, source_url, data_flags
    ) VALUES (
        %(offer_no)s, %(brand)s, %(model)s, %(cpu)s, %(ram_gb)s, %(ram_is_min)s, %(storage_gb)s,
        %(storage_is_min)s, %(screen_inch)s, %(screen_is_min)s, %(resolution)s, %(gpu)s, %(os)s,
        %(country)s, %(price_uzs)s, %(stock_qty)s, %(warranty_months)s, %(delivery_days)s,
        %(offer_valid_until)s, %(description)s, %(source_url)s, %(data_flags)s
    )
    ON CONFLICT (offer_no) DO UPDATE SET
        brand = EXCLUDED.brand, model = EXCLUDED.model, cpu = EXCLUDED.cpu,
        ram_gb = EXCLUDED.ram_gb, ram_is_min = EXCLUDED.ram_is_min,
        storage_gb = EXCLUDED.storage_gb, storage_is_min = EXCLUDED.storage_is_min,
        screen_inch = EXCLUDED.screen_inch, screen_is_min = EXCLUDED.screen_is_min,
        resolution = EXCLUDED.resolution, gpu = EXCLUDED.gpu, os = EXCLUDED.os,
        country = EXCLUDED.country, price_uzs = EXCLUDED.price_uzs, stock_qty = EXCLUDED.stock_qty,
        warranty_months = EXCLUDED.warranty_months, delivery_days = EXCLUDED.delivery_days,
        offer_valid_until = EXCLUDED.offer_valid_until, description = EXCLUDED.description,
        source_url = EXCLUDED.source_url, data_flags = EXCLUDED.data_flags
"""

POLICY_UPSERT = """
    INSERT INTO policies (policy_id, topic, rule) VALUES (%(policy_id)s, %(topic)s, %(rule)s)
    ON CONFLICT (policy_id) DO UPDATE SET topic = EXCLUDED.topic, rule = EXCLUDED.rule
"""


def clean_text_value(value) -> str | None:
    if pd.isna(value):
        return None
    text = str(value).strip()
    if text == "":
        return None
    return text


def parse_spec_value(value) -> tuple[float | None, bool]:
    if pd.isna(value):
        return None, False
    text = str(value).strip().lower()
    is_min = text.startswith("min")
    number = float(text.removeprefix("min").strip())
    return number, is_min


def normalize_operating_system(value) -> str | None:
    text = clean_text_value(value)
    if text is None:
        return None
    key = text.lower().replace(" ", "")
    if "windows11" in key or "windows10" in key:
        version = "11" if "windows11" in key else "10"
        if "pro" in key:
            return f"Windows {version} Pro"
        if "home" in key:
            return f"Windows {version} Home"
        return f"Windows {version}"
    if "mac" in key:
        return "macOS"
    if "ubuntu" in key or "linux" in key:
        return "Linux"
    if "dos" in key or "безос" in key:
        return "No OS"
    return text


def infer_brand_from_model(model: str) -> str | None:
    text = model.translate(CYRILLIC_TO_LATIN).lower()
    for brand in SHORT_BRANDS:
        if re.search(rf"\b{brand.lower()}\b", text):
            return brand
    for brand in LONG_BRANDS:
        if brand.lower() in text:
            return brand
    return None


def is_premium_model(model: str, description: str) -> bool:
    text = f"{model} {description}".lower()
    return any(word in text for word in PREMIUM_WORDS)


def clean_laptop_row(row: dict) -> dict:
    flags = []

    brand = row["brand"]
    if brand == "Other":
        inferred_brand = infer_brand_from_model(row["model"])
        if inferred_brand:
            brand = inferred_brand
            flags.append("brand_inferred")

    ram_gb, ram_is_min = parse_spec_value(row["ram_gb"])
    if ram_gb is not None and not RAM_MIN_GB <= ram_gb <= RAM_MAX_GB:
        ram_gb, ram_is_min = None, False
        flags.append("ram_unclear")

    storage_gb, storage_is_min = parse_spec_value(row["storage_gb"])
    if storage_gb is not None and not STORAGE_MIN_GB <= storage_gb <= STORAGE_MAX_GB:
        storage_gb, storage_is_min = None, False
        flags.append("storage_unclear")

    screen_inch, screen_is_min = parse_spec_value(row["screen_inch"])

    price_uzs = int(row["price_uzs"])
    warranty_months = int(row["warranty_months"])
    delivery_days = int(row["delivery_days"])

    if warranty_months > MAX_WARRANTY_MONTHS:
        flags.append("warranty_suspicious")
    if delivery_days > MAX_DELIVERY_DAYS:
        flags.append("long_delivery")
    if price_uzs < PREMIUM_MIN_PRICE and is_premium_model(row["model"], row["description"]):
        flags.append("price_suspicious")

    return {
        "offer_no": row["offer_no"].strip(),
        "brand": brand,
        "model": row["model"].strip(),
        "cpu": clean_text_value(row["cpu"]),
        "ram_gb": ram_gb,
        "ram_is_min": ram_is_min,
        "storage_gb": storage_gb,
        "storage_is_min": storage_is_min,
        "screen_inch": screen_inch,
        "screen_is_min": screen_is_min,
        "resolution": clean_text_value(row["resolution"]),
        "gpu": clean_text_value(row["gpu"]),
        "os": normalize_operating_system(row["os"]),
        "country": clean_text_value(row["country"]),
        "price_uzs": price_uzs,
        "stock_qty": int(row["stock_qty"]),
        "warranty_months": warranty_months,
        "delivery_days": delivery_days,
        "offer_valid_until": pd.to_datetime(row["offer_valid_until"]).date(),
        "description": clean_text_value(row["description"]) or "",
        "source_url": clean_text_value(row["source_url"]),
        "data_flags": flags,
    }


def read_laptops() -> list[dict]:
    sheet = pd.read_excel(WAREHOUSE_FILE, sheet_name="Laptops")
    return [clean_laptop_row(row) for row in sheet.to_dict("records")]


def read_policies() -> list[dict]:
    sheet = pd.read_excel(WAREHOUSE_FILE, sheet_name="Shop_Policies")
    return sheet.to_dict("records")


def import_warehouse() -> None:
    # shortcut: the upsert resets stock_qty to the Excel value and undoes completed sales; add a stock movements table if stock gets a second source
    laptops = read_laptops()
    policies = read_policies()

    with connect() as conn, conn.cursor() as cursor:
        cursor.executemany(LAPTOP_UPSERT, laptops)
        cursor.executemany(POLICY_UPSERT, policies)

    in_stock = sum(1 for laptop in laptops if laptop["stock_qty"] > 0)
    flag_counts = Counter()
    for laptop in laptops:
        flag_counts.update(laptop["data_flags"])

    log.info("laptops: %d, in stock: %d", len(laptops), in_stock)
    log.info("flags: %s", dict(flag_counts))
    log.info("policies: %d", len(policies))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    import_warehouse()
