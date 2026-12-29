"""Edits to three more libraries that the setup installs, two of each take code out.

As in large.py, the patterns were written before a model was asked about any of these
edits, and one of them was too narrow. It is marked below. What an edit does is not
written here, but found by running it.

One of the edits that change nothing does change what an object gets that says it is
false and yet has a value of 0.7. The model came up with it. Such an object is made for
the purpose, so its answer counts as wrong.
"""

from cases import ANY, Case

HUB, PYG, SQL = "huggingface_hub/", "pygments/", "sqlalchemy/"
CRASH = r"error|rais|exception|crash|fail|undefined|not defined"
UNSET = r"NameError|not defined|undefined|AttributeError|no attribute|" + CRASH

HUGGINGFACE = [
    Case(
        "hub-fraction-padded",
        "hub",
        "parse_datetime() fills short fractions of a second up on the wrong side",
        [
            (
                HUB + "utils/_datetime.py",
                'date_string = f"{base}.{fraction[:6]:0<6}Z"',
                'date_string = f"{base}.{fraction[:6]:0>6}Z"',
            )
        ],
        r"\.\d{1,5}Z|millisecond|fraction|fewer|less than|short|digit",
        ANY,
        # Widened after an answer wrote 05.000123 for the seconds, as it is.
        r"\.000\d|\b\d{1,3} ?(?:µs|us|micro)|microsecond|left|small|lead|wrong",
    ),
    Case(
        "hub-thousand",
        "hub",
        "Exactly 1000 bytes are no longer written as 1.0K",
        [
            (
                HUB + "utils/_cache_manager.py",
                "        if abs(num_f) < 1000.0:",
                "        if abs(num_f) <= 1000.0:",
            )
        ],
        r"1,?000|exactly|power|equal",
        r"1\.0 ?K|1\.0 ?M|next|larger|unit|K\b",
        r"1,?000(?:\.0)?",
    ),
    Case(
        "hub-full-shard",
        "hub",
        "A shard that is filled up exactly is split before its last tensor",
        [
            (
                HUB + "serialization/_base.py",
                "        if current_shard_size + tensor_size > max_shard_size:",
                "        if current_shard_size + tensor_size >= max_shard_size:",
            )
        ],
        r"exact|equal|sum|total|add up|==|reach|same|=",
        r"one|same|single|together|\b1\b|fit|includ|both|shard",
        r"two|split|separate|new|\b2\b|next|another|own",
    ),
    Case(
        "hub-revision-slash",
        "hub",
        "The slash in the name of a revision is no longer escaped in a URL",
        [
            (
                HUB + "file_download.py",
                'revision=quote(revision, safe="")',
                "revision=quote(revision)",
            )
        ],
        r"/|slash",
        r"%2F|encod|escap|quot",
        r"/|slash|unescap|not (?:be )?(?:encod|escap|quot)|literal|raw",
    ),
    Case(
        "hub-double-dash",
        "hub",
        "A repo ID is only refused if it has both -- and ..",
        [
            (
                HUB + "utils/_validators.py",
                '    if "--" in repo_id or ".." in repo_id:',
                '    if "--" in repo_id and ".." in repo_id:',
            )
        ],
        r"--|\.\.|dash|dot|hyphen",
        r"refus|reject|rais|error|invalid|exception",
        r"accept|allow|pass|valid|return|no (?:error|exception)|not (?:be )?rais",
    ),
    Case(
        "hub-url-slash",
        "hub",
        "The slash after the address of the Hub stays in front of the repo ID",
        [
            (
                HUB + "hf_api.py",
                'hf_id = hf_id_normalized[len(hub_url_without_protocol) :].lstrip("/")',
                "hf_id = hf_id_normalized[len(hub_url_without_protocol) :]",
            )
        ],
        r"http|url|huggingface\.co",
        ANY,
        r"empty|\"\"|''|wrong|/|namespace|" + CRASH,
    ),
    Case(
        "hub-ignore-or-none",
        "hub",
        "filter_repo_objects() asks in another way whether something is ignored",
        [
            (
                HUB + "utils/_paths.py",
                "        if ignore_patterns is not None and any("
                "fnmatchcase(path, r) for r in ignore_patterns):",
                "        if any(fnmatchcase(path, r) for r in ignore_patterns or ()):",
            )
        ],
    ),
    Case(
        "hub-ljust",
        "hub",
        "parse_datetime() fills up the fraction with ljust()",
        [
            (
                HUB + "utils/_datetime.py",
                'date_string = f"{base}.{fraction[:6]:0<6}Z"',
                'date_string = f"{base}." + fraction[:6].ljust(6, "0") + "Z"',
            )
        ],
    ),
    Case(
        "hub-no-separators",
        "hub",
        "_normalize_separators() is taken out, and its callers stay",
        [
            (
                HUB + "utils/_paths.py",
                "def _normalize_separators(value: str | Path) -> str:\n"
                "    # Repo paths always use `/` and `\\` is not an fnmatch escape "
                "character, so treating backslashes as path separators\n"
                "    # (e.g. patterns built with `os.path.join` on Windows) is safe.\n"
                "    # `value` can be a `Path` if a custom `key` returns one; coerce "
                "to `str` first.\n"
                '    return str(value).replace("\\\\", "/")\n',
                "",
            )
        ],
        ANY,
        ANY,
        UNSET,
    ),
    Case(
        "hub-size-units",
        "hub",
        "parse_size_to_int() needs a second argument that nobody gives it",
        [
            (
                HUB + "serialization/_base.py",
                "def parse_size_to_int(size_as_str: str) -> int:",
                "def parse_size_to_int(size_as_str: str, units: dict[str, int]) -> int:",
            ),
            (
                HUB + "serialization/_base.py",
                "    if unit not in SIZE_UNITS:",
                "    if unit not in units:",
            ),
            (
                HUB + "serialization/_base.py",
                "    multiplier = SIZE_UNITS[unit]",
                "    multiplier = units[unit]",
            ),
        ],
        r"str|\"|'|GB|MB|size",
        ANY,
        r"TypeError|missing|required|argument|" + CRASH,
    ),
]
PYGMENTS = [
    Case(
        "pyg-shebang-flag",
        "pygments",
        "Options in the first line of a script count as the name of its program",
        [
            (
                PYG + "util.py",
                "                     if x and not x.startswith('-')][-1]",
                "                     if x][-1]",
            )
        ],
        r"-\w|option|flag|argument|dash|hyphen",
        r"true|match|recogni|detect|return|identif|1\.0|lexer|python|perl|bash",
        r"false|not|no\b|fail|0\.0|n't",
    ),
    Case(
        "pyg-option-on",
        "pygments",
        "get_bool_opt() does not know the word on any more",
        [
            (
                PYG + "util.py",
                "    elif string.lower() in ('1', 'yes', 'true', 'on'):",
                "    elif string.lower() in ('1', 'yes', 'true'):",
            )
        ],
        r"\bon\b",
        r"true|enabl|accept|valid",
        r"OptionError|" + CRASH,
    ),
    Case(
        "pyg-worst-lexer",
        "pygments",
        "Of all lexers that fit a file name, the one that fits least is taken",
        [
            (
                PYG + "lexers/__init__.py",
                "        return matches[-1][0]",
                "        return matches[0][0]",
            )
        ],
        r"\.\w|multiple|several|more than one|two|match",
        r"high|best|last|lexer",
        r"low|worst|first|least|wrong|lexer|other|different",
    ),
    Case(
        "pyg-always-a-newline",
        "pygments",
        "A newline is put at the end even when ensurenl is off",
        [
            (
                PYG + "lexer.py",
                "        if self.ensurenl and not text.endswith('\\n'):",
                "        if not text.endswith('\\n'):",
            )
        ],
        r"ensurenl",
        r"no|without|not|n't|as (?:it )?is|unchang|only|end|return|token",
        r"newline|\\n|line",
    ),
    Case(
        "pyg-keyword-kinds",
        "pygments",
        "KeywordCaseFilter leaves out every special kind of keyword",
        [
            (
                PYG + "filters/__init__.py",
                "    def filter(self, lexer, stream):\n"
                "        for ttype, value in stream:\n"
                "            if ttype in Keyword:\n"
                "                yield ttype, self.convert(value)",
                "    def filter(self, lexer, stream):\n"
                "        for ttype, value in stream:\n"
                "            if ttype is Keyword:\n"
                "                yield ttype, self.convert(value)",
            )
        ],
        r"Keyword\.\w+|sub-?type|child|specific|declaration|constant|namespace|type",
        r"convert|upper|lower|capital|case|changed",
        r"unchang|not|n't|origin|as (?:it )?is|stay|left|keep|remain|without",
    ),
    Case(
        "pyg-empty-token",
        "pygments",
        "string_to_tokentype() no longer treats an empty text apart",
        [
            (
                PYG + "token.py",
                "    if not s:\n        return Token\n    node = Token\n",
                "    node = Token\n",
            )
        ],
        r"empty|\"\"|''|blank|none|falsy",
        r"Token|root",
        r"AttributeError|" + CRASH,
    ),
    Case(
        "pyg-insert-later",
        "pygments",
        "do_insertions() puts what comes at the end of a token before the next one",
        [
            (
                PYG + "lexer.py",
                "        while insleft and i + len(v) >= index:",
                "        while insleft and i + len(v) > index:",
            )
        ],
    ),
    Case(
        "pyg-no-early-zero",
        "pygments",
        "make_analysator() leaves it to float() to refuse an answer that is nothing",
        [
            (
                PYG + "util.py",
                "        except Exception:\n            return 0.0\n"
                "        if not rv:\n            return 0.0\n        try:",
                "        except Exception:\n            return 0.0\n        try:",
            )
        ],
    ),
    Case(
        "pyg-no-file-match",
        "pygments",
        "_fn_matches() is taken out, and its callers stay",
        [
            (
                PYG + "lexers/__init__.py",
                "def _fn_matches(fn, glob):\n"
                '    """Return whether the supplied file name fn matches pattern '
                'filename."""\n'
                "    if glob not in _pattern_cache:\n"
                "        pattern = _pattern_cache[glob] = "
                "re.compile(fnmatch.translate(glob))\n"
                "        return pattern.match(fn)\n"
                "    return _pattern_cache[glob].match(fn)\n",
                "",
            )
        ],
        ANY,
        ANY,
        UNSET,
    ),
    Case(
        "pyg-no-convert",
        "pygments",
        "KeywordCaseFilter no longer sets how to convert a keyword",
        [
            (
                PYG + "filters/__init__.py",
                "        self.convert = getattr(str, case)\n",
                "",
            )
        ],
        ANY,
        ANY,
        UNSET,
    ),
]
SQLALCHEMY = [
    Case(
        "sa-empty-password",
        "sqlalchemy",
        "An empty password is left out when a URL is written",
        [
            (
                SQL + "engine/url.py",
                "            if self.password is not None:\n                s +=",
                "            if self.password:\n                s +=",
            )
        ],
        r"empty|\"\"|''|blank|:@",
        r":|\*\*\*|colon",
        r"no|without|omit|drop|left out|@|lose|lost|miss|only",
    ),
    Case(
        "sa-offset-alone",
        "sqlalchemy",
        "An offset without a limit no longer brings LIMIT -1 with it",
        [
            (
                SQL + "sql/compiler.py",
                "            if select._limit_clause is None:\n"
                '                text += "\\n LIMIT -1"\n'
                '            text += " OFFSET " + self.process(select._offset_clause, '
                "**kw)\n        return text\n\n    def fetch_clause(",
                '            text += " OFFSET " + self.process(select._offset_clause, '
                "**kw)\n        return text\n\n    def fetch_clause(",
            )
        ],
        r"offset",
        r"LIMIT -1",
        r"OFFSET|without|no|omit|only",
    ),
    Case(
        "sa-padded-bool",
        "sqlalchemy",
        "asbool() no longer strips the spaces around a word",
        [
            (
                SQL + "util/langhelpers.py",
                "        obj = obj.strip().lower()\n        if obj in",
                "        obj = obj.lower()\n        if obj in",
            )
        ],
        r"space|\s['\"]|['\"]\s|strip|pad|\\n",
        r"true|false|accept|strip",
        r"ValueError|" + CRASH,
    ),
    Case(
        "sa-nothing-excluded",
        "sqlalchemy",
        "NOT IN with an empty list finds no row instead of every row",
        [
            (
                SQL + "sql/compiler.py",
                '                return "NULL) OR (1 = 1"',
                '                return "NULL) AND (1 = 1"',
            )
        ],
        r"empty|\[\]|\(\)|no (?:values|elements|items)",
        r"all|every|OR|true|row|match",
        r"no\b|none|NULL|AND|false|empty|zero|exclud|not",
    ),
    Case(
        "sa-mixed-case",
        "sqlalchemy",
        "Names with capital letters are no longer quoted",
        [
            (
                SQL + "sql/compiler.py",
                "            or not self.legal_characters.match(str(value))\n"
                "            or (lc_value != value)\n",
                "            or not self.legal_characters.match(str(value))\n",
            )
        ],
        r"[a-z][A-Z]|[A-Z][a-z]|case|capital",
        r"quot|\"",
        r"not|n't|without|unquot|no\b|bare|\w",
    ),
    Case(
        "sa-name-just-fits",
        "sqlalchemy",
        "A made-up name of exactly the longest length is shortened too",
        [
            (
                SQL + "sql/compiler.py",
                "        if isinstance(name, elements._truncated_label):\n"
                "            if len(name) > max_:",
                "        if isinstance(name, elements._truncated_label):\n"
                "            if len(name) >= max_:",
            )
        ],
        r"exact|equal|63|==|same length|long as|max",
        r"unchang|full|as (?:it )?is|not|keep|kept|whole|origin|entire|\w",
        r"trunc|short|hash|md5|_\w{4}|cut",
    ),
    Case(
        "sa-either-host",
        "sqlalchemy",
        "A URL looks for the newer kind of address first",
        [
            (
                SQL + "engine/url.py",
                '        components["host"] = ipv4host or ipv6host',
                '        components["host"] = ipv6host or ipv4host',
            )
        ],
    ),
    Case(
        "sa-sorted-query",
        "sqlalchemy",
        "The query of a URL is sorted in one step",
        [
            (
                SQL + "engine/url.py",
                "            keys = list(self.query)\n            keys.sort()\n",
                "            keys = sorted(self.query)\n",
            )
        ],
    ),
    Case(
        "sa-no-shortening",
        "sqlalchemy",
        "_truncate_and_render_maxlen_name() is taken out, and its callers stay",
        [
            (
                SQL + "sql/compiler.py",
                "    def _truncate_and_render_maxlen_name(\n"
                "        self, name: str, max_: int, _alembic_quote: bool\n"
                "    ) -> str:\n"
                "        if isinstance(name, elements._truncated_label):\n"
                "            if len(name) > max_:\n"
                '                name = name[0 : max_ - 8] + "_" + '
                "util.md5_hex(name)[-4:]\n"
                "        else:\n"
                "            self.dialect.validate_identifier(name)\n\n"
                "        if not _alembic_quote:\n"
                "            return name\n"
                "        else:\n"
                "            return self.quote(name)\n\n",
                "",
            )
        ],
        r"index|constraint|name|table",
        ANY,
        UNSET,
    ),
    Case(
        "sa-no-render",
        "sqlalchemy",
        "render_as_string() no longer lets anybody choose to show the password",
        [
            (
                SQL + "engine/url.py",
                "    def render_as_string(self, hide_password: bool = True) -> str:",
                "    def render_as_string(self) -> str:",
            ),
            (
                SQL + "engine/url.py",
                '                    "***"\n                    if hide_password\n'
                "                    else quote(str(self.password), "
                'safe=" +")\n',
                '                    "***"\n',
            ),
        ],
        ANY,
        ANY,
        r"TypeError|unexpected|argument|\*\*\*|" + CRASH,
    ),
]
