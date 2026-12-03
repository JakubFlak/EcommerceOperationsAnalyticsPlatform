"""Customer, product, warehouse, and assortment generation."""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime, time
from decimal import Decimal
from itertools import product
from typing import Any, Callable

from faker import Faker

from .config import PRODUCT_CATEGORIES


WAREHOUSE_CITIES = ("Warszawa", "Kraków", "Gdańsk", "Wrocław", "Poznań")

_CATEGORY_SHARES = {
    "Ovens & Equipment": Decimal("0.10"),
    "Flour & Dough": Decimal("0.24"),
    "Cheese & Dairy": Decimal("0.12"),
    "Sauces & Toppings": Decimal("0.22"),
    "Pizza Accessories": Decimal("0.16"),
    "Pizzeria Supplies": Decimal("0.16"),
}


@dataclass(frozen=True)
class _ProductTemplate:
    subcategory: str
    names: tuple[str, ...]
    brands: tuple[str, ...]
    variants: tuple[tuple[str, int, int], ...]


def _template(
    subcategory: str,
    names: tuple[str, ...],
    brands: tuple[str, ...],
    variants: tuple[tuple[str, int, int], ...],
) -> _ProductTemplate:
    return _ProductTemplate(subcategory, names, brands, variants)


_PRODUCT_TEMPLATES = (
    _template(
        "Home Ovens",
        (
            "Piec elektryczny do pizzy",
            "Piec gazowy do pizzy",
            "Piec do pizzy z kamieniem szamotowym",
            "Piec do pizzy z płytą kordierytową",
            "Piec do pizzy z regulacją temperatury",
            "Piec do pizzy z funkcją grilla",
            "Piec do pizzy na blat kuchenny",
            "Piec do pizzy do zabudowy",
            "Piec do pizzy z podwójną grzałką",
            "Piec do pizzy z elektronicznym sterowaniem",
        ),
        ("Forno Viva", "Pizzanova", "Casa di Pizza"),
        (
            ("komora 32 cm", 250000, 450000),
            ("komora 40 cm", 350000, 600000),
            ("komora 45 cm", 450000, 800000),
        ),
    ),
    _template(
        "Professional Ovens",
        (
            "Piec elektryczny gastronomiczny",
            "Piec gazowy gastronomiczny",
            "Piec opalany drewnem",
            "Piec tunelowy do pizzy",
            "Piec obrotowy do pizzy",
            "Piec kopułowy do pizzerii",
            "Piec modułowy do pizzy",
            "Piec konwekcyjny do pizzy",
            "Piec gastronomiczny z kamieniem",
            "Piec gastronomiczny z cyfrowym sterowaniem",
        ),
        ("Forno Pro", "Pizzanova Pro", "Alba Forni"),
        (
            ("1-komorowy", 1000000, 1800000),
            ("2-komorowy", 1600000, 3000000),
            ("3-komorowy", 2400000, 4500000),
        ),
    ),
    _template(
        "Dough Mixers",
        (
            "Miesiarka spiralna do ciasta",
            "Mikser planetarny",
            "Miesiarka z wyjmowaną dzieżą",
            "Miesiarka z dzieżą stałą",
            "Miesiarka do ciasta na pizzę",
            "Mikser gastronomiczny",
            "Miesiarka z timerem",
            "Miesiarka dwubiegowa",
        ),
        ("Impasta", "Forno Pro", "GastroLinea"),
        (
            ("dzieża 5 kg", 70000, 130000),
            ("dzieża 10 kg", 140000, 280000),
            ("dzieża 20 kg", 300000, 600000),
        ),
    ),
    _template(
        "Kitchen Equipment",
        (
            "Stół roboczy ze stali nierdzewnej",
            "Waga gastronomiczna",
            "Termometr kuchenny",
            "Lampa grzewcza do wydawania",
            "Szafka gastronomiczna",
            "Regał ze stali nierdzewnej",
            "Pojemnik na składniki do pizzy",
            "Deska do przygotowania ciasta",
            "Rękawice piekarnicze",
            "Mata silikonowa do ciasta",
            "Krajalnica gastronomiczna",
            "Chłodziarka podblatowa",
        ),
        ("GastroLinea", "Kuchnia Pro", "StalChef"),
        (
            ("model kompaktowy", 8000, 35000),
            ("model gastronomiczny", 18000, 90000),
            ("model do intensywnej pracy", 45000, 250000),
        ),
    ),
    _template(
        "Flour",
        (
            "Mąka pszenna do pizzy typ 00",
            "Mąka pszenna do pizzy typ 0",
            "Mąka pszenna typ 450",
            "Mąka pszenna typ 550",
            "Mąka pszenna typ 650",
            "Mąka pszenna pełnoziarnista",
            "Mąka z pszenicy durum",
            "Mąka orkiszowa jasna",
            "Mąka orkiszowa pełnoziarnista",
            "Mąka żytnia",
            "Mąka z semoliny",
            "Mąka do długiej fermentacji",
            "Mąka do ciasta neapolitańskiego",
            "Mąka do ciasta rzymskiego",
            "Mąka bez dodatku polepszaczy",
        ),
        ("Molino Verde", "Młyn Mazurski", "Ziarno i Ogień"),
        (
            ("1 kg", 500, 1200),
            ("5 kg", 2200, 5000),
            ("10 kg", 4000, 9000),
            ("25 kg", 9000, 19000),
        ),
    ),
    _template(
        "Yeast",
        (
            "Drożdże świeże piekarskie",
            "Drożdże instant",
            "Drożdże suszone aktywne",
            "Drożdże do długiej fermentacji",
            "Drożdże piekarskie do pizzy",
            "Drożdże instant do ciasta",
            "Drożdże świeże gastronomiczne",
            "Drożdże suszone do wypieków",
        ),
        ("Piekarz Polski", "Molino Verde", "Ziarno i Ogień"),
        (
            ("100 g", 200, 800),
            ("500 g", 600, 2000),
            ("1 kg", 1200, 3600),
            ("5 kg", 5000, 14000),
        ),
    ),
    _template(
        "Semolina",
        (
            "Semolina z pszenicy durum",
            "Semolina drobno mielona",
            "Semolina gruboziarnista",
            "Semolina do podsypywania",
            "Semolina do makaronu",
            "Semolina do ciasta na pizzę",
            "Semolina pełnoziarnista",
            "Kasza manna z durum",
        ),
        ("Molino Verde", "Młyn Mazurski", "Terra di Grano"),
        (
            ("500 g", 500, 1200),
            ("1 kg", 800, 2000),
            ("5 kg", 3000, 8000),
            ("25 kg", 11000, 30000),
        ),
    ),
    _template(
        "Dough Ingredients",
        (
            "Oliwa extra virgin do ciasta",
            "Oliwa z oliwek do wypieków",
            "Sól morska drobna",
            "Sól morska gruboziarnista",
            "Sól do ciasta na pizzę",
            "Miód do ciasta drożdżowego",
            "Słód jęczmienny do ciasta",
            "Gluten pszenny",
            "Zakwas pszenny suszony",
            "Polepszacz do ciasta",
            "Mieszanka do ciasta na pizzę",
            "Otręby pszenne do podsypywania",
        ),
        ("Ziarno i Ogień", "Molino Verde", "Spiżarnia Piekarza"),
        (
            ("250 g", 300, 1000),
            ("1 kg", 800, 2500),
            ("5 kg", 3500, 12000),
            ("10 kg", 6500, 22000),
        ),
    ),
    _template(
        "Mozzarella",
        (
            "Mozzarella fior di latte",
            "Mozzarella w kostce",
            "Mozzarella tarta",
            "Mozzarella w kulce",
            "Mozzarella blok do pizzy",
            "Mozzarella w zalewie",
            "Mozzarella o obniżonej wilgotności",
            "Mozzarella do pieca opalanego drewnem",
            "Mozzarella do pizzy neapolitańskiej",
            "Mozzarella do pizzy rzymskiej",
            "Mozzarella mini",
            "Mozzarella w plastrach",
            "Mozzarella gastronomiczna",
            "Mozzarella z mleka krowiego",
            "Mozzarella wiórki do zapiekania",
        ),
        ("Latteria Bianca", "Caseificio Stella", "Serowa Dolina"),
        (
            ("250 g", 800, 2200),
            ("1 kg", 2500, 7000),
            ("2,5 kg", 7000, 18000),
        ),
    ),
    _template(
        "Fior di Latte",
        (
            "Fior di latte klasyczne",
            "Fior di latte w kostce",
            "Fior di latte w kulce",
            "Fior di latte gastronomiczne",
            "Fior di latte do pizzy neapolitańskiej",
            "Fior di latte o obniżonej wilgotności",
            "Fior di latte w zalewie",
            "Fior di latte mini",
            "Fior di latte w plastrach",
            "Fior di latte tarta",
            "Fior di latte z mleka krowiego",
            "Fior di latte do pieca",
            "Fior di latte blok",
            "Fior di latte świeże",
            "Fior di latte do gastronomii",
        ),
        ("Latteria Bianca", "Caseificio Stella", "Serowa Dolina"),
        (
            ("250 g", 1000, 2600),
            ("1 kg", 3000, 8000),
            ("2,5 kg", 8000, 20000),
        ),
    ),
    _template(
        "Other Cheese",
        (
            "Ser gorgonzola",
            "Ser ricotta",
            "Ser provolone",
            "Ser pecorino",
            "Ser parmezan dojrzewający",
            "Ser taleggio",
            "Ser scamorza",
            "Ser cheddar",
            "Ser grana padano",
            "Ser mascarpone",
            "Ser kozi dojrzewający",
            "Ser wędzony",
            "Ser pleśniowy do pizzy",
            "Ser twardy do tarcia",
            "Ser mozzarella di bufala",
        ),
        ("Caseificio Stella", "Serowa Dolina", "Latteria Bianca"),
        (
            ("250 g", 1000, 3000),
            ("1 kg", 3500, 10000),
            ("2,5 kg", 9000, 26000),
        ),
    ),
    _template(
        "Tomatoes",
        (
            "Pomidory pelati",
            "Pomidory krojone",
            "Pomidory całe bez skórki",
            "Pomidory San Marzano",
            "Passata pomidorowa",
            "Przecier pomidorowy",
            "Pomidory siekane do pizzy",
            "Pomidory w sosie własnym",
            "Pomidory cherry w puszce",
            "Koncentrat pomidorowy",
        ),
        ("Pomodora", "Terra Rossa", "Ogród Włoski"),
        (
            ("400 g", 200, 800),
            ("2,5 kg", 1000, 3000),
            ("5 kg", 2000, 6000),
        ),
    ),
    _template(
        "Salami & Meat",
        (
            "Salami piccante do pizzy",
            "Salami łagodne w plastrach",
            "Salami spianata",
            "Salami ventricina",
            "Szynka dojrzewająca",
            "Szynka cotto do pizzy",
            "Kiełbasa nduja",
            "Kiełbasa salsiccia",
            "Boczek wędzony do pizzy",
            "Salami w kostce",
        ),
        ("Salumeria Alba", "Casa di Salumi", "Spiżarnia Włoska"),
        (
            ("250 g", 800, 2500),
            ("500 g", 1500, 4500),
            ("1 kg", 2500, 8500),
        ),
    ),
    _template(
        "Olives",
        (
            "Oliwki Kalamata",
            "Oliwki zielone bez pestek",
            "Oliwki czarne bez pestek",
            "Oliwki taggiasca",
            "Oliwki zielone krojone",
            "Oliwki czarne krojone",
            "Oliwki nadziewane papryką",
            "Oliwki z ziołami",
            "Oliwki greckie w zalewie",
            "Oliwki do pizzy gastronomiczne",
        ),
        ("Ogród Włoski", "Terra Rossa", "Delizia Mediterranea"),
        (
            ("200 g", 400, 1400),
            ("1 kg", 2000, 6000),
            ("3 kg", 5000, 15000),
        ),
    ),
    _template(
        "Oils & Sauces",
        (
            "Oliwa extra virgin",
            "Oliwa z oliwek do pizzy",
            "Oliwa aromatyzowana czosnkiem",
            "Oliwa aromatyzowana chili",
            "Olej z pestek winogron",
            "Sos pesto bazyliowe",
            "Sos pesto czerwone",
            "Sos czosnkowy do pizzy",
            "Sos balsamiczny",
            "Sos pikantny do pizzy",
        ),
        ("Delizia Mediterranea", "Terra Rossa", "Ogród Włoski"),
        (
            ("250 ml", 500, 2500),
            ("500 ml", 800, 4500),
            ("1 l", 1500, 10000),
        ),
    ),
    _template(
        "Spices",
        (
            "Oregano suszone",
            "Bazylia suszona",
            "Płatki chili",
            "Czosnek granulowany",
            "Pieprz czarny mielony",
            "Rozmaryn suszony",
            "Tymianek suszony",
            "Mieszanka ziół do pizzy",
            "Papryka słodka mielona",
            "Papryka ostra mielona",
        ),
        ("Spiżarnia Włoska", "Zioła z Południa", "Delizia Mediterranea"),
        (
            ("50 g", 300, 1800),
            ("250 g", 1000, 5000),
            ("1 kg", 2500, 15000),
        ),
    ),
    _template(
        "Pizza Peels",
        (
            "Łopata do pizzy aluminiowa",
            "Łopata do pizzy perforowana",
            "Łopata do pizzy drewniana",
            "Łopata do pizzy ze stali nierdzewnej",
            "Łopata obrotowa do pizzy",
            "Łopata do pizzy z krótkim trzonkiem",
            "Łopata do pizzy z długim trzonkiem",
            "Łopata do pizzy składana",
            "Łopata do pizzy z anodowanego aluminium",
            "Łopata do pizzy profesjonalna",
            "Łopata do wkładania pizzy",
            "Łopata do wyjmowania pizzy",
        ),
        ("Pala Mia", "Forno Pro", "Pizzanova"),
        (
            ("głowica 30 cm", 8000, 20000),
            ("głowica 36 cm", 12000, 35000),
            ("głowica 40 cm", 18000, 50000),
        ),
    ),
    _template(
        "Cutters & Scrapers",
        (
            "Nóż kołowy do pizzy",
            "Nóż wahadłowy do pizzy",
            "Skrobka do ciasta ze stali",
            "Skrobka do ciasta plastikowa",
            "Radełko do pizzy",
            "Łopatka do ciasta",
            "Zestaw skrobek do ciasta",
            "Nóż do pizzy z osłoną",
            "Nóż do pizzy z drewnianą rączką",
            "Skrobka do dzieży",
            "Łopatka do porcjowania ciasta",
            "Zestaw noża i skrobki do pizzy",
        ),
        ("Pala Mia", "Kuchnia Pro", "GastroLinea"),
        (
            ("1 sztuka", 1500, 8000),
            ("zestaw 3 sztuk", 4000, 15000),
            ("zestaw profesjonalny", 8000, 30000),
        ),
    ),
    _template(
        "Baking Stones & Trays",
        (
            "Kamień do pizzy kordierytowy",
            "Kamień do pizzy szamotowy",
            "Blacha do pizzy perforowana",
            "Blacha do pizzy stalowa",
            "Blacha do pizzy aluminiowa",
            "Forma do pizzy głębokiej",
            "Taca do pizzy gastronomiczna",
            "Kamień do pieczenia chleba i pizzy",
            "Blacha do pizzy z powłoką",
            "Zestaw kamieni do pizzy",
            "Forma do pizzy rzymskiej",
            "Blacha do pizzy prostokątna",
        ),
        ("Pizzanova", "Forno Pro", "Casa di Pizza"),
        (
            ("wymiar 30 x 30 cm", 7000, 18000),
            ("wymiar 40 x 40 cm", 12000, 30000),
            ("wymiar 60 x 40 cm", 18000, 50000),
        ),
    ),
    _template(
        "Dough Boxes",
        (
            "Skrzynka na ciasto z pokrywą",
            "Skrzynka na ciasto bez pokrywy",
            "Skrzynka do fermentacji ciasta",
            "Skrzynka na kulki ciasta",
            "Skrzynka gastronomiczna perforowana",
            "Skrzynka do przechowywania ciasta",
            "Pojemnik do wyrastania ciasta",
            "Skrzynka na ciasto z uchwytami",
            "Skrzynka do transportu ciasta",
            "Pokrywa do skrzynki na ciasto",
            "Wózek na skrzynki do ciasta",
            "Zestaw skrzynek do fermentacji",
        ),
        ("GastroLinea", "Pizzeria Praktyk", "Kuchnia Pro"),
        (
            ("wymiar 40 x 30 cm", 3000, 7500),
            ("wymiar 60 x 40 cm", 5000, 12000),
            ("zestaw 5 sztuk", 12000, 30000),
        ),
    ),
    _template(
        "Food Containers",
        (
            "Pojemnik gastronomiczny z pokrywą",
            "Pojemnik na składniki do pizzy",
            "Pojemnik do przechowywania żywności",
            "Pojemnik GN ze stali nierdzewnej",
            "Pojemnik GN polipropylenowy",
            "Pojemnik na sos z pokrywką",
            "Pojemnik hermetyczny",
            "Pojemnik na dodatki do pizzy",
            "Pojemnik transportowy na żywność",
            "Wkład do pojemnika na składniki",
            "Zestaw pojemników gastronomicznych",
            "Pokrywa do pojemnika gastronomicznego",
        ),
        ("Pizzeria Praktyk", "GastroLinea", "StalChef"),
        (
            ("pojemność 1 l", 500, 1500),
            ("pojemność 5 l", 1500, 5000),
            ("pojemność 10 l", 3000, 9000),
        ),
    ),
    _template(
        "Packaging",
        (
            "Pudełko na pizzę kraft",
            "Pudełko na pizzę białe",
            "Pudełko na pizzę z nadrukiem",
            "Pudełko na pizzę z tektury falistej",
            "Pudełko na kawałek pizzy",
            "Torba papierowa na pizzę",
            "Papier do pakowania żywności",
            "Serwetki gastronomiczne",
            "Pojemnik na sos na wynos",
            "Pudełko na pizzę z recyklingu",
            "Przekładki do pudełek na pizzę",
            "Zestaw opakowań na wynos",
        ),
        ("Pizzeria Praktyk", "Pakuj Dobrze", "GastroLinea"),
        (
            ("opakowanie 50 sztuk", 5000, 12000),
            ("opakowanie 100 sztuk", 9000, 22000),
            ("opakowanie 200 sztuk", 17000, 40000),
        ),
    ),
)


