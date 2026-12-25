"""Which tables a SQL statement reads and writes, for every language that embeds SQL."""

import re

# Locking and upsert clauses use the word UPDATE without naming a table.
CLAUSE = re.compile(
    r"\b(?:(?:FOR|DO|KEY|ON)\s+UPDATE\b"
    r"|(DELETE\s+FROM|FROM|JOIN|INTO|UPDATE)\s+([\w.-]+))",
    re.IGNORECASE,
)


def table_access(sql):
    """Yield (READS or WRITES, table name) in the order they are written."""
    for clause, table in CLAUSE.findall(sql):
        if table:
            reads = clause.upper() in ("FROM", "JOIN")
            yield "READS" if reads else "WRITES", table.rstrip(".")
