"""Africa's Talking SMS, free sandbox tier, with no SDK dependency.

Why no SDK
----------
The africastalking Python package is a thin wrapper over two HTTP endpoints. Calling them
with `requests` is fewer moving parts, one less thing to install on the runner, and it
makes the sandbox and live difference explicit instead of hidden in a constructor.

Sandbox versus live, and the bill
---------------------------------
Sandbox: username is literally "sandbox", the host is api.sandbox.africastalking.com, and
messages only reach phones registered in the simulator. Nothing is charged and no real
phone is touched. This is the default, deliberately.

Live: username is your app's name, the host is api.africastalking.com, and each message
costs money. AT_ENVIRONMENT must be set to "live" on purpose, and SEND_ENABLED must also
be true. Two switches rather than one, because the cost of getting this wrong is real SMS
to real farmers.

A free Africa's Talking account carries a small promotional balance; sending beyond it
fails with InsufficientBalance, which this reports verbatim rather than swallowing.

Environment
-----------
  AT_USERNAME      "sandbox", or your live app username
  AT_API_KEY       from the Africa's Talking dashboard, Settings, API Key
  AT_SENDER_ID     optional alphanumeric sender ID; omit on sandbox
  AT_ENVIRONMENT   "sandbox" (default) or "live"
  SEND_ENABLED     "true" to actually post; anything else logs and returns ok=False
"""
from __future__ import annotations

import os
from typing import Any

import requests

from ..config import load_env

load_env()

SANDBOX_HOST = "https://api.sandbox.africastalking.com"
LIVE_HOST = "https://api.africastalking.com"
TIMEOUT = 30


def _config() -> dict[str, Any]:
    env = os.environ.get("AT_ENVIRONMENT", "sandbox").strip().lower()
    username = os.environ.get("AT_USERNAME", "sandbox").strip()
    # The one combination that is always a mistake: a live host with the sandbox username,
    # or the reverse. Fail loudly instead of posting to the wrong place.
    if env == "live" and username == "sandbox":
        raise RuntimeError("AT_ENVIRONMENT=live but AT_USERNAME is still 'sandbox'")
    if env != "live" and username != "sandbox":
        raise RuntimeError(
            f"AT_USERNAME={username!r} looks like a live app, but AT_ENVIRONMENT is "
            f"{env!r}. Set AT_ENVIRONMENT=live to use it.")
    return {
        "env": env,
        "username": username,
        "api_key": os.environ.get("AT_API_KEY", ""),
        "sender": os.environ.get("AT_SENDER_ID", "").strip(),
        "host": LIVE_HOST if env == "live" else SANDBOX_HOST,
        "enabled": os.environ.get("SEND_ENABLED", "").strip().lower() == "true",
    }


def segments(body: str) -> int:
    """How many SMS one message costs.

    The whole unit economics claim is one SQL query and one SMS per ward per day, so a
    template that quietly runs to 161 characters doubles the bill. GSM-7 gives 160 per
    segment and 153 when concatenated; any character outside GSM-7 forces UCS-2 at 70.
    Swahili uses plain Latin letters, so GSM-7 is the normal case.
    """
    gsm7 = set(
        "@£$¥èéùìòÇ\nØø\rÅå"
        "Δ_ΦΓΛΩΠΨΣΘΞÆæß"
        "É !\"#¤%&'()*+,-./0123456789:;<=>?"
        "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§"
        "¿abcdefghijklmnopqrstuvwxyzäöñüà"
    )
    if any(ch not in gsm7 for ch in body):
        per = 70 if len(body) <= 70 else 67
    else:
        per = 160 if len(body) <= 160 else 153
    return max(1, -(-len(body) // per))


def send(phone: str, body: str) -> dict[str, Any]:
    """Send one SMS. Returns ok, messageId, cost, error. Never raises on a send failure.

    A failed send must not abort a fan-out that still has 200 people to reach, so the
    error is returned and recorded against that one message.
    """
    cfg = _config()

    if not cfg["enabled"]:
        return {"ok": False, "error": "SEND_ENABLED is not true; nothing was sent",
                "would_send": body, "to": phone, "segments": segments(body)}
    if not cfg["api_key"]:
        return {"ok": False, "error": "AT_API_KEY is not set"}

    data = {"username": cfg["username"], "to": phone, "message": body}
    if cfg["sender"]:
        data["from"] = cfg["sender"]

    try:
        r = requests.post(
            f"{cfg['host']}/version1/messaging",
            data=data,
            headers={"apiKey": cfg["api_key"],
                     "Accept": "application/json",
                     "Content-Type": "application/x-www-form-urlencoded"},
            timeout=TIMEOUT,
        )
    except requests.RequestException as exc:
        return {"ok": False, "error": f"network: {exc}"}

    if r.status_code >= 400:
        return {"ok": False, "error": f"HTTP {r.status_code}: {r.text[:300]}"}

    try:
        payload = r.json()
    except ValueError:
        return {"ok": False, "error": f"not JSON: {r.text[:300]}"}

    recipients = payload.get("SMSMessageData", {}).get("Recipients", [])
    if not recipients:
        # The gateway accepted the request and sent to nobody. On sandbox this almost
        # always means the number is not registered in the simulator.
        return {"ok": False,
                "error": payload.get("SMSMessageData", {}).get("Message",
                                                               "no recipients accepted"),
                "raw": payload}

    rec = recipients[0]
    ok = str(rec.get("status", "")).lower() == "success"
    return {"ok": ok,
            "messageId": rec.get("messageId"),
            "cost": rec.get("cost"),
            "status": rec.get("status"),
            "error": None if ok else rec.get("status"),
            "segments": segments(body)}


def render(template: str, ward: str, confidence_pct: int | None) -> str:
    """Fill an alert template.

    If confidence_pct is null the whole confidence sentence is removed, not left as
    "Confidence %." or "Confidence None%". A number that means nothing is a liability, and
    a blank where a number should be is the same liability with extra steps.
    """
    out = template.replace("{ward}", ward)
    if confidence_pct is None:
        for tail in (" Uhakika {conf}%.", " Confidence {conf}%.",
                     "Uhakika {conf}%.", "Confidence {conf}%."):
            out = out.replace(tail, "")
        out = out.replace("{conf}", "")
    else:
        out = out.replace("{conf}", str(int(confidence_pct)))
    return out.strip()


if __name__ == "__main__":  # a smoke test that costs nothing
    import json
    import sys

    to = sys.argv[1] if len(sys.argv) > 1 else "+254700000000"
    msg = "Ngao test: mvua kubwa saa 48 zijazo. Funika mahindi yanayokaushwa sasa."
    print(f"{len(msg)} chars, {segments(msg)} SMS segment(s)")
    print(json.dumps(send(to, msg), indent=2))
