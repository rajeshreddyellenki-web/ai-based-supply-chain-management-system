import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import database  # noqa: E402
from app import create_app  # noqa: E402


class AppTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "test.db")
        self.client = create_app(self.path).test_client()
        page = self.client.get("/orders").get_data(as_text=True)
        self.csrf = re.search(r'name="csrf" value="(\w+)"', page).group(1)

    def tearDown(self):
        self.tmp.cleanup()

    def post(self, url, **data):
        return self.client.post(url, data={"csrf": self.csrf, **data},
                                follow_redirects=True)

    def value(self, sql):
        conn = database.connect(self.path)
        result = conn.execute(sql).fetchone()[0]
        conn.close()
        return result

    def test_pages_load(self):
        for url in ["/", "/products", "/products/1", "/suppliers", "/orders"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertEqual(self.client.get("/products/999").status_code, 404)

    def test_sale_cannot_exceed_stock(self):
        stock = self.value("SELECT stock FROM products WHERE id=1")
        self.post("/products/1/sale", quantity=stock + 1)
        self.assertEqual(self.value("SELECT stock FROM products WHERE id=1"), stock)
        self.post("/products/1/sale", quantity=1)
        self.assertEqual(self.value("SELECT stock FROM products WHERE id=1"), stock - 1)

    def test_order_received_only_once(self):
        stock = self.value("SELECT stock FROM products WHERE id=1")
        self.post("/orders", product_id=1, quantity=10)
        self.post("/orders/1/receive")
        self.post("/orders/1/receive")
        self.assertEqual(self.value("SELECT stock FROM products WHERE id=1"), stock + 10)

    def test_add_supplier_and_product(self):
        self.post("/suppliers", name="New Co", lead_time_days=3, rating=5)
        self.post("/products", name="Webcam", stock=5, price=1500, supplier_id=4)
        self.assertEqual(self.value("SELECT COUNT(*) FROM products"), 6)
        new_id = self.value("SELECT id FROM products WHERE name='Webcam'")
        page = self.client.get(f"/products/{new_id}").get_data(as_text=True)
        self.assertIn("at least 14 days", page)

    def test_bad_input_and_missing_token_rejected(self):
        self.post("/products", name="Bad", stock=-1, price="nan", supplier_id=1)
        self.assertEqual(self.value("SELECT COUNT(*) FROM products"), 5)
        response = self.client.post("/orders", data={"product_id": 1, "quantity": 1})
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
