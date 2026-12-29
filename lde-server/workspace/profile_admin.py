"""Offline provisioner. Only public.json and token.json (hash) go to the server."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def write(path, data):
    tmp = path.with_suffix(".new")
    tmp.write_text(data + "\n")
    tmp.replace(path)


def provision(out, agent, studio, project, days):
    for url in (agent, studio):
        if not re.fullmatch(r"https://[a-z0-9][a-z0-9.-]+", url):
            raise ValueError("Expected HTTPS origin")
    if agent == studio or not 1 <= days <= 365:
        raise ValueError("Use separate hosts and a lifetime of 1–365 days")
    out.mkdir(parents=True, mode=0o700, exist_ok=True)
    if out.stat().st_mode & 0o077:
        raise ValueError("Profile directory must be private")
    key = out / "signing.key"
    if not key.exists():
        key.write_bytes(Ed25519PrivateKey.generate().private_bytes_raw())
    signer = Ed25519PrivateKey.from_private_bytes(key.read_bytes())
    pin = b64(signer.public_key().public_bytes_raw())
    profile = {"version": 1, "project": project, "studio": studio, "mcp": agent+"/mcp",
               "pdf": agent+"/api/pdf", "transport": "streamable-http",
               "auth": {"scheme": "Bearer", "environment": "LDE_AGENT_TOKEN"}}
    payload = b64(json.dumps(profile, ensure_ascii=False, separators=(",", ":")).encode())
    header = b64(b'{"alg":"EdDSA","typ":"JOSE"}')
    sig = b64(signer.sign((header+"."+payload).encode()))
    write(out/"public.json", json.dumps({"protected": header, "payload": payload, "signature": sig}))
    write(out/"public.key", pin)
    write(out/"connect.url", agent+"/#"+pin)
    write(out/"mcp.json", json.dumps({"mcpServers": {"lde": {"url": profile["mcp"],
          "headers": {"Authorization": "Bearer ${LDE_AGENT_TOKEN}"}}}}, indent=2))
    token = secrets.token_urlsafe(32)
    write(out/"agent.token", token)
    write(out/"token.json", json.dumps({"sha256": hashlib.sha256(token.encode()).hexdigest(),
                                         "expires": int(time.time()) + days*86400}))


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    cli.add_argument("agent")
    cli.add_argument("studio")
    cli.add_argument("project")
    cli.add_argument("--days", type=int, default=90)
    args = cli.parse_args()
    provision(**vars(args))
