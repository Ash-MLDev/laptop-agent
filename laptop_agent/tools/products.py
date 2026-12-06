from laptop_agent.db import connect

DESCRIPTION_LIMIT = 500
MAX_RESULTS = 10
ALTERNATIVE_PRICE_RANGE = 0.2
SORT_ORDERS = {
    "price_asc": "price_uzs ASC",
    "price_desc": "price_uzs DESC",
}

FLAG_WARNINGS = {
    "ram_unclear": "RAM in the source data was implausible and is hidden; check the description.",
    "storage_unclear": "Storage in the source data was implausible and is hidden; check the description.",
    "warranty_suspicious": "The warranty value looks wrong (probably days, not months); ask the shop to confirm.",
    "long_delivery": "Delivery takes unusually long.",
    "price_suspicious": "The price looks unrealistic for this model; it cannot be booked through the chat.",
    "brand_inferred": "The brand was taken from the model name; the seller listed it as Other.",
}


def format_uzs(amount: int) -> str:
    return f"{amount:,}".replace(",", " ") + " UZS"


def describe_spec(value, is_min: bool, unit: str) -> str:
    if value is None:
        return "not stated"
    number = f"{value:g}"
    if is_min:
        return f"from {number} {unit}"
    return f"{number} {unit}"


def laptop_title(brand: str, model: str) -> str:
    if brand == "Other":
        return f"{model} (brand not specified)"
    if brand.lower() in model.lower():
        return model
    return f"{brand} {model}"


def laptop_card(row: dict, with_description: bool = False) -> dict:
    card = {
        "offer_no": row["offer_no"],
        "title": laptop_title(row["brand"], row["model"]),
        "brand": row["brand"],
        "model": row["model"],
        "cpu": row["cpu"] or "not stated",
        "ram": describe_spec(row["ram_gb"], row["ram_is_min"], "GB"),
        "storage": describe_spec(row["storage_gb"], row["storage_is_min"], "GB"),
        "screen": describe_spec(row["screen_inch"], row["screen_is_min"], "inch"),
        "resolution": row["resolution"] or "not stated",
        "gpu": row["gpu"] or "not stated",
        "os": row["os"] or "not stated",
        "price": format_uzs(row["price_uzs"]),
        "available_qty": max(row["available_qty"], 0),
        "warranty_months": row["warranty_months"],
        "delivery_days": row["delivery_days"],
        "offer_valid_until": row["offer_valid_until"].isoformat(),
        "warnings": [FLAG_WARNINGS[flag] for flag in row["data_flags"] if flag in FLAG_WARNINGS],
    }
    if with_description:
        card["description"] = row["description"][:DESCRIPTION_LIMIT]
    return card


def search_laptops(
    max_price: int | None = None,
    min_price: int | None = None,
    min_ram_gb: float | None = None,
    min_storage_gb: float | None = None,
    min_screen: float | None = None,
    max_screen: float | None = None,
    brand: str | None = None,
    text: str | None = None,
    in_stock_only: bool = True,
    known_specs_only: bool = False,
    sort: str = "price_asc",
    limit: int = 5,
) -> dict:
    conditions = ["NOT 'price_suspicious' = ANY(data_flags)"]
    params = {}

    if max_price is not None:
        conditions.append("price_uzs <= %(max_price)s")
        params["max_price"] = max_price
    if min_price is not None:
        conditions.append("price_uzs >= %(min_price)s")
        params["min_price"] = min_price
    if min_ram_gb is not None:
        conditions.append("ram_gb >= %(min_ram_gb)s")
        params["min_ram_gb"] = min_ram_gb
    if min_storage_gb is not None:
        conditions.append("storage_gb >= %(min_storage_gb)s")
        params["min_storage_gb"] = min_storage_gb
    if min_screen is not None:
        conditions.append("screen_inch >= %(min_screen)s")
        params["min_screen"] = min_screen
    if max_screen is not None:
        conditions.append("screen_inch <= %(max_screen)s")
        params["max_screen"] = max_screen
    if brand:
        conditions.append("lower(brand) = lower(%(brand)s)")
        params["brand"] = brand
    if text:
        conditions.append("search_text @@ plainto_tsquery('simple', %(text)s)")
        params["text"] = text
    if in_stock_only:
        # the same Tashkent date booking.offer_expired uses, so search never offers what booking refuses
        conditions.append("available_qty > 0 AND offer_valid_until >= (now() AT TIME ZONE 'Asia/Tashkent')::date")
    if known_specs_only:
        conditions.append("brand <> 'Other' AND cpu IS NOT NULL")

    params["limit"] = max(1, min(limit, MAX_RESULTS))
    sql = (
        "SELECT * FROM laptops_available WHERE "
        + " AND ".join(conditions)
        + f" ORDER BY {SORT_ORDERS.get(sort, SORT_ORDERS['price_asc'])} LIMIT %(limit)s"
    )

    with connect() as conn:
        rows = conn.execute(sql, params).fetchall()
    result = {"count": len(rows), "results": [laptop_card(row) for row in rows]}
    # the budget in UZS form, so an answer that repeats it passes the fact check
    if max_price is not None:
        result["max_price"] = format_uzs(max_price)
    if min_price is not None:
        result["min_price"] = format_uzs(min_price)
    return result


def recommend_laptops(
    max_price: int,
    min_ram_gb: float | None = None,
    min_screen: float | None = None,
    max_screen: float | None = None,
    limit: int = 3,
) -> dict:
    return search_laptops(
        max_price=max_price,
        min_ram_gb=min_ram_gb,
        min_screen=min_screen,
        max_screen=max_screen,
        known_specs_only=True,
        sort="price_desc",
        limit=limit,
    )


def get_laptop(offer_no: str) -> dict:
    offer_no = offer_no.strip().upper()
    with connect() as conn:
        row = conn.execute("SELECT * FROM laptops_available WHERE offer_no = %s", (offer_no,)).fetchone()
    if row is None:
        return {
            "found": False,
            "offer_no": offer_no,
            "message": "No laptop with this offer number in the database.",
        }
    card = {"found": True, **laptop_card(row, with_description=True)}
    if card["available_qty"] == 0:
        card["alternatives"] = find_alternatives(row)
    return card


def find_alternatives(row: dict) -> list[dict]:
    price = row["price_uzs"]
    filters = {
        "min_price": int(price * (1 - ALTERNATIVE_PRICE_RANGE)),
        "max_price": int(price * (1 + ALTERNATIVE_PRICE_RANGE)),
        "min_ram_gb": row["ram_gb"],
        "known_specs_only": True,
        "limit": 3,
    }
    same_brand = search_laptops(brand=row["brand"], **filters)["results"]
    any_brand = search_laptops(**filters)["results"]
    chosen_offers = {laptop["offer_no"] for laptop in same_brand}
    others = [laptop for laptop in any_brand if laptop["offer_no"] not in chosen_offers]
    return (same_brand + others)[:3]


def compare_laptops(offer_nos: list[str]) -> dict:
    return {"laptops": [get_laptop(offer_no) for offer_no in offer_nos[:3]]}


def get_policies() -> dict:
    with connect() as conn:
        rows = conn.execute("SELECT policy_id, topic, rule FROM policies ORDER BY policy_id").fetchall()
    return {"policies": rows}
