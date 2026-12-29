# CodeAtlas demo

## Who it is for, what the risk is based on, and AI Impact (four minutes)

Start here. It goes from the use case to the risk to the AI, and each step is one click from the home page.

**Before.** Open the app on its home page. For the last part a language model has to answer: check that **Ask AI** stands at the bottom right and not **Ask the code**.

| Do | Say |
| --- | --- |
| Home page | "CodeAtlas is for teams who have to change a system they did not write. Think of a bank whose COBOL has run for decades. The people who wrote it have left, and a wrong change reaches customers' money." |
| Press **Change a rule in an old system** | "Interest has to be worked out differently. This is a real mainframe system, published by AWS. Before anybody touches the code we see the batch job that runs it, the file it writes and the three tests that are missing." |
| Point at the two answers under **High risk** | "Two questions. How far would a mistake spread? Nobody calls this program. But 14 other programs read what it writes, so 73 of 100 mistakes in code like this change several jobs. And would the harm stay? Yes: it writes to the transaction file, and wrong data stays wrong after the code is repaired." |
| Open **How is this worked out?**, then **See the trial and how well it does**. Scroll to **And in COBOL?** | "We do not hand out points. We ran the batch jobs of this credit card system in order, like one day at a bank, and broke it on purpose, 657 times. Then we looked which jobs came out different. The score is learned from that. Of two mistakes it puts the right one first in 86 of 100 pairs. With numbers from Python it was 71. For Python we did the same with our own code, and tried it on a library it was not trained on." |
| Back to the home page, press **Check an edit before it goes live** | "Now somebody makes a change. One character in a payment rule." |
| Press **1. Change the comparison** | "Nothing breaks. Every call still fits. So the static analysis can only say that something may change." |
| Tick the box and press **Detect impact with AI** | "So we ask the AI. It gets the code and none of our own findings." |
| Read out the finding, then click a quote | Say what it found. If it missed the case, say so. "Each quote is looked up in the source. One that does not exist is thrown out." |
| Press **Compared** in the bar at the lower edge | "Here are both answers side by side. The rules see that the code changed and what it reaches. Only the AI says for which order, and what happens to it. We ran this very edit, so the screen can say who is right." |
| Open **How often each of them is right** | "54 edits to five large real projects, such as SQLAlchemy, checked by running the code. Both saw all 41 changes. 13 edits change nothing: the AI saw that 10 times, the rules never. Naming every affected place is hard: the AI managed it for 36 of 54, the rules for 32." |
| Point at the **Conclusion** | "So which one do we believe? It says so for each edit. Here everything still fits, so go by the AI. Had we deleted the function, it would say the rules." |
| In `shop/pricing.py`, select the first two lines of `calculate_total` and delete them | "Now an accident. Half a function is gone, and five files that need it cannot load." |
| Press **Fix with AI** | "The AI says what I deleted, what it breaks, and writes the corrected code. We try that code on a copy first. If it cannot be read, or a call no longer fits, you never see it." |
| Press **Use this code** | "One click, and the project fits again." |

**If they ask "why these numbers?"** Say that no number was chosen by us except the limits: High begins where more mistakes spread than not, and Medium at one in three. That lasting harm counts one level more is our rule too. The percentages come from 481 planted mistakes and from edits that we ran. Say as well what it does not show: both projects are in Python, and the score says what to look at first, not what will fail.

**If they ask "does that hold for our COBOL?"** Say it openly: it was measured on one system, because we had no second one that can be run. Only batch programs were run, and the screens get the same numbers. With a bank's own jobs and test data the same script learns the numbers of that bank.

**If they ask "how much time does it save?"** Say that it has not been measured.

## A four-minute tour

### The ready-made video

- `demo/CodeAtlas-demo-voice.mp4`: just under two minutes, captions and a computer voice.
- `demo/CodeAtlas-demo-silent.mp4`: the same picture with captions and no sound, to record your own voice over (QuickTime or any video editor).

Both are assembled from real screens of the app, with added camera moves and pointer, plus a live recording of the 3D map. They are not one continuous screen capture. If the rules ask for a live screen recording, record your own with the script below (Shift+Command+5 on a Mac). The videos are too large for Git, so upload them separately.

### Before recording

1. Stop any old server, then run `make demo` and `make dev` and open http://localhost:5173.
2. Make the window full screen (1440 px wide or more) and keep the default paper theme (◐ switches to the dark one).
3. Pick `banking-java` on the home page.
4. Run through once without recording.

### The script

