# Requirements coverage

Problem statement: Code Red 2026, Track 5, PS-2 (Unisys), "Next-Generation Interactive Code Visualization Platform".

The goal is to turn source code into navigable views of architecture, dependencies, business logic and execution workflows, without anyone drawing diagrams by hand.

## Required features

| # | Requirement | How CodeAtlas meets it | Limits |
| --- | --- | --- | --- |
| 01 | Automatic visualization from source | Architecture, dependency, call and workflow diagrams are generated from the index | Accuracy depends on the parser for that language |
| 02 | Interactive drill-down | Folders → components → symbols → statements, with zoom, pan, filter and breadcrumbs | Crowded layers collapse into "+N more" |
| 03 | Code dependency mapping | Programs, modules, functions, tables, data files, APIs and external libraries, upstream and downstream | Targets decided at run time stay unresolved |
| 04 | Dynamic workflow visualization | Business process, statement control flow and call sequence, with branches, refusals and data steps | Paths are static and can include branches that never run together |
| 05 | Natural-language code understanding | Ask the code answers from the graph, cites the source, and says when it only found names | Answers come from fixed rules by default; a language model is optional |
| 06 | Bidirectional code navigation | Clicking a box opens its lines; placing the cursor in code selects and highlights it | |
| 07 | Intelligent simplification | Abstraction levels, grouping by layer and folder, tests and utility calls hidden on demand | |
| 08 | Language extensibility | Python, Java, TypeScript, JavaScript, Solidity, COBOL with JCL, and FORTRAN; new languages plug in as adapters | Java, COBOL and FORTRAN use our own parsers, not full compilers |
| 09 | Export for documentation and reviews | SVG, PNG and self-contained interactive HTML of the diagram on screen; Mermaid, JSON and Markdown of the graph | Compare, Modernize and Insights have no image export |

## The four example questions

| Question in the statement | Example to try |
| --- | --- |
| A complete customer-transaction workflow | On `banking-java`: "Explain the complete customer transaction workflow" |
| Modules affected by a function change | On `banking-java`: "Which modules are affected if I change the transfer function?" |
| Data flowing from an API to a database | On `transactions`: "How does data flow from the API to the database?" |
| Dependencies of a COBOL program | On `app` (AWS CardDemo): "What are the dependencies of the COBOL program COACTUPC?" |

## Typical workflow

| Step | Where |
| --- | --- |
| Load an existing codebase | **Add repository**: folder, HTTPS Git URL or ZIP |
| Generate architecture, dependency and workflow views | Automatic after indexing |
| Navigate and simplify | Explore views: levels, filter, lenses |
| Drill into modules, functions, statements | Double-click, then Trace → Flow → Statements |
| Move between diagrams and source | Source drawer, both directions |
| Ask a question or inspect change impact | Ask the code, and the Impact view |
| Try an edit before it is saved | AI Impact |
| Export for review | The export buttons on each diagram, or **Export** in the header |

## Deliverables

| Deliverable | Status |
| --- | --- |
| Working visualization prototype | The application in this repository; see [SETUP.md](SETUP.md) |
| Interactive source and AI demonstration with impact analysis | Script in [DEMO_SCRIPT.md](DEMO_SCRIPT.md) |

## Who it is for

Teams who have to change a system they did not write, first of all those with COBOL. [USE_CASES.md](USE_CASES.md) has four situations, and each is a card on the home page.

## Judging criteria

| Criterion | Weight | What to show |
| --- | --- | --- |
| Visualization innovation and user experience | 30% | Layered architecture, 3D map, impact blast radius |
| Code and dependency accuracy | 25% | Trust view, scored on published benchmarks and real projects; [TESTING.md](TESTING.md) |
| Interactive navigation and workflow exploration | 20% | Drill-down to statements, source sync, Directions |
| AI-assisted understanding and insights | 15% | AI Impact: a language model says what an edit does and corrects one that went wrong, beside the static analysis, with its measured accuracy; Ask the code with citations; Insights |
| Scalability and extensibility | 10% | Django index, language adapters |
