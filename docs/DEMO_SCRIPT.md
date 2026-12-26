# CodeAtlas four-minute demo

## The ready-made video

- `demo/CodeAtlas-demo-voice.mp4`: just under two minutes, captions and a computer voice.
- `demo/CodeAtlas-demo-silent.mp4`: the same picture with captions and no sound, to record your own voice over (QuickTime or any video editor).

Both are assembled from real screens of the app, with added camera moves and pointer, plus a live recording of the 3D map. They are not one continuous screen capture. If the rules ask for a live screen recording, record your own with the script below (Shift+Command+5 on a Mac). The videos are too large for Git, so upload them separately.

## Before recording

1. Stop any old server, then run `make demo` and `make dev` and open http://localhost:5173.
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
| 1:50 | Impact (◎ on the left). `transfer` is already chosen | "What if we change it? High risk, and here is why: it writes to ACCOUNTS, a public API depends on it, it enforces three business rules and no test reaches it. Below are the path from the API to the table, the rules, and the four tests to write first." |
| 2:25 | **Ask AI** → **Business rules** | "In plain English. Each rule links to the code that enforces it." |
| 2:50 | Ask AI → **API to database** | "And the path from the API to the database, call by call." |
| 3:05 | **Trust**, scroll slowly | "And we checked it on code we did not write. This is how often the links are right, how many it misses, and how often its first five tests catch a real fault." |
| 3:20 | Repository → `django`, Explore → **3D Map**, press **Spin** | "The same engine on 909 files. Every component named, every dependency drawn." |
| 3:35 | Repository → `app`, open **Insights** | "It reads mainframe code too: AWS CardDemo, COBOL and JCL." |
| 3:50 | **＋ Add repository** | "Point it at your own folder, Git URL or ZIP. In this local setup, CodeAtlas indexes it on this machine." |