| Time | Do | Say |
| --- | --- | --- |
| 0:00 | Explore → **Insights** | "This is a money-transfer service we have never seen. CodeAtlas has already read it: two entry points, the business logic in TransferService, two tables." |
| 0:30 | **Architecture**. Hover `TransferService.java` | "Nobody drew this. Layers run from entry points to data stores. Hovering shows what depends on a file and what it uses." |
| 1:00 | Double-click `TransferService.java`, then `transfer` | "From the whole system down to one method, shown as a business process: three ways a transfer is refused, and every table it reads and writes." |
| 1:30 | Press **Statements**, then click a line in the code | "The diagram and the source stay linked in both directions." |
| 1:50 | Impact (◎ on the left). `transfer` is already chosen | "What if we change it? Medium risk, and not Low, because it writes to ACCOUNTS: wrong balances stay wrong after the repair. A public API depends on it, it enforces three business rules and no test reaches it. Below are the path from the API to the table, the rules, and the four tests to write first." |
| 2:25 | **Ask the code** → **Business rules** | "In plain English. Each rule links to the code that enforces it." |
| 2:50 | Ask the code → **API to database** | "And the path from the API to the database, call by call." |
| 3:05 | **Trust**, scroll slowly | "And we checked it on code we did not write. This is how often the links are right, how many it misses, and how often its first five tests catch a real fault." |
| 3:20 | Repository → `django`, Explore → **3D Map**, press **Spin** | "The same engine on 909 files. Every component named, every dependency drawn." |
| 3:35 | Repository → `app`, open **Insights** | "It reads mainframe code too: AWS CardDemo, COBOL and JCL." |
| 3:50 | **＋ Add repository** | "Point it at your own folder, Git URL or ZIP. In this local setup, CodeAtlas indexes it on this machine." |

## The two-file repair (two minutes)

Shows an edit that breaks another file, and its repair. Everything is local, in Python, and needs no AI key.

**Before.** Run `make dev`, open http://localhost:5173 and choose **Small shop**. Run `make repair-demo` once in a second terminal.

| Do | Say |
| --- | --- |
| Point at the card on the right: `place_order → check_payment`, **Fits** | "This rule refuses large online payments. CodeAtlas has already found who calls it." |
| In `payments.py`, line 6, type `, limit` after `total`. In line 8, replace `ONLINE_LIMIT` with `limit`. Or press **1. Change the rule** | "I only touched one file. A moment after I stop typing, it names a call in another file that no longer fits." |
| Point at **Way to POST /orders** | "And this is what it means for a customer: the rule, the checkout, the order API. Each step is a line of code." |
| Click **Open checkout.py:12** | "The finding opens the exact line." |
| Type `, payments.ONLINE_LIMIT` after `total`. Or press **2. Repair the caller** | "I repair it in the second file. The finding is resolved only because the call was read again and now fits." |
| Point at **Still worth a review** and `POST /orders` | "It does not claim that all is well. The rule works differently now, so it still lists the API and the test to run." |
| Show the terminal with `make repair-demo` | "And the test agrees: it passes, fails for exactly this reason, and passes again." |
| Press **Reset all**, then **Reset all** again | "These were drafts. The project was never touched." |

**If the editor fails:** open Impact → **A diff** and paste `scripts/repair_demo/1-rule.patch`. The change report shows the way from the rule to `POST /orders` and the tests to run. It does not name the missing value, and it cannot say that a finding was resolved: for that, show the output of `make repair-demo`.

**If checking while typing is slow:** untick **While I type** and press **Analyze changes** after each edit.

## One character, found by AI (two minutes)

Shows a change in behaviour that no broken call gives away. It needs a language model, such as Groq ([SETUP.md](SETUP.md)).

**Before.** Run `make boundary-demo AI=1`. It asks the model first, writes down its answer with the time, and only then runs the test. All of it is kept in `docs/boundary-run.json`. Read it: the model can miss, and the script says **MISS** if it does. Wait a minute before the demo, because of the provider's limit.

| Do | Say |
| --- | --- |
| Open **Small shop**, then `shop/payments.py`, line 8 | "This rule decides which orders the shop takes online." |
| Choose **Payment limit, one character** and press **1. Change the comparison** | "One character. The function takes the same values and the same code calls it. No call is broken." |
| Tick the box and press **Detect impact with AI** | "Now a language model reads the code. It gets the edit and the code around it, and none of our own findings." |
| Read out the input, **Original**, **Draft** and **Affects**, as they are | Say what it found. If it missed the case, say that it missed it. |
| Click the two quotes, then the steps to `POST /orders` | "Each quote was looked up in the source. A quote that does not exist is thrown out." |
| Point at **Test it recommends · Not run** | "This is a prediction. So we test it." |
| Show the terminal with `make boundary-demo` | "The same three orders each time: just below, exactly at and just above the limit. With the edit, only the one exactly at the limit fails. With the original back, all pass." |

**If the provider does not answer:** the panel says so, and nothing takes its place. Show `docs/boundary-run.json` if you recorded a run, and say that it is a recording, of which model and from when.
