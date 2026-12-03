"""AI-Based Supply Chain Management System - Flask web application."""
import math
import os
import secrets
from datetime import date, timedelta

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   session, url_for)

import ai_model
import database

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def create_app(db_path=None):
    app = Flask(__name__)
    app.config["SECRET_KEY"] = secrets.token_hex(16)
    app.config["DB_PATH"] = db_path or os.path.join(BASE_DIR, "supply_chain.db")
    database.init_db(app.config["DB_PATH"])

    def db():
        if "db" not in g:
            g.db = database.connect(app.config["DB_PATH"])
        return g.db

    @app.teardown_appcontext
    def close_db(_error):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    # --- security: every form must carry the session token (CSRF) ----------
    @app.before_request
    def check_csrf():
        if request.method == "POST":
            token = session.get("csrf")
            if not token or request.form.get("csrf") != token:
                abort(400, "Form expired. Reload the page and try again.")

    @app.context_processor
    def add_csrf():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        return {"csrf_token": session["csrf"]}

    # --- helpers -----------------------------------------------------------
    def number(field, cast=int, low=0, high=1_000_000_000):
        try:
            value = cast(request.form[field])
        except (KeyError, ValueError):
            raise ValueError(f"Enter a valid number for {field.replace('_', ' ')}.")
        if not math.isfinite(value) or not low <= value <= high:
            raise ValueError(
                f"{field.replace('_', ' ').capitalize()} must be between {low} and {high}.")
        return value

    def text(field):
        value = request.form.get(field, "").strip()
        if not value:
            raise ValueError(f"{field.capitalize()} is required.")
        return value[:100]

    def get_product(product_id):
        row = db().execute(
            """SELECT p.*, s.name AS supplier, s.lead_time_days
               FROM products p JOIN suppliers s ON s.id = p.supplier_id
               WHERE p.id = ?""", (product_id,)).fetchone()
        if row is None:
            abort(404)
        return row

    def analyse(product):
        """Run the forecast and reorder logic for one product."""
        rows = db().execute(
            "SELECT sale_date, quantity FROM sales WHERE product_id = ?",
            (product["id"],)).fetchall()
        days, quantities = ai_model.daily_series([tuple(r) for r in rows])
        # history ends yesterday, so the first forecast day is today
        forecast = ai_model.forecast_demand(days, quantities)
        on_order = db().execute(
            """SELECT COALESCE(SUM(quantity), 0) FROM orders
               WHERE product_id = ? AND status = 'Pending'""",
            (product["id"],)).fetchone()[0]
        advice = None
        if forecast:
            advice = ai_model.reorder_advice(
                product["stock"], on_order, product["lead_time_days"], forecast)
        return {"days": days, "quantities": quantities, "forecast": forecast,
                "advice": advice, "on_order": on_order}

    # --- pages -------------------------------------------------------------
    @app.route("/")
    def dashboard():
        products = db().execute(
            """SELECT p.*, s.name AS supplier, s.lead_time_days
               FROM products p JOIN suppliers s ON s.id = p.supplier_id
               ORDER BY p.name""").fetchall()
        items = [{"p": p, **analyse(p)} for p in products]
        stats = {
            "products": len(products),
            "value": sum(p["stock"] * p["price"] for p in products),
            "alerts": sum(1 for i in items
                          if i["advice"] and i["advice"]["reorder_needed"]),
            "pending": db().execute(
                "SELECT COUNT(*) FROM orders WHERE status = 'Pending'").fetchone()[0],
        }
        return render_template("dashboard.html", items=items, stats=stats)

    @app.route("/products", methods=["GET", "POST"])
    def products():
        if request.method == "POST":
            try:
                supplier_id = number("supplier_id", low=1)
                if not db().execute("SELECT 1 FROM suppliers WHERE id = ?",
                                    (supplier_id,)).fetchone():
                    raise ValueError("Select a valid supplier.")
                with db() as conn:
                    conn.execute(
                        "INSERT INTO products (name, stock, price, supplier_id) VALUES (?,?,?,?)",
                        (text("name"), number("stock"), number("price", float), supplier_id))
                flash("Product added.")
            except ValueError as error:
                flash(str(error))
            return redirect(url_for("products"))
        rows = db().execute(
            """SELECT p.*, s.name AS supplier FROM products p
               JOIN suppliers s ON s.id = p.supplier_id ORDER BY p.name""").fetchall()
        suppliers = db().execute("SELECT * FROM suppliers ORDER BY name").fetchall()
        return render_template("products.html", products=rows, suppliers=suppliers)

    @app.route("/products/<int:product_id>")
    def product_detail(product_id):
        product = get_product(product_id)
        data = analyse(product)
        chart = None
        if data["forecast"]:
            actual = data["quantities"][-30:]
            predicted = data["forecast"]["values"]
            top = max(actual + predicted) or 1
            total = len(actual) + len(predicted)

            def points(values, offset):
                return " ".join(
                    f"{40 + (offset + i) * 740 / (total - 1):.1f},{220 - v * 200 / top:.1f}"
                    for i, v in enumerate(values))

            chart = {"actual": points(actual, 0),
                     "predicted": points(predicted, len(actual)),
                     "top": round(top),
                     "start": data["days"][-len(actual)],
                     "end": data["forecast"]["dates"][-1]}
        return render_template("product.html", p=product, chart=chart, **data)

    @app.route("/products/<int:product_id>/sale", methods=["POST"])
    def record_sale(product_id):
        get_product(product_id)
        try:
            quantity = number("quantity", low=1)
            with db() as conn:
                # the WHERE clause stops stock from ever going negative
                updated = conn.execute(
                    "UPDATE products SET stock = stock - ? WHERE id = ? AND stock >= ?",
                    (quantity, product_id, quantity)).rowcount
                if not updated:
                    raise ValueError("Not enough stock for this sale.")
                conn.execute(
                    "INSERT INTO sales (product_id, sale_date, quantity) VALUES (?,?,?)",
                    (product_id, date.today().isoformat(), quantity))
            flash("Sale recorded.")
        except ValueError as error:
            flash(str(error))
        return redirect(url_for("product_detail", product_id=product_id))

    @app.route("/suppliers", methods=["GET", "POST"])
    def suppliers():
        if request.method == "POST":
            try:
                values = (text("name"), request.form.get("contact", "").strip()[:100],
                          number("lead_time_days", low=1, high=365),
                          number("rating", float, low=1, high=5))
                with db() as conn:
                    conn.execute(
                        """INSERT INTO suppliers (name, contact, lead_time_days, rating)
                           VALUES (?,?,?,?)""", values)
                flash("Supplier added.")
            except ValueError as error:
                flash(str(error))
            return redirect(url_for("suppliers"))
        rows = [dict(r) for r in db().execute("SELECT * FROM suppliers").fetchall()]
        return render_template("suppliers.html",
                               suppliers=ai_model.rank_suppliers(rows))

    @app.route("/orders", methods=["GET", "POST"])
    def orders():
        if request.method == "POST":
            try:
                product = get_product(number("product_id", low=1))
                quantity = number("quantity", low=1)
                today = date.today()
                expected = today + timedelta(days=product["lead_time_days"])
                with db() as conn:
                    conn.execute(
                        """INSERT INTO orders (product_id, quantity, order_date, expected_date)
                           VALUES (?,?,?,?)""",
                        (product["id"], quantity, today.isoformat(), expected.isoformat()))
                flash(f"Order placed for {quantity} x {product['name']}.")
            except ValueError as error:
                flash(str(error))
            return redirect(url_for("orders"))
        rows = db().execute(
            """SELECT o.*, p.name AS product FROM orders o
               JOIN products p ON p.id = o.product_id ORDER BY o.id DESC""").fetchall()
        products = db().execute("SELECT * FROM products ORDER BY name").fetchall()
        return render_template("orders.html", orders=rows, products=products)

    @app.route("/orders/<int:order_id>/receive", methods=["POST"])
    def receive_order(order_id):
        with db() as conn:
            order = conn.execute("SELECT * FROM orders WHERE id = ?",
                                 (order_id,)).fetchone()
            if order is None:
                abort(404)
            # only a Pending order can be received, so stock is added once
            changed = conn.execute(
                "UPDATE orders SET status = 'Received' WHERE id = ? AND status = 'Pending'",
                (order_id,)).rowcount
            if changed:
                conn.execute("UPDATE products SET stock = stock + ? WHERE id = ?",
                             (order["quantity"], order["product_id"]))
                flash("Order received. Stock updated.")
        return redirect(url_for("orders"))

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000)
