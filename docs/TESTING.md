# Testing, accuracy and performance

Figures measured on one development Mac on 13 December 2026 unless another date is given.

## Automated checks

| Command | What it does |
| --- | --- |
| `make check` | Regenerates the API client, lints, checks formatting, runs the backend tests and builds the web app |
| `cd frontend && node --test tests/*.test.mjs` | Layout tests for the atlas and the 3D map |
| `make acceptance` | Walks the demo API route three times (after `make demo`) |
| `make benchmark` | Indexes 1,000 files and times a one-file edit |

Latest results (26 December): `make check` passed with 128 backend tests; 8 frontend tests passed; the acceptance walkthrough passed three times in a row.

## Accuracy

Each language has a small project whose relationships were labelled by hand. The evaluator compares every relationship the analyzer resolves with those labels and checks that designated dynamic calls stay unresolved.

| Language | Precision | Recall |
| --- | --- | --- |
| Python | 1.00 | 1.00 |
| Java | 1.00 | 1.00 |
| TypeScript and JavaScript | 1.00 | 1.00 |
| Solidity | 1.00 | 1.00 |
| COBOL | 1.00 | 1.00 |
| FORTRAN | 1.00 | 1.00 |

The **Trust** view in the app recomputes these. To run one:

```bash
PYTHONPATH=backend .venv/bin/codeatlas eval backend/tests/fixtures/java_golden
```

**What these figures do not show.** The samples are small. A score of 1.00 on them says nothing about how much is missed in a large enterprise code base.

### Calls through objects

Following declared types resolved 533 more calls on Healthchecks and 401 more on Django, and removed 57 links on Django that were wrong (a mixin's `super()` call linked back to itself). These gains were checked by reading random samples, not by labelling every link.

### Where links lead in real projects

The **Trust** view reports this for any repository. Measured on 26 December.

| Project | Links | Proven from source | Inferred | Outside the code | Target not known |
| --- | --- | --- | --- | --- | --- |
| banking-java | 47 | 53% | 0% | 47% | 0% |
| django | 31,326 | 52% | 3% | 18% | 28% |
| healthchecks | 19,360 | 29% | 7% | 40% | 23% |

"Proven" means followed to a symbol in the project. It does not mean each one was checked by hand.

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
