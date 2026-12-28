# Testing, accuracy and performance

Figures measured on one development Mac on 13 December 2026 unless another date is given.

## Automated checks

| Command | What it does |
| --- | --- |
| `make check` | Regenerates the API client, lints, checks formatting, runs the backend tests and builds the web app |
| `cd frontend && node --test tests/*.test.mjs` | Layout tests for the atlas and the 3D map |
| `make repair-demo` | Makes the two edits of the [guided repair](AI_IMPACT.md) in a copy of the sample shop, runs its test after each, and compares that with what the analysis says |
| `make boundary-demo` | Changes one comparison in a copy of the sample shop and runs a test with an order just below, exactly at and just above the limit. With `AI=1` it asks the language model first and records the answer before the test |
| `make acceptance` | Walks the demo API route three times (after `make demo`) |
| `make benchmark` | Indexes 1,000 files and times a one-file edit |

Latest results (28 December): `make check` passed with 374 backend tests (8 more were skipped); 35 frontend tests passed; `make repair-demo` and `make boundary-demo` passed. The acceptance walkthrough last passed three times in a row on 26 December.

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
- **Not run yet: a real model.** No figure here says how often a model finds the change. `make boundary-demo AI=1` records that.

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
- The risk score is a guide. [RISK.md](RISK.md) says how often it was right.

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
