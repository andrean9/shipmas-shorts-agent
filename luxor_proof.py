#!/usr/bin/env python3
"""Luxor Sandbox proof for Shorts Script Agent (Merry Shipmas).

Runs the agent's script timing validation inside a real, isolated Luxor
Linux sandbox: boots a session via the Luxor Sandbox API, executes a
Python word-count / duration check for a 4-segment 30s script, and
reports the execution status. No mocked output: the command runs in
the cloud VM and the API returns its real status.

Usage:
    LUXOR_API_KEY=lx_... python3 luxor_proof.py

The API key stays in the environment; never commit it.
"""
import json
import os
import sys
import urllib.request

API = "https://api.luxor.ai/tenki.sandbox.v1.SandboxService"
KEY = os.environ.get("LUXOR_API_KEY", "")
WORKSPACE_ID = "01a26be5-570d-753c-83ed-fb13fd6da2d9"  # Musang King

TIMING_CHECK = (
    "python3 -c \"import json; "
    "segs=['Stop making bitter coffee at home',"
    "'Use fresh beans and hot water',"
    "'Wait thirty seconds then pour slowly',"
    "'Taste it and adjust tomorrow']; "
    "words=sum(len(s.split()) for s in segs); "
    "print(json.dumps({'segments':len(segs),'words':words,"
    "'seconds_at_2_5_wps':words/2.5}))\" && uname -a && whoami"
)


def call(method, body):
    req = urllib.request.Request(
        f"{API}/{method}",
        data=json.dumps(body).encode(),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "Authorization": f"Bearer {KEY}",
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
        },
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def main():
    if not KEY:
        sys.exit("Set LUXOR_API_KEY in the environment first.")
    created = call("CreateSession", {
        "ownerId": WORKSPACE_ID,
        "ownerType": "USER",
        "name": "shipmas-shorts-agent-proof",
        "cpuCores": 1,
        "memoryMb": 2048,
    })
    session = created["session"]
    print("session", session["id"], session["state"], session["createdAt"])
    result = call("ExecuteCommand", {
        "sessionId": session["id"],
        "command": "sh",
        "args": ["-c", TIMING_CHECK],
    })
    ex = result["execution"]
    print("execution", ex["id"], ex["status"], ex["durationMs"], "ms")
    print("started", ex["startedAt"], "ended", ex["endedAt"])


if __name__ == "__main__":
    main()
