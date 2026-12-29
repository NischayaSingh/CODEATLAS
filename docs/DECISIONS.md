# Decisions

Run the same check command locally and on GitHub. Use the Flask tutorial app in the upstream Flask repository for a small real application with routes and SQLite. Demo checkouts are independent repositories.

## Implementation choices

- Python uses a local Tree-sitter grammar for syntax validation and CPython AST for symbol, reference and control-flow extraction. COBOL, CSD and JCL use deterministic text parsers. The Java adapter illustrates extension registration. TypeScript, JavaScript and Solidity use their local Tree-sitter grammars.
- SQLite WAL stores a graph per repository, indexed relation lookups, source hashes, parsed chunks, view bundles, AI answers and sampled Git snapshots. The implementation uses Python sqlite3 for atomic batch writes and Git subprocesses for history. The indexer reads source without importing the analyzed application.
- A warm process reuses graph topology when one Python file changes and its identifiers, references and complexity stay stable. Structural edits go through full resolution with cached file parses.
- The UI uses strict TypeScript, React, deck.gl, Web Worker treemap layout, React Flow, ELK and locally bundled Monaco. Dense graphs switch to straight line segments to limit geometry. State is managed with React hooks and generated OpenAPI types.
- Offline questions use deterministic graph recipes. Model-assisted answers are opt-in, use bounded graph tools and pass a citation validator. Only a subset of natural-language relationship phrasings can be checked automatically.
- The standalone HTML viewer serializes an independent offline graph layout. It includes search, selection, tour stops, pan and zoom. PNG capture runs in the browser.
- Accuracy is measured on published call graphs and on what the TypeScript and Solidity compilers say, not on our own samples: those reached 100% because the rules were written against them. There is no trained model. The rules were improved on one part of the projects and scored on another. A function that is only handed over is no longer counted as called.
- Tests are ordered by joining two rankings, distance in calls and shared words (BM25), after a published comparison of ways to order tests (Peng, Shi and Zhang, ISSTA 2020). The order was settled on two projects, then frozen before the five reported ones were run.
- Risk is how likely something goes wrong, times how far it goes, and both come from code that was run ([RISK.md](RISK.md)). Before 29 December 2026 it was a sum of points. Most of those points were judgement, so nobody could say why it was 25 and not 15, and on a project that was new to them they put mistakes in no better order than chance. Harm that stays after the repair is no part of the number and raises the level instead, because it was read and not measured. The extraction planner fixes candidate membership and charges a unit cost to bring adjacent symbols inside the proposed boundary.
