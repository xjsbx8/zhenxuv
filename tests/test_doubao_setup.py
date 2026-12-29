"""Run from repo root with python -B -m unittest discover -s tests."""
import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import setup_doubao as setup


class LocalSetup(unittest.TestCase):
    def test_missing_files(self):
        with tempfile.TemporaryDirectory() as base, mock.patch.object(setup, "ROOT", Path(base)):
            with self.assertRaisesRegex(FileNotFoundError, "doubao_stdio"):
                setup.settings()

    def test_missing_media(self):
        with tempfile.TemporaryDirectory() as base, mock.patch.object(setup, "ROOT", Path(base)), \
                mock.patch.object(setup.shutil, "which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "ffmpeg"):
                setup.check_media()

    def test_invalid_override(self):
        with mock.patch.dict(os.environ, FRAME_AI_PYTHON="relative/python"):
            with self.assertRaisesRegex(ValueError, "FRAME_AI_PYTHON"):
                setup.settings()

    def test_page_and_override(self):
        with mock.patch.dict(os.environ, FRAME_AI_PYTHON=sys.executable):
            server = setup.settings()
        self.assertEqual(server["env"], {"FRAME_AI_PYTHON": sys.executable})
        server["args"][0] = "中文 & test/<script>.py"
        page = setup.format_page(server, "example")
        self.assertIn("中文 &amp; test/&lt;script&gt;.py", page)
        self.assertIn(setup.CHECK, page)
        self.assertNotIn("{rows}", page)
        self.assertEqual(page.count("<button "), 5)

    def test_incomplete_probe_does_not_write(self):
        with tempfile.TemporaryDirectory() as base, mock.patch.object(setup, "ROOT", Path(base)), \
                mock.patch.object(setup, "settings", return_value={"command": "test", "args": []}), \
                mock.patch.object(setup, "check_media"), \
                mock.patch.object(setup.subprocess, "run", return_value=mock.Mock(returncode=0, stdout=b"")):
            with self.assertRaisesRegex(ValueError, "未收到完整"):
                setup.prepare()
            self.assertEqual(list(Path(base).iterdir()), [])

    def test_stdio_session(self):
        asyncio.run(self.session())

    async def session(self):
        with mock.patch.dict(os.environ, FRAME_AI_PYTHON=""):
            server = setup.settings()
        self.assertNotIn("env", server)
        self.assertEqual(len(server["args"]), 1)
        env = os.environ.copy()
        for key in ("PYTHONUTF8", "PYTHONPATH", "FRAME_TOOL_PROFILE", "FRAME_AI_PYTHON"):
            env.pop(key, None)
        process = await asyncio.create_subprocess_exec(
            server["command"], *server["args"], cwd=tempfile.gettempdir(), env=env,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, limit=4 * 1024 * 1024)

        async def request(method, params, seq=None):
            message = {"jsonrpc": "2.0", "method": method, "params": params}
            if seq is not None:
                message["id"] = seq
            process.stdin.write((json.dumps(message) + "\n").encode())
            await process.stdin.drain()
            if seq is not None:
                reply = json.loads(await asyncio.wait_for(process.stdout.readline(), timeout=40))
                self.assertEqual(reply["id"], seq)
                return reply["result"]

        try:
            init = await request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                               "clientInfo": {"name": "neutral", "version": "1"}}, 1)
            self.assertEqual(init["serverInfo"]["name"], "zhenxuv")
            await request("notifications/initialized", {})
            names = {t["name"] for t in (await request("tools/list", {}, 2))["tools"]}
            self.assertEqual(len(names), 5)
            self.assertTrue({"frame_tools", "frame_flow"} <= names)
            for i in (3, 4):
                result = await request("tools/call", {"name": "frame_tools", "arguments": {"action": "list"}}, i)
                self.assertFalse(result.get("isError"))
                data = json.loads(result["content"][0]["text"])
                self.assertEqual(data["visible_count"], len(names))
                self.assertGreater(data["total_count"], len(names))
                self.assertTrue(data["groups"])
        finally:
            process.stdin.close()
            try:
                await asyncio.wait_for(process.wait(), 10)
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
                raise
        self.assertEqual(process.returncode, 0)
