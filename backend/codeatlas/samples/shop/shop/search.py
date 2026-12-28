"""Finds products by name."""

from shop import catalogue


def find(text):
    return [name for name in catalogue.product_names() if text in name]
