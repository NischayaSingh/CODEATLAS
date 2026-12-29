# What the risk score is based on

Risk is how likely something goes wrong, together with how much harm it does. That is the usual definition ([NIST SP 800-30](https://csrc.nist.gov/glossary/term/risk)). CodeAtlas works out both and multiplies them. Nobody hands out points.

**Risk = how likely × how far**

| Question | Answer | Where it comes from |
| --- | --- | --- |
| How likely does the edit change a result? | A percentage | Edits that we ran before and after |
| How far would a mistake spread? | A percentage | Mistakes that we planted in CodeAtlas |
| Would the harm stay after the repair? | Yes or no | Read from the code |

In the **Impact** view nobody has made an edit yet. There the first answer is taken as 100%: *if* somebody makes a mistake here, how far does it go? In **AI Impact** there is an edit, so all three are answered.

A score of 40 means: of 100 mistakes in code like this, about 40 break something in several places.

## The level

| Score | Level | In words |
| --- | --- | --- |
| 50 and more | High | More of such mistakes spread than not |
| 33 to 49 | Medium | At least one in three spreads |
| Less than 33 | Low | Fewer than one in three spread |

Three things go before the estimate:

- **What is known to be broken is 100 and High.** Other code still uses what is gone, a file cannot be read, an API breaks its promise, stored data is dropped, or a layer rule of the project is broken. These are looked up and not guessed.
- **An edit that changes nothing that runs is 0.** That is a comment, the layout, or another name for a variable that only one function knows.
- **Harm that stays counts one level more.** Repairing the code does not bring back wrong stored data, nor undo what somebody saw whom a broken check let in. So code that writes stored data, or decides who may do something, goes from Low to Medium or from Medium to High.

## How far would a mistake spread?

We learned this by breaking CodeAtlas on purpose, on 29 December 2026.

1. We picked 481 functions of CodeAtlas at random and planted one small mistake in each, in a copy. A `<` became `<=`, a `+` became `-`, a result became `None`, a call was left out.
2. After each mistake we ran the tests of CodeAtlas that use this line, 492 tests in all.
3. A mistake **spread** when tests in two or more files noticed it. That was so for 196 of the 481.
4. Before all that, CodeAtlas had counted how many other files rely on each function, directly or through others. Tests are not counted.

Left out are 19 mistakes in CodeAtlas after which the tests never ended, so nobody could count who notices them.

The more files relied on the spot, the more often the mistake spread:

| Other files that rely on it | Mistakes planted | Spread to several places | What the score says |
| --- | --- | --- | --- |
| 0 to 3 | 144 | 31% | 31% |
| 4 to 9 | 138 | 38% | 39% |
| 10 or more | 199 | 49% | 49% |

Three groups of about the same size. Of the 28 mistakes in code that no other file seemed to use, 11 spread all the same, mostly in the Python parser: CodeAtlas picks its parsers from a table, and the map does not follow that.

The score is a curve through these results (logistic regression, with two numbers learned):

`share = 1 / (1 + e^-(-1.054 + 0.3094 × ln(1 + files)))`

### Does it hold for code it has not seen?

If you pick one mistake that spread and one that did not, how often does the score rate the first one higher? A coin toss gets 50%.

| Project | Mistakes planted | Spread | Our old points | The score now |
| --- | --- | --- | --- | --- |
| CodeAtlas | 481 | 196 | 48% | 59% |
| networkx | 144 | 51 | 46% | 69% |

For CodeAtlas, each file was scored with what was learned from the other files. From networkx nothing was learned at all. It is a library by other people for something else, and the order holds there too. There the score is too low rather than too high:

| Other files that rely on it | Mistakes planted | Spread to several places | What the score says |
| --- | --- | --- | --- |
| 0 to 3 | 112 | 27% | 26% |
| 4 to 9 | 16 | 50% | 40% |
| 10 or more | 16 | 81% | 49% |

We also tried the number of functions, of direct users and of entry points, users counted by distance, and the length and complexity of the code. The number of files is the simplest, and none of the others was clearly better. Length and complexity were no help at all. We looked at both projects for that choice. So networkx is new to the two numbers, and not to the choice of what to count.

## How likely does an edit change a result?

[TESTING.md](TESTING.md) describes edits that we ran before and after, on small and large projects. So we know which of them really changed a result, and what had been said beforehand.

| What was known | A result changed | Used in the score |
| --- | --- | --- |
| Other code no longer fits, looked up in the code | Certain | 100% |
| The AI found a change, and its quotes held up | 118 of 121 | 97% |
| The AI was not asked, and the code was changed | 119 of 153 | 77% |
| The AI expects no change | 1 of 35 | 5% |

One edit that did and one that did not are added to each row before the percentage is worked out. So a few right answers never make it certain.

This is why the risk moves when you ask the AI: its answer makes a change of behaviour more likely or less.

## What it does not show

- It is a guide to what to look at first, and no forecast. Many mistakes in code that much relies on are harmless, and some in quiet code are not.
- That tests notice a mistake in several places is not the same as harm to a customer.
- That harm which stays counts one level more is our rule. It was not measured. Neither were the limits of 50 and 33: they are where "most" and "one in three" begin.
- Both projects are written in Python. For the other languages the same curve is used, and that was not tested.
- Most of the edits behind the first question were made by us, and more of them change something than usual.

## How to repeat it

```bash
PYTHONPATH=backend .venv/bin/python scripts/mistake_accuracy.py --project codeatlas --count 500
PYTHONPATH=backend .venv/bin/python scripts/mistake_accuracy.py --project networkx --count 160
PYTHONPATH=backend .venv/bin/python scripts/mistake_accuracy.py --learn
```

Every planted mistake is in `scripts/mistake_accuracy.json`, with how many test files noticed it. `--learn` works out the two numbers again from that file, in a second.

## What came before

Until 28 December 2026 the score was a sum of points, such as 25 for a long function and 20 for a write to stored data. We chose most of these points ourselves, and nobody could say why it was 25 and not 15.

On 26 December 2026 those points were compared with later bug fixes in seven open-source Python projects: Flask, Healthchecks, NetBox, Paperless-ngx, Redash, Starlette and Wagtail, with 28,605 functions, of which 1,213 were changed by a later bug fix. Two things came out of it that still hold:

- **Long functions were repaired more often later**, and so was code that had changed in the last year. Length alone ranked later repairs better (0.74, where 0.5 is a coin toss) than all points together (0.71). That says where mistakes happen, and not how far they go. So the report says it as a note, and it is not in the score.
- **A missing test said little about later repairs.** Functions without a test were repaired about as often as the others. The report still names each missing test, because without one nobody is told when something goes wrong.
