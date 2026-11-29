import tempfile
import unittest
from pathlib import Path

from auto_pr import apply_changes, extract_mentioned_files, parse_llm_json, safe_repo_path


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

    def test_apply_changes_atomic_validation(self):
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

            written = apply_changes(root, [{"path": "nested/ok.txt", "content": "hello"}])
            self.assertEqual(written, ["nested/ok.txt"])
            self.assertEqual((root / "nested/ok.txt").read_text(encoding="utf-8"), "hello")


if __name__ == "__main__":
    unittest.main()
