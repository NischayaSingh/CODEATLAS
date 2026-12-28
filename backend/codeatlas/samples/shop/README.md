# The sample shop

A small online shop, written to show what an edit can do to the rest of a project.
`shop/pricing.py` works out what an order costs, and `shop/payments.py` refuses orders
that are too large to pay online. The checkout uses both, the invoices use the prices, and
the API uses them. The newsletter and the catalogue have nothing to do with it.
