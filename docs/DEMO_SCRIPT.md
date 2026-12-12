# Code Red round 2: four-minute demo

Deck: https://claude.ai/artifact/QQXd5ZUn7SDN9SAUGrea4c (download it as PowerPoint or PDF from that page, and replace `[Team name]`).

## The ready-made video

- `demo/CodeAtlas-demo-voice.mp4`: just under two minutes, captions and a computer voice.
- `demo/CodeAtlas-demo-silent.mp4`: the same picture with captions and no sound, to record your own voice over (QuickTime or any video editor).

Both are assembled from real screens of the app, with added camera moves and pointer, plus a live recording of the 3D map. They are not one continuous screen capture. If the rules ask for a live screen recording, record your own with the script below (Shift+Command+5 on a Mac). The videos are too large for Git, so upload them separately.

## Before recording

1. Stop any old server, then run `make dev` and open http://localhost:5173.
2. Make the window full screen (1440 px wide or more) and keep the default paper theme (◐ switches to the dark one).
3. Pick `banking-java` in the Repository list and dismiss the welcome screen.
4. Run through once without recording.

## The script

| Time | Do | Say |
| --- | --- | --- |
| 0:00 | Explore → **Insights** | "This is a money-transfer service we have never seen. CodeAtlas has already read it: two entry points, the business logic in TransferService, two tables." |
| 0:30 | **Architecture**. Hover `TransferService.java` | "Nobody drew this. Layers run from entry points to data stores. Hovering shows what depends on a file and what it uses." |
| 1:00 | Double-click `TransferService.java`, then `transfer` | "From the whole system down to one method, shown as a business process: three ways a transfer is refused, and every table it reads and writes." |
| 1:30 | Press **Statements**, then click a line in the code | "The diagram and the source stay linked in both directions." |
| 1:50 | Impact (◎ on the left). `transfer` is already chosen | "What if we change it? Risk 70: it reaches the public API, touches two tables, and no test covers it." |
| 2:25 | **Ask AI** → **Business rules** | "In plain English. Each rule links to the code that enforces it." |
| 2:50 | Ask AI → **API to database** | "And the path from the API to the database, call by call." |
| 3:10 | Repository → `django`, Explore → **3D Map**, press **Spin** | "The same engine on 909 files. Every component named, every dependency drawn." |
| 3:35 | Repository → `app`, open **Insights** | "It reads mainframe code too: AWS CardDemo, COBOL and JCL." |
| 3:50 | **＋ Index repository** | "Point it at your own folder, Git URL or ZIP. The code stays on your machine." |

## Questions judges may ask

**Is this a language model?**
By default no. Answers are built from the code graph by rules, so each statement can be traced to a line. An optional local model can be switched on (`make dev-ai`); its claims are checked against the graph.

**How accurate is it?**
Python, Java, COBOL and FORTRAN each score 1.00 precision and recall on small hand-labelled samples in the repository. Open the Trust tab to show this. Larger labelled sets are round 3 work.

**What can't it do?**
Java and COBOL are read by our own parsers, not full compilers, so some constructs are missed. Calls decided at run time stay marked as unresolved.

**Does it scale?**
Django (909 files) indexes in a few seconds on a laptop. Very large maps are capped on screen and explored by focusing on one node.

**What did you use to build it?**
Python, FastAPI, SQLite and NetworkX; React, TypeScript and Monaco. Say honestly how you used AI coding tools if asked, and check the hackathon rules on this.

## Know your code before the call

Judges often open one file and ask about it. Each team member should be able to explain:

- `backend/codeatlas/indexing/engine.py`: how files become one graph
- `backend/codeatlas/views/business.py`: how code becomes a business process
- `backend/codeatlas/analysis/intel.py`: how impact and risk are worked out
- `frontend/src/views/architecture/ArchitectureView.tsx` and `views/map3d/map3dModel.ts`: how the layouts are computed
