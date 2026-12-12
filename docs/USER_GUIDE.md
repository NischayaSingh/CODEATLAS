# User guide

## The screen

| Area | What it holds |
| --- | --- |
| Header | Repository list, search (Cmd/Ctrl+K), Guided tour, Copy link, Export, Index repository, theme, welcome |
| Left rail | Explore, Trace, Impact, History, Modernize, Trust |
| Left panel | Live tools, lenses, domains, entry points ("landmarks") and source files |
| Centre | The current view, with the source drawer below it |
| Right panel | Facts about the selected item and what you can do with it |

Selecting something anywhere selects it everywhere. The address bar records the repository, view and selection, so **Back** works and **Copy link** shares exactly what you see.

## First five minutes

1. Pick a repository, or press **Index repository**.
2. Open **Explore → Insights** to learn what the system is, where to start reading and what is risky.
3. Open **Architecture** to see its layers.
4. Click a box to read its code. Double-click to go inside.
5. Press **Ask AI** and ask a question.

## Explore

### Architecture
Layers run from entry points through interface, business logic and data access to data stores and external systems.

- **Folders** or **Components** sets the level of detail.
- Hover a box to see what depends on it (upstream) and what it relies on (downstream).
- Click to open the code. Double-click to drill in, then into a symbol's statements.
- **Filter components** dims everything that does not match.
- **Tests** shows or hides test code.
- **SVG**, **PNG** and **HTML** export the diagram.

### 3D Map
The same system with one floor per layer and every node named.

- Choose **Components**, **Files** or **Symbols**.
- Drag to rotate, or turn on **Move** to pan. **Top** and **Front** are fixed cameras; **Spin** rotates.
- Click a node to trace its links; double-click to see only its neighbourhood.
- **All links** draws every dependency.

### Insights
A written summary with numbers: entry points, the riskiest code, data stores and who writes them, circular dependencies, possibly unused functions and the share of functions reached by a test.

### Dependencies
The relationships around one symbol. Choose Upstream, Both or Downstream, set the depth, and hide utilities and unknown calls.

### Atlas
A zoomable treemap from domains down to individual symbols. Lenses in the left panel recolour it: layer, language, complexity, recent changes, ownership, test coverage, hotspots, unused code. **War-Room** lets one person present and others follow from another browser tab.

## Trace

### Flow
- **Business process**: the steps and decisions in plain words, including refusals and data reads and writes.
- **Statements**: the control flow of one function, linked line by line to the source.
- **Call sequence**: which component calls which, in order.

### Directions
Pick **From** and **To** to see how one reaches the other, hop by hop, with the line of code for each hop. Suggested journeys from a request to its data are listed to start with.

## Impact
Choose a symbol, paste a diff, or compare two Git revisions. The view shows what is affected step by step, a risk score out of 100, which entry points to retest, which tests reach the code and which data is involved.

## History

- **Time** lists the commits that touched this project, newest first. Pick one, or press Play, to see the files added and removed and how links across domains, circular dependencies and unused code have moved.
- **Compare** summarises what changed between two commits: symbols and links added, changed and removed.

## Modernize
Ranks parts of the system that are self-contained enough to separate, lists the interfaces to expose and data to untangle, proposes migration waves and exports the plan. Where copybooks exist, it also drafts a data contract.

## Trust
Two questions answered. **Where every link leads** splits the current repository's links into four groups: proven from source, inferred, leading outside this code (libraries, the language, inherited library members) and target not known. **Checked against hand-labelled code** shows precision and recall for each language.

## Ask AI

Suggested questions cover the transaction workflow, change impact, API to database, dependencies, overview, callers, business rules, riskiest code, data stores and entry points. You can also type your own. Name a function, table or program, or select it first.

Each name in an answer opens its source, and **Show work** lists what was looked up. By default the answer is assembled from the code graph by rules, so it can be traced; a model can be switched on (see [SETUP.md](SETUP.md)).

## Source drawer
The code behind the selection. Placing the cursor selects the enclosing symbol and highlights it in the diagram. **Edit source** saves to the file and re-indexes; it refuses to overwrite a file that changed in the meantime.

## Live tools

- **Watch files** re-indexes as you edit.
- **Runtime traffic** overlays calls observed by running `make trace-demo` or `codeatlas trace`.

## Exporting

The buttons on a diagram, and **SVG**, **PNG** and **HTML** in the header's Export menu, save what is on screen. The HTML file opens on its own, without the server. **Mermaid**, **JSON** and **MD** export the graph at the chosen level.
