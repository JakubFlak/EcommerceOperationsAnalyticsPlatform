"""Validated configuration for the synthetic source-data generator."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator


ALLOWED_VAT_RATES = {Decimal("23.00"), Decimal("8.00"), Decimal("5.00"), Decimal("0.00")}
PRODUCT_CATEGORIES = {
    "Ovens & Equipment": (
        "Home Ovens",
        "Professional Ovens",
        "Dough Mixers",
        "Kitchen Equipment",
    ),
    "Flour & Dough": ("Flour", "Yeast", "Semolina", "Dough Ingredients"),
    "Cheese & Dairy": ("Mozzarella", "Fior di Latte", "Other Cheese"),
    "Sauces & Toppings": (
        "Tomatoes",
        "Salami & Meat",
        "Olives",
        "Oils & Sauces",
        "Spices",
    ),
    "Pizza Accessories": ("Pizza Peels", "Cutters & Scrapers", "Baking Stones & Trays"),
    "Pizzeria Supplies": ("Dough Boxes", "Food Containers", "Packaging"),
}
PRODUCT_SUBCATEGORIES = frozenset(
    subcategory
    for subcategories in PRODUCT_CATEGORIES.values()
    for subcategory in subcategories
)
ANOMALY_NAMES = {
    "failed_payment_attempts",
    "delayed_shipments",
    "late_arriving_updates",
    "duplicate_events",
    "partial_returns",
    "reservation_inconsistencies",
}


class AnomalyConfig(BaseModel):
    """Explicitly opted-in anomaly categories and their caller-supplied rates."""

    model_config = ConfigDict(extra="forbid")

    enabled: set[str] = Field(default_factory=set)
    rates: dict[str, Decimal] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_anomalies(self) -> "AnomalyConfig":
        unknown = self.enabled.difference(ANOMALY_NAMES)
        if unknown:
            raise ValueError(f"Unknown anomaly categories: {', '.join(sorted(unknown))}")
        if set(self.rates) != self.enabled:
            raise ValueError("Provide exactly one explicit rate for each enabled anomaly")
        for name, rate in self.rates.items():
            if not rate.is_finite() or rate <= 0 or rate > 1:
                raise ValueError(f"Anomaly rate for {name} must be greater than 0 and at most 1")
        return self


class GeneratorConfig(BaseModel):
    """Public generation settings, including explicit synthetic product VAT assumptions."""

    model_config = ConfigDict(extra="forbid")

    start_date: date
    end_date: date
    customer_count: int = Field(default=10_000, ge=0)
    product_count: int = Field(default=1_000, gt=0)
    warehouse_count: int = Field(default=3, gt=0)
    order_count: int = Field(default=50_000, ge=0)
    order_item_count: int = Field(default=100_000, ge=0)
    incremental_orders_per_day: Decimal | None = Field(default=None, ge=0)
    incremental_customers_per_day: Decimal | None = Field(default=None, ge=0)
    seed: int = 42
    product_subcategory_to_vat_rate: dict[str, Decimal] = Field(default_factory=dict)
    shipping_vat_rate: Decimal = Decimal("23.00")
    guest_order_rate: Decimal = Field(default=Decimal("0.05"), ge=0, le=1)
    assortment_share: Decimal = Field(default=Decimal("0.60"), gt=0, le=1)
    opening_stock_quantity: int = Field(default=60, gt=0)
    replenishment_interval_days: int = Field(default=7, gt=0)
    replenishment_share: Decimal = Field(default=Decimal("0.10"), gt=0, le=1)
    replenishment_quantity: int = Field(default=20, gt=0)
    output_dir: Path = Path("data/synthetic")
    anomalies: AnomalyConfig = Field(default_factory=AnomalyConfig)

    @model_validator(mode="after")
    def validate_configuration(self) -> "GeneratorConfig":
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        if self.order_item_count < self.order_count:
            raise ValueError("order_item_count must provide at least one item per order")
        if self.order_count == 0 and self.order_item_count != 0:
            raise ValueError("order_item_count must be zero when order_count is zero")
        if self.order_count == 0 and self.incremental_orders_per_day not in {None, Decimal(0)}:
            raise ValueError("incremental_orders_per_day requires a non-zero historical order_count")
        unknown_subcategories = set(self.product_subcategory_to_vat_rate).difference(
            PRODUCT_SUBCATEGORIES
        )
        if unknown_subcategories:
            raise ValueError(
                "Unknown product subcategories: "
                f"{', '.join(sorted(unknown_subcategories))}"
            )
        for subcategory, rate in self.product_subcategory_to_vat_rate.items():
            if rate not in ALLOWED_VAT_RATES:
                raise ValueError(
                    f"VAT rate for {subcategory!r} must be one of "
                    "23.00, 8.00, 5.00, or 0.00"
                )
        if self.shipping_vat_rate not in ALLOWED_VAT_RATES:
            raise ValueError("shipping_vat_rate must be one of the approved VAT rates")
        return self

    def validate_for_generation(self) -> None:
        """Require a user-supplied mapping before any catalogue is generated."""
        if set(self.product_subcategory_to_vat_rate) != PRODUCT_SUBCATEGORIES:
            missing = PRODUCT_SUBCATEGORIES.difference(
                self.product_subcategory_to_vat_rate
            )
            extra = set(self.product_subcategory_to_vat_rate).difference(
                PRODUCT_SUBCATEGORIES
            )
            details = []
            if missing:
                details.append(f"missing: {', '.join(sorted(missing))}")
            if extra:
                details.append(f"unknown: {', '.join(sorted(extra))}")
            raise ValueError(
                "Configure product_subcategory_to_vat_rate with one explicit VAT rate "
                "for every supported product subcategory before generating a catalogue"
                + (f" ({'; '.join(details)})" if details else "")
            )