def _money(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.01')):.2f}"


def _category_quotas(product_count: int) -> dict[str, int]:
    exact = {
        category: Decimal(product_count) * share
        for category, share in _CATEGORY_SHARES.items()
    }
    quotas = {category: int(value) for category, value in exact.items()}
    remainder = product_count - sum(quotas.values())
    category_order = tuple(_CATEGORY_SHARES)
    ranked = sorted(
        enumerate(category_order),
        key=lambda item: (-(exact[item[1]] - quotas[item[1]]), item[0]),
    )
    for _, category in ranked[:remainder]:
        quotas[category] += 1
    return quotas


def _product_candidates(seed: int) -> dict[str, list[dict[str, Any]]]:
    subcategory_to_category = {
        subcategory: category
        for category, subcategories in PRODUCT_CATEGORIES.items()
        for subcategory in subcategories
    }
    candidates: dict[str, list[dict[str, Any]]] = {
        subcategory: [] for subcategory in subcategory_to_category
    }
    for template in _PRODUCT_TEMPLATES:
        category = subcategory_to_category[template.subcategory]
        for name, brand, (variant, minimum_cents, maximum_cents) in product(
            template.names, template.brands, template.variants
        ):
            candidates[template.subcategory].append(
                {
                    "category": category,
                    "subcategory": template.subcategory,
                    "product_name": f"{brand} {name} {variant}",
                    "brand": brand,
                    "minimum_price_cents": minimum_cents,
                    "maximum_price_cents": maximum_cents,
                }
            )
    rng = random.Random(seed)
    for subcategory_candidates in candidates.values():
        rng.shuffle(subcategory_candidates)
    return candidates


def _select_products(product_count: int, seed: int) -> list[dict[str, Any]]:
    candidates = _product_candidates(seed)
    quotas = _category_quotas(product_count)
    selected: list[dict[str, Any]] = []
    for category, category_quota in quotas.items():
        subcategories = PRODUCT_CATEGORIES[category]
        quotient, remainder = divmod(category_quota, len(subcategories))
        for index, subcategory in enumerate(subcategories):
            subcategory_quota = quotient + int(index < remainder)
            available = candidates[subcategory]
            if subcategory_quota > len(available):
                raise ValueError(
                    f"Product templates for {subcategory!r} provide only "
                    f"{len(available)} variants; {subcategory_quota} are required."
                )
            selected.extend(available[:subcategory_quota])
    random.Random(seed).shuffle(selected)
    return selected


def generate_catalog(
    config: Any,
    allocate: Callable[[str], int],
    utc_timestamp: Callable[[datetime], str],
    rng_for: Callable[..., Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, list[int]]]:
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
    candidates = _select_products(config.product_count, config.seed)
    for candidate in candidates:
        product_id = allocate("products")
        rng = rng_for("product", product_id)
        price_cents = rng.randint(
            candidate["minimum_price_cents"], candidate["maximum_price_cents"]
        )
        price = Decimal(price_cents) / Decimal(100)
        products.append(
            {
                "product_id": product_id,
                "sku": f"SKU-{product_id:08d}",
                "product_name": candidate["product_name"],
                "category": candidate["category"],
                "brand": candidate["brand"],
                "unit_price_net": _money(price),
                "vat_rate": _money(
                    config.product_subcategory_to_vat_rate[candidate["subcategory"]]
                ),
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
