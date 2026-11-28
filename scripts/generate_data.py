#!/usr/bin/env python3
"""
generate_data.py
================
Step 1 of the Retail Sales Data Engineering Pipeline.

Generates three synthetic, reproducible retail datasets for a fictional Indian
e-commerce company ("ShopKart India") and saves them as CSV files in data/:

    data/customers.csv   1,000 rows
    data/products.csv      100 rows
    data/orders.csv     10,000 rows   (calendar year 2025)

It also writes an OPTIONAL file used only by the incremental-load demo:

    data/incremental/orders_incremental.csv   (January 2026 batch)

Real source systems are never perfectly clean, so a SMALL, DOCUMENTED number of
bad records is injected on purpose. The data-quality layer in Snowflake must
find every one of them. Nothing else in the data is broken.

    orders.csv   15 exact duplicate rows      -> DUPLICATE_ORDER_ID
                  5 rows with no customer_id   -> MISSING_CUSTOMER_ID
                  5 rows with no product_id    -> MISSING_PRODUCT_ID
                  5 rows with negative quantity-> INVALID_QUANTITY
                  5 rows with an unknown status-> INVALID_ORDER_STATUS
                  5 rows pointing to customers that do not exist (C9001-C9005)
                  5 rows pointing to products that do not exist  (P9001-P9005)
                 25 rows with blank payment_method   (fixable -> cleansing)
                 30 rows with messy status text e.g. " delivered" (fixable)
    products.csv  2 rows with an invalid price (P0099 = -499.00, P0100 = 0.00)
    customers.csv 8 rows with a missing email          (kept, flagged as warning)
                 12 rows with messy city text e.g. "  pune " (fixable)

Reproducibility
---------------
All numbers, dates, IDs and relationships come from one NumPy random generator
seeded with SEED = 42, so every run produces the same values.
Names come from Faker (locale en_IN, also seeded with 42). If Faker is not
installed, the script falls back to a built-in list of Indian names so it still
runs; only first_name, last_name and email change between the two modes.

Usage (from the project root, inside your virtual environment):
    python scripts/generate_data.py
"""

from __future__ import annotations

import re
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

try:
    from faker import Faker
except ImportError:  # handled gracefully below
    Faker = None

# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------
SEED = 42
N_CUSTOMERS = 1_000
N_PRODUCTS = 100
N_ORDERS = 10_000

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
INCREMENTAL_DIR = DATA_DIR / "incremental"

ORDER_START = date(2025, 1, 1)          # one full year of orders
ORDER_END = date(2025, 12, 31)
REGISTRATION_START = date(2022, 1, 1)    # every customer registers before 2025,
REGISTRATION_END = date(2024, 12, 31)    # so no order predates its customer

VALID_STATUSES = ["Delivered", "Shipped", "Processing", "Cancelled", "Returned"]
PAYMENT_METHODS = ["UPI", "Credit Card", "Debit Card", "Cash on Delivery",
                   "Net Banking", "Wallet"]
PAYMENT_WEIGHTS = [0.40, 0.18, 0.14, 0.15, 0.08, 0.05]

# (city, state, weight) - metros get more customers, as in real life
CITY_STATE = [
    ("Mumbai", "Maharashtra", 10), ("Delhi", "Delhi", 10),
    ("Bengaluru", "Karnataka", 10), ("Hyderabad", "Telangana", 8),
    ("Chennai", "Tamil Nadu", 8), ("Kolkata", "West Bengal", 7),
    ("Pune", "Maharashtra", 7), ("Ahmedabad", "Gujarat", 6),
    ("Jaipur", "Rajasthan", 4), ("Lucknow", "Uttar Pradesh", 4),
    ("Surat", "Gujarat", 3), ("Kochi", "Kerala", 3),
    ("Chandigarh", "Chandigarh", 3), ("Indore", "Madhya Pradesh", 3),
    ("Bhopal", "Madhya Pradesh", 2), ("Nagpur", "Maharashtra", 2),
    ("Coimbatore", "Tamil Nadu", 2), ("Visakhapatnam", "Andhra Pradesh", 2),
    ("Patna", "Bihar", 2), ("Bhubaneswar", "Odisha", 2),
    ("Guwahati", "Assam", 1), ("Thiruvananthapuram", "Kerala", 1),
    ("Mysuru", "Karnataka", 1), ("Noida", "Uttar Pradesh", 1),
    ("Gurugram", "Haryana", 1),
]

