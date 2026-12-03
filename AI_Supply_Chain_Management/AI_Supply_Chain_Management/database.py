"""SQLite database setup and sample data."""
import random
import sqlite3
from datetime import date, timedelta

SCHEMA = """
CREATE TABLE IF NOT EXISTS suppliers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    contact TEXT,
    lead_time_days INTEGER NOT NULL CHECK (lead_time_days > 0),
    rating REAL NOT NULL CHECK (rating BETWEEN 1 AND 5)
);
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    stock INTEGER NOT NULL CHECK (stock >= 0),
    price REAL NOT NULL CHECK (price >= 0),
    supplier_id INTEGER NOT NULL REFERENCES suppliers(id)
);
CREATE TABLE IF NOT EXISTS sales (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id),
    sale_date TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity >= 0)
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    order_date TEXT NOT NULL,
    expected_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Pending'
);
"""


def connect(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(path):
    """Create the tables and, on first run only, add sample data."""
    conn = connect(path)
    conn.executescript(SCHEMA)
    if conn.execute("SELECT COUNT(*) FROM suppliers").fetchone()[0] == 0:
        seed(conn)
    conn.commit()
    conn.close()


def seed(conn):
    rng = random.Random(42)  # fixed seed gives the same demo data each time
    conn.executemany(
        "INSERT INTO suppliers (name, contact, lead_time_days, rating) VALUES (?,?,?,?)",
        [
            ("Alpha Traders", "alpha@example.com", 5, 4.5),
            ("Bharat Supplies", "bharat@example.com", 8, 4.0),
            ("Global Logistics", "global@example.com", 12, 3.6),
        ],
    )
    # name, stock, price, supplier_id, average daily demand, daily trend
    products = [
        ("Laptop", 25, 52000, 1, 4, 0.02),
        ("Wireless Mouse", 400, 600, 2, 12, 0.03),
        ("Keyboard", 60, 1100, 2, 8, 0.00),
        ("Monitor", 200, 9500, 3, 5, 0.01),
        ("USB Cable", 90, 200, 1, 20, -0.02),
    ]
    today = date.today()
    for name, stock, price, supplier_id, base, trend in products:
        product_id = conn.execute(
            "INSERT INTO products (name, stock, price, supplier_id) VALUES (?,?,?,?)",
            (name, stock, price, supplier_id),
        ).lastrowid
        for i in range(120):  # 120 days of history, ending yesterday
            day = today - timedelta(days=120 - i)
            weekend = 1.3 if day.weekday() >= 5 else 1.0
            qty = (base + trend * i) * weekend + rng.gauss(0, base * 0.15)
            conn.execute(
                "INSERT INTO sales (product_id, sale_date, quantity) VALUES (?,?,?)",
                (product_id, day.isoformat(), max(0, round(qty))),
            )
