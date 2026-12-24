import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import auto_pr
from auto_pr import (
    apply_changes,
    call_llm,
    call_manifest,
    extract_mentioned_files,
    is_bot_workflow,
    normalize_error_signature,
    open_or_update_pr,
    parse_llm_json,
    resolve_model_candidates,
    rollback_changes,
    safe_repo_path,
    verify_changes,
)


class _FakeHTTPResponse:
    def __init__(self, payload: dict):
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def _http_error(url: str, code: int, body: str) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        url, code, f"HTTP {code}", hdrs={}, fp=io.BytesIO(body.encode("utf-8"))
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

    def test_parse_llm_json_fenced_prose_and_validation(self):
        raw = '```json\n{"summary": "Fixed bug", "changes": [{"path": "a.py", "content": "x=1"}]}\n```'
        parsed = parse_llm_json(raw)
        self.assertEqual(parsed["summary"], "Fixed bug")
        self.assertEqual(len(parsed["changes"]), 1)

        wrapped = 'Here is the fix:\n{"summary": "Wrapped", "changes": []}\nThanks!'
        self.assertEqual(parse_llm_json(wrapped)["summary"], "Wrapped")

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
        self.assertFalse(is_bot_workflow("CodeQL Advanced"))
        self.assertFalse(is_bot_workflow("Build and Test"))

    def test_resolve_model_candidates_dedupes_and_strips_prefix(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GEMINI_FALLBACK_MODELS", None)
            self.assertEqual(
                resolve_model_candidates("gemini/gemini-4-hydrogen"),
                ["gemini-4-hydrogen", "gemini-3.8-flash", "gemini-flash-lite-latest"],
            )
            self.assertEqual(
                resolve_model_candidates("gemini-3.8-flash"),
                ["gemini-3.8-flash", "gemini-flash-lite-latest"],
            )
        with mock.patch.dict(
            os.environ,
            {"GEMINI_FALLBACK_MODELS": "gemini/gemini-2.5-flash, gemini-4-hydrogen"},
            clear=False,
        ):
            self.assertEqual(
                resolve_model_candidates("gemini-4-hydrogen"),
                ["gemini-4-hydrogen", "gemini-2.5-flash"],
            )

    def test_call_manifest_handles_unconfigured_success_and_banner(self):
        self.assertIsNone(call_manifest("sys", "usr", manifest_url="", manifest_key=""))

        ok_resp = _FakeHTTPResponse(
            {"choices": [{"message": {"content": '{"summary": "ok", "changes": []}'}}]}
        )
        with mock.patch.object(auto_pr.urllib.request, "urlopen", return_value=ok_resp) as m_open:
            text = call_manifest(
                "sys",
                "usr",
                manifest_url="https://manifest.example/v1/",
                manifest_key="secret-key",
            )
        self.assertEqual(text, '{"summary": "ok", "changes": []}')
        req = m_open.call_args.args[0]
        self.assertEqual(req.full_url, "https://manifest.example/v1/chat/completions")

        err_resp = _FakeHTTPResponse(
            {"choices": [{"message": {"content": "[🦚 Manifest] provider down"}}]}
        )
        with mock.patch.object(auto_pr.urllib.request, "urlopen", return_value=err_resp):
            self.assertIsNone(
                call_manifest(
                    "sys",
                    "usr",
                    manifest_url="https://manifest.example/v1",
                    manifest_key="secret-key",
                )
            )

    def test_call_llm_manifest_primary_skips_direct_gemini(self):
        manifest_payload = '{"summary": "from manifest", "changes": [{"path": "a.py", "content": "x = 1\\n"}]}'
        with mock.patch.object(auto_pr, "call_manifest", return_value=manifest_payload):
            with mock.patch.object(auto_pr.urllib.request, "urlopen") as m_open:
                res = call_llm("", "", "gemini-4-hydrogen", "fix it", retry_delay=0)
        self.assertEqual(res["summary"], "from manifest")
        m_open.assert_not_called()

    def test_call_llm_retries_503_and_falls_back_to_next_gemini_model(self):
        calls: list[tuple[str, dict, dict]] = []
        ok_body = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {
                                        "summary": "recovered on fallback",
                                        "changes": [{"path": "a.py", "content": "x = 2\n"}],
                                    }
                                )
                            }
                        ]
                    }
                }
            ]
        }

        def fake_urlopen(req, timeout=90):
            body = json.loads(req.data.decode("utf-8"))
            headers = {k.lower(): v for k, v in req.header_items()}
            calls.append((req.full_url, body, headers))
            if "gemini-4-hydrogen" in req.full_url:
                raise _http_error(req.full_url, 503, '{"error":{"code":503,"status":"UNAVAILABLE"}}')
            return _FakeHTTPResponse(ok_body)

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GEMINI_FALLBACK_MODELS", None)
            with mock.patch.object(auto_pr, "call_manifest", return_value=None):
                with mock.patch.object(auto_pr.urllib.request, "urlopen", side_effect=fake_urlopen):
                    res = call_llm(
                        "",
                        "test-api-key",
                        "gemini-4-hydrogen",
                        "fix failing test",
                        service_tier="flex",
                        retry_delay=0,
                    )

        self.assertEqual(res["summary"], "recovered on fallback")
        # 2 attempts on gemini-4-hydrogen (initial + 1 retry on 503), then 1 success on gemini-3.8-flash
        self.assertEqual(len(calls), 3)
        self.assertIn("gemini-4-hydrogen:generateContent", calls[0][0])
        self.assertIn("gemini-4-hydrogen:generateContent", calls[1][0])
        self.assertIn("gemini-3.8-flash:generateContent", calls[2][0])
        self.assertEqual(calls[2][1]["serviceTier"], "flex")
        self.assertEqual(calls[2][2]["x-goog-api-key"], "test-api-key")

    def test_call_manifest_handles_malformed_url(self):
        self.assertIsNone(
            call_manifest("sys", "usr", manifest_url="not-a-valid-url", manifest_key="k")
        )

    def test_filter_changes_blocks_oversized_truncated_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            big = root / "big.py"
            big.write_text("x" * (auto_pr.MAX_FILE_CHARS + 10), encoding="utf-8")
            small = root / "small.py"
            small.write_text("x = 1\n", encoding="utf-8")
            kept = auto_pr.filter_changes(
                [
                    {"path": "big.py", "content": "truncated"},
                    {"path": "small.py", "content": "x = 2\n"},
                ],
                allow_workflow_edits=True,
                repo_root=root,
            )
            self.assertEqual([c["path"] for c in kept], ["small.py"])

    def test_call_llm_custom_base_url_uses_openai_compat_with_fallback(self):
        seen_models: list[str] = []

        def fake_urlopen(req, timeout=90):
            body = json.loads(req.data.decode("utf-8"))
            seen_models.append(body["model"])
            if body["model"] == "gemini-4-hydrogen":
                raise _http_error(req.full_url, 429, "rate limited")
            return _FakeHTTPResponse(
                {
                    "choices": [
                        {
                            "message": {
                                "content": '{"summary": "custom ok", "changes": []}'
                            }
                        }
                    ]
                }
            )

        with mock.patch.object(auto_pr, "call_manifest", return_value=None):
            with mock.patch.object(auto_pr.urllib.request, "urlopen", side_effect=fake_urlopen):
                res = call_llm(
                    "https://proxy.example/v1",
                    "proxy-key",
                    "gemini-4-hydrogen",
                    "fix",
                    fallback_models=["gemini-3.8-flash"],
                    retry_delay=0,
                )
        self.assertEqual(res["summary"], "custom ok")
        self.assertEqual(seen_models, ["gemini-4-hydrogen", "gemini-4-hydrogen", "gemini-3.8-flash"])

    def test_call_llm_raises_when_all_models_fail(self):
        with mock.patch.object(auto_pr, "call_manifest", return_value=None):
            with mock.patch.object(
                auto_pr.urllib.request,
                "urlopen",
                side_effect=_http_error("https://example.invalid", 503, "busy"),
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    call_llm(
                        "",
                        "key",
                        "gemini-4-hydrogen",
                        "fix",
                        fallback_models=["gemini-3.8-flash"],
                        retry_delay=0,
                    )
        self.assertIn("gemini-4-hydrogen", str(ctx.exception))
        self.assertIn("gemini-3.8-flash", str(ctx.exception))

    def test_rollback_changes_deletes_new_files_and_reverts_tracked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tracked = root / "tracked.py"
            tracked.write_text("orig\n", encoding="utf-8")
            created = root / "new_file.py"
            created.write_text("bad\n", encoding="utf-8")

            with mock.patch.object(auto_pr, "run") as m_run:
                rollback_changes(root, ["tracked.py", "new_file.py"], {"tracked.py"})

            m_run.assert_called_once_with(["git", "checkout", "--", "tracked.py"], check=False)
            self.assertFalse(created.exists())
            self.assertTrue(tracked.exists())

    def test_open_or_update_pr_stages_only_written_files(self):
        recorded: list[list[str]] = []

        def fake_run(cmd, *, check=True):
            recorded.append(cmd)
            if cmd[:3] == ["git", "diff", "--cached"]:
                return "scripts/auto_pr.py"
            if cmd[:3] == ["gh", "pr", "list"]:
                return "[]"
            if cmd[:3] == ["gh", "pr", "create"]:
                return "https://github.com/JWEB0689/github-auto-pr/pull/99"
            return ""

        with mock.patch.object(auto_pr, "run", side_effect=fake_run):
            url = open_or_update_pr(
                "auto-pr/issue-9",
                "fix: resolve #9",
                "body",
                False,
                written=["scripts/auto_pr.py"],
            )

        self.assertEqual(url, "https://github.com/JWEB0689/github-auto-pr/pull/99")
        self.assertIn(["git", "add", "--", "scripts/auto_pr.py"], recorded)
        self.assertNotIn(["git", "add", "-A"], recorded)


if __name__ == "__main__":
    unittest.main()