# category -> (number of products, [(item, min price, max price, brands that make it)])
# Prices are in INR. Each item lists only brands that plausibly sell it.
CATALOG = {
    "Electronics": (18, [
        ("Smartphone", 8_000, 45_000, ["Samsung", "Xiaomi", "OnePlus", "Realme"]),
        ("Wireless Earbuds", 999, 6_000, ["boAt", "OnePlus", "Realme", "Samsung"]),
        ("Smartwatch", 1_500, 15_000, ["boAt", "Samsung", "Noise"]),
        ("Power Bank", 799, 3_000, ["Xiaomi", "Ambrane", "boAt"]),
        ("Bluetooth Speaker", 1_200, 8_000, ["boAt", "JBL", "Xiaomi"]),
        ("Laptop", 32_000, 85_000, ["Lenovo", "HP", "Dell", "Asus"])]),
    "Fashion": (18, [
        ("Cotton Kurta", 599, 2_500, ["Biba", "W", "Fabindia"]),
        ("Slim Fit Jeans", 999, 3_500, ["Levi's", "Wrangler", "Spykar"]),
        ("Running Shoes", 1_499, 6_000, ["Puma", "Adidas", "Campus"]),
        ("Formal Shirt", 799, 2_500, ["Allen Solly", "Peter England", "Van Heusen"]),
        ("Silk Saree", 999, 6_000, ["Fabindia", "Biba"]),
        ("Casual T-Shirt", 399, 1_200, ["Puma", "Allen Solly", "Levi's"])]),
    "Home & Kitchen": (15, [
        ("Pressure Cooker", 1_200, 3_500, ["Prestige", "Hawkins", "Pigeon"]),
        ("Mixer Grinder", 2_000, 6_000, ["Bajaj", "Philips", "Prestige"]),
        ("Water Bottle Set", 299, 1_200, ["Milton", "Cello"]),
        ("Non-Stick Tawa", 499, 1_800, ["Prestige", "Pigeon", "Hawkins"]),
        ("Electric Kettle", 699, 2_200, ["Philips", "Bajaj", "Pigeon"]),
        ("Air Fryer", 3_500, 9_000, ["Philips", "Prestige"])]),
    "Beauty & Personal Care": (12, [
        ("Face Wash", 149, 450, ["Himalaya", "Mamaearth", "Nivea"]),
        ("Moisturiser", 199, 799, ["Nivea", "Lakme", "Biotique"]),
        ("Hair Oil", 149, 499, ["Parachute", "Biotique", "Mamaearth"]),
        ("Sunscreen SPF 50", 299, 899, ["Lakme", "Mamaearth", "Biotique"]),
        ("Lipstick", 249, 899, ["Lakme", "Maybelline"])]),
    "Sports & Fitness": (10, [
        ("Yoga Mat", 499, 1_800, ["Boldfit", "Decathlon"]),
        ("Cricket Bat", 1_200, 7_000, ["SG", "SS", "MRF"]),
        ("Dumbbell Set", 999, 4_500, ["Boldfit", "Decathlon"]),
        ("Football", 499, 1_800, ["Nivia", "Cosco"]),
        ("Skipping Rope", 199, 599, ["Boldfit", "Cosco"])]),
    "Books": (10, [
        ("Fiction Paperback", 199, 599, ["Penguin", "HarperCollins", "Rupa"]),
        ("Exam Guide", 299, 899, ["Arihant", "McGraw Hill"]),
        ("Self-Help Book", 249, 699, ["Penguin", "HarperCollins", "Jaico"]),
        ("Children's Storybook", 149, 499, ["Rupa", "Penguin"])]),
    "Grocery": (9, [
        ("Basmati Rice 5kg", 499, 999, ["India Gate", "Daawat"]),
        ("Atta 10kg", 399, 699, ["Aashirvaad", "Pillsbury"]),
        ("Sunflower Oil 1L", 149, 249, ["Fortune", "Saffola"]),
        ("Assam Tea 500g", 199, 399, ["Tata", "Red Label"]),
        ("Ghee 1L", 549, 799, ["Amul", "Patanjali"])]),
    "Toys": (8, [
        ("Building Blocks Set", 799, 4_500, ["Lego", "Funskool"]),
        ("Board Game", 499, 1_999, ["Hasbro", "Funskool"]),
        ("Remote Control Car", 999, 3_500, ["Mattel", "Funskool"]),
        ("Jigsaw Puzzle 500 pcs", 299, 899, ["Funskool", "Ravensburger"])]),
}
MODEL_SUFFIXES = ["Classic", "Pro", "Lite", "Plus", "Max", "Neo", "Prime",
                  "Edge", "Air", "Ultra", "Select", "Essential"]

