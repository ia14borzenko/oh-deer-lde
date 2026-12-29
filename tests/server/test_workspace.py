"""Local tests of the isolated server. No network, portal or credentials required."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from cryptography.exceptions import InvalidSignature

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "lde-server/workspace")]
from connect import verified
from gateway import allows
from profile_admin import provision
from worker import Remote, URI


class Profiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.make()

    def make(self):
        provision(self.dir, "https://agent.example.org", "https://studio.example.org", "demo", 1)

    def test_signed_profile(self):
        data = json.loads((self.dir/"public.json").read_bytes())
        pin = (self.dir/"public.key").read_text().strip()
        cfg = verified(data, pin)
        self.assertEqual(cfg["mcp"], "https://agent.example.org/mcp")
        with self.assertRaises(InvalidSignature):
            verified(dict(data, payload="e30"), pin)
        with self.assertRaises(InvalidSignature):
            verified(data, "A"*43)

    def test_revoke_and_expire(self):
        token = (self.dir/"agent.token").read_text().strip()
        policy = json.loads((self.dir/"token.json").read_bytes())
        auth = "Bearer " + token
        self.assertTrue(allows(auth, policy))
        self.assertFalse(allows(auth, dict(policy, expires=0)))
        self.assertFalse(allows(token, policy))
        self.assertFalse(allows("", policy))
        for f in ("token.json", "public.json", "mcp.json", "connect.url"):
            self.assertNotIn(token, (self.dir/f).read_text())
        key = (self.dir/"public.key").read_bytes()
        self.make()
        self.assertEqual((self.dir/"public.key").read_bytes(), key)
        self.assertFalse(allows(auth, json.loads((self.dir/"token.json").read_bytes())))


class Policy(unittest.TestCase):
    def setUp(self):
        self.rpc = Remote(Mock(root=ROOT, doc="main"))

    def request(self, method, **params):
        return self.rpc.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})

    def test_locked_scope(self):
        for name in ("write_file", "project_open", "project_list", "update", "document_switch",
                     "submit", "share_new", "read", "new_calc", "restore"):
            with self.subTest(tool=name):
                self.assertEqual(self.request("tools/call", name=name)["error"]["code"], -32602)

    def test_schema_is_enforced(self):
        for name, args in [
            ("edit_element", {"new_src": "x", "uid": "a"}),
            ("edit_element", {"new_src": "x", "uid": "a", "base_src": None}),
            ("insert_element", {"src": "x", "after_uid": "", "file": "extra.md"}),
            ("insert_element", {"src": "x", "after_uid": ""}),
            ("list", {"what": "--help"}),
            ("render_page", {"width": False}),
        ]:
            with self.subTest(tool=name), patch.object(self.rpc, "_call_locked") as handler:
                self.assertTrue(self.rpc.call(name, args)["isError"])
                handler.assert_not_called()

    def test_resources(self):
        tools = self.request("tools/list")["result"]["tools"]
        render = next(x for x in tools if x["name"] == "render_page")
        self.assertEqual(render["_meta"]["ui"]["resourceUri"], URI)
        resource = self.request("resources/read", uri=URI)["result"]["contents"][0]
        self.assertIn("ui/initialize", resource["text"])
        self.assertIn("ui/notifications/tool-result", resource["text"])
        self.assertIn("error", self.request("resources/read", uri="file:///not-available"))


if __name__ == "__main__":
    unittest.main()
