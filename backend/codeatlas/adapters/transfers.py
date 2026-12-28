"""Which programs a COBOL variable can name.

A program often starts another through a data name: XCTL PROGRAM(NEXT-PGM). What that
name can hold is said by the MOVE statements before it, or by a table of names that is
written out as literals, often in a copybook.
"""

import re
from bisect import bisect_left
from collections import defaultdict
from typing import NamedTuple

VERBS = set(
    """ACCEPT ADD ALTER CALL CANCEL CLOSE COMPUTE CONTINUE DELETE DISPLAY DIVIDE ELSE
    END-ADD END-CALL END-COMPUTE END-DELETE END-DIVIDE END-EVALUATE END-EXEC END-IF
    END-MULTIPLY END-PERFORM END-READ END-REWRITE END-SEARCH END-START END-STRING
    END-SUBTRACT END-UNSTRING END-WRITE EVALUATE EXEC EXIT GO GOBACK IF INITIALIZE INSPECT
    MERGE MOVE MULTIPLY NEXT OPEN PERFORM READ RELEASE RETURN REWRITE SEARCH SET SORT
    START STOP STRING SUBTRACT UNSTRING WHEN WRITE""".split()
)
# After one of these the code may have come another way.
BRANCHES = set(
    """IF ELSE END-IF EVALUATE WHEN END-EVALUATE PERFORM END-PERFORM GO SEARCH
    END-SEARCH""".split()
)
OPENS = {"IF", "EVALUATE", "SEARCH", "WHEN", "ELSE"}
BLANK = set(
    "SPACE SPACES ZERO ZEROS ZEROES LOW-VALUE LOW-VALUES HIGH-VALUE HIGH-VALUES".split()
)
NAME = re.compile(r"[A-Z0-9#@$][A-Z0-9#@$-]{0,7}")
TOKEN = re.compile(r"'[^']*'|\"[^\"]*\"|[\w#@$-]+|[().]")
HEADING = re.compile(r"[A-Z0-9][\w-]*( SECTION)?\.")


class Move(NamedTuple):
    place: int
    line: int
    source: str
    literal: bool


class Moves:
    """What the program puts into its variables, in the order it is written."""

    def __init__(self, lines, values, declared):
        self.values, self.declared = values, declared
        self.into = defaultdict(list)
        self.branches = []
        self.lines = []
        tokens = []
        ended = True
        for code, line in lines:
            if ended and HEADING.fullmatch(code):
                self.branches.append(len(tokens))
            ended = code.endswith(".")
            for word in TOKEN.findall(code):
                tokens.append(word)
                self.lines.append(line)
        opened = False
        for i, word in enumerate(tokens):
            if word in BRANCHES or word == "." and opened:
                self.branches.append(i)
            opened = word in OPENS or opened and word != "."
            if word == "MOVE":
                self.read(tokens, i)
        self.branches.sort()

    def read(self, tokens, i):
        source = tokens[i + 1] if i + 1 < len(tokens) else ""
        at = next(
            (j for j in range(i + 2, min(i + 14, len(tokens))) if tokens[j] == "TO"), 0
        )
        if not at or VERBS & set(tokens[i + 2 : at]):
            return
        literal = source[:1] in {"'", '"'}
        if not literal and tokens[i + 2] == "(":
            source = ""  # a part of a value, or one of many
        move = Move(i, self.lines[i], source.strip("'\" "), literal)
        depth = 0
        for j in range(at + 1, len(tokens)):
            word = tokens[j]
            if word in VERBS or word == ".":
                break
            depth += (word == "(") - (word == ")")
            qualifies = word in {"OF", "IN"} or tokens[j - 1] in {"OF", "IN"}
            if not depth and word not in "()" and not qualifies:
                self.into[word].append(move)

    def just_before(self, name, line):
        """The MOVE that surely ran last before `line`, when nothing branches between."""
        here = bisect_left(self.lines, line)
        earlier = [m for m in self.into.get(name, ()) if m.place < here]
        if not earlier:
            return None
        last = earlier[-1]
        between = bisect_left(self.branches, last.place)
        clear = between == len(self.branches) or self.branches[between] >= here
        return last if clear else None

    def names(self, moves, seen=()):
        """The program names among what was moved, with the line that says so."""
        found = {}
        for move in moves:
            names = []
            if move.literal:
                names = [move.source]
            # A name from outside this program may have been filled by its caller.
            elif move.source in self.declared and move.source not in seen:
                if move.source in self.values:
                    names.append(self.values[move.source])
                deeper = self.into.get(move.source, ())
                names += self.names(deeper, (*seen, move.source))
            for name in names:
                if name not in BLANK and NAME.fullmatch(name):
                    found.setdefault(name, move.line)
        return found


def started(moves, transfers):
    """The program names behind each use of a variable to start one.

    `transfers` holds (variable, line, whether control does not come back) and the
    result has one {name: line that sets it} for each.
    """
    direct = [moves.just_before(name, line) for name, line, _ in transfers]
    # What was moved for a transfer that never comes back is not there for the others.
    spent = {
        id(m)
        for m, (_, _, leaves) in zip(direct, transfers)
        if m is not None and leaves
    }
    found = []
    for move, (name, _, _) in zip(direct, transfers):
        if move is not None:
            found.append(moves.names([move]))
            continue
        every = moves.into.get(name, [])
        left = [m for m in every if id(m) not in spent] or every
        names = moves.names(left)
        if name in moves.values:
            names.setdefault(moves.values[name], 0)
        found.append(names)
    return found


