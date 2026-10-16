"""Parse every statement in standalone/db/*.sql as PostgreSQL, and fail on Oracle leftovers.

Why this exists
---------------
The schema is a translation of an Oracle file, and the failure mode of a translation is a
single surviving Oracle function that nobody notices until psql stops on it. This parses
the whole folder with a real SQL parser in the postgres dialect, and separately greps the
non-comment lines for the Oracle constructs this port was supposed to remove.

It is not a substitute for applying the files to a live database - a parser will not catch
a column that does not exist - but it does catch every syntax error and every leftover,
which is what a first run usually stops on.

Usage: python standalone/db/check_sql.py
"""
from __future__ import annotations

import glob
import os
import re
import sys

import sqlglot

HERE = os.path.dirname(os.path.abspath(__file__))

# Oracle-only constructs that must not survive the port. Each is a regex applied to the
# SQL with comments stripped, because the headers name these on purpose when explaining
# what was translated.
ORACLE = {
    "VARCHAR2": r"\bVARCHAR2\b",
    "NUMBER type": r"\bNUMBER\s*(\(|,|\s+(NOT|NULL|PRIMARY|DEFAULT|GENERATED))",
    "NVL": r"\bNVL\s*\(",
    "SYSDATE / SYSTIMESTAMP": r"\bSYS(DATE|TIMESTAMP)\b",
    "FROM dual": r"\bFROM\s+dual\b",
    "LISTAGG": r"\bLISTAGG\s*\(",
    "REGEXP_LIKE": r"\bREGEXP_LIKE\s*\(",
    "MERGE INTO": r"\bMERGE\s+INTO\b",
    "GENERATED AS IDENTITY": r"\bGENERATED\s+(ALWAYS|BY\s+DEFAULT)\b",
    "SDO_": r"\bSDO_",
    "CLOB": r"\bCLOB\b",
    "TO_CHAR on json": r"\bTO_CHAR\s*\(\s*\w*payload",
}


def strip_comments(sql: str) -> str:
    out = []
    for line in sql.splitlines():
        if line.lstrip().startswith("--"):
            continue
        # an inline -- comment, ignoring one inside a quoted string
        if "--" in line:
            q = False
            for i, ch in enumerate(line):
                if ch == "'":
                    q = not q
                elif not q and ch == "-" and line[i:i + 2] == "--":
                    line = line[:i]
                    break
        out.append(line)
    return "\n".join(out)


def main() -> None:
    files = sorted(glob.glob(os.path.join(HERE, "*.sql")))
    if not files:
        sys.exit("no .sql files found")

    failures = 0
    for path in files:
        raw = open(path, encoding="utf-8").read()
        code = strip_comments(raw)

        leftovers = [name for name, pat in ORACLE.items()
                     if re.search(pat, code, re.IGNORECASE)]

        try:
            parsed = sqlglot.parse(code, dialect="postgres")
            statements = [s for s in parsed if s is not None]
            err = None
        except Exception as exc:  # sqlglot raises ParseError and friends
            statements, err = [], str(exc).splitlines()[0][:200]

        name = os.path.basename(path)
        if err:
            print(f"FAIL  {name:<26} parse error: {err}")
            failures += 1
        elif leftovers:
            print(f"FAIL  {name:<26} Oracle syntax survived: {', '.join(leftovers)}")
            failures += 1
        else:
            print(f"ok    {name:<26} {len(statements)} statements parse as postgres")

    print()
    if failures:
        sys.exit(f"{failures} file(s) failed")
    print(f"{len(files)} files, all parse as PostgreSQL, no Oracle-only syntax left")


if __name__ == "__main__":
    main()
