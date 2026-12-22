import tempfile
import unittest
from pathlib import Path

from auto_pr import (
    apply_changes,
    extract_mentioned_files,
    is_bot_workflow,
    normalize_error_signature,
    parse_llm_json,
    safe_repo_path,
    verify_changes,
)


class TestAutoPR(unittest.TestCase):
    def test_safe_repo_path_blocks_traversal_and_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ok = safe_repo_path(root, "src/app.py")
            self.assertEqual(ok, (root / "src/app.py").resolve())

            for bad in ["../secret.txt", "/etc/passwd", ".git/config", ""]:
                with self.assertRaises(ValueError):
                    safe_repo_path(root, bad)

            with self.assertRaises(ValueError):
                safe_repo_path(root, ".github/workflows/ci.yml", allow_workflow_edits=False)

            wf_ok = safe_repo_path(root, ".github/workflows/ci.yml", allow_workflow_edits=True)
            self.assertEqual(wf_ok, (root / ".github/workflows/ci.yml").resolve())

    def test_normalize_error_signature_is_stable_across_timestamps_and_ids(self):
        log1 = "2026-12-01T10:12:00.123Z Error: ModuleNotFoundError in commit a1b2c3d4 run 123456"
        log2 = "2026-12-10T22:45:59.999Z Error: ModuleNotFoundError in commit deadbeef run 987654"
        sig1 = normalize_error_signature("CI", log1)
        sig2 = normalize_error_signature("CI", log2)
        self.assertEqual(sig1, sig2)
        self.assertEqual(len(sig1), 10)
        self.assertNotEqual(sig1, normalize_error_signature("Build", log1))

    def test_extract_mentioned_files_exact_and_basename(self):
        tracked = ["src/auth.py", "src/utils/date.py", "tests/test_auth.py", "a/dup.py", "b/dup.py"]
        log = "Traceback in src/auth.py line 12 -> failed inside date.py and dup.py"
        found = extract_mentioned_files(log, tracked)
        self.assertEqual(found, ["src/auth.py", "src/utils/date.py"])

    def test_parse_llm_json_fenced_and_validation(self):
        raw = '```json\n{"summary": "Fixed bug", "changes": [{"path": "a.py", "content": "x=1"}]}\n```'
        parsed = parse_llm_json(raw)
        self.assertEqual(parsed["summary"], "Fixed bug")
        self.assertEqual(len(parsed["changes"]), 1)

        with self.assertRaises(ValueError):
            parse_llm_json('{"summary": "No list"}')

    def test_apply_changes_and_verify_syntax(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                apply_changes(
                    root,
                    [
                        {"path": "ok.txt", "content": "hi"},
                        {"path": "../escape.txt", "content": "nope"},
                    ],
                )
            self.assertFalse((root / "ok.txt").exists())

            written = apply_changes(root, [{"path": "good.py", "content": "x = 1 + 2\n"}])
            self.assertIsNone(verify_changes(root, written))

            bad = apply_changes(root, [{"path": "bad.py", "content": "def broken(:\n"}])
            self.assertIsNotNone(verify_changes(root, bad))

            bad_json = apply_changes(root, [{"path": "bad.json", "content": "{not json"}])
            self.assertIsNotNone(verify_changes(root, bad_json))


    def test_is_bot_workflow(self):
        self.assertTrue(is_bot_workflow("PR-Agent + Sign-off"))
        self.assertTrue(is_bot_workflow("Auto-PR"))
        self.assertTrue(is_bot_workflow("AUTO-PR"))
        self.assertTrue(is_bot_workflow("Scheduled Failure Watcher"))
        self.assertTrue(is_bot_workflow("Repo-Wide Improve"))
        self.assertTrue(is_bot_workflow("Auto-Fixer"))
        self.assertFalse(is_bot_workflow(""))
        self.assertFalse(is_bot_workflow("CI"))
        self.assertFalse(is_bot_workflow("Build and Test"))


if __name__ == "__main__":
    unittest.main()
