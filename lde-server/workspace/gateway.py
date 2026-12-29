"""Private nginx auth_request endpoint. No project, plaintext token or network access."""
import hashlib
import hmac
import json
import re
import socketserver
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path


def allows(header, policy):
    if not re.fullmatch(r"Bearer [A-Za-z0-9_-]{43}", header, re.I):
        return False
    actual = hashlib.sha256(header[7:].encode()).hexdigest()
    return policy["expires"] > time.time() and hmac.compare_digest(actual, policy["sha256"])


class Auth(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        try:
            ok = allows(self.headers.get("Authorization", ""), json.loads(Path("/policy/token.json").read_bytes()))
        except (OSError, ValueError, KeyError, TypeError):
            ok = False
        self.send_response(204 if ok else 401)
        if not ok:
            self.send_header("WWW-Authenticate", 'Bearer realm="LDE"')
        self.end_headers()


if __name__ == "__main__":
    path = Path("/ipc/auth.sock")
    path.unlink(missing_ok=True)
    with socketserver.UnixStreamServer(str(path), Auth) as server:
        path.chmod(0o660)
        server.serve_forever()
