# Who CodeAtlas is for

CodeAtlas is for teams who have to change a system they did not write. Before they change a piece of code, it shows what depends on it, how risky a change is and why, and what to test.

The first users we have in mind are banks, insurers and public offices with COBOL systems. Those systems still do the daily work, the people who wrote them are leaving, and a wrong change reaches customers' money.

## The problem

- Most trouble comes from changes. Google's reliability engineers put roughly 70% of outages down to changes in a live system ([Site Reliability Engineering, 2016](https://sre.google/sre-book/introduction/)).
- There is a lot of old code. A survey paid for by Micro Focus, a seller of COBOL tools, estimated 775 to 850 billion lines of COBOL in daily use in 2022. Take the number as an estimate.
- Before a change, somebody has to find out what else uses the code. Without a map that means searching, reading and asking around, and what is missed shows up in production.

## Four situations

Each one is a card on the home page. It opens a sample project on the right screen.

### 1. Change a rule in an old system

**Who:** a developer at a bank with COBOL. **Task:** interest has to be worked out differently.

The card opens the change report of `1300-COMPUTE-INTEREST` in CardDemo, a mainframe credit card system published by AWS. It says:

- The batch job `INTCALC` runs this code, through the program `CBACT04C`.
- It leads to a write to `TRANSACT-FILE`, so a mistake ends up in stored transactions.
- The formula itself: balance times rate, divided by 1200.
- No test reaches it, and which three to write.
- The risk is High, **73 of 100**. No program calls this one, but 14 other programs read the accounts and transactions that it writes. We planted 657 mistakes in this system and ran its batch jobs, and so many of those in code like this changed several jobs. [RISK.md](RISK.md) has the trial.

### 2. Check an edit before it goes live

**Who:** a developer, or whoever reviews the change. **Task:** one character changes in a payment rule, from `>` to `>=`.

No call breaks, so nothing stands out. The card opens **AI Impact** on this example. Make the edit and press **Detect impact with AI**. In our runs the model found that an order of exactly 5,000 is now refused, showed the way to `POST /orders` and named the test to run. It is a prediction: `make boundary-demo` runs the test that proves it.

### 3. Take over code you did not write

**Who:** a new team member, or a company that takes over a project. **Task:** understand it.

The card opens the summary of Healthchecks, a real web service of about 48,000 lines: what it is, its main ideas, what it does, where to start reading and what is risky.

### 4. Move off a mainframe in steps

**Who:** a team that replaces old software. **Task:** decide what goes first.

The card opens **Modernize** on CardDemo. It ranks the parts by how much of their work stays inside them, and lists for each one the interfaces to offer, the data it shares and an order for the moves.

## What it does not do

- It reads code and does not run it. What is decided at run time can be missing from the map.
- It does not replace tests. It says which to run and which to write.
- We have not measured how much time it saves a team. [TESTING.md](TESTING.md) has what we did measure, and [RISK.md](RISK.md) says what the risk score is based on.
- COBOL links have not been scored against somebody else's answers, because we found none that are published.
