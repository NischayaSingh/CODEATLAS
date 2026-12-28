"""Orders on disk."""

import sqlite3


def connect():
    return sqlite3.connect("shop.sqlite")


def save_order(customer, total):
    with connect() as conn:
        row = conn.execute(
            "INSERT INTO ORDERS (customer, total) VALUES (?, ?)", (customer, total)
        )
    return row.lastrowid


def find_order(number):
    with connect() as conn:
        return conn.execute(
            "SELECT customer, total FROM ORDERS WHERE id = ?", (number,)
        ).fetchone()
