# A real change, step by step

> If I remove this payment check, which customer workflows could break, and which tests should I run first?

This follows one real pull request from [django-payments](https://github.com/jazzband/django-payments), a library that online shops use to take payments. It is pull request **#510**, "stripe: confirm a payment only once on redelivered webhooks", commit `21e88cd4d17779dc1b828a770a48bfd52337376d`.

## 1. The function to remove

When a customer pays, Stripe calls the shop to say so. `return_event_payload` in `payments/stripe/providers.py` (lines 225 to 241) checks the signature on that call. Without it, anybody could tell the shop that an order was paid.

## 2. Paste the change

Index the project at that commit, open **Impact → A diff** and paste a diff that deletes the function. `python scripts/regressions.py walk` writes one for you as `walk.patch`.

![The verdict: high risk, with the reasons](media/walkthrough-1.png)

The picture is from 27 December, when the score still was a sum of points. It is worked out in another way now: see [RISK.md](RISK.md).

## 3. What breaks

![Two APIs, step by step](media/walkthrough-2.png)

| Customer workflow | How it reaches the check |
| --- | --- |
| Stripe calls the shop's shared address | `/process/<variant>/` → `static_callback` → `get_token_from_request` → `return_event_payload` |
| Stripe calls the address of one payment | `/process/<token>/` → `process_data` → the Stripe `process_data` → `return_event_payload` |

Clicking a step opens the lines that prove it. Both paths are marked as partly inferred: which payment provider runs is chosen in the shop's settings, so CodeAtlas links every provider the project has.

## 4. Which tests to run first, and where the analysis stops

![Tests in order, then the calls that could not be followed](media/walkthrough-3.png)

The project has 135 tests. CodeAtlas lists 29. With the function deleted, the whole suite has **6 failures, and they are the first 6 on the list**. The first to catch it is `test_process_data_confirms_only_once_on_redelivery`.

The analysis stops in two kinds of places:

- `payment.save()`, line 283. Each shop brings its own payment model, named in its settings. Nothing in this code says what else happens when it is saved.
- `stripe.Webhook.construct_event()`, line 235. This is Stripe's own library, which is not read.

What breaks past these points is not in the report, and somebody has to look.

## Do it yourself

```bash
python scripts/regressions.py walk
```

This downloads the project at that commit, deletes the function, prints each step above and runs the tests before and after. It needs `uv` and Git. On a Mac the tests run without network and without access to your home folder.

This is one example, and a good one. [TESTING.md](TESTING.md#do-the-suggested-tests-catch-real-faults) has the figures for all the pull requests, including those where CodeAtlas missed.
