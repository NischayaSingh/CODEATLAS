# Testing, accuracy and performance

Figures measured on one development Mac on 13 December 2026 unless another date is given.

## Automated checks

| Command | What it does |
| --- | --- |
| `make check` | Regenerates the API client, lints, checks formatting, runs the backend tests and builds the web app |
| `cd frontend && node --test tests/*.test.mjs` | Layout tests for the atlas and the 3D map, and the panels of AI Impact, rendered as a visitor sees them |
| `make repair-demo` | Makes the two edits of the [guided repair](AI_IMPACT.md) in a copy of the sample shop, runs its test after each, and compares that with what the analysis says |
| `make boundary-demo` | Changes one comparison in a copy of the sample shop and runs a test with an order just below, exactly at and just above the limit. With `AI=1` it asks the language model first and records the answer before the test |
| `python scripts/selection_accuracy.py [FOLDER ...]` | Whether **Detect impact with AI** is sent the code that uses what an edit takes out. Asks no model |
| `python scripts/deletion_accuracy.py` | Deletes random functions and classes in copies of nine large projects, really loads every file, runs the tests of CodeAtlas and networkx, and compares that with what the static analysis says. Asks no model |
| `python scripts/edit_accuracy.py` | Makes 88 edits in copies of five large and two small projects, runs both versions, and compares that with the static analysis. With `--ai` it asks the model too, at most `--most` questions |
| `python scripts/mistake_accuracy.py --project codeatlas` | Plants small mistakes in copies of CodeAtlas or networkx, runs their tests, and learns from it how far a mistake spreads. The risk score is based on that. Asks no model |
| `python scripts/cobol_accuracy.py --run` | Plants small mistakes in copies of the COBOL programs of CardDemo, runs its batch jobs in order and compares what comes out. `--learn` works out the numbers of the risk score for COBOL. Needs GnuCOBOL. Asks no model |
| `python scripts/repair_accuracy.py --times 3` | Has the model correct 16 broken drafts and compares the result with the expected code |
| `python scripts/codeatlas_check.py` | Shows what the AI buttons said about the code of CodeAtlas itself. `--ai` asks the model that is set up, and `--run` runs the tests that it wrote, in a sandbox |
| `make acceptance` | Walks the demo API route three times (after `make demo`) |
| `make benchmark` | Indexes 1,000 files and times a one-file edit |

Latest results (29 December): `make check` passed with 539 backend tests (8 more were skipped); 71 frontend tests passed; `make repair-demo` and `make boundary-demo` passed. The acceptance walkthrough last passed three times in a row on 26 December.

### How often the AI is right about an edit

We make edits, run the original and the edited code on the same inputs, and so know what each edit does. Then we ask.

**Small projects.** Measured on 28 December with GitHub Copilot, which chose `gpt-6-luna` for nearly all answers: 34 edits to two small Python projects. **Detect impact with AI** was asked three times about each, 102 times in all. The static analysis answers the same each time.

| | Sample shop, 15 edits: AI | Static analysis | Lending desk, 19 edits: AI | Static analysis |
| --- | --- | --- | --- | --- |
| Sees that something changes | 35 of 36 | 36 of 36 | 42 of 42 | 42 of 42 |
| Sees that nothing changes | 9 of 9 | 0 of 9 | 15 of 15 | 3 of 15 |
| Names an input, and what happens before and after | 35 of 36 | says nothing | 40 of 42 | says nothing |
| Names each affected place, and no other | 42 of 45 | 30 of 45 | 57 of 57 | 48 of 57 |