# Fallback names (used only when Faker is not installed)
FALLBACK_FIRST = ["Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Sai", "Reyansh",
                  "Krishna", "Ishaan", "Rohan", "Kabir", "Ananya", "Diya", "Aadhya",
                  "Saanvi", "Myra", "Ira", "Kiara", "Priya", "Sneha", "Neha", "Pooja",
                  "Rahul", "Amit", "Karan", "Siddharth", "Nikhil", "Meera", "Kavya",
                  "Lakshmi", "Riya", "Tanvi", "Harsh", "Manish", "Deepika", "Anjali",
                  "Varun", "Gaurav", "Shreya", "Divya"]
FALLBACK_LAST = ["Sharma", "Verma", "Patel", "Reddy", "Iyer", "Nair", "Gupta", "Singh",
                 "Kumar", "Das", "Mehta", "Joshi", "Rao", "Chopra", "Banerjee", "Mukherjee",
                 "Pillai", "Kulkarni", "Desai", "Shah", "Agarwal", "Bose", "Menon",
                 "Chauhan", "Malhotra", "Bhat", "Saxena", "Pandey", "Mishra", "Ghosh"]
EMAIL_DOMAINS = ["gmail.com", "yahoo.co.in", "outlook.com", "rediffmail.com", "hotmail.com"]


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def random_dates(rng: np.random.Generator, start: date, end: date, n: int) -> list[date]:
    """Return n uniformly random dates between start and end (inclusive)."""
    span = (end - start).days
    offsets = rng.integers(0, span + 1, size=n)
    return [start + timedelta(days=int(d)) for d in offsets]


def make_names(n: int) -> tuple[list[str], list[str], str]:
    """Return (first_names, last_names, source). Uses Faker if installed."""
    if Faker is not None:
        Faker.seed(SEED)
        fake = Faker("en_IN")
        first = [fake.first_name() for _ in range(n)]
        last = [fake.last_name() for _ in range(n)]
        return first, last, "Faker (en_IN)"
    # Separate generator so the main data stream is identical in both modes
    name_rng = np.random.default_rng(SEED + 1)
    first = list(name_rng.choice(FALLBACK_FIRST, size=n))
    last = list(name_rng.choice(FALLBACK_LAST, size=n))
    return first, last, "built-in fallback list (Faker not installed)"


def email_from_name(first: str, last: str, number: int, domain: str) -> str:
    """Build a unique, lower-case email such as aarav.sharma0007@gmail.com."""
    clean = lambda s: re.sub(r"[^a-z]", "", s.lower())
    return f"{clean(first)}.{clean(last)}{number:04d}@{domain}"


