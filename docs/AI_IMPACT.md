# AI Impact

Edit files inside CodeAtlas and see what the edits could affect before you save. The panel beside the editor begins with a summary:

| Part | Who says it | When |
| --- | --- | --- |
| **1. What is broken** | Static analysis | At once, while you type |
| **2. What will go wrong, and for which input** | AI prediction | After you press **Detect impact with AI** |
| **3. How to test it** | The tests that exist: static analysis. The suggested one: AI prediction | The first at once, the second with the AI's answer. **Write this test with AI** gives its code |
| **4. How to fix it** | AI prediction, checked by CodeAtlas | After you press **Fix with AI** |

- **Which other files are affected** stands in the first part, for every edit. It names each file with the line that ties it to your edit: files that cannot load, that no longer fit, that use the edited code directly, and that are reached through others. CodeAtlas follows imports, calls and other uses outward from the edit, without AI. A use that cannot be seen in the code, such as a field of an object whose type is not known, is missing from the list.
- **Which answer to go by** stands on top, for this very edit. See [below](#which-answer-to-go-by).
- **If the AI was not asked, did not answer or could not tell**, the summary says that. While something is broken it never says "no change".
- **A fix is offered only after CodeAtlas checked it.** One that did not pass is counted, not shown.

The details stand below the editor, over the whole width. Scroll down, or press a name in the bar **Results in detail**. In a wide window they are three columns side by side, and each scrolls by itself. In a narrow one they stand below each other.

- **AI answer.** A language model reads the edit. **Detect impact with AI** says what behaves differently. **Fix with AI** says what is wrong with the edit and writes the corrected code. It is asked only when you press a button.
- **Static analysis.** Follows rules, needs no AI model, and answers while you type.
- **Compared.** The answer of the AI beside the one of the static analysis, question by question, and how often each of them is right.

Below the columns stand the **Conclusion**, the full change report and the buttons to keep the edits. **Back to the code** leads up again, and so does a click on any place in the code.

## Try it in two minutes

1. On the home page, press **Try AI Impact**. It opens the small shop that comes with CodeAtlas (`backend/codeatlas/samples/shop`).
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

**What the model gets.** The edited lines and the code around them in both versions. Right after that comes the code that uses what you edited: the lines that import it and the lines that call it. Then the callers up to a route or another entry point, the values that the code uses, and up to three tests nearby. If the edit is in a value outside of any function, such as a list of names, the functions that use it are sent too. That is about 9,000 characters at most. It can ask for more code once. If it cannot tell, it gets more of the callers, if there are any, and is asked once more. For a definition that you took out, it is also told that the draft of that file has none of that name any more. **What the model was sent** lists every excerpt, and **Not sent, for lack of room** names the uses that did not fit. The static preview's findings, scores and wording are never sent.

**What you get.** For each finding: what changes, an input that shows it, what happens to it in the original and in the draft, what it affects, the lines that show it, a test to run, and what the model assumes.

**What is checked.** CodeAtlas looks up each quote in the code that was sent, and each step of the call path in the map.

| Label | Meaning |
| --- | --- |
| **AI prediction · quotes checked** | Every line it cites exists in the version it names, the edited line is cited in both, and the call path leads from the edit to what it names. For code that you took out, the line that still imports it counts as a step, and the draft has no line to cite |
| **AI hypothesis · needs verification** | A part of that could not be found, the edited line is not cited in every version that has it, or an edit of a shared value is judged without a word on what is assumed. The finding says which |
| **Left out** | None of its quotes exist, or it describes the same outcome twice |

A checked quote shows that the code exists. It does not show that the conclusion is right. The test it recommends is marked **Not run**, because CodeAtlas runs nothing. Statements about probabilities, or about tests that were run, are removed.

A finding can be about a call that nobody makes, such as one without a new parameter that every caller here already passes. It is set apart under **Matters only to code outside this project**, and is not counted as a change.

**When you go on editing.** Each answer names the draft revision that it is about. After another edit it is greyed out and marked. A slow answer about an earlier draft never replaces one about a later draft.

**When the model reports no change.** That is its opinion and no proof. If the static analysis knows of uses that no longer fit, the screen says so in the same place, and not "no change". A failed or late answer says nothing about the edit, and the panel says so.

**When the model could not tell.** Then the screen says exactly that. It is not the same as no change.

## Fix with AI

For an edit that went wrong: one that cannot be parsed, or that other code no longer fits. It also works on an edit that is only wrong in what it does, once **Detect impact with AI** has found that.

Try it: delete the first two lines of `calculate_total` in `shop/pricing.py`, tick the box and press **Fix with AI**. You get:

- **What your edit did**, compared with the original.
- **What is wrong with it.**
- **Corrected code**, as a comparison with your draft. The best repair comes first, and a second one if the edit can well be meant in another way. A repair can change several files, such as a caller.
- **What it breaks as it is now**, with the lines of the code that relies on it.

**Use this code** puts a repair into the editor. Undo takes it back. If an edit is left, the AI is then asked what it does now.

**What the model gets.** The same code as above, and what the parser and the check of all uses found wrong. So this answer is no second opinion on the rules, and it is not used in the comparison.

**What is checked.** Each repair is tried on a copy of your draft. It is offered only if the parser can read the result and every known use of the edited code fits. For Python that includes names that nothing sets any more, and results that are used and no longer returned. If a repair fails, the model gets the reason and one more try. After that it is left out, and the reason is shown. Quotes are looked up like those of a finding. The repaired code is not run, and nobody checks that it does what you want. Read it first.

## Which answer to go by

The summary begins with it, and the **Conclusion** below the columns repeats it with the figures that it rests on. It depends on the kind of the edit:

| Your edit | Go by | Why |
| --- | --- | --- |
| Has a syntax error | Static analysis | A parser found it. Nothing can run before it is repaired |
| Leaves a call, a use or an import that no longer fits | Static analysis | It looked up each use. The AI often names fewer. Read the AI for what somebody will notice |
| Fits everywhere, and may change a result | AI | It follows the values. The static analysis cannot tell whether a result changes. It lists what is connected |
| Fits everywhere, and the AI could not tell or found nothing that holds up | Neither: a test | Nobody followed the values |
| Changes only comments, layout or type hints | Static analysis | The same code runs as before |

- Before the AI was asked, it says whether asking is worth it.
- For the edits that we ran ourselves, it goes by who was right.
- It is advice for this kind of edit and no proof for yours. The shares behind it are in **Trust** and in [TESTING.md](TESTING.md).

### What only the AI can tell

Both notice that code was edited. In these cases the static analysis cannot say what comes of it, as it does not follow values:

| Kind of edit | An example that we ran, and the AI got right |
| --- | --- |
| A comparison moves by one | An order of exactly the limit is refused after `>` became `>=` |
| A number or formula | A late day costs 0.50 and no longer 0.25 |
| Another condition | One of two conditions is enough to borrow a book |
| The order of steps | An order is saved before its payment is checked |
| Which result comes first, or is left out | Colouring a graph begins with the nodes of the lowest degree |
| Another kind of error | A loan without a copy left raises `ValueError`, and nobody catches it |
| The same thing in other words | The query of a URL is sorted in one step, and nothing changes |

For the first six the static analysis does show what is connected. For the last one it warns without need. The AI is wrong now and then, so confirm it with a test.

## A test for your edit

If no test tries the input that the AI names, press **Write this test with AI** under **How to test it**. You get the file, where to save it, what to install and the command to run. It asks the model once more, or twice if the first test does not hold up.

- **What the model gets.** The same code as before, the test that it suggested, the first lines of the edited file, and the names of the packages that the project uses.
- **What is checked.** The test can be parsed, it expects something, everything it imports from the project is there, and it loads the file you edited. A test that fails one of these goes back once, and is not shown if it fails again.
- **The commands are not from the model.** CodeAtlas works them out from the project, such as its `package.json`. It never tells you to install a package that it does not know and that the project does not have, as a model can make up a name.
- **It was not run.** It should pass with the original code and fail with your edit. If you meant the change, correct what the test expects. Read it before you run it.
- **Edits to types only.** Types in TypeScript are gone when the code runs, so no test can notice such an edit. You get the command for the type check of TypeScript instead, and no model is asked.
- Python, TypeScript, JavaScript, Java and Solidity. For Java only the brackets and the class name are checked, and for Solidity its imports are not.

## AI and static analysis, compared

After **Detect impact with AI** both answers stand side by side:

| Question | AI | Static analysis |
| --- | --- | --- |
| Does anything behave differently? | Follows the values through both versions | Sees that code changed, not whether its result does |
| For which input, and what happens to it? | Names one, with the outcome before and after | Says nothing, unless a call no longer fits |
| Which uses do not fit any more? | Names those it noticed | Finds each one that it can follow |
| Where would somebody notice? | Routes, pages, jobs or programs where the difference shows | Everything that is linked with the edit |
| Which test would show it? | Often proposes a new one | Chooses among those that exist |

Each row says whether they agree. **The AI names fewer** means that it names some of the same places and nothing else. That is no contradiction. Agreement is a good sign and no proof: both can be wrong. Neither gets the other's answer.

**Right or wrong** is shown only for edits whose outcome is known, because the original and the edited code were run on the same inputs. Those are the edits of our test to the small projects, among them the guided example **Payment limit, one character**. For your own edits nobody ran anything, so the screen shows how often each side was right in our tests, large projects apart from small ones: see [TESTING.md](TESTING.md) and **Trust**. The AI is not always right. That is why its answer never stands alone.

## When a file has a syntax error

While you type, a draft often cannot be parsed for a moment. A missing quote is enough. A box below the summary says so, with the place, which can be clicked:

> Analysis incomplete — fix the syntax error in engine.py at line 35

- **The parser has the first word.** Each edit is checked by itself, about a quarter of a second after you pause. That also happens with **While I type** off. The answer names the draft revision, and is never used for another one.
- **What cannot load is certain.** A file with a syntax error cannot be imported, and neither can the files that need it. They are listed step by step, with the line of each import. The risk says **High until repaired**.
- **What the edit took away** is named, such as "The line that defines it was taken out, with 23 of its other 25 lines".
- **Fix with AI** writes the corrected code. **Repair without AI** puts back the lines around the error as they were before your edit, if that can be parsed.
- **What uses the code you edited** comes from the version before the error, and is marked so. So are the tests to run once it is repaired.
- **Detect impact with AI** works here too, so both answers can be compared for the same edit. The static analysis names the line and what cannot load. The AI says what somebody will notice of it. It is asked to look for code that cannot be read, and is not told that a parser found some, nor where. Go by the static analysis for the error itself.
- **Several files.** If one of them cannot be parsed, findings from the others stay and say which files they come from. The whole is still marked incomplete. A path that leads through the unreadable file does not count.
- **Older findings** are folded away while the error is there, under a line that names their revision.

Four kinds of statement are kept apart on the screen:

| Marked | Who says it | How sure it is |
| --- | --- | --- |
| Confirmed by a parser | Python's own parser, or the one for TypeScript, JavaScript and Solidity | The file cannot be read as it is. A parser can be older than the newest syntax |
| Parsed, and every known use fits | The parser and the static analysis, about a repair | It can be read and the calls fit. Whether it does what you want is not known |
| AI prediction or AI hypothesis | A language model | Its quotes were looked up. Its conclusion was not tested |
| Not run | Nobody | CodeAtlas never runs your tests |

If only CodeAtlas could not follow a file, and no parser confirms an error, the numbers say **Unknown**. Where a syntax error could go unnoticed, the summary says **Syntax not confirmed**: COBOL, JCL and FORTRAN have no check, and in Java only the brackets are checked.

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

They help to decide what to look at first. The project risk comes from trials. The estimated impact score of a file does not: it follows fixed rules that were chosen by judgement, and it is no probability.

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

**How likely the edit changes a result, times how far a mistake there spreads.** There are no points to add up. **Show how** gives the answers for your edit:

| Question | Where the answer comes from |
| --- | --- |
| How likely does the edit change a result? | Edits that we ran before and after. It depends on who said what: 97% when the AI found a change that holds up against the code, 77% when only the static analysis looked, 5% when the AI expects no change |
| How far would a mistake spread? | Small mistakes that we planted in CodeAtlas. The more files rely on the edited code, the more of them broke something in several places. COBOL has a trial of its own: there it counts who runs the program and who reads the data it writes. Those programs are also listed under the affected files |
| Would the harm stay after the repair? | Read from the code: whether stored data is written, or who may do something is decided |

So the risk moves when you press **Detect impact with AI**: its answer changes the first percentage.

From 50 it is High, from 33 Medium. If the harm would stay, it is one level higher. What is broken for certain is 100, and so is an edit that cannot be read. An edit that changes nothing that runs is 0, also if it gives a variable inside a function another name. If a file outside the map names the edited code, it is at least Medium. Missing tests and things that could not be checked are listed beside it and are not counted.

[RISK.md](RISK.md) has the trials, how well the score did, and what it does not show. The change report uses the same score for code that nobody has edited yet.

## What it looks at

All edits are read together, so one can repair what another broke. The original graph finds the users of code that was removed or renamed; the edited graph finds new links.

| Noticed | Python | TypeScript, JavaScript, Java, Solidity | COBOL, FORTRAN |
| --- | --- | --- | --- |
| Added, removed, renamed code | Yes | Yes | Yes |
| Comments and layout have no effect | Yes | Yes | Yes |
| Signatures, and calls that no longer fit | Yes | Yes | No |
| Logic and returned values | Yes | Yes | As "how it works changed" |
| Names that nothing sets any more | Yes | TypeScript and JavaScript | No |
| Results that are used and no longer returned | Yes | No | No |
| Checks, permissions and handling of errors that came, went or changed | Yes | By their words | By their words |
| Constants, imports, API addresses, tables | Yes | Where the language adapter finds them | Tables and files |
| Syntax errors | Yes | Yes. Java: brackets only | No, and the screen says so |

### Files that cannot load any more

In Python, an import of something that is gone stops the whole file. So does a use of it that runs while the file is loaded: a decorator, a base class, a default, an annotation, a line outside of all functions, or a call there of a function that needs it. A package also stops if a file still lists the name in `__all__` and the package passes everything on with `import *`.

It also stops every file that needs that one, whatever it imports from it. A file whose import stands inside a function loads, and fails when that function runs. It is listed too, but not counted. **Cannot load any more** lists them, each with the line that stops it. Every page or API in them is shown as not starting, also those that have nothing to do with the edit.

This is certain, so such a file counts 100% however far it is from the edit. The number of files says it too, such as "7 for certain, 55 possibly". The others have a link to the edit, and only fail if they get to the broken line. We checked this by deleting code from real projects and loading every file: see [TESTING.md](TESTING.md#is-it-right-about-what-a-deletion-breaks).

This is known for Python only. TypeScript, Java and the others find such a mistake when the program is built.

### Which tests to run first

1. **Fails for certain:** tests whose file cannot load, and tests that run the broken line whatever happens. Each says why.
2. **Tests with a way to the edit**, nearest first. They may pass all the same.
3. **A guess**, only if no test has a way to the edit: tests whose file loads the edited one and speaks of the same things.

**No test was found for** lists changed code that no test seems to run. It is left out while something is broken, as that comes first.

### Files that are not in the map

Some files are not read into the map: those over 1 MB, those in `build`, `dist` or `vendor`, notebooks, and languages without a parser. CodeAtlas still searches them for names. If one names what you edited, it is listed under **Not known** with its line, the result is not called complete, and the risk is not Low. This is a search for words. It does not say what happens in that file.

### How calls are checked

A call is compared with the definition by the rules of the language: position, name, default values, and lists that are handed over whole. A call is reported only if it certainly does not fit. If CodeAtlas is not sure where a call leads, or how many values it passes, it says so under **Not known**.

## What it cannot tell

- Whether a result is **right**. It sees that a calculation changed, not that it is now wrong.
- Names made up while a program runs, settings outside the project, and programs elsewhere that use its APIs.
- Calls it could not follow. They are listed under **Not known**, and are never taken as safe.
- Layer rules in `.codeatlas.yml` are not applied to edits on the hosted version.
- Drafts stay in the browser where you typed them. Up to 40 files, 1 MB each.
- Patches use plain line endings, so a file with Windows line endings may need `git apply --ignore-whitespace`.

## AI wording

This is the smaller use of a model, apart from the two buttons above. The summary of the static preview is written by rules and marked **Written offline, without AI**. If whoever runs CodeAtlas sets a model (see [SETUP.md](SETUP.md)), or you turned on your own GitHub Copilot on the hosted version, a button offers to have it reworded. It sends source lines to that model only after you tick a box to agree. The model gets numbered facts from the analysis. Sentences that cite none of them, name unknown code or state a percentage are dropped. It never sets a number.

## Privacy

- Your code is read as text and never run.
- **Detect impact with AI** and **Fix with AI** send parts of your code to the model that the box names, each time you press the button. **Use this code** asks for the impact of the repaired draft, so it sends code too. The server checks that you may see the project and that you agreed, before it looks up any code. It keeps neither the code nor the answer.
- On the hosted version, imported projects and saved versions are kept in private storage under your account, and survive a new release. Nobody else can open them unless you share them.
- Drafts are stored in your browser. They are sent to CodeAtlas to be analyzed and are not kept there unless you save a version.