- **The shop was used to improve the question** to the model, so its figures flatter. **The lending desk was kept back:** no answer about it was read before the question was final.
- **What the numbers do not show.** Both projects are small, in Python, and written by us. Other models, such as the one from Groq on the public site, were not measured. Expect less there.
- **The answer key was corrected** after the first answers: in some cases the model named a real difference that our inputs had missed. We added those inputs and ran the code again. One pattern that recognises a right answer was made stricter.
- **It still misses.** The edit it did worst on turns a sum into a loop, which differs only for very large and very small prices together. One answer saw no difference, and two named a second place where our inputs showed none. In a later try in the app, it reported a call without the new parameter that nobody in the project makes. Such findings are now set apart. This changed none of the figures above.
- The edits, the keys and all answers are in `scripts/edit_accuracy/`.

These answers were given before the request was changed on 28 December to send the users of deleted code first. The app says so beside the figures.

**Large projects.** On 28 and 29 December we asked about 54 edits to five real projects, once each. 13 of them change nothing. 6 are in TypeScript, the others in Python. All five are on the computer after the setup, so nothing was downloaded. Excerpts of these five were sent to GitHub Copilot, and no other project.

| | AI | Static analysis |
| --- | --- | --- |
| Sees that something changes | 41 of 41 | 41 of 41 |
| Sees that nothing changes | 10 of 13 | 0 of 13 |
| Names an input, and what happens before and after | 40 of 41 | says nothing |
| Names each affected place, and no other | 36 of 54 | 32 of 54 |

| Names each affected place, and no other | Files | Edits | AI | Static analysis |
| --- | --- | --- | --- | --- |
| networkx | 583 | 12 | 9 | 6 |
| CodeAtlas itself | 360 | 12 | 12 | 8 |
| SQLAlchemy | 258 | 10 | 5 | 4 |
| Pygments | 343 | 10 | 3 | 6 |
| Hugging Face Hub client | 185 | 10 | 7 | 8 |

- **Nothing is trained.** No model learns from these edits. They measure how often each side is right, and show us which rules to repair.
- **54 edits are a sample.** The app shows beside each share where the true one likely lies. 10 of 13, for one, can stand for anything from half to nine in ten.
- **What a right answer has to name** was written down before a model was asked. Four patterns were too narrow, and are marked in `large.py` and `libraries.py`. In each case running the edit bears the answer out. Without that, the third row would be 36 of 41.
- **The grading of places was changed twice.** Before the answers about the last three projects were read, a function on the checked path of a finding began to count as named, and for the rules the class around what they reach. By the first grading the AI had 7 of 12 in networkx and 7 of 12 in CodeAtlas. After reading those answers, the edited code itself began to count too, as it already did for the rules. That gave the AI 2 of its 36.
- **The question to the model was not changed** after reading any of these answers. **Some rules were:** they now follow decorators, functions that return a function, and metaclasses. That came from looking at the edits to the three new projects, so in another project the rules may score lower.
- **An edit in two kinds.** After 5 of the 54 something no longer fits. There the static analysis names all places 4 times and the AI 3 times. After the other 49 everything fits. There the AI knows 46 times whether anything changes, and the static analysis 36 times. The advice **Which answer to go by** follows from this, and `test_trust.py` fails if the figures no longer support it.
- **To repeat it:** `PYTHONPATH=backend .venv/bin/python scripts/edit_accuracy.py --save` scores the kept answers and asks nothing. With `CODEATLAS_MODEL=copilot` and `--ai --most 40` it asks about edits without an answer.

### Is the AI sent the code that an edit can break?

A model can only find what it is shown. `python scripts/selection_accuracy.py` makes random edits in memory, on indexed projects or on any folder, and checks whether code that uses the edited code is in the request. It asks no model. Measured on 28 December:

| Edit | 11 projects: before | After | 12 other libraries: before | After |
| --- | --- | --- | --- | --- |
| Delete a function | 151 of 232 | 232 of 232 | 138 of 293 | 293 of 293 |
| Delete two neighbours | 93 of 208 | 208 of 208 | 152 of 287 | 287 of 287 |
| Delete a class | 60 of 128 | 126 of 128 | 90 of 257 | 255 of 257 |

