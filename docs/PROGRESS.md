# CodeAtlas verification

## Local results

| Check | Result |
| --- | --- |
| Production UI, generated OpenAPI client, lint and formatting | Passed |
| Backend tests | 167 passed |
| Frontend layout tests | 8 passed |
| Our own small samples, six languages | Every labelled link as expected. This guards against breakage and is not a measure of accuracy |
| Accuracy on code we did not write | Python 94% right, 56% found; TypeScript and JavaScript 98%, 91%; Solidity 99%, 92%. See [TESTING.md](TESTING.md) |
| Suggested tests on 45 real pull requests | The first five include a failing test in 82% |
| Calls through objects | Attributes, return types, loops, `with` and chains are followed where declared. On healthchecks 533 more calls resolve; on django 401 more, and 57 wrong `super()` self-links are gone. Checked by sampling, not labelled in full |
| API walkthrough | Three consecutive passes with graph-only answers |
| 1,000 Django files, fresh SQLite database | 2.473 seconds, 24,990 nodes, 50,458 edges, zero parse errors. Builtin and literal-method calls are no longer counted |
| Re-index after editing one file | 0.328 seconds for a comment-only change in a warm process |
| Transaction sample API p95, 30 local TestClient requests per route | Neighbors 1.29 ms, CFG 1.17 ms, directions 1.20 ms |
| 10,000 nodes and 30,000 edges | 60.1 animation frames/s in a four-second combined synthetic pan and continuous zoom in the in-app browser, up from 24.8 during the earlier pan. This measures requestAnimationFrame cadence after warmup, not GPU presentation or semantic level switches. |

The accuracy numbers cover the labeled fixtures. Each evaluation checks emitted resolved non-containment relationships and tests designated unresolved calls separately. Re-run measurements with `make check`, `make acceptance`, `make benchmark` and the dev server's `/benchmark.html`.

## Architecture, workflow and language additions (12 December 2026)

Checked in the in-app browser against a copy of the index: Architecture (banking-java, transactions, CardDemo, Flask tutorial) including component drill-down and source-file highlighting; Dependencies; Atlas; Business process; Statements including source cursor to diagram; Impact; Trust; search; welcome walkthrough; light theme; SVG, PNG and HTML export of the architecture diagram. The 10,000-node panning benchmark below was not re-run after these changes.

The 3D map was checked on banking-java, transactions, CardDemo (228 components, and files capped at 260 of 274) and Django: selection, neighbourhood focus, light theme, and SVG, PNG and HTML export. Names never overlap; on maps too large for one screen it opens at a readable size and is panned. Its layout and label placement have their own tests. Frame rate was about 32 per second while spinning 228 nodes and 421 links.

`make verify-ai` passed after these changes: the local Qwen3 0.6B model returned a grounded, cited answer with a `get_node` call.

13 December: the Impact blast-radius view, the Insights tab, further offline questions (rules, risk, data stores, entry points, unused code, cycles) and ZIP upload of a new project were checked in the in-app browser against a copy of the index. Returned refusals such as `return "DECLINED"` now count as rejections, and constructors are no longer reported as unused.

26 December: the change report was added on top of the impact and Guardian code. Before it, the app showed affected symbols and a score, but not the path from API to database, the business rules, the missing tests or the reasons for the score. Checked in a local browser on banking-java, transactions, Flask tutorial, Healthchecks and CardDemo, in light and dark themes and at phone width: picking a function, pasting a diff, comparing Git versions, ticking the checklist and copying the report. The pull-request comment on GitHub was not run.

26 December, later: a review of the change report found and fixed wrong verdicts for deleted and moved files, diffs matched to a file of the same name, tests that go through a helper, class-based Django APIs, long decorators and circles that only got smaller. Reading a project again no longer discards open edits or a pasted diff. Projects can be removed. Ask AI answers project-wide questions about rules and tests, and says when nothing matches. Files in languages that are not read are reported. The hosted version states its real 4 MB ZIP limit and replaces a project that is added again. Checked in a local browser at desktop and phone width, and against a local copy of the hosted build.

26 December, third round: TypeScript, JavaScript and Solidity are read. The risk score was compared with later bug fixes and corrected. Reports name tests that run code without checking it. Calls picked from tables and calls recorded in a run count towards impact. The hosted version takes ZIPs of 60 MB, larger maps and GitHub versions, opens projects elsewhere through a private link, and lists its storage far less often. The pull-request comment updates itself and stays within GitHub's size limit. Checked with the automated tests, on Verdex, Flask, Click, Healthchecks and Django, and in a browser against a local copy of the hosted build.

27 December: accuracy is measured on published benchmarks and real projects instead of our own samples, and the Trust view shows those figures. Functions that are only handed over are linked as *refers to*. The change report orders the tests to run and says where the analysis stops. 45 real pull requests were undone to check that order. **Open code** shows the code in every view. Indexing got slower by these rules and was then made faster again. Checked with 167 backend and 8 frontend tests, and in a browser on Healthchecks, django-payments and the samples.

The Java and FORTRAN fixtures are small samples with hand-labeled edges. Their scores say nothing about large enterprise code bases.

## Phase ledger

0. Both development servers responded through the local proxy. GitHub-hosted CI and Docker execution remain unverified. Docker is unavailable on this machine.
1. Python analysis, SQLite indexes, content-addressed parsing and graph evaluation run against the fixtures and Flask tutorial.
2. The browser displayed all four atlas levels. Selection, breadcrumbs, search and the Inspector worked on parsed source. The 2D benchmark reached the target on this Mac.
3. Ten seeded symbols round-tripped through source and locate. Monaco and drill-down line selection were checked in the browser.
4. Three-level call targets and exact source lines passed tests. Browser checks covered drill-in, Back and Business. Execution paths are bounded static traces and can include mutually exclusive branches.
5. Verified the directed transaction route through the SQL write and the impact of a service change. Diff hunk attribution uses current spans. Removed lines count against the line above them, so a symbol removed whole is not listed itself.
6. Four offline question recipes, citation filtering, answer caching and evidence navigation were checked. The local Qwen3 0.6B Instruct model called get_node through LiteLLM and returned a grounded uncached answer citing services/payments.py line 4. The one-tool limit prevented repeated calls in this test.
7. CardDemo indexed 156 files, 7,240 nodes and 11,329 edges. COACTUPC dependency evidence, CVCRD01Y contract generation and the modernization plan were checked. COBOL parsing covers common constructs and does not implement a complete compiler grammar.
8. Thirty sampled Flask snapshots loaded. The stable timeline uses the union of file paths. History and ownership use a bounded Git window.
9. Browser checks covered Skyline, service planning, offline HTML interaction and SVG rendering. Source saves reject conflicting edits. Screenshot-based PNG output depends on browser canvas support.
10. The offline walkthrough is a 72-second animated overview. A real-time recording of the six-minute live presentation is still outstanding. The Java parser added later is described in the section above.

## Stretch verification

- Guardian compared local Git revisions and rendered Markdown. Hosted PR commenting remains untested.
- A real stdio MCP session initialized, listed 11 tools and queried tables.
- The transaction trace captured four calls. The automated fixture checks repeated calls and invalidation after source changes.
- Two WebSocket clients exchanged cursor, selection, level, pan and scale. The follower received the disconnect event. Shared Yjs annotation editing was deferred in the plan.
