# AI Impact

Edit files inside CodeAtlas and see what the edits could affect before you save. There are two ways to look at them, and the screen keeps them apart:

- **Static preview.** Follows rules, needs no AI model, and answers while you type.
- **AI detection.** A language model reads the edit and says what behaves differently. It is asked only when you press the button.

## Try it in two minutes

1. On the home page, choose **Small shop** under **Sample projects**. It comes with CodeAtlas (`backend/codeatlas/samples/shop`).
2. AI Impact opens with `shop/payments.py`. Use the buttons under **Try it**, or type the edits yourself.

### Payment limit: a repair across two files

| Step | What you see | Risk |
| --- | --- | --- |
| **Before.** Nothing is edited | `place_order` calls `check_payment` in `shop/checkout.py`, line 12, and the call fits | – |
| **1. Change the rule.** In `shop/payments.py`, `check_payment(total)` becomes `check_payment(total, limit)` and compares with `limit` | One finding: the call in `checkout.py` does not pass `limit`. It shows both versions of the definition, the call, and the way to `POST /orders`. A click opens the call | 57, High |
| **2. Repair the caller.** `place_order` passes `payments.ONLINE_LIMIT` | The same finding is under **Resolved**, with the line that repaired it. `POST /orders` stays listed, because the rule works differently now | 29, Medium |

`make repair-demo` proves that this is what really happens. It copies the shop to a temporary folder and runs its test there after each step: it passes, fails with `missing 1 required positional argument: 'limit'`, and passes again.

### Tax by region: a wider change

Choose **Tax by region** beside **Try it**.

| Step | What you see | Risk |
| --- | --- | --- |
| **1. Change a function.** `calculate_total()` now needs a region | `checkout.py`, `invoices.py` and a test no longer work. The effect goes on to `POST /orders` and `POST /invoices` | 72, High |
| **2. Fix the callers.** The checkout and the invoices pass the region | Only the test is still broken | 58, High |
| **3. Fix the tests** | Nothing is broken. The price still decides what is stored as an order | 31, Medium |

In step 1 the checkout still passes two values, so counting them finds nothing wrong. CodeAtlas compares the places: the discount now arrives as the region.

Other edits worth trying: delete `calculate_total`, rename it, change only a comment (risk 0), or leave a bracket open (a visible warning).

### Payment limit, one character: the edit that only shows in behaviour

Choose **Payment limit, one character** beside **Try it**. One comparison changes. The function takes the same values and the same code calls it, so no call breaks. Then press **Detect impact with AI**.

`make boundary-demo` runs a test of the rule on a copy of the shop: with the original, with the edit, and with the original put back.

## Detect impact with AI

This needs a language model, such as one from Groq ([SETUP.md](SETUP.md)). Without one the panel says that AI detection is not available. The static preview goes on working, and is never shown as AI.

1. Edit one or more files.
2. Tick the box. It names the model that your code is sent to. Nothing is sent before. If another model takes over, such as after you sign out, you are asked again.
3. Press **Detect impact with AI**.

**What the model gets.** The edited lines, the code around them in both versions, the callers up to a route or another entry point, the values that the code uses, and up to three tests nearby. That is about 9,000 characters at most. It can ask for more code once. **What the model was sent** lists every excerpt. The static preview's findings, scores and wording are never sent.

**What you get.** For each finding: what changes, an input that shows it, what happens to it in the original and in the draft, what it affects, the lines that show it, a test to run, and what the model assumes.

**What is checked.** CodeAtlas looks up each quote in the code that was sent, and each step of the call path in the map.

| Label | Meaning |
| --- | --- |
| **AI prediction · quotes checked** | Every line it cites exists in the version it names, the edited line is cited in both, and the call path leads from the edit to what it names |
| **AI hypothesis · needs verification** | A part of that could not be found. The finding says which |
| **Left out** | None of its quotes exist, or it describes the same outcome twice |

A checked quote shows that the code exists. It does not show that the conclusion is right. The test it recommends is marked **Not run**, because CodeAtlas runs nothing. Statements about probabilities, or about tests that were run, are removed.

**When you go on editing.** Each answer names the draft revision that it is about. After another edit it is greyed out and marked. A slow answer about an earlier draft never replaces one about a later draft.

**When the model reports no change.** That is its opinion and no proof. A failed or late answer says nothing about the edit, and the panel says so.

## Using it

- **Open the editor** with **Edit & Analyze** above any source file, or from Impact.
- **Edit several files.** Each keeps its draft while you switch, and after a reload. A dot marks an edited file. **Compare** shows the original beside the draft.
- **Results** follow when you pause typing. For a large project, untick **While I type** and press **Analyze changes**. Results older than your last edit are greyed out and marked.
- **Findings come first**: what no longer fits, what cannot be decided now, and what was repaired. Each line of evidence is marked **Draft** or **Original**, for the text it was read from. If the draft no longer has the line, a click shows it in the original.
- **Resolved is only said after a new check.** The call has to be found again and has to fit. A line that moved is still the same finding. While a file cannot be read, its findings are undecided, not resolved.
- **Reset file** and **Reset all** put the original back. Undo brings your draft back.
- **Click a file** in the list for the chain of steps that leads to it. Click a step to open its line. The graph lights the same chain. Arrows run from your edit outward, which is the opposite of who calls whom.
- **Keep the edits** with **Download patch** (for `git apply`) or **Save as new version**. A version is a separate project, and the original stays as it was. Your files on GitHub are never changed.

