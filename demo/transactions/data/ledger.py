import sqlite3


def connect():
    conn = sqlite3.connect("ledger.sqlite")
    conn.execute("CREATE TABLE IF NOT EXISTS TRANSACTIONS (amount INTEGER NOT NULL)")
    return conn


def record(amount):
    with connect() as conn:
        conn.execute("INSERT INTO TRANSACTIONS (amount) VALUES (?)", (amount,))
    return {"posted": amount}


def balance():
    with connect() as conn:
        return conn.execute("SELECT SUM(amount) FROM TRANSACTIONS").fetchone()[0] or 0
