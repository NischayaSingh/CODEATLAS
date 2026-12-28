// The guided examples for the shop that comes with CodeAtlas.
type Step = {
  title: string;
  told: string;
  /** Edits as [file, text to find, replacement]. */
  edits: [string, string, string][];
};
type Example = { name: string; about: string; files: string[]; steps: Step[] };

export const EXAMPLES: Example[] = [
  {
    // The same two edits as in scripts/repair_demo, where the test of the shop runs too.
    name: "Payment limit, two files",
    about:
      "Two edits in two files: a rule asks for one more value, then its caller passes it.",
    files: ["shop/payments.py", "shop/checkout.py"],
    steps: [
      {
        title: "Change the rule",
        told: "check_payment() now needs a limit, and place_order() does not pass one. Click the finding to open that call.",
        edits: [
          [
            "shop/payments.py",
            "def check_payment(total):",
            "def check_payment(total, limit):",
          ],
          ["shop/payments.py", "if total > ONLINE_LIMIT:", "if total > limit:"],
        ],
      },
      {
        title: "Repair the caller",
        told: "place_order() passes the limit, so that finding is resolved. POST /orders stays listed, because its rule works differently now.",
        edits: [
          [
            "shop/checkout.py",
            "payments.check_payment(total)",
            "payments.check_payment(total, payments.ONLINE_LIMIT)",
          ],
        ],
      },
    ],
  },
  {
    name: "Tax by region, five files",
    about:
      "Three steps: change calculate_total(), fix what it breaks, and watch the risk move.",
    files: [
      "shop/pricing.py",
      "shop/checkout.py",
      "shop/invoices.py",
      "tests/test_pricing.py",
      "tests/test_checkout.py",
    ],
    steps: [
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
          [
            "tests/test_checkout.py",
            '{"items": items, "customer"',
            '{"items": items, "region": "UK", "customer"',
          ],
        ],
      },
    ],
  },
  {
    // The same edit as in scripts/boundary_demo, which asks the model and runs the test.
    // What comes of it is not told here: that is for the model to find.
    name: "Payment limit, one character",
    about:
      "One comparison changes. The function takes the same values, and the same code calls it.",
    files: ["shop/payments.py"],
    steps: [
      {
        title: "Change the comparison",
        told: "The rule compares in another way now. Press “Detect impact with AI” to ask the model what that does.",
        edits: [
          [
            "shop/payments.py",
            "if total > ONLINE_LIMIT:",
            "if total >= ONLINE_LIMIT:",
          ],
        ],
      },
    ],
  },
];
