"""MCP stdio adapter for a pinned, signed LDE profile. Credentials never enter the profile."""
import argparse
import base64
import http.client
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def decode(s):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", s):
        raise ValueError("Invalid base64url")
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def verified(jws, pin):
    key = Ed25519PublicKey.from_public_bytes(decode(pin))
    protected, payload = jws["protected"], jws["payload"]
    key.verify(decode(jws["signature"]), (protected+"."+payload).encode("ascii"))
    if json.loads(decode(protected)) != {"alg": "EdDSA", "typ": "JOSE"}:
        raise ValueError("Unexpected signature format")
    cfg = json.loads(decode(payload))
    if (cfg["version"] != 1 or cfg["transport"] != "streamable-http"
            or not re.fullmatch(r"https://[a-z0-9][a-z0-9.-]+/mcp", cfg["mcp"])
            or cfg["auth"]["scheme"] != "Bearer"):
        raise ValueError("Unsupported profile")
    return cfg


def exchange(url, body=None, token=None):
    target = urlsplit(url)
    if target.scheme != "https" or not target.hostname or target.username or target.port:
        raise ValueError("Expected HTTPS origin")
    headers = {"Accept": "application/json, text/event-stream"}
    if token:
        headers.update({"Authorization": "Bearer " + token, "Content-Type": "application/json",
                        "MCP-Protocol-Version": "2025-06-18"})
    conn = http.client.HTTPSConnection(target.hostname, timeout=115)
    try:
        conn.request("GET" if body is None else "POST", target.path, body, headers)
        res = conn.getresponse()
        if res.status == 202:
            return None
        if res.status != 200:
            raise OSError(f"LDE HTTP {res.status}")
        limit = 16*1024*1024 if token else 32768
        data = res.read(limit+1)
        if len(data) > limit:
            raise ValueError("Response too large")
        return json.loads(data)
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", help="HTTPS connection link with #public-key or local public.json")
    parser.add_argument("--key", help="Owner's pinned Ed25519 public key (base64url)")
    parser.add_argument("--token-file", type=Path, help="Local mode 0600 file, otherwise LDE_AGENT_TOKEN")
    parser.add_argument("--verify", action="store_true", help="Print authenticated public profile and exit")
    args = parser.parse_args()
    if args.profile.startswith("https://"):
        url = urlsplit(args.profile)
        if url.path not in ("", "/", "/.well-known/lde.json") or url.query:
            parser.error("Expected connection URL")
        pin = args.key or url.fragment
        data = exchange("https://"+url.netloc+"/.well-known/lde.json")
    else:
        pin = args.key
        data = json.loads(Path(args.profile).read_bytes())
    if not pin:
        parser.error("Missing trusted public key")
    cfg = verified(data, pin)
    if args.verify:
        print(json.dumps(cfg, ensure_ascii=False, indent=2))
        return
    if args.token_file:
        if args.token_file.stat().st_mode & 0o077:
            parser.error("Token file must not be readable by group or others")
        token = args.token_file.read_text().strip()
    else:
        token = os.environ.get("LDE_AGENT_TOKEN", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        parser.error("Missing or invalid agent credential")
    for line in sys.stdin.buffer:
        msg = None
        try:
            msg = json.loads(line)
            reply = exchange(cfg["mcp"], line, token)
        except (ValueError, OSError, http.client.HTTPException) as exc:
            if isinstance(msg, dict) and "id" not in msg:
                continue
            reply = {"jsonrpc": "2.0", "id": msg.get("id") if isinstance(msg, dict) else None,
                     "error": {"code": -32000, "message": f"LDE unavailable ({type(exc).__name__})"}}
        if reply is not None:
            print(json.dumps(reply, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
