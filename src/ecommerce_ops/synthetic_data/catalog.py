"""Customer, product, warehouse, and assortment generation."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, Callable

from faker import Faker


WAREHOUSE_CITIES = ("Warszawa", "Kraków", "Gdańsk", "Wrocław", "Poznań")


def _money(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.01')):.2f}"


def generate_catalog(
    config: Any,
    allocate: Callable[[str], int],
    utc_timestamp: Callable[[datetime], str],
    rng_for: Callable[..., Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, list[int]]]:
    fake = Faker("pl_PL")
    fake.seed_instance(config.seed)
    created_at = utc_timestamp(datetime.combine(config.start_date, time.min))
    warehouses: list[dict[str, Any]] = []
    for index in range(config.warehouse_count):
        warehouse_id = allocate("warehouses")
        warehouses.append(
            {
                "warehouse_id": warehouse_id,
                "warehouse_name": f"Warehouse {warehouse_id:03d}",
                "city": WAREHOUSE_CITIES[index % len(WAREHOUSE_CITIES)],
                "is_active": True,
                "created_at": created_at,
            }
        )

    products: list[dict[str, Any]] = []
    categories = config.product_categories
    for index in range(config.product_count):
        product_id = allocate("products")
        rng = rng_for("product", product_id)
        category = categories[index % len(categories)]
        price = Decimal(rng.randint(500, 100_000)) / Decimal(100)
        products.append(
            {
                "product_id": product_id,
                "sku": f"SKU-{product_id:08d}",
                "product_name": f"{fake.word().title()} {product_id}",
                "category": category,
                "brand": fake.company() if index % 3 else None,
                "unit_price_net": _money(price),
                "vat_rate": _money(config.category_to_vat_rate[category]),
                "is_active": True,
                "created_at": created_at,
                "updated_at": created_at,
            }
        )

    assortments: dict[str, list[int]] = {}
    assortment_size = max(1, int(Decimal(config.product_count) * config.assortment_share))
    for warehouse in warehouses:
        assortment_rng = rng_for("assortment", warehouse["warehouse_id"])
        assortments[str(warehouse["warehouse_id"])] = sorted(
            assortment_rng.sample(
                [product["product_id"] for product in products],
                min(assortment_size, len(products)),
            )
        )
    return warehouses, products, assortments


def generate_customer(
    customer_id: int,
    created_at: str,
    seed: int,
) -> dict[str, Any]:
    fake = Faker("pl_PL")
    fake.seed_instance(seed + customer_id * 7919)
    business = customer_id % 5 == 0
    customer_type = "business" if business else "individual"
    return {
        "customer_id": customer_id,
        "first_name": fake.first_name(),
        "last_name": fake.last_name(),
        "email": f"customer{customer_id}@example.test",
        "phone": fake.phone_number()[:30] if customer_id % 4 else None,
        "city": fake.city(),
        "postal_code": fake.postcode()[:10],
        "customer_type": customer_type,
        "company_name": fake.company() if business else None,
        "tax_id": fake.nip() if business else None,
        "created_at": created_at,
        "updated_at": created_at,
    }
