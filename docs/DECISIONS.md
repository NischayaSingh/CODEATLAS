# Decisions

Run the same check command locally and on GitHub. Use the Flask tutorial app in the upstream Flask repository for a small real application with routes and SQLite. Demo checkouts are independent repositories.

## Implementation choices

- Python uses a local Tree-sitter grammar for syntax validation and CPython AST for symbol, reference and control-flow extraction. COBOL, CSD and JCL use deterministic text parsers. The Java adapter illustrates extension registration. TypeScript, JavaScript and Solidity use their local Tree-sitter grammars.
- SQLite WAL stores a graph per repository, indexed relation lookups, source hashes, parsed chunks, view bundles, AI answers and sampled Git snapshots. The implementation uses Python sqlite3 for atomic batch writes and Git subprocesses for history. The indexer reads source without importing the analyzed application.
- A warm process reuses graph topology when one Python file changes and its identifiers, references and complexity stay stable. Structural edits go through full resolution with cached file parses.
- The UI uses strict TypeScript, React, deck.gl, Web Worker treemap layout, React Flow, ELK and locally bundled Monaco. Dense graphs switch to straight line segments to limit geometry. State is managed with React hooks and generated OpenAPI types.
- Offline questions use deterministic graph recipes. Model-assisted answers are opt-in, use bounded graph tools and pass a citation validator. Only a subset of natural-language relationship phrasings can be checked automatically.
- The standalone HTML viewer serializes an independent offline graph layout. It includes search, selection, tour stops, pan and zoom. PNG capture runs in the browser.
- Risk is a sum of named reasons, so the verdict can be checked and disputed. The earlier score, the largest upstream severity, called four in five functions of some projects high risk and none medium. The weights were judgement at first, and were corrected after a comparison with later bug fixes in seven projects ([RISK.md](RISK.md)). The extraction planner fixes candidate membership and charges a unit cost to bring adjacent symbols inside the proposed boundary.
