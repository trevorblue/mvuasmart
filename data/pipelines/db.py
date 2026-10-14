"""Run SQL against NgaoDB through the ORDS REST SQL endpoint.

Credentials come from .env (git-ignored) and are never printed. Usage:

    python db.py check                 # connection + schema summary
    python db.py file fixes/01.sql     # run a script, report errors
    python db.py query "SELECT ..."    # one statement, print rows
"""
from __future__ import annotations

import json
import os
import sys

import requests

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")


def load_env(path: str | None = None) -> dict:
    path = path or os.path.join(ROOT, ".env")
    env = {}
    if os.path.exists(path):
        for line in open(path):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    env.update({k: v for k, v in os.environ.items() if k.startswith(("NGAO_", "EE_"))})
    return env


ENV = load_env()
URL = ENV.get(
    "NGAO_ORDS_URL",
    "https://g93fcef1cec31ea-ngaodb.adb.eu-frankfurt-1.oraclecloudapps.com/ords/admin/_/sql",
)
SCHEMA = ENV.get("NGAO_SCHEMA", "WKSP_NGAO")


def _auth():
    pw = ENV.get("NGAO_ADB_ADMIN_PASSWORD", "")
    if not pw:
        sys.exit(
            "No database password yet.\n"
            "Open MVUA-SMART/.env and type the NgaoDB ADMIN password after "
            "NGAO_ADB_ADMIN_PASSWORD=  then save."
        )
    return ("ADMIN", pw)


def run(script: str, quiet: bool = True):
    """Run a SQL script. Returns (errors, full response)."""
    body = f"ALTER SESSION SET CURRENT_SCHEMA={SCHEMA};\n{script}"
    r = requests.post(
        URL, auth=_auth(), headers={"Content-Type": "application/sql"},
        data=body.encode(), timeout=300,
    )
    r.raise_for_status()
    j = r.json()
    errors = []
    for item in j.get("items", []):
        if item.get("errorCode") or item.get("errorMessage"):
            errors.append((item.get("statementText", "")[:120], item.get("errorMessage")))
        elif not quiet:
            rs = item.get("resultSet", {}).get("items", item.get("response"))
            if rs:
                print(json.dumps(rs, default=str, indent=2)[:4000])
    return errors, j


def rows(sql: str) -> list[dict]:
    """Run one SELECT and return its rows."""
    errs, j = run(sql if sql.rstrip().endswith(";") else sql + ";")
    if errs:
        raise RuntimeError(errs)
    for item in j.get("items", []):
        if "resultSet" in item:
            return item["resultSet"]["items"]
    return []


CHECKS = """
SELECT table_name, num_rows FROM all_tables WHERE owner='WKSP_NGAO' ORDER BY table_name;
"""


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "check":
        print("tables:")
        for r in rows(
            "SELECT table_name FROM all_tables WHERE owner='WKSP_NGAO' ORDER BY table_name"
        ):
            print("  ", r["table_name"])
    elif cmd == "file":
        errs, _ = run(open(sys.argv[2]).read(), quiet=False)
        for e in errs:
            print("ERR", e)
        sys.exit(1 if errs else 0)
    elif cmd == "query":
        for r in rows(sys.argv[2]):
            print(r)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
