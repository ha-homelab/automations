"""Reject uncertain scope before skipping required Home Assistant runtime work."""

import json
import os
from pathlib import Path
import subprocess
import sys
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/validate.yml"


class ScopeGateTests(unittest.TestCase):
    def run_gate(self, result):
        text = WORKFLOW.read_text().split(
            "      - name: Require successful change classification\n", 1
        )[1]
        lines = []
        for line in text.split("        run: |\n", 1)[1].splitlines():
            if line and not line.startswith("          "):
                break
            lines.append(line)
        result = subprocess.run(
            [sys.executable, "-c", textwrap.dedent("\n".join(lines))],
            env={**os.environ, "SCOPE": json.dumps(result)},
            capture_output=True,
            timeout=10,
        )
        return result.returncode

    def test_proven_paths_pass(self):
        for run, reason in [
            ("true", "non-documentation-change"),
            ("false", "documentation-only"),
        ]:
            self.assertEqual(
                self.run_gate(
                    {"result": "success", "outputs": {"run": run, "reason": reason}}
                ),
                0,
            )

    def test_failed_missing_and_uncertain_scopes_fail(self):
        for status in ["failure", "cancelled", "skipped"]:
            self.assertNotEqual(
                self.run_gate(
                    {
                        "result": status,
                        "outputs": {"run": "false", "reason": "documentation-only"},
                    }
                ),
                0,
            )
        for output in [
            {},
            {"run": "false"},
            {"run": "maybe"},
            {"run": "false", "reason": "git-error"},
        ]:
            self.assertNotEqual(
                self.run_gate({"result": "success", "outputs": output}), 0
            )
        self.assertNotEqual(self.run_gate({}), 0)


if __name__ == "__main__":
    unittest.main()
