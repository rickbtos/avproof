# SPDX-License-Identifier: Apache-2.0
"""T-SEC-01/02: avproof never opens a network connection while checking.

Static scan of the package: no networking module is imported, every FFmpeg
and ffprobe invocation restricts protocols to local files, and no shell is
used to start a process.
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "avproof"
NETWORK = {"socket", "ssl", "urllib", "http", "requests", "httpx", "ftplib", "smtplib", "asyncio", "aiohttp",
           "xmlrpc", "telnetlib", "websocket", "websockets"}


def modules():
    return sorted(SRC.rglob("*.py"))


class NoNetwork(unittest.TestCase):
    def test_no_network_imports(self):
        for path in modules():
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    names = [node.module]
                for n in names:
                    self.assertNotIn(n.split(".")[0], NETWORK, f"{path.name} imports {n}")

    def test_ffmpeg_calls_restrict_protocols(self):
        text = (SRC / "media.py").read_text(encoding="utf-8")
        tree = ast.parse(text)
        calls = 0
        for node in ast.walk(tree):
            if isinstance(node, ast.List) and any(
                    isinstance(e, ast.Constant) and e.value in ("-i", "-show_streams", "-show_entries")
                    for e in node.elts):
                calls += 1
                consts = [e.value for e in node.elts if isinstance(e, ast.Constant)]
                self.assertIn("-protocol_whitelist", consts, ast.get_source_segment(text, node))
                i = consts.index("-protocol_whitelist")
                self.assertEqual(consts[i + 1], "file")
        self.assertGreaterEqual(calls, 2)

    def test_no_shell(self):
        for path in modules():
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("shell=True", text, path.name)
            self.assertNotIn("os.system", text, path.name)
            self.assertNotIn("os.popen", text, path.name)


class NoNetworkAtRunTime(unittest.TestCase):
    """T-SEC-04: a full check/verify/gate in this process never touches the socket layer.

    Covers avproof's own process only. External checkers run as separate
    programs; what they do is out of avproof's control (SECURITY.md).
    """

    def test_commands_run_with_sockets_disabled(self):
        import os
        import socket
        from unittest import mock

        from _support import DATA, run_json, tmpdir, write_spec

        def refuse(*_a, **_k):
            raise AssertionError("avproof tried to use the network")

        d = tmpdir()
        media = d / "clip.mp4"
        media.write_bytes(b"pretend video\n")
        spec = write_spec(d, {"avproof_spec": "0.1", "name": "net", "external": [
            {"checker": "qc-skill", "kind": "video", "rules": {"video": {}}},
            {"checker": "rendercheck", "args": ["--max-black", "0.5"]}]})
        env = {"AVPROOF_QC": str(DATA / "stubs" / "qc_stub.py"),
               "AVPROOF_RENDERCHECK": str(DATA / "stubs" / "rendercheck_stub.py"), "AVPROOF_STUB_MODE": "pass"}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(socket, "socket", side_effect=refuse), \
                mock.patch.object(socket, "create_connection", side_effect=refuse), \
                mock.patch.object(socket, "getaddrinfo", side_effect=refuse):
            rc = d / "r.json"
            self.assertEqual(run_json("check", media, "--spec", spec, "--receipt", rc)[0], 0)
            self.assertEqual(run_json("verify", media, "--spec", spec, "--receipt", rc)[0], 0)
            self.assertEqual(run_json("gate", media, "--spec", spec, "--receipt", rc,
                                      "--decision-out", d / "decision.json")[0], 0)


if __name__ == "__main__":
    unittest.main()
