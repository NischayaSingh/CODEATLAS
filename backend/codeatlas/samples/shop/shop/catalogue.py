"""What is for sale. It and the search use each other."""

from shop import search

PRODUCTS = ["lamp", "chair", "table"]


def product_names():
    return sorted(PRODUCTS)


def related(name):
    return [found for found in search.find(name[:3]) if found != name]