It counts an edit if at least one use is sent. When a class has many uses, not all of them fit: 324 of 431 in the 11 projects, and the other 107 were named to the model. The libraries were not used to improve the selection, except for one fault that they showed. The uses are those that the map knows, so this does not measure what the map misses. It also does not say whether the model then draws the right conclusion.

### How often the corrected code is right

Measured on 28 December, with the same model. 16 drafts were left broken or half done: lines deleted, a bracket or colon lost, a function renamed in one place only. For each we wrote down what the code should be afterwards. **Fix with AI** was asked three times about each.

| | Drafts | Answers | First repair as expected | One of its repairs as expected |
| --- | --- | --- | --- | --- |
| Sample shop, used while building it | 8 | 24 | 24 | 24 |
| Lending desk, kept back | 8 | 24 | 23 | 24 |

- The one other answer filled in a half-typed condition with a rule of its own, and offered the original as the second repair.
- Two earlier rounds on the shop gave 15 and 14 of 16. One repair had left out a `return`, and passed our check. The check now notices that, and the question asks to follow a new name instead of keeping both.
- The repairs were compared as parsed code. They were not run. TypeScript was tried by hand on a few drafts, and other languages were not tried.

On 29 December the AI buttons were tried on the code of CodeAtlas itself, with GitHub Copilot. **Fix with AI** brought back the original code for 5 of 5 broken Python drafts. **Write this test with AI** wrote 5 tests that passed our checks. They were read and not run: 4 look right, and 1 expects what the edit does instead of what the original does. So read what a test expects. The TypeScript code was not tried, and neither was a model of Groq.

### Drafts with a syntax error

Tried on 28 December on CodeAtlas's own source (314 files), in Chrome with GitHub Copilot. In `engine.py` the line `"site-packages",` was replaced by a lone quote. The parser reports an unterminated string literal at line 35.

| | At first | Now |
| --- | --- | --- |
| Files it could affect | 0 of 314 | 82 of 314: they cannot load without `engine.py` |
| Risk | 49, High | 52, High until repaired |
| Uses that no longer fit | "Nothing was found that no longer fits" | The files that cannot load, each with the line of its import |
| Tests | "No existing test reaches this edit. 220 more reach it." | Those to run once it is repaired, from the version before the error |
| AI | Was asked what the broken draft does, and answered as if it ran | Corrects the code. Its impact is asked for after that |

- **A real case.** In a project of 17 files, 24 lines of a function were deleted by mistake. With GitHub Copilot the first answer, after about 20 seconds, said which function was gone, named the function and the API address that need it, and put back the original text.
- **Original line back:** the warning goes, and there is nothing to report.
- **Whole line taken out:** the draft can be parsed. The rules find 89 files, and the model may be asked.
- **Two files, one of them broken:** the finding from the readable file stays.
- `test_syntax.py`, `test_mending.py`, `test_versus.py` and `syntax.test.mjs` cover these cases without a real model.
- **Not tried:** Groq with this version.

### Is it right about what a deletion breaks?

This asks no model. `python scripts/deletion_accuracy.py` picks a function or class that other code uses, at random, and deletes it in a copy of the project. Then two things are really done, before and after: every Python file is loaded, and the project's own tests are run. That is compared with what AI Impact says.

Measured on 29 December in nine large projects, 20 deletions in each. The rules were improved with other deletions, picked before. The ones below were picked and run after that.

| Project | Files | Names every file that cannot load, and no other | Files that really could not load, and were named |
| --- | --- | --- | --- |
| CodeAtlas | 360 | 20 of 20 | 244 of 244 |
| networkx | 583 | 20 of 20 | 8,101 of 8,101 |
| SQLAlchemy | 258 | 17 of 20 | 2,449 of 2,723 |
| Pygments | 343 | 20 of 20 | 265 of 265 |
| Hugging Face Hub | 185 | 20 of 20 | 539 of 539 |
| Pydantic | 106 | 19 of 20 | 240 of 241 |
| aiohttp | 54 | 19 of 20 | 457 of 509 |
| botocore | 77 | 20 of 20 | 212 of 212 |
| MCP SDK | 110 | 20 of 20 | 1,404 of 1,404 |
| **Together** | **2,076** | **175 of 180** | **13,911 of 14,238** |

