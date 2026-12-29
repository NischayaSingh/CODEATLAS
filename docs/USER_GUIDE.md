# User guide

## The screen

| Area | What it holds |
| --- | --- |
| Header | Home (press the CodeAtlas name), repository list, read again, delete, search (Cmd/Ctrl+K), Guided tour, Copy link, Export, Add repository, theme, welcome |
| Left rail | Explore, Trace, Impact, AI Impact, History, Modernize, Trust |
| Left panel | Live tools, lenses, domains, entry points ("landmarks") and source files |
| Centre | The current view, with the source drawer below it |
| Right panel | One thing at a time: what the project is about, the selected item, or the answers to your questions |

In 3D the project stands behind all of this as a city, and the panels float over it. See [City](#city). **3D** in the header switches between that and the flat view, and your browser remembers the choice.

Selecting something anywhere selects it everywhere. The address bar records the repository, view and selection, so **Back** works. **Copy link** gives a link to exactly what you see. On your own computer it opens only there: it is a bookmark, not a way to share. On the hosted version it opens for you and for people you share the project with.

## Home

CodeAtlas opens on its home page: who it is for, your projects, and what you can do with them. The four cards under **Use cases** each open a sample on the screen that helps: a COBOL rule in the change report, a one-character edit in AI Impact, the summary of a web service, and a plan to move off a mainframe. [USE_CASES.md](USE_CASES.md) describes them. **Try AI Impact** opens the guided example of AI Impact. Press a project to open it. Under **Sample projects** are eight that come with CodeAtlas, among them a COBOL credit card system, a FORTRAN payroll run and the whole of Django. Press **CodeAtlas** in the top left corner to come back. A shared link skips this page and opens what it points to.

## First five minutes

1. Pick a project on the home page, or press **Add repository**. It takes a GitHub link, a folder or a ZIP. The hosted version takes a public GitHub link, or a ZIP of up to 60 MB.
2. Read **About this project** on the right: what it is, its main ideas and how work moves through it. **Explore → Insights** has the same with more room, and says where to start reading and what is risky.
3. Open **Architecture** to see its layers.
4. Click a box to read its code. Double-click to go inside.
5. Press **Ask the code** and ask a question.

Or press **Guided tour** in the header. It starts with what the project is about and the ideas you will meet. A card on the map then takes you to up to five places: where work arrives, what it runs, what most of the code relies on, what to be careful with, and where the data ends up. Press **Next** at your own pace, or **Play** to let it go on by itself. Close it with × or Escape.

CodeAtlas reads Python, Java, TypeScript, JavaScript, Solidity, COBOL, JCL and FORTRAN. If a good part of a project is in another language, it says so when the project is added, in Insights and in every change report, because that code is missing from the maps.

To delete a project, press the bin on its card on the home page, or the bin beside its name in the header while it is open. CodeAtlas asks first. A folder on your computer stays as it is. A copy that CodeAtlas downloaded or unpacked is deleted, with any edits made in it. On the hosted version, adding the same GitHub link again replaces the earlier copy.

On the hosted version, press **Sign in** and continue with GitHub to add projects. They are private to your account and open in any browser where you sign in. If this browser has projects from before there were accounts, the home page names them above **Your projects** once you sign in. **Move to my account** takes all of them over. After **Not now** a single line stays there, so that you can still do it later.

Your picture in the header opens your account: who is signed in, whether your GitHub Copilot answers, and **Sign out**. When you sign in, GitHub shows which account you are about to use. It asks for your password and two-factor code only when it needs them, usually not in a browser that is signed in to GitHub already. CodeAtlas cannot demand them, and never sees them. To always need a second factor for your account, turn it on in GitHub's settings.

## What a project is about

The panel on the right of the City and the Atlas says it in short while nothing is selected. Close it with ×, and **About this project** brings it back. On a small window that button opens Insights instead.

| Part | Where it comes from |
| --- | --- |
| The opening | The first paragraph of the project's README that says something, or the description in its package file. Without either, a sentence made from the code |
| Main ideas | The words that its classes, tables, files and functions are named after, apart from the words of programming. For a library, its largest folders or most used classes |
| What it does | Its pages, APIs, screens and jobs, with their authors' descriptions where there are any |
| How work moves through it | One real way from a request to the data |

Click any of them to see it in the code. No AI writes this, and nothing in a README is followed as an instruction. A project with a thin README and names that say little gets a thin summary.

## Explore

### City
Your project as a city, shown first when 3D is on.

| On the ground | In the code |
| --- | --- |
| District | A folder |
| Building | A file: taller with more functions, wider with more lines |
| Floor | A function |
| Flag | A file where work enters: a route, a job, a command |
| Round store beside the city | A database table or data file |

- Drag to turn, scroll to zoom, drag with the right button to move. The buttons at the lower right show the whole city or the view from above, zoom, turn it slowly, and pause everything that moves. The city on the home page can be dragged and paused too.
- A few people in the streets walk between files that are linked. The button with the two figures empties the streets.
- **Point at a building** to see at once what it is linked with.
- **Click a building** to select its file, or **click the ground of a district** to select a folder. One line in the air then stands for each folder it is linked with, so that a file with hundreds of links stays readable. The file you clicked is white (dark blue on a light page). Amber lines come from what uses it, blue lines lead to what it uses, and a paper plane shows the direction. A path through the streets below goes the same way.
- **Click a line or its sign** to see the files behind it. Each of the eight strongest links gets a line of its own, and the others step aside. Click the sign again, or press Esc, to go back. The number on a sign counts the files. In a large project the three busiest folders on each side have a sign, and one more stands for the rest.
- **Point at a plane on such a line** to read the call it stands for. **Click it** to ride along behind it. A card then lists all calls of that link, and each opens its line of code.
- **Click a path on the ground** to walk along it to the other end.
- Click a floor of the selected building to select that function, then **Open code**. Double-click to fly there.
- Press Esc to close a card.
- The lenses in the left panel recolour the buildings. The box at the lower left says what the colours mean. Click its title to fold it away.

Beside the other screens the city acts out what you read:

| Screen | What the city shows |
| --- | --- |
| Impact | What you change in red, what it can break in amber, tests to run in green |
| Trace | The files on the route, and the way between them |
| Modernize | The area that could be split off |
| Trust | How many of each file's links were followed to their target |

The arrows in a panel's corner give it the whole window. If your device cannot draw 3D, CodeAtlas uses the flat view. If it is set to reduce motion, the camera does not move by itself, and only small things do: planes, people and lights. Windows asks for this when **Animation effects** is off, and macOS when **Reduce motion** is on. On a computer that draws slowly, such as one without a working graphics driver, the city gets a little less sharp so that it keeps moving.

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
What the project is about, its main ideas, what it does and what it is built with. Below that a summary with numbers: entry points, the riskiest code that more than one place uses, data stores and who writes them, circular dependencies, possibly unused functions and the share of functions reached by a test.

### Dependencies
The relationships around one symbol. Choose Upstream, Both or Downstream, set the depth, and hide utilities and unknown calls.

### Atlas
A map from areas down to single functions. **Areas**, **Folders**, **Files** and **Code** set how close you look. Each area shows what is inside it, the largest first, and the last tile holds what did not fit. Select or point at something, and the headings of the others say how often it is used by them or uses them. Lenses in the left panel recolour it: layer, language, complexity, recent changes, ownership, test coverage, hotspots, unused code. **War-Room** lets one person present and others follow from another browser tab.

## Trace

### Flow
- **Business process**: the steps and decisions in plain words, including refusals and data reads and writes.
- **Statements**: the control flow of one function, linked line by line to the source.
- **Call sequence**: which component calls which, in order.

### Directions
Pick **From** and **To** to see how one reaches the other, hop by hop, with the line of code for each hop. Suggested journeys from a request to its data are listed to start with.

## Impact: the change report

Say what you are changing in one of three ways:

- **A function.** Type its name. An API, class or table works too.
- **A diff.** Paste the output of `git diff`. It is checked as soon as you paste it, whether or not the change is already in the code.
- **Git versions.** Pick two commits or branches, or compare a commit with your files as they are now. On the hosted version this works for projects added with a GitHub link, and shows the latest 20 commits and all branches.

The report then answers, from top to bottom:

1. **How risky is it?** High, Medium or Low, with a percentage: of 100 mistakes in code like this, so many break something in several places. Two answers stand below it. **How far would a mistake spread?** comes from mistakes that we planted in CodeAtlas and, for COBOL, in a credit card system whose batch jobs we ran. **Would the harm stay after the repair?** is read from the code, and raises the level by one. What is known to break is 100. **How is this worked out?** explains it. Below that stands how sure the links are: Strong, Fair or Thin, with how many were seen running, stated in the code, or worked out. These are two questions. A high score on thin evidence means "look closer", not "this will break".
2. **What breaks?** Each API or job that leads to the change, step by step, down to the data it reads or writes.
3. **Which business rules are affected?** Rules in the code you are changing, rules decided after it runs, and rules in code it calls. Each one links to its line.
4. **Which tests are missing?** A checklist with values to try. Ticks are remembered in your browser.
5. **Which tests should run again?** The existing tests that run or name the code, most likely to fail first. Start with the first five.
6. **Where does this analysis stop?** Calls that lead into a library, or to something the source does not name. Anything that breaks past them is not in the report, so check those by hand.

With **Git versions**, three more parts compare the old code with the new:

- **Changes to the API.** Addresses that are gone or have moved, values that callers must now give, and fields that came, went or changed their type. Fields are read from Python data classes only.
- **Changes to stored data.** What the migrations do to data that is already there: Django, Alembic and SQL files. A pasted diff has this part too.
- **Checks and permissions.** A condition that refuses something else than before, a login or permission check that came or went, an error that is no longer handled. It is read from the text, so it is a reason to look, not proof.

When the links around a change are thin, the list of tests to run is made longer, and the report says so.

**Ask AI what could go wrong** puts that question to the language model that is set up, about the code you picked. The question and the code go to that model. Without a model the button reads **Ask what could go wrong**, and fixed rules answer.

**Copy report** copies everything as Markdown for a pull request or ticket, with your ticks. The **full impact map** at the bottom draws all the code involved and can be exported.

If the change deletes or moves a file, or takes out a function, that other files still import, the report says so first and rates it High.

"Reached by a test" means that a test runs the code. When that test does not seem to check a result, or never looks for a refusal the code can give, the check is listed under **Run by a test, but not checked**. This is judged from the words in the test, so read it before you rely on it.

The score says what to look at first and is no forecast: see [RISK.md](RISK.md).

## AI Impact: edit and see
**AI Impact** in the menu, or **Edit & Analyze** above any source file and on the Impact screen, opens an editor beside a list of what your edits could affect. Edit as many files as you need. Nothing changes in the project until you save a new version or download a patch.

**Summary of your edit** stands at the top: what is broken, what will go wrong and for which input, how to test it, and how to fix it. Each part says whether the static analysis or the AI says so. Above them stands **Which answer to go by** for this edit, and why.

What is broken comes from a static preview, made by rules. **Detect impact with AI** asks a language model instead, if one is set up: it reads the edited code and says which input behaves differently, what that affects and which test would show it. You agree first to send the code. Its answers are predictions, and the lines it cites are checked. When it finds a change in behaviour and the score of the rules is not High, a note beside the score says to look at the finding first.

**How the effect spreads**, the picture below the code, can be made smaller or larger: pull the bar above it, or use the arrow keys on it. A double-click brings back the usual height, and **Hide** puts the picture away. CodeAtlas remembers it.

**Fix with AI** is for an edit that went wrong. The AI says what you changed, what is wrong with it and what it breaks, and writes the corrected code. CodeAtlas tries that code on a copy first, and only offers it if it can be parsed and every known use fits. **Use this code** puts it into the editor.

**Write this test with AI** stands under **How to test it** once the AI has suggested a test that the project does not have. It gives you the code, where to save it and the command to run. CodeAtlas checks that the test fits your project, and does not run it.

**Results in detail** is the bar at the lower edge. Scroll down or press a name in it. **AI answer**, **Static analysis** and **Compared** stand side by side in three columns, or below each other in a narrow window. **Compared** sets both answers against each other, question by question. For the examples whose code was run, it says who is right. The **Conclusion** says which of the two is more reliable for this edit, and how often each was right about edits like it. The full change report and the buttons to keep the edits come last. **Back to the code** leads up again.

If your draft has a syntax error, a box says **Analysis incomplete** and where it is. Below it stand the files that cannot load until it is repaired. **Fix with AI** writes the corrected code, and **Repair without AI** puts back the lines around the error. [AI_IMPACT.md](AI_IMPACT.md) has a guided example and explains the numbers.

## History

- **Time** lists the commits that touched this project, newest first. Pick one, or press Play, to see the files added and removed and how links across domains, circular dependencies and unused code have moved.
- **Compare** summarises what changed between two commits: symbols and links added, changed and removed.

The sample projects have something to look at too. The four small ones that were written for CodeAtlas come with an example history of a few steps, and say that it is an example. The others come with the version they were taken from. Add such a project with its GitHub link to step through more of it.

## Modernize
A project of fewer than 12 files of code is best left in one piece, and that is what it says. For a larger one it is a plan.

Ranks parts of the system that are self-contained enough to separate, lists the interfaces to expose and data to untangle, proposes migration waves and exports the plan. Where copybooks exist, it also drafts a data contract.

## Trust
Eight parts, from what a deletion breaks to our own checks.

- **Is it right about what a deletion breaks?** We deleted code at random from nine large real projects, loaded every file, ran the tests where a project has them with it, and compared that with what CodeAtlas had said. No AI has a part in it.
- **How often is the AI right about an edit?** We made edits to large and small projects, ran the original and the edited code, and compared that with what the AI and the static analysis had said. The large projects stand first. **Which one to go by** shows the figures behind the advice in AI Impact.
- **How often is the corrected code right?** The same for **Fix with AI**, on drafts that were left broken or half done.
- **What the risk is based on** shows the mistakes that we planted in CodeAtlas and in a COBOL system, how many of them spread, how the score did on a project it had not seen, and how often edits really changed a result.
- **Where every link leads** splits the current repository's links into four groups: proven from source, inferred, leading outside this code (libraries, the language, inherited library members) and target not known.
- **How often it is right** scores the links on projects we did not write, against answers we did not write. It says how many drawn links are right and how many real links are found. The rest are missing from the map, so a small impact is not proof that nothing else is affected.
- **Do the suggested tests catch real faults?** shows what happened when real fixes were undone and the suggested tests were run.
- **Our own small checks** are tiny projects used to notice when a change to CodeAtlas breaks something. Passing them is expected and says nothing about accuracy.

[TESTING.md](TESTING.md) explains how each figure was measured.

## Ask the code

It is called **Ask AI** once a language model is set up. To be answered by your own GitHub Copilot, press **Use my Copilot**. You need a Copilot plan, and answers count towards it. It answers about every project: the samples, a GitHub repository or a ZIP. An answer usually takes 10 to 30 seconds. The code it cites exists, but a list in an answer may still miss something, so open the lines it points to. Turn it off in the menu under your picture. The line under the question box names the model that your question is sent to. If there is no such line, no AI is involved: fixed rules read the code graph and the source.

Suggested questions cover the overview, transaction workflow, API to database, business rules, riskiest code, data stores and entry points. With code selected, they add change impact, missing tests, callers and dependencies. You can also type your own. Name a function, table or program, or select it first. Without one, questions about missing tests, business rules or where data is written cover the whole project.

Ordinary questions work as well: "How is the fee calculated?", "Where are orders stored?", "What is the tax rate?", "Who refuses large orders?", "What language is this written in?". The rules look for code whose name, description or statements are about it, and show the lines that say so. They know words, not meaning, so a question put in words that the code does not use can miss.

The badge above an answer says how far to trust it:

| Badge | Meaning |
| --- | --- |
| ✓ Read from the code | The answer comes from the links and lines it cites |
| Found by name only, not an answer | A search found code or lines with those words. Nothing checked whether they answer the question |
| Partly checked against the code | Something in it cites code that does not exist, and was taken out |
| No code cited | There is nothing to open, for example because nothing was found |

After it stands who answered: fixed rules, or the name of the model.

Each name in an answer opens its source, and **Show work** lists what was looked up. To switch on a model, see [SETUP.md](SETUP.md).

## Source drawer
The code behind the selection. Placing the cursor selects the enclosing symbol and highlights it in the diagram. **Edit source** saves to the file and re-indexes; it refuses to overwrite a file that changed in the meantime. Unsaved edits are kept while you look at other files.

## Live tools

- **Read the project again** (the arrows beside the project name) picks up changes made in another editor. For a project added by Git address it also downloads new commits.
- **Watch files** re-indexes as you edit.
- **Runtime traffic** overlays calls observed by running `make trace-demo` or `codeatlas trace`. Every run adds to what is known, and the last 50 are kept. Impact and the change report use them too, so they include calls that cannot be read from the source. A call counts for as long as the two files it connects stay the same. The panel tells calls that were only seen running from those that were read but never seen, and from those the source does not explain. Only Python in one process is recorded.

## Exporting

The buttons on a diagram, and **SVG**, **PNG** and **HTML** in the header's Export menu, save what is on screen. The HTML file opens on its own, without the server. **Mermaid**, **JSON** and **MD** export the graph at the chosen level.