# Tables of names -------------------------------------------------------------

SENTENCE = re.compile(r"(?:'[^']*'|\"[^\"]*\"|[^'\".]|\.(?=\S))+")
ITEM = re.compile(r"\s*(\d\d?)\s+([\w-]+)(.*)", re.S)
PICTURE = re.compile(r"\bPIC(?:TURE)?\s+(?:IS\s+)?(\S+)")


class Item:
    def __init__(self, level, name="", rest=""):
        self.level, self.name, self.children = level, name, []
        spoken = re.sub(r"'[^']*'|\"[^\"]*\"", "''", rest)
        redefines = re.search(r"\bREDEFINES\s+([\w-]+)", spoken)
        self.redefines = redefines[1] if redefines else ""
        occurs = re.search(r"\bOCCURS\s+(?:\d+\s+TO\s+)?(\d+)", spoken)
        self.times = int(occurs[1]) if occurs else 1
        value = re.search(r"\bVALUE\s+(?:IS\s+)?(?:'([^']*)'|\"([^\"]*)\")", rest)
        self.value = (value[1] or value[2] or "").strip() if value else ""
        picture = PICTURE.search(spoken)
        self.own = width(picture[1], spoken) if picture else 0
        self.start = 0

    def one(self):
        """The length of one occurrence."""
        inside = sum(c.one() * c.times for c in self.children if not c.redefines)
        return self.own or inside

    def place(self, start):
        self.start = at = start
        starts = {}
        for child in self.children:
            child.place(starts.get(child.redefines, at))
            starts[child.name] = child.start
            if not child.redefines:
                at += child.one() * child.times


def width(picture, rest):
    size = 0
    for mark, times in re.findall(r"([A-Z9/,.+*$-])(?:\((\d+)\))?", picture):
        size += 0 if mark in "SVP" else int(times or 1)
    if re.search(r"\bCOMP(UTATIONAL)?-3\b|\bPACKED-DECIMAL\b", rest):
        return size // 2 + 1
    if re.search(r"\bCOMP(UTATIONAL)?(-[45])?\b|\bBINARY\b", rest):
        return 2 if size < 5 else 4 if size < 10 else 8
    return size


def tables(lines):
    """The names that a field of a table can hold: {field: [name, …]}.

    The names are written as unnamed literals one after another, and the table is laid
    over them with REDEFINES, so a field holds the literals that lie where it does.
    """
    text = []
    for code, _ in lines:
        if "PROCEDURE DIVISION" in code:
            break
        text.append(code)
    text = "\n".join(text)
    if "REDEFINES" not in text or "OCCURS" not in text:
        return {}
    top = Item(0)
    path = [top]
    for sentence in SENTENCE.findall(text):
        found = ITEM.match(sentence)
        if not found or int(found[1]) in (66, 78, 88):
            continue
        item = Item(int(found[1]), found[2], found[3])
        while path[-1].level >= item.level:
            path.pop()
        path[-1].children.append(item)
        path.append(item)
    top.place(0)
    literals = {}
    fields = defaultdict(list)

    def walk(item, starts, repeated):
        for child in item.children:
            offset = child.start - item.start
            length = child.one()
            again = [
                s + offset + n * length for s in starts for n in range(child.times)
            ][:5000]
            if child.value:
                literals[again[0]] = (length, child.value)
            many = repeated or child.times > 1
            if child.own and many and not child.value:
                fields[child.name].append((length, again))
            walk(child, again, many)

    walk(top, [0], False)
    found = {}
    for name, places in fields.items():
        held = [
            literals[at][1]
            for length, starts in places
            for at in starts
            if at in literals and literals[at][0] == length
        ]
        names = [h for h in dict.fromkeys(held) if NAME.fullmatch(h)]
        if names:
            found[name] = names
    return found


def from_tables(chunks):
    """Replace a variable that lies in such a table by the names in it."""
    books = {
        c["nodes"][0]["name"]: c
        for c in chunks.values()
        if c["nodes"] and c["nodes"][0]["kind"] == "copybook"
    }

    def copied(chunk):
        seen, todo = [chunk], [chunk]
        while todo:
            for _, kind, target, _ in todo.pop()["refs"]:
                book = books.get(target) if kind == "COPIES" else None
                if book and not any(book is s for s in seen):
                    seen.append(book)
                    todo.append(book)
        return seen

    for chunk in chunks.values():
        if not any(r[2].startswith("dynamic:") for r in chunk["refs"]):
            continue
        known = {}
        for part in copied(chunk):
            known = {**part.get("lists", {}), **known}
        refs = []
        for owner, kind, target, line in chunk["refs"]:
            names = known.get(target.removeprefix("dynamic:"), ())
            if target.startswith("dynamic:") and names:
                refs += [[owner, kind, f"held:{name}:0", line] for name in names]
            else:
                refs.append([owner, kind, target, line])
        chunk["refs"] = refs
