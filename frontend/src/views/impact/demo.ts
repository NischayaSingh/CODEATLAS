// The guided example for the shop that comes with CodeAtlas.
export const DEMO_FILES = [
  "shop/pricing.py",
  "shop/checkout.py",
  "shop/invoices.py",
  "tests/test_pricing.py",
];

type Step = {
  title: string;
  told: string;
  /** Edits as [file, text to find, replacement]. */
  edits: [string, string, string][];
};

export const DEMO: Step[] = [
  {
    title: "Change a function",
    told: "calculate_total() now needs a region. The checkout, the invoices and the order API feel it.",
    edits: [
      [
        "shop/pricing.py",
        "def calculate_total(items, discount=0):",
        "def calculate_total(items, region, discount=0):",
      ],
      [
        "shop/pricing.py",
        "TAX_RATE = 0.2\n",
        'TAX_RATES = {"UK": 0.2, "US": 0.07}\n',
      ],
      ["shop/pricing.py", "(1 + TAX_RATE)", "(1 + TAX_RATES[region])"],
    ],
  },
  {
    title: "Fix the callers",
    told: "checkout.py and invoices.py now pass the region, so they work again. The tests still do not.",
    edits: [
      [
        "shop/checkout.py",
        'calculate_total(cart["items"], cart["discount"])',
        'calculate_total(cart["items"], cart["region"], cart["discount"])',
      ],
      [
        "shop/invoices.py",
        'calculate_total(order["items"])',
        'calculate_total(order["items"], order["region"])',
      ],
    ],
  },
  {
    title: "Fix the tests",
    told: "Nothing is broken any more. What is left is ordinary risk: this still decides what is written as an order.",
    edits: [
      [
        "tests/test_pricing.py",
        '"quantity": 2}]) == 24',
        '"quantity": 2}], "UK") == 24',
      ],
      [
        "tests/test_pricing.py",
        '"quantity": 1}], 5) == 6',
        '"quantity": 1}], "UK", 5) == 6',
      ],
    ],
  },
];