# --------------------------------------------------------------------------
# Dataset generators
# --------------------------------------------------------------------------
def generate_customers(rng: np.random.Generator) -> pd.DataFrame:
    first, last, source = make_names(N_CUSTOMERS)
    print(f"  Names generated with: {source}")

    weights = np.array([w for _, _, w in CITY_STATE], dtype=float)
    city_idx = rng.choice(len(CITY_STATE), size=N_CUSTOMERS, p=weights / weights.sum())
    domains = rng.choice(EMAIL_DOMAINS, size=N_CUSTOMERS)
    reg_dates = random_dates(rng, REGISTRATION_START, REGISTRATION_END, N_CUSTOMERS)

    rows = []
    for i in range(N_CUSTOMERS):
        city, state, _ = CITY_STATE[city_idx[i]]
        rows.append({
            "customer_id": f"C{i + 1:04d}",
            "first_name": first[i],
            "last_name": last[i],
            "email": email_from_name(first[i], last[i], i + 1, str(domains[i])),
            "city": city,
            "state": state,
            "registration_date": reg_dates[i].isoformat(),
        })
    df = pd.DataFrame(rows)

    # Injected issues (documented in the module docstring)
    picks = rng.choice(N_CUSTOMERS, size=20, replace=False)
    missing_email_idx, messy_city_idx = picks[:8], picks[8:]
    df.loc[missing_email_idx, "email"] = None
    for idx in messy_city_idx:  # e.g. "Pune" -> "  pune "
        df.loc[idx, "city"] = f"  {df.loc[idx, 'city'].lower()} "
    return df


def generate_products(rng: np.random.Generator) -> pd.DataFrame:
    rows, used_names = [], set()
    pid = 1
    for category, (count, items) in CATALOG.items():
        for _ in range(count):
            # draw until the product name is unique
            while True:
                item, lo, hi, brands = items[int(rng.integers(len(items)))]
                brand = str(rng.choice(brands))
                suffix = str(rng.choice(MODEL_SUFFIXES))
                name = f"{brand} {item} {suffix}"
                if name not in used_names:
                    used_names.add(name)
                    break
            # Indian retail style price ending in 9, e.g. 1299.00
            raw_price = rng.uniform(lo, hi)
            price = max(99.0, float(round(raw_price / 100) * 100 - 1))
            rows.append({
                "product_id": f"P{pid:04d}",
                "product_name": name,
                "category": category,
                "brand": brand,
                "price": round(price, 2),
                "stock_quantity": int(rng.integers(0, 501)),
            })
            pid += 1
    df = pd.DataFrame(rows)
    assert len(df) == N_PRODUCTS, f"expected {N_PRODUCTS} products, got {len(df)}"

    # Injected issues: two products with an invalid price
    df.loc[df["product_id"] == "P0099", "price"] = -499.00
    df.loc[df["product_id"] == "P0100", "price"] = 0.00
    return df


def pick_status(rng: np.random.Generator, order_date: date) -> str:
    """Recent orders are still in transit; older orders have mostly finished."""
    if order_date >= date(2025, 12, 20):
        probs = [0.30, 0.35, 0.25, 0.10, 0.00]
    else:
        probs = [0.78, 0.02, 0.00, 0.12, 0.08]
    return str(rng.choice(VALID_STATUSES, p=probs))