No file was named that did load. CodeAtlas and networkx have their tests with them, so those were run too:

| | CodeAtlas | networkx |
| --- | --- | --- |
| The first test to run really failed | 15 of 20 | 20 of 20 |
| One of the first three really failed | 16 of 20 | 20 of 20 |
| Tests that "fail for certain" really failed | 43 of 43 | 85 of 85 |

- **What it still misses.** SQLAlchemy loads the parts for each database by a name that is put together while it runs, and wraps some functions in decorators several times. In aiohttp a compiled file imports what was deleted, and CodeAtlas reads no compiled files. In Pydantic it is a class that another class makes.
- **One deletion without a warning.** In Pydantic, one of several `@overload` lines of a function was taken out. They are for type checkers, and nothing changes when the program runs.
- **SQLAlchemy was run a second time.** Some of its files come with a compiled copy, and Python loads that one instead of the edited file. So the first run did not measure the edit. The compiled copies are now left out.
- **What these projects showed us.** A project may have a file with the name of a module of Python, such as `types.py`. CodeAtlas took `import types` in its other files for that file. This made 191 wrong links in Pydantic, 174 in SQLAlchemy and 54 in Hugging Face Hub. Now there are none.
- **What was wrong.** A file that uses its own deleted class while it loads, such as in an annotation, was not counted. Nor was one that calls a function which makes a table of what is gone, nor a package that passes on everything a file lists in `__all__`. Taking `isolates` out of networkx stops all 540 files that could be loaded, and CodeAtlas had named none.
- **The tests to run first** were often some that still pass. Now those that fail for certain come first, and say why. A test without a link to the edit is offered only as a guess, and marked so.
- **What it does not show.** All nine projects are in Python. A test that is suggested because it has a way to the edit can still pass, as it need not get to the broken line.
- Annotations are read when a file loads, as Python does up to version 3.13. From 3.14 on they wait, so a file whose only use is in an annotation may load there.

### Code that is taken out of CodeAtlas itself

Measured on 29 December on this project (340 files). The edits were made in memory. Who really uses the code was looked up with Python's own parser, apart from CodeAtlas.

| Taken out | Files that use it | Named by the static analysis | Files that cannot load, by Python's imports and by CodeAtlas | Shown to the AI | GitHub Copilot |
| --- | --- | --- | --- | --- | --- |
| `uses`, of which another file has one too | 2 | 2 | 42 and 42 | 2 | Right, named 2 |
| `check` and `stopped` | 5 | 5 | 42 and 42 | 5 | Right, named 5 |
| The class `Syntax` | 4 | 4 | 42 and 42 | 4 | Right, named 4 |
| `gap` and `compare`, in two files | 8 | 8 | 57 and 57 | 8 | Right, named 6 |
| The last three together | 11 | 11 | 57 and 57 | 11 | Right, named 11 |

- **At random.** 200 functions and classes that other files use, in two rounds of 100. Before the changes of that day, 3 of the first 100 gave no warning: `java.parse`, `fortran.parse` and `script.parse` stand in a table of parsers and are never called there. One more did not name every file. Now all 200 give a warning, and each file that uses the code is named.
- **What was wrong.** Code of another file that is used without a call was not linked. An import of a value, such as `from api import app`, did not lead to its file, nor did `from app import app`. And a file was not counted as unable to load if it was first reached through an import inside a function. That left out 7 or 8 files in each case.
- **The AI** was asked once for each case, so this shows that it can and not how often it does. "Right" means that it said which import fails and what stops, and nothing untrue.
- `test_own_source.py` repeats the five cases and eight random ones, without a model.

### GitHub Copilot on projects of your own

