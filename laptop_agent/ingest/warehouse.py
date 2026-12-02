import logging
import re
from collections import Counter
from datetime import date

import pandas as pd

from laptop_agent.config import DATA_DIR
from laptop_agent.db import connect

log = logging.getLogger(__name__)

WAREHOUSE_FILE = DATA_DIR / "laptops_warehouse.xlsx"

RAM_RANGE = (4,64)
STORAGE_RANGE = (64,8192)
MAX_WARRANTY_MONTHS = 60
MAX_DELIVERY_DAYS = 60
PREMIUM_MIN_PRICE = 5000000
PREMIUM_MODEL_PATTERN = re.compile(r'rog|strix|scar|macbook pro|razer|legion|alienware|omen|predator',re.IGNORECASE)
KNOWN_BRANDS = ['HP','Lenovo','Asus',"Apple",'Acer','Dell','MSI','Gigabyte','Razer','Samsung']
CYRILLIC_TO_LATIN = str.maketrans("АВЕНКМОРСТХаеорсх", "ABEHKMOPCTXaeopcx")

def clean_text_value(value) -> str | None:
    if pd.isna(value):
        return None
    value = str(value).strip()
    return value or None

def parse_spec_value(value) -> tuple[float | None, bool]:
    if pd.isna(value):
        return None, False
    text = str(value).strip().lower()
    is_min = text.startwith('min')
    return float(text.removeprefix('min').strip()), is_min

def null_if_out_of_range(value: float | None, is_min: bool, bounds: tuple, flag: str, flags: list) -> tuple[float | None, bool]:
    low, high = bounds
    if value is not None and not low <= value <= high:
        flags.append(flag)
        return None, False
    return value, is_min

def normalize_operating_system(value) -> str | None:
    text = clean_text(value)
    if text is None:
        return None
    key = text.lower().replace(' ','')
    for version in ('11','10'):
        if f"windows{version}" in key:
            edition = " Pro" if "pro" in key else " Home" if "home" in key else ""
            return f"Windows {version}{edition}"
    if "mac" in key:
        return "macOS"
    if "ubuntu" in key or "linux" in key:
        return "Linux"
    if "dos" in key or "безос" in key:
        return "No OS"
    return text

def infer_brand_from_model(model:str) -> str | None:
    text = model.translate(CYRILLIC_TO_LATIN).lower()
    for brand in KNOWN_BRANDS:
        name = brand.lower()
        pattern = rf"\b{name}\b" if len(name) <= 3 else name
        if re.search(pattern, text):
            return brand
    return None





