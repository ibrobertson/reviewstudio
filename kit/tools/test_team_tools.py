"""Offline unit tests for team checkout CLI parsing in send_review.py and stdio MCP in reviewstudio_mcp.py."""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))
import reviewstudio_mcp  # noqa: E402
import send_review  # noqa: E402
import team_git  # noqa: E402


class TestTeamCliAndMcp(unittest.TestCase):
    def test_checkout_agent_uses_reported_machine(self) -> None:
        with patch.dict("os.environ", {"CODEX_THREAD_ID": "test"}, clear=True), patch("socket.gethostname", return_value="studio.local"):
            self.assertEqual(send_review.checkout_agent("producer"), "Codex on Studio")
            self.assertEqual(send_review.checkout_agent(""), "Codex on Studio")
            self.assertEqual(send_review.checkout_agent("Claude on Studio-02"), "Claude on Studio-02")
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(send_review.checkout_agent(""), "")

    def test_worktree_round_is_optional_and_forwarded(self) -> None:
        schemas = {t["name"]: t["inputSchema"] for t in reviewstudio_mcp.WORKTREE_TOOLS}
        submit = schemas["submit_worktree"]
        self.assertNotIn("round_label", schemas["prepare_worktree"]["properties"])
        self.assertIn("round_label", submit["properties"])
        self.assertNotIn("round_label", submit["required"])
        args = dict(project="river", claim_id=1, title="Birch", note="Wider crown. Check the silhouette.")
        with patch.object(team_git, "client"), patch.object(team_git, "prepare", return_value={"worktree": "."}), \
                patch.object(team_git, "submit") as publish:
            for label in ("", "Round 2 · Side view"):
                if label:
                    args["round_label"] = label
                reviewstudio_mcp.local_worktree("submit_worktree", args)
                self.assertEqual(publish.call_args.kwargs["round_label"], label)
                self.assertEqual(publish.call_args.args[4:6], (args["title"], args["note"]))

    def test_parse_claim_target(self) -> None:
        self.assertEqual(send_review._parse_claim_target("WO-130"), ("wo", "WO-130"))
        self.assertEqual(send_review._parse_claim_target("wo-042"), ("wo", "WO-042"))
        self.assertEqual(send_review._parse_claim_target("T-20261215-120000"), ("ticket", "T-20261215-120000"))
        self.assertEqual(send_review._parse_claim_target("ticket:T-123"), ("ticket", "T-123"))
        self.assertEqual(send_review._parse_claim_target("review:2026-12-15-trout"), ("review", "2026-12-15-trout"))
        self.assertEqual(send_review._parse_claim_target("2026-12-15-trout"), ("review", "2026-12-15-trout"))

    def test_team_flags_parse_without_files(self) -> None:
        a = send_review.parse_args(["--game", "Mend River", "--claims"])
        self.assertTrue(a.claims)
        a = send_review.parse_args(
            ["--game", "Mend River", "--claim", "WO-130", "--paths", "scenes/river.tscn", "scripts/fish/", "--branch", "wo-130"]
        )
        self.assertEqual(a.claim, "WO-130")
        self.assertEqual(a.paths, ["scenes/river.tscn", "scripts/fish/"])
        self.assertEqual(a.branch, "wo-130")
        a = send_review.parse_args(["--game", "Mend River", "--collect", "--mine"])
        self.assertTrue(a.collect and a.mine)
        a = send_review.parse_args(["--game", "Mend River", "--next-wo"])
        self.assertTrue(a.next_wo)

    def test_stdio_mcp_initialize_and_ping(self) -> None:
        mcp_script = TOOLS_DIR / "reviewstudio_mcp.py"
        msgs = "\n".join([
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"}),
        ]) + "\n"
        proc = subprocess.run(
            [sys.executable, str(mcp_script)],
            input=msgs,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        lines = [json.loads(l) for l in proc.stdout.strip().splitlines() if l.strip()]
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0]["id"], 1)
        self.assertEqual(lines[0]["result"]["serverInfo"]["name"], "review-studio-local")
        self.assertEqual(lines[1], {"jsonrpc": "2.0", "id": 2, "result": {}})

    def test_remote_validation_and_mcp_schema(self) -> None:
        self.assertEqual(team_git.validate_remote(TOOLS_DIR, ""), "")
        with self.assertRaises(ValueError):
            team_git.validate_remote(TOOLS_DIR, "--upload-pack=evil")
        with self.assertRaises(ValueError):
            team_git.validate_remote(TOOLS_DIR, "nonexistent-remote-xyz")
        for tool in reviewstudio_mcp.WORKTREE_TOOLS:
            self.assertIn("remote", tool["inputSchema"]["properties"])


if __name__ == "__main__":
    unittest.main()