### Work on the files on your computer

Press **Open my folder** above the editor and choose the project's top folder. From then on you can edit in CodeAtlas, in your usual editor, or in both.

- **Your own editor.** Save a file there, and the report here follows within about two seconds. Every file that differs from the project is checked, up to the 40 changed last.
- **Here.** **Save to my folder** writes your edits to the files. The browser asks you first. Line ends stay as they were.
- **Both at once.** If a file changed on disk while you edited it here, CodeAtlas asks which text to keep. Nothing is overwritten.
- **What is sent.** The files stay on your computer. Only those that differ from the project are sent, to be checked like any other draft.

Following a folder needs Chrome, Edge or another browser built on Chromium. Firefox and Safari read the folder once: open it again after you save. New files are not checked until the project is added again.

This also works on a hosted copy whose firewall refuses requests for source code. The sample shop needs no folder there, because its text comes with the page.

## How the numbers are made

**None of them is a probability.** They follow fixed rules that were chosen by judgement and have not been compared with what past changes broke. They help to decide what to look at first.

### Estimated impact score of one file (0 to 100%)

Four factors multiplied. The screen lists them for each file. If several chains lead to a file, the strongest counts.

| Factor | Value |
| --- | --- |
| The edit | A link that no longer works 100%. Edit that cannot be read 80%, API address 80%, returned value 75%, stored data 70%, refusals 65%, logic or a constant 60%, a check, a permission or the handling of errors 60%, signature 50%, types 30%, an extra optional value 15% |
| Distance | 100% for the first step, then 70% of that for each further step |
| Kind of link | Calls 100%, inheritance and use 90%, web requests 80%, imports 70%, shared data 60% |
| Certainty | How sure CodeAtlas is of each link: 100% if the source states it, less if it was inferred |

**Certainty is also shown on its own.** It says how good the evidence is, not how likely a fault is.

### Project reach

The screen shows how many files could feel the edits, out of all indexed files, such as 3 of 15. Edited files are counted apart. The risk below uses only the first number. Files that only import an edited module are listed separately and do not count.

### Project risk (0 to 100)

How soon the edits deserve a careful look. Six parts added up:

| Part | Most | How |
| --- | --- | --- |
| Broken code | 35 | 25 for the first file that no longer works, 5 for each more. 35 if an edit cannot be read |
| Entry points | 20 | 20 times the highest estimate among the APIs, pages and jobs reached |
| Critical work | 15 | 8 if stored data is written, 7 if business rules are in or after the edit |
| Reach | 10 | 1 for each file downstream |
| Tests | 10 | The share of changed functions that no test reaches |
| Not known | 10 | 2 for each thing that could not be checked, and 5 more for unreadable code |

From 60 it is High, from 25 Medium. Anything broken or unreadable is High whatever the sum.

This is not the score of the change report, which rates code before you say what you will change. See [RISK.md](RISK.md) for that one.

## What it looks at

All edits are read together, so one can repair what another broke. The original graph finds the users of code that was removed or renamed; the edited graph finds new links.

| Noticed | Python | TypeScript, JavaScript, Java, Solidity | COBOL, FORTRAN |
| --- | --- | --- | --- |
| Added, removed, renamed code | Yes | Yes | Yes |
| Comments and layout have no effect | Yes | Yes | Yes |
| Signatures, and calls that no longer fit | Yes | Yes | No |
| Logic and returned values | Yes | Yes | As "how it works changed" |
| Checks, permissions and handling of errors that came, went or changed | Yes | By their words | By their words |
| Constants, imports, API addresses, tables | Yes | Where the language adapter finds them | Tables and files |
| Syntax errors | Yes | Yes. Java: brackets only | No, and the screen says so |

### How calls are checked

A call is compared with the definition by the rules of the language: position, name, default values, and lists that are handed over whole. A call is reported only if it certainly does not fit. If CodeAtlas is not sure where a call leads, or how many values it passes, it says so under **Not known**.

## What it cannot tell

- Whether a result is **right**. It sees that a calculation changed, not that it is now wrong.
- Names made up while a program runs, settings outside the project, and programs elsewhere that use its APIs.
- Calls it could not follow. They are listed under **Not known**, add to the risk, and are never taken as safe.
- Layer rules in `.codeatlas.yml` are not applied to edits on the hosted version.
- Drafts stay in the browser where you typed them. Up to 40 files, 1 MB each.
- Patches use plain line endings, so a file with Windows line endings may need `git apply --ignore-whitespace`.

## AI wording

This is the smaller use of a model, apart from **Detect impact with AI**. The summary of the static preview is written by rules and marked **Written offline, without AI**. If whoever runs CodeAtlas sets a model (see [SETUP.md](SETUP.md)), or you turned on your own GitHub Copilot on the hosted version, a button offers to have it reworded. It sends source lines to that model only after you tick a box to agree. The model gets numbered facts from the analysis. Sentences that cite none of them, name unknown code or state a percentage are dropped. It never sets a number.

## Privacy

- Your code is read as text and never run.
- **Detect impact with AI** sends parts of your code to the model that the box names, each time you press the button. The server checks that you may see the project and that you agreed, before it looks up any code. It keeps neither the code nor the answer.
- On the hosted version, imported projects and saved versions are kept in private storage under your account, and survive a new release. Nobody else can open them unless you share them.
- Drafts are stored in your browser. They are sent to CodeAtlas to be analyzed and are not kept there unless you save a version.
