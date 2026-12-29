"""What Pygments makes of some options, file names and texts, as JSON."""

import json

from pygments import highlight, lexers, token, util
from pygments.filters import KeywordCaseFilter
from pygments.formatters import NullFormatter
from pygments.lexer import do_insertions
from pygments.token import Token


def outcome(call, *given, **more):
    try:
        said = call(*given, **more)
        return said if isinstance(said, str) else repr(said)
    except Exception as exc:  # noqa: BLE001 - a crash is an outcome too
        return f"{type(exc).__name__}: {exc}"


def over(call, given):
    return {repr(g): outcome(call, g) for g in given}


def name(lexer):
    return lexer and lexer.__name__


SCRIPTS = [
    "#!/usr/bin/env python\nx = 1\n",
    "#!/usr/bin/python -u\nx = 1\n",
    "#!/usr/bin/perl -w\nmy $x = 1;\n",
    "#!/bin/bash\necho hi\n",
    "#!/bin/bash -e\necho hi\n",
    "#!\n",
    "#! -x\n",
    "just words",
    "<?php echo 1; ?>",
    "<!DOCTYPE html><html></html>",
]
NAMES = [
    *("a.py", "Makefile", "x.h", "x.html", "x.sql", "x.pl", "x.m", "x.v", "x.unknown"),
    *("CMakeLists.txt", "x.txt", "x.inc", "x.cls", "x.bas", "Dockerfile", ""),
]
CODE = {
    "python": "import os\nif True and None:\n    pass\n",
    "java": "public class A { int x = 1; }\n",
    "sql": "select a from b;\n",
}
WORDS = [
    True,
    False,
    1,
    0,
    "on",
    "ON",
    "off",
    "yes",
    "no",
    "true",
    "1",
    "0",
    "maybe",
    "",
]


def cased(language, case):
    lexer = lexers.get_lexer_by_name(language)
    return list(
        KeywordCaseFilter(case=case).filter(lexer, lexer.get_tokens(CODE[language]))
    )


def inserted(at):
    """Puts a mark at each of the places into three tokens."""
    marks = [(i, [(0, Token.Mark, f"<{i}>")]) for i in at]
    tokens = [(0, Token.A, "abc"), (3, Token.B, "de"), (5, Token.C, "f")]
    return list(do_insertions(marks, tokens))


def rated(value):
    class Rated:
        @util.make_analysator
        def analyse_text(text):
            return value

    return Rated.analyse_text("x")


def written(text, **options):
    return highlight(
        text, lexers.get_lexer_by_name("python", **options), NullFormatter()
    )


found = {
    "shebang_matches": {
        f"{text!r}, {program}": outcome(util.shebang_matches, text, program)
        for text in SCRIPTS
        for program in ("python", "perl", "bash")
    },
    "guess_lexer": over(lambda t: name(type(lexers.guess_lexer(t))), SCRIPTS),
    "get_bool_opt": over(lambda w: util.get_bool_opt({"x": w}, "x"), WORDS),
    "get_lexer_by_name": {
        f"{alias}, {options}": outcome(
            lambda: name(type(lexers.get_lexer_by_name(alias, **options)))
        )
        for alias, options in [
            *(("python", {}), ("PYTHON", {}), ("no such thing", {}), ("", {})),
            *(("python", {"stripall": w}) for w in ("on", "off", "yes")),
        ]
    },
    "find_lexer_class_for_filename": over(
        lambda n: name(lexers.find_lexer_class_for_filename(n)), NAMES
    ),
    "get_lexer_for_filename": over(
        lambda n: name(type(lexers.get_lexer_for_filename(n))), NAMES
    ),
    "guess_lexer_for_filename": over(
        lambda n: name(type(lexers.guess_lexer_for_filename(n, "x = 1\n"))), NAMES
    ),
    "highlight": {
        f"{text!r}, {options}": outcome(written, text, **options)
        for text in ("x = 1", "x = 1\n", "\n x\n\n", "")
        for options in ({}, {"ensurenl": False}, {"stripnl": False}, {"stripall": True})
    },
    "KeywordCaseFilter": {
        f"{language}, {case}": outcome(cased, language, case)
        for language in CODE
        for case in ("upper", "capitalize", "lower")
    },
    "string_to_tokentype": over(
        token.string_to_tokentype,
        ["", "Token", "String.Double", "Keyword", "lower", Token.Name, "Name."],
    ),
    "do_insertions": over(
        inserted,
        [
            (),
            (0,),
            (1,),
            (3,),
            (5,),
            (6,),
            (9,),
            (0, 3),
            (3, 3),
            (3, 5, 6),
            (2, 4, 6, 7),
        ],
    ),
    "make_analysator": over(
        rated,
        [
            None,
            0,
            0.0,
            "",
            False,
            True,
            [],
            {},
            0.3,
            1,
            7,
            -2,
            "0.5",
            "no",
            float("nan"),
        ],
    ),
}
print(json.dumps(found))
