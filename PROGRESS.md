# CodeAtlas verification

## Local results

| Check | Result |
| --- | --- |
| Production UI, generated OpenAPI client, lint and formatting | Passed |
| Backend tests | 12 passed |
| Python golden | Precision 1.00, recall 1.00, F1 1.00 |
| COBOL golden | Precision 1.00, recall 1.00, F1 1.00 |
| Browser walkthrough | Three consecutive passes, no console errors in those runs |
| API walkthrough | Three consecutive passes with graph-only answers |
| 1,000 Django files, fresh SQLite database | 3.077 seconds, 26,605 nodes, 59,462 edges, zero parse errors |
| Re-index after editing one file | 0.395 seconds for a comment-only change in a warm process |
| Transaction sample API p95, 30 local TestClient requests per route | Neighbors 1.43 ms, CFG 1.64 ms, directions 1.41 ms |
| 10,000 nodes and 30,000 edges | 24.8 animation frames per second over a four-second synthetic pan in the in-app browser. The 60 fps target remains open. |

The accuracy numbers cover the labeled fixtures. Each evaluation checks emitted resolved non-containment relationships and tests designated unresolved calls separately. Re-run measurements with `make check`, `make acceptance`, `make benchmark` and the dev server's `/benchmark.html`.

## Phase ledger

0. Both development servers responded through the local proxy. GitHub-hosted CI and Docker execution remain unverified. Docker is unavailable on this machine.
1. Python analysis, SQLite indexes, content-addressed parsing and graph evaluation run against the fixtures and Flask tutorial.
2. The browser displayed all four atlas levels. Selection, breadcrumbs, search and the Inspector worked on parsed source. The dense-map rendering budget remains open.
3. Ten seeded symbols round-tripped through source and locate. Monaco and drill-down line selection were checked in the browser.
4. Three-level call targets and exact source lines passed tests. Browser checks covered drill-in, Back and Business. Execution paths are bounded static traces and can include mutually exclusive branches.
5. Verified the directed transaction route through the SQL write and the impact of a service change. Diff hunk attribution uses current spans, so removed-only symbols can be missed.
6. Four offline question recipes, citation filtering, answer caching and evidence navigation were checked. Live provider tool calling needs configured model credentials for verification.
7. CardDemo indexed 156 files, 7,240 nodes and 11,329 edges. COACTUPC dependency evidence, CVCRD01Y contract generation and the modernization plan were checked. COBOL parsing covers common constructs and does not implement a complete compiler grammar.
8. Thirty sampled Flask snapshots loaded. The stable timeline uses the union of file paths. History and ownership use a bounded Git window.
9. Browser checks covered Skyline, service planning, offline HTML interaction and SVG rendering. Source saves reject conflicting edits. Screenshot-based PNG output depends on browser canvas support.
10. The local walkthroughs and benchmarks above ran successfully except for the frame-rate target. A recorded presentation video and optional P2 integrations are outstanding. The Java adapter is a skeleton.