def generate_orders(rng: np.random.Generator, customers: pd.DataFrame,
                    products: pd.DataFrame) -> pd.DataFrame:
    n_bad_unique = 30   # 6 issue types x 5 rows, each with a new order_id
    n_duplicates = 15
    n_clean = N_ORDERS - n_bad_unique - n_duplicates   # 9,955

    # Only products with a valid price can be sold
    valid_products = products[products["price"] > 0].reset_index(drop=True)
    price_lookup = dict(zip(products["product_id"], products["price"]))

    # 30 customers never order (useful for LEFT JOIN demos); others follow a
    # skewed distribution so a few customers buy much more than the rest.
    all_customer_ids = customers["customer_id"].to_numpy()
    non_buyers = set(rng.choice(all_customer_ids, size=30, replace=False))
    buyers = np.array([c for c in all_customer_ids if c not in non_buyers])
    cust_w = rng.gamma(shape=1.2, scale=1.0, size=len(buyers))
    prod_w = rng.gamma(shape=2.0, scale=1.0, size=len(valid_products))

    # Seasonality: festive season (Oct-Dec) is busier
    month_w = np.array([.070, .065, .075, .075, .080, .075,
                        .080, .085, .085, .100, .110, .100])
    months = rng.choice(np.arange(1, 13), size=n_clean, p=month_w / month_w.sum())
    order_dates = []
    for m in months:
        first_day = date(2025, int(m), 1)
        next_month = date(2026, 1, 1) if m == 12 else date(2025, int(m) + 1, 1)
        order_dates.append(first_day + timedelta(days=int(rng.integers((next_month - first_day).days))))
    order_dates.sort()  # order IDs increase with time, like a real system

    cust_ids = rng.choice(buyers, size=n_clean, p=cust_w / cust_w.sum())
    prod_ids = rng.choice(valid_products["product_id"].to_numpy(), size=n_clean,
                          p=prod_w / prod_w.sum())
    quantities = rng.choice([1, 2, 3, 4, 5], size=n_clean, p=[.55, .25, .10, .06, .04])
    payments = rng.choice(PAYMENT_METHODS, size=n_clean, p=PAYMENT_WEIGHTS)

    rows = []
    for i in range(n_clean):
        qty = int(quantities[i])
        price = price_lookup[prod_ids[i]]
        rows.append({
            "order_id": f"O{i + 1:06d}",
            "customer_id": str(cust_ids[i]),
            "product_id": str(prod_ids[i]),
            "quantity": qty,
            "order_date": order_dates[i].isoformat(),
            "order_status": pick_status(rng, order_dates[i]),
            "payment_method": str(payments[i]),
            "total_amount": round(qty * price, 2),
        })
    clean = pd.DataFrame(rows)

    # ---- fixable issues on clean rows (cleansing demo) --------------------
    fix_idx = rng.choice(n_clean, size=55, replace=False)
    blank_payment_idx, messy_status_idx = fix_idx[:25], fix_idx[25:]
    clean.loc[blank_payment_idx, "payment_method"] = None
    styles = [lambda s: s.lower(), lambda s: s.upper(), lambda s: f" {s.lower()}",
              lambda s: f"{s} "]
    for k, idx in enumerate(messy_status_idx):
        clean.loc[idx, "order_status"] = styles[k % len(styles)](clean.loc[idx, "order_status"])

    # ---- rejectable issues: 30 new rows, one problem each -----------------
    template_idx = rng.choice(n_clean, size=n_bad_unique, replace=False)
    bad = clean.loc[template_idx].copy().reset_index(drop=True)
    bad["order_id"] = [f"O{n_clean + k + 1:06d}" for k in range(n_bad_unique)]
    bad["order_status"] = "Delivered"
    bad["payment_method"] = "UPI"
    issue_blocks = {
        "missing_customer": range(0, 5), "missing_product": range(5, 10),
        "negative_quantity": range(10, 15), "invalid_status": range(15, 20),
        "orphan_customer": range(20, 25), "orphan_product": range(25, 30),
    }
    for k in issue_blocks["missing_customer"]:
        bad.loc[k, "customer_id"] = None
    for k in issue_blocks["missing_product"]:
        bad.loc[k, "product_id"] = None
    for k in issue_blocks["negative_quantity"]:
        qty = -int(rng.integers(1, 4))
        bad.loc[k, "quantity"] = qty
        bad.loc[k, "total_amount"] = round(qty * price_lookup[bad.loc[k, "product_id"]], 2)
    for j, k in enumerate(issue_blocks["invalid_status"]):
        bad.loc[k, "order_status"] = ["Unknown", "On Hold", "Lost", "Pending Approval", "Unknown"][j]
    for j, k in enumerate(issue_blocks["orphan_customer"]):
        bad.loc[k, "customer_id"] = f"C{9001 + j}"
    for j, k in enumerate(issue_blocks["orphan_product"]):
        bad.loc[k, "product_id"] = f"P{9001 + j}"

    # ---- 15 exact duplicates (the source system sent them twice) ----------
    dup_idx = rng.choice(n_clean, size=n_duplicates, replace=False)
    dups = clean.loc[dup_idx].copy()

    orders = pd.concat([clean, bad, dups], ignore_index=True)
    orders = orders.sort_values("order_id", kind="stable").reset_index(drop=True)
    orders["quantity"] = orders["quantity"].astype(int)
    assert len(orders) == N_ORDERS
    return orders


