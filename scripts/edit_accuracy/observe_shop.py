"""What the sample shop answers to many inputs, as JSON. Runs inside a copy of it."""

import json
import sqlite3
from pathlib import Path


def fresh():
    Path("shop.sqlite").unlink(missing_ok=True)
    conn = sqlite3.connect("shop.sqlite")
    conn.execute("CREATE TABLE ORDERS (id INTEGER PRIMARY KEY, customer, total)")
    conn.execute("INSERT INTO ORDERS (customer, total) VALUES ('Eve', 12)")
    conn.commit()
    conn.close()


def outcome(call):
    fresh()
    try:
        said = json.dumps(call())
    except Exception as exc:  # noqa: BLE001 - a crash is an outcome too
        said = f"{type(exc).__name__}: {exc}"
    conn = sqlite3.connect("shop.sqlite")
    rows = conn.execute("SELECT total FROM ORDERS WHERE id > 1").fetchall()
    conn.close()
    return said + (f", saved with total {rows[0][0]}" if rows else ", nothing saved")


def order(price, discount=0, **more):
    def call():
        from shop.api.orders import create_order

        items = [{"price": price, "quantity": 1}] if price is not None else []
        return create_order(
            {"items": items, "customer": "Ann", "discount": discount, **more}
        )

    return outcome(call)


def invoice(price, tiny=0, **more):
    def call():
        from shop.api.orders import create_invoice

        items = [{"price": price, "quantity": 1 if tiny else 2}]
        items += [{"price": 1e-7, "quantity": 1}] * tiny
        return create_invoice({"items": items, "customer": "Ann", **more})

    return outcome(call).removesuffix(", nothing saved")


def reading(number):
    def call():
        from shop.api.orders import read_order

        return read_order(number)

    return outcome(call).removesuffix(", nothing saved")


def observed():
    prices = (10, 0.99, 100, 4000, 4166, 4166.66, 4166.67, 4167, 4200, 5000, 6000)
    # 12,500 / 3 is no whole number of pence, so 5,000 with tax needs a discount.
    orders = {f"goods for {p}, no discount": order(p) for p in prices}
    orders["goods for 5000, discount 833.33"] = order(5000, 833.33)
    orders["goods for 4166.665, total exactly 5000"] = order(4166.665)
    orders["goods for 100, discount 10"] = order(100, 10)
    orders["an empty cart"] = order(None)
    orders["goods for 100, region UK"] = order(100, region="UK")
    orders["goods for 100, region US"] = order(100, region="US")
    return {
        "create_order": orders,
        "create_invoice": {
            "two for 10": invoice(10),
            "two for 0.99": invoice(0.99),
            "two for 10, discount 5": invoice(10, discount=5),
            "two for 10, region UK": invoice(10, region="UK"),
            "two for 10, region US": invoice(10, region="US"),
            # Where adding up in another way can show: a model came up with this one.
            "a very large price and 100,000 tiny ones": invoice(1e10, tiny=100_000),
        },
        "read_order": {
            "an order that exists": reading(1),
            "an order that does not": reading(9),
        },
    }


if __name__ == "__main__":
    print(json.dumps(observed()))
