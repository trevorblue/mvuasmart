"""Read settings from a .env file, so no password is ever typed into a terminal or a chat.

What a .env file is
-------------------
A plain text file of NAME=value lines, sitting in the repository root, holding the
settings a program needs at startup. Nothing magic: this module reads it and puts each
line into the process environment, which is where every script here already looks.

What it protects and what it does not
-------------------------------------
It keeps the password out of the two places it would actually leak: the shell history, and
git. `.gitignore` has `.env` in it, so the file cannot be committed by accident.

It does NOT encrypt anything. Anyone who can read the file can read the password. That is
fine for a local development database and is the normal arrangement; for the GitHub
Actions runner the same values go in repository secrets instead, which are encrypted.

Precedence: a real environment variable always wins over the file. That way a CI run,
where the values arrive as secrets, is unaffected by whatever a .env happens to contain.

Usage, at the top of any script:

    from standalone.config import load_env
    load_env()
"""
from __future__ import annotations

import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT = os.path.join(ROOT, ".env")

_loaded = False


def load_env(path: str | None = None, override: bool = False) -> dict[str, str]:
    """Read .env into os.environ. Returns the names it set, never the values.

    Returning only the names is deliberate: a caller that prints the result to a log
    cannot leak a password by doing so.
    """
    global _loaded
    path = path or os.environ.get("NGAO_ENV_FILE") or DEFAULT
    found: dict[str, str] = {}

    if not os.path.exists(path):
        _loaded = True
        return found

    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            # `export FOO=bar` is accepted, because people paste that shape out of habit.
            if line.startswith("export "):
                line = line[len("export "):].strip()
            if "=" not in line:
                continue
            name, _, value = line.partition("=")
            name, value = name.strip(), value.strip()
            # Strip one matching pair of surrounding quotes, and nothing else. A password
            # containing a quote in the middle must survive intact.
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            if not name:
                continue
            if override or name not in os.environ:
                os.environ[name] = value
            found[name] = "set"

    _loaded = True
    return found


def database_url() -> str:
    """The connection string, or a message saying exactly what to do about its absence."""
    if not _loaded:
        load_env()
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise SystemExit(
            "DATABASE_URL is not set.\n\n"
            "Create a file called .env in the repository root containing:\n\n"
            "    DATABASE_URL=postgresql://ngao:YOUR_PASSWORD@localhost:5432/ngao\n\n"
            "Copy standalone/.env.example to .env and fill in the password. The file is\n"
            "already in .gitignore, so it cannot be committed."
        )
    return url


def redact(url: str) -> str:
    """postgresql://ngao:secret@host/db  ->  postgresql://ngao:***@host/db

    Used wherever a connection string is printed, which is the other way a password
    escapes: into a log that somebody later pastes into a chat or an issue.
    """
    if "://" not in url or "@" not in url:
        return url
    scheme, _, rest = url.partition("://")
    creds, _, host = rest.rpartition("@")
    if ":" in creds:
        user, _, _pw = creds.partition(":")
        creds = f"{user}:***"
    return f"{scheme}://{creds}@{host}"


if __name__ == "__main__":
    names = load_env()
    print(f".env: {len(names)} setting(s) loaded" if names
          else f"no .env found at {DEFAULT}")
    for n in sorted(names):
        print(f"  {n}")
    url = os.environ.get("DATABASE_URL", "")
    print(f"\nDATABASE_URL = {redact(url) if url else '(not set)'}")
    print(f"AT_USERNAME  = {os.environ.get('AT_USERNAME', '(not set)')}")
    print(f"AT_API_KEY   = {'set' if os.environ.get('AT_API_KEY') else '(not set)'}")
    print(f"SEND_ENABLED = {os.environ.get('SEND_ENABLED', '(not set)')}")