def generate_incremental(rng: np.random.Generator, orders: pd.DataFrame,
                         customers: pd.DataFrame, products: pd.DataFrame) -> pd.DataFrame:
    """
    OPTIONAL incremental batch (January 2026) for sql/optional/08_incremental_load.sql:
      200 brand-new orders   (O010001-O010200)          -> MERGE inserts them
       20 status updates     (Processing/Shipped orders now Delivered) -> MERGE updates
        5 unchanged repeats  (already loaded, identical) -> MERGE ignores
        5 in-file duplicates (copies of new orders)      -> removed before MERGE
    """
    price_lookup = dict(zip(products["product_id"], products["price"]))
    valid_products = products.loc[products["price"] > 0, "product_id"].to_numpy()
    valid_customers = customers["customer_id"].to_numpy()

    new_rows = []
    for k in range(200):
        d = date(2026, 1, 1) + timedelta(days=int(rng.integers(0, 31)))
        pid = str(rng.choice(valid_products))
        qty = int(rng.choice([1, 2, 3], p=[.6, .3, .1]))
        new_rows.append({
            "order_id": f"O{10_001 + k:06d}",
            "customer_id": str(rng.choice(valid_customers)),
            "product_id": pid,
            "quantity": qty,
            "order_date": d.isoformat(),
            "order_status": str(rng.choice(["Delivered", "Shipped", "Processing", "Cancelled"],
                                           p=[.5, .25, .15, .1])),
            "payment_method": str(rng.choice(PAYMENT_METHODS, p=PAYMENT_WEIGHTS)),
            "total_amount": round(qty * price_lookup[pid], 2),
        })
    new = pd.DataFrame(new_rows)

    # Only fully clean, unique rows are used as update / repeat candidates
    counts = orders["order_id"].value_counts()
    clean_mask = (
        orders["order_id"].map(counts).eq(1)
        & orders["order_status"].isin(VALID_STATUSES)
        & orders["payment_method"].notna()
        & orders["customer_id"].isin(valid_customers)
        & orders["product_id"].isin(valid_products)
        & (orders["quantity"] > 0)
    )
    clean_orders = orders[clean_mask]
    in_transit = clean_orders[clean_orders["order_status"].isin(["Processing", "Shipped"])]
    updates = in_transit.loc[rng.choice(in_transit.index, size=20, replace=False)].copy()
    updates["order_status"] = "Delivered"
    repeat_pool = clean_orders.index.difference(updates.index)   # never overlap updates
    repeats = clean_orders.loc[rng.choice(repeat_pool, size=5, replace=False)].copy()
    in_file_dups = new.loc[rng.choice(new.index, size=5, replace=False)].copy()

    inc = pd.concat([new, updates, repeats, in_file_dups], ignore_index=True)
    inc["quantity"] = inc["quantity"].astype(int)
    return inc.sort_values("order_id", kind="stable").reset_index(drop=True)


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def main() -> int:
    print("=" * 64)
    print(" Retail Sales Pipeline - Synthetic Data Generator")
    print("=" * 64)
    if Faker is None:
        print("  WARNING: Faker is not installed. Using built-in Indian names.")
        print("           Run 'pip install -r requirements.txt' to use Faker.")

    rng = np.random.default_rng(SEED)
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        INCREMENTAL_DIR.mkdir(parents=True, exist_ok=True)

        print("\n[1/4] Generating customers ...")
        customers = generate_customers(rng)
        print("[2/4] Generating products ...")
        products = generate_products(rng)
        print("[3/4] Generating orders ...")
        orders = generate_orders(rng, customers, products)
        print("[4/4] Generating optional incremental batch ...")
        incremental = generate_incremental(rng, orders, customers, products)

        outputs = {
            DATA_DIR / "customers.csv": customers,
            DATA_DIR / "products.csv": products,
            DATA_DIR / "orders.csv": orders,
            INCREMENTAL_DIR / "orders_incremental.csv": incremental,
        }
        print()
        for path, df in outputs.items():
            df.to_csv(path, index=False, lineterminator="\n", float_format="%.2f")
            print(f"  Saved {path.relative_to(PROJECT_ROOT).as_posix():<42} {len(df):>6,} rows")
    except OSError as exc:
        print(f"\nERROR: could not write CSV files: {exc}", file=sys.stderr)
        return 1

    print("\nDone. Next step: python scripts/validate_data.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