Tried on 28 December with a real Copilot plan, on CodeAtlas itself added from GitHub, on Flask and healthchecks added as ZIPs, and on the Java and COBOL demos.

| | Before the changes of that day | After |
| --- | --- | --- |
| Questions whose answer was shown | 8 of 9 | 10 of 10 |
| Runs of **Detect impact with AI** that gave a finding | 0 of 2 | 6 of 6, on four edits |

On a fifth edit, in Flask, Copilot said that it could not tell from the code it was sent. The questions before and after were different ones, and few, so these figures are no accuracy measure. An answer is shown when the code it cites exists. Three answers were compared with the source by hand: two were right, and one list of COBOL programs missed two that write to the same file under another name. Django (15 MB as a ZIP) is refused on the hosted copy because its map is too large.

### AI detection: what was run, and what was not

Measured on 28 December.

- **The test.** `make boundary-demo`: the original passes all three orders. With the edit, only the order exactly at the limit fails: `assert 'refused' == 'accepted'`. With the original back, all three pass.
- **The request.** Sent with the real LiteLLM library to a stand-in for Groq on this Mac. It carries the edited lines, both versions and the strict form of the answer.
- **The checks and the screen.** Tested with prepared answers: good ones, made-up quotes, a slow answer, a used-up limit, no answer and no model.
- **A real model.** GitHub Copilot found the change in the app on 28 December, in 12 seconds. `make boundary-demo AI=1` records a run. How often it is right is measured [above](#how-often-the-ai-is-right-about-an-edit).

## Accuracy

Until 26 December this page showed 100% for every language. That was true, and it meant little: the score came from tiny projects we had written ourselves. Those are still run, to notice when a change breaks something. The figures below were measured on 27 December on code we did not write, against answers we did not write.

- **Right** (precision): of the calls CodeAtlas draws, how many are real.
- **Found** (recall): of the real calls, how many CodeAtlas draws. The others are missing from the map.

| Language | Right | Found | Measured on | Who says what is right |
| --- | --- | --- | --- | --- |
| Python | 94% | 56% | 26 real packages, 7,616 calls | [PyCG macro-benchmark](https://github.com/vitsalis/PyCG), published call graphs |
| TypeScript and JavaScript | 98% | 91% | 7 real projects, 36,743 calls | The TypeScript compiler |
| JavaScript, tricky cases | 96% | 51% | 126 tiny programs | SWARM-CG, a research benchmark |
| Solidity | 99% | 92% | 5 real projects, 29,342 calls | The Solidity compiler |
| Java, tricky cases | cannot be told | 50% | 109 tiny programs | CATS, a research benchmark |
| COBOL, FORTRAN | not measured | not measured | | We found no published answers |

The **Trust** view shows the same numbers, read from the files the scripts write.

COBOL has no such figure, but one part was counted on 28 December. CardDemo has 157 statements that begin with `READ`, `WRITE`, `REWRITE` or `DELETE`. 149 of them now lead to their file. Three of the others delete from a table, and are read as SQL. Five write a record whose layout stands in a copybook, in a program with several such files, so the file is not known. Before that day a `WRITE` to a file was mostly missed, because it names the record and not the file.

### How the rules were improved

CodeAtlas follows rules. There is no trained model, so nothing was "trained" on papers. The benchmarks were used to find which kinds of call the rules got wrong. To keep the score honest, the code was split first:

| | Rules improved by reading these mistakes | Never looked at, and reported above |
| --- | --- | --- |
| Python | 34 packages: 96% right, 50% found | 26 packages, picked by a hash of their names |
| TypeScript and JavaScript | 5 projects (hono, ky, redux, zod, zustand): 99% right, 87% found | 7 projects (axios, date-fns, express, h3, immer, p-queue, query) |
| Solidity | none | all 5 (OpenZeppelin, PRBMath, Solady, Solmate, Uniswap v4 core) |

On the 26 Python packages the rules before this work were about 87% right and found 47%.

A function that is only handed over, such as a click handler, used to be drawn as a call. It is now a link of its own, *refers to*. Impact follows both.

### What these figures do not show

- **Python misses more than two in five calls.** The language rarely states types, and CodeAtlas leaves a call out when nothing says where it leads. A short impact list is not proof that nothing else is affected.
- The TypeScript compiler cannot name the target of 10,885 more calls in those 7 projects. They are left out, neither right nor wrong.
- The JavaScript tricky cases were also used to improve the rules, so expect less on new ones.
- The Java programs mostly hide the target on purpose, through reflection for example. Ordinary Java has not been measured. Their answers list only the calls each program is about, so "right" cannot be told.
- Only calls are scored. Routes, database access, imports and business rules are not.

### Do it yourself

This downloads about 80 projects at fixed versions. Their code is only read, never run.

```bash
python scripts/accuracy_sources.py /tmp/accuracy
export PYTHONPATH=backend
.venv/bin/python scripts/accuracy.py python /tmp/accuracy/python --benchmark /tmp/accuracy/benchmarks/PyCG
.venv/bin/python scripts/accuracy.py ts /tmp/accuracy/ts-unseen
SOLC=/path/to/node_modules/solc .venv/bin/python scripts/accuracy.py sol /tmp/accuracy/sol
```

Solidity needs the compiler: `npm install solc@0.8.39` in any folder. Add `--save FILE` to write the numbers down and `--show` to list every mistake.

## Do the suggested tests catch real faults?

The change report lists the tests to run again, most likely to fail first. To see whether that list is any good, 45 merged pull requests from five open-source Python projects were undone one at a time, keeping their tests. That brings back the exact fault each one fixed. The whole test suite then says which tests notice.

| Way of choosing tests | First five include a failing test | Tests chosen, typically | Failing tests it chose | Chose no failing test at all |
| --- | --- | --- | --- | --- |
| CodeAtlas | **82%** | 55 (17% of the suite) | 86% | 3 of 45 |
| By folder: every test in the folder that matches the change | 18% | 553 (100%) | 100% | 1 of 45 |
| By file name: tests named after a changed file | 16% | 5 (1%) | 9% | 29 of 45 |

The other two ways have no order, so their first column is the chance that five tests picked at random from their choice include a failing one.

| Project | Pull requests | First five include a failing test | Chose no failing test |
| --- | --- | --- | --- |
| django-payments | 10 | 10 | 0 |
| Click | 10 | 9 | 0 |
| Werkzeug | 10 | 9 | 0 |
| Flask | 10 | 7 | 0 |
| django-oscar | 5 | 2 | **3** |

### Where it misses

- **CodeAtlas missed at least one failing test in 9 of 45 pull requests, and all of them in 3.** Run the whole suite before a release. The list is for finding a fault early.
- All three complete misses are in django-oscar. Its tests open pages by address, and the project puts its classes together at run time, so no path from test to code can be read from the source. Expect the same in other projects built this way.
- The folder rule missed in only one pull request, because it runs nearly everything: in 36 of the 45 it chose the whole suite, since these projects keep their tests in one folder. Where tests are split by folder it would choose fewer.

### How the experiment was kept fair

- **Order settled first.** The way tests are ordered was worked out on 12 pull requests from two other projects (Jinja and marshmallow, 75% there), then frozen before the five projects above were run. It joins distance in calls with shared words, as compared in Peng, Shi and Zhang, *Empirically Revisiting and Enhancing IR-Based Test-Case Prioritization* (ISSTA 2020).
- **One later change.** While writing the [walk-through](WALKTHROUGH.md), which uses django-payments, two rules for following calls were added. All 57 pull requests were then run again with them. Every figure in the first table came out the same, except that the typical share of the suite rose from 17% to 19%.
- **How they were picked.** The newest merged pull requests that change both source and tests, up to ten a project, and five for django-oscar because its suite is slow. 19 were passed over: in 15 no test notices the change, 2 merge one branch into another, 1 changes no source, and in 1 more than half of all tests fail.
- **What it does not cover.** Only Python. Only faults that a test already catches. Only changes that came with a test, which makes the right test easier to find than for an ordinary change.

### Do it yourself

Every pull request, commit and result, including those passed over, is in [regressions.json](regressions.json).

```bash
python scripts/regressions.py report        # the table, from the saved results
python scripts/regressions.py run --again   # run all the test suites, several hours
python scripts/regressions.py walk          # one pull request, step by step
```

It needs `uv` and Git, and `gh` to look for new pull requests. The test suites are other people's code: on a Mac they run without network and without access to your home folder.

### Calls through objects

An earlier step, measured on 26 December: following declared types resolved 533 more calls on Healthchecks and 401 more on Django, and removed 57 links on Django that were wrong (a mixin's `super()` call linked back to itself). These gains were checked by reading random samples, not by labelling every link.

### Where links lead in real projects

The **Trust** view reports this for any repository. Measured on 27 December.

| Project | Links | Proven from source | Inferred | Outside the code | Target not known |
| --- | --- | --- | --- | --- | --- |
| banking-java | 47 | 53% | 0% | 47% | 0% |
| django, all 2,988 files | 163,045 | 48% | 6% | 19% | 27% |
| healthchecks | 19,665 | 30% | 7% | 40% | 23% |

"Proven" means followed to a symbol in the project by a rule that is almost always right. The scores above say how often.

### Known gaps

- Calls decided at run time are linked as inferred when the choices are in the code: a table of functions, `getattr` with a fixed prefix, a task queue. When the name comes from input or configuration they stay unresolved. No reader can list all of these. For Python, `codeatlas trace` records the ones that happen in a run.
- A value whose type is never declared is not guessed.
- Calls into outside libraries are recorded, but not followed into the library.
- Java, COBOL and FORTRAN are read by our own parsers, which cover common constructs and not the whole grammar. Java calls that depend on generics or lambdas can be missed.
- Whether a test checks a result is judged from its words. A test with an unrelated check still counts as one.
- Tests are tied to an API by the address they request. An address built at run time, or a prefix added elsewhere, can be missed or matched to the wrong route. 117 of 143 Healthchecks endpoints have at least one such link.
- Business rules are read from refusals, messages and arithmetic. A rule kept in configuration, a database or a form library is not listed.
- New code in a pasted diff is not analysed until the diff is applied and the project is read again. A deleted function is reported through the code that still names it.
- A deleted or moved file is matched to its users by their import statements. An import built at run time is missed.
- TypeScript types are not worked out as the compiler does, so a method on a value of unknown type is not linked. Vue and Svelte files are not read.
- Go, Ruby, C# and other languages are counted and reported, but not read.
- The risk score is a guide. [RISK.md](RISK.md) says how it was learned and how often it was right.

## Performance

| Measurement | Result |
| --- | --- |
| First index of 1,000 Django files (24,582 symbols, 50,486 relationships, no parse errors) | 3.6 to 6.6 s, depending on machine load |
| First index of all of Django (2,988 files, 76,038 symbols, 216,390 relationships), 27 December | 15 s. It was 12 s before this week's rules, which find more links |
| Re-index after a comment-only edit, warm process | 0.39 s |
| API response, 95th percentile, transaction sample | under 2 ms |
| 2D atlas panning, 10,000 nodes and 30,000 edges (12 December, before later interface changes) | 60 frames per second |
| 3D map spinning, 228 nodes and 421 links (12 December) | about 32 frames per second |

## Not yet verified

- The Docker setup.
- The pull-request comment on GitHub itself. Its steps were run here against a stand-in for GitHub: the first run writes a comment, later runs update it.
- Very large enterprise code bases.
- Browsers other than the Chromium-based one used for checking.

The dated history of checks is in [PROGRESS.md](PROGRESS.md).
