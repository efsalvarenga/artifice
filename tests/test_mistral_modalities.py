"""Tests for mistral_ocr.py specialised modality script."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
import socket
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import mistral_ocr  # noqa: E402


class MistralOCRTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()

    def test_get_api_key_from_env(self):
        with patch.dict(os.environ, {"MISTRAL_API_KEY": "secret-test-key"}):
            self.assertEqual(mistral_ocr.get_api_key(), "secret-test-key")

    def test_get_api_key_from_vibe_env(self):
        vibe_dir = self.root / ".vibe"
        vibe_dir.mkdir(parents=True)
        env_file = vibe_dir / ".env"
        env_file.write_text('MISTRAL_API_KEY="vibe-secret-key"\n', encoding="utf-8")

        with patch.dict(os.environ, {}, clear=True), patch("pathlib.Path.home", return_value=self.root):
            self.assertEqual(mistral_ocr.get_api_key(), "vibe-secret-key")

    def test_get_api_key_respects_vibe_home_env(self):
        vibe_home = self.root / "custom_vibe_home"
        vibe_home.mkdir(parents=True)
        env_file = vibe_home / ".env"
        env_file.write_text('MISTRAL_API_KEY="custom-vibe-home-key"\n', encoding="utf-8")

        with patch.dict(os.environ, {"VIBE_HOME": str(vibe_home)}, clear=True):
            self.assertEqual(mistral_ocr.get_api_key(), "custom-vibe-home-key")

    def test_get_api_key_raises_typed_error_without_exiting(self):
        stderr = io.StringIO()
        with patch.dict(os.environ, {}, clear=True), \
             patch("pathlib.Path.home", return_value=self.root), \
             redirect_stderr(stderr):
            with self.assertRaises(mistral_ocr.MissingApiKeyError) as ctx:
                mistral_ocr.get_api_key()

        self.assertIsInstance(ctx.exception, RuntimeError)
        self.assertEqual(str(ctx.exception), "MISTRAL_API_KEY not found in environment or ~/.vibe/.env")
        self.assertEqual(stderr.getvalue(), "")

    def ok_response(self):
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({"pages": [{"markdown": "ok"}]}).encode("utf-8")
        mock_response.__enter__.return_value = mock_response
        return mock_response

    def test_main_passes_explicit_default_and_override_timeout_to_urlopen(self):
        cases = (
            (["mistral_ocr.py", "https://example.com/doc.pdf"], 60),
            (["mistral_ocr.py", "--timeout", "5", "https://example.com/doc.pdf"], 5),
            (["mistral_ocr.py", "--timeout", "1", "https://example.com/doc.pdf"], 1),
        )
        for argv, expected in cases:
            with self.subTest(argv=argv):
                with patch.dict(os.environ, {"MISTRAL_API_KEY": "test-key"}), \
                     patch.object(sys, "argv", argv), \
                     patch("urllib.request.urlopen", return_value=self.ok_response()) as mock_urlopen, \
                     redirect_stdout(io.StringIO()):
                    self.assertIsNone(mistral_ocr.main())
                mock_urlopen.assert_called_once()
                self.assertEqual(mock_urlopen.call_args.kwargs.get("timeout"), expected)

    def test_main_rejects_invalid_timeout_with_exit_two(self):
        for value in ("0", "-3", "1.5", "abc"):
            with self.subTest(value=value):
                stderr = io.StringIO()
                with patch.dict(os.environ, {"MISTRAL_API_KEY": "test-key"}), \
                     patch.object(sys, "argv", ["mistral_ocr.py", "--timeout", value, "doc.pdf"]), \
                     patch("urllib.request.urlopen") as mock_urlopen, \
                     redirect_stderr(stderr):
                    with self.assertRaises(SystemExit) as ctx:
                        mistral_ocr.main()
                self.assertEqual(ctx.exception.code, 2)
                self.assertIn(
                    "argument --timeout: must be a whole number of seconds >= 1", stderr.getvalue()
                )
                mock_urlopen.assert_not_called()

    def test_process_document_wraps_timeout_and_url_errors(self):
        timeout_errors = (
            TimeoutError("timed out"),
            socket.timeout("timed out"),
            urllib.error.URLError(socket.timeout("timed out")),
        )
        for err in timeout_errors:
            for timeout, label in ((None, "60 s"), (7, "7 s")):
                with self.subTest(err=repr(err), timeout=timeout):
                    kwargs = {} if timeout is None else {"timeout": timeout}
                    with patch("urllib.request.urlopen", side_effect=err):
                        with self.assertRaises(RuntimeError) as ctx:
                            mistral_ocr.process_document("https://example.com/doc.pdf", api_key="k", **kwargs)
                    self.assertEqual(
                        str(ctx.exception),
                        f"OCR API request timed out (no response within {label}; "
                        "raise --timeout for large or slow requests)",
                    )
                    self.assertIs(ctx.exception.__cause__, err)

        url_err = urllib.error.URLError(ConnectionRefusedError(61, "Connection refused"))
        with patch("urllib.request.urlopen", side_effect=url_err):
            with self.assertRaises(RuntimeError) as ctx:
                mistral_ocr.process_document("https://example.com/doc.pdf", api_key="k")
        self.assertIn("OCR API request failed", str(ctx.exception))
        self.assertIn("Connection refused", str(ctx.exception))
        self.assertIs(ctx.exception.__cause__, url_err)

        http_err = urllib.error.HTTPError(
            "https://api.mistral.ai/v1/ocr", 503, "Service Unavailable", {}, io.BytesIO(b'{"message": "busy"}')
        )
        with patch("urllib.request.urlopen", side_effect=http_err):
            with self.assertRaises(RuntimeError) as ctx:
                mistral_ocr.process_document("https://example.com/doc.pdf", api_key="k")
        self.assertEqual(str(ctx.exception), "OCR API request failed (HTTP 503): busy")

    def http_error_with_failing_body(self, body_err):
        http_err = urllib.error.HTTPError(
            "https://api.mistral.ai/v1/ocr", 500, "Internal Server Error", {}, io.BytesIO(b"")
        )
        http_err.read = MagicMock(side_effect=body_err)
        return http_err

    def test_process_document_wraps_timeout_while_reading_http_error_body(self):
        for body_err in (socket.timeout("timed out"), TimeoutError("timed out")):
            with self.subTest(err=repr(body_err)):
                http_err = self.http_error_with_failing_body(body_err)
                with patch("urllib.request.urlopen", side_effect=http_err):
                    with self.assertRaises(RuntimeError) as ctx:
                        mistral_ocr.process_document("https://example.com/doc.pdf", api_key="k", timeout=1)
                self.assertEqual(
                    str(ctx.exception),
                    "OCR API request timed out (no response within 1 s; "
                    "raise --timeout for large or slow requests)",
                )
                self.assertIs(ctx.exception.__cause__, body_err)

    def test_process_document_reports_http_code_when_error_body_unreadable(self):
        http_err = self.http_error_with_failing_body(ConnectionResetError(54, "Connection reset by peer"))
        with patch("urllib.request.urlopen", side_effect=http_err):
            with self.assertRaises(RuntimeError) as ctx:
                mistral_ocr.process_document("https://example.com/doc.pdf", api_key="k")
        self.assertTrue(str(ctx.exception).startswith("OCR API request failed (HTTP 500):"), str(ctx.exception))
        self.assertIs(ctx.exception.__cause__, http_err)

    def test_ocr_process_document_url(self):
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({"pages": [{"markdown": "# Sample Heading"}]}).encode("utf-8")
        mock_response.__enter__.return_value = mock_response

        with patch("urllib.request.urlopen", return_value=mock_response) as mock_urlopen:
            res = mistral_ocr.process_document("https://example.com/doc.pdf", api_key="test-key")
            self.assertIn("pages", res)
            req = mock_urlopen.call_args[0][0]
            body = json.loads(req.data.decode("utf-8"))
            self.assertEqual(body["document"]["type"], "document_url")
            self.assertEqual(body["document"]["document_url"], "https://example.com/doc.pdf")

    def test_ocr_process_document_local_pdf(self):
        test_file = self.root / "test.pdf"
        test_file.write_bytes(b"%PDF-1.4 mock content")

        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({"pages": [{"markdown": "Page 1"}]}).encode("utf-8")
        mock_response.__enter__.return_value = mock_response

        with patch("urllib.request.urlopen", return_value=mock_response) as mock_urlopen:
            res = mistral_ocr.process_document(str(test_file), api_key="test-key")
            self.assertEqual(res["pages"][0]["markdown"], "Page 1")
            req = mock_urlopen.call_args[0][0]
            body = json.loads(req.data.decode("utf-8"))
            self.assertEqual(body["document"]["type"], "document_url")
            self.assertTrue(body["document"]["document_url"].startswith("data:application/pdf;base64,"))

    def test_ocr_process_document_local_image(self):
        test_file = self.root / "test.png"
        test_file.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")

        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({"pages": [{"markdown": "Image content"}]}).encode("utf-8")
        mock_response.__enter__.return_value = mock_response

        with patch("urllib.request.urlopen", return_value=mock_response) as mock_urlopen:
            res = mistral_ocr.process_document(str(test_file), api_key="test-key")
            self.assertEqual(res["pages"][0]["markdown"], "Image content")
            req = mock_urlopen.call_args[0][0]
            body = json.loads(req.data.decode("utf-8"))
            self.assertEqual(body["document"]["type"], "image_url")
            self.assertTrue(body["document"]["image_url"].startswith("data:image/png;base64,"))

    def test_ocr_process_document_file_not_found(self):
        with self.assertRaises(FileNotFoundError):
            mistral_ocr.process_document("/nonexistent/file.pdf", api_key="test-key")

    def test_ocr_process_document_unsupported_format(self):
        test_file = self.root / "test.txt"
        test_file.write_text("This is a text file", encoding="utf-8")

        with self.assertRaises(ValueError) as context:
            mistral_ocr.process_document(str(test_file), api_key="test-key")
        self.assertIn("Unsupported file format '.txt'", str(context.exception))

    def test_ocr_process_document_oversized_file(self):
        test_file = self.root / "oversized.pdf"
        test_file.write_bytes(b"%PDF-1.4 mock content")

        mock_stat = MagicMock()
        mock_stat.st_size = mistral_ocr.MAX_FILE_BYTES + 1
        mock_stat.st_mode = 0o100644
        with patch.object(Path, "stat", return_value=mock_stat):
            with self.assertRaises(ValueError) as context:
                mistral_ocr.process_document(str(test_file), api_key="test-key")
            self.assertIn("exceeds maximum limit", str(context.exception))

    def enter_marker_cwd(self):
        previous_cwd = os.getcwd()
        self.addCleanup(os.chdir, previous_cwd)
        (self.root / "AGENTS.md").write_text(
            "Privacy: on-device\nReview: local-only\n",
            encoding="utf-8",
        )
        os.chdir(self.root)

    def test_policy_blocks_hosted_removed(self):
        self.assertFalse(hasattr(mistral_ocr, "policy_blocks_hosted"))

    def test_main_markdown_stdout_ignores_legacy_agents_markers(self):
        self.enter_marker_cwd()
        (self.root / "doc.pdf").write_bytes(b"%PDF-1.4 mock content")
        payload = {"pages": [{"markdown": "# Page 1"}, {"markdown": "## Page 2"}]}
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(payload).encode("utf-8")
        mock_response.__enter__.return_value = mock_response
        stdout = io.StringIO()
        stderr = io.StringIO()
        with patch.dict(os.environ, {"MISTRAL_API_KEY": "test-key"}), \
             patch.object(sys, "argv", ["mistral_ocr.py", "doc.pdf"]), \
             patch("urllib.request.urlopen", return_value=mock_response) as mock_urlopen, \
             redirect_stdout(stdout), \
             redirect_stderr(stderr):
            result = mistral_ocr.main()

        self.assertIsNone(result)
        mock_urlopen.assert_called_once()
        self.assertEqual(stdout.getvalue(), "# Page 1\n\n---\n\n## Page 2\n")
        self.assertEqual(stderr.getvalue(), "")

        empty_stdout = io.StringIO()
        with patch.object(sys, "argv", ["mistral_ocr.py", "doc.pdf"]), \
             patch.object(mistral_ocr, "process_document", return_value={"pages": []}), \
             redirect_stdout(empty_stdout):
            self.assertIsNone(mistral_ocr.main())
        self.assertEqual(empty_stdout.getvalue(), "\n")

    def test_main_json_and_output_file_modes_ignore_legacy_agents_markers(self):
        self.enter_marker_cwd()
        payload = {"pages": [{"markdown": "# Page 1"}, {"markdown": "Body text"}]}

        json_stdout = io.StringIO()
        json_stderr = io.StringIO()
        with patch.object(sys, "argv", ["mistral_ocr.py", "--json", "--model", "mistral-ocr-custom", "doc.pdf"]), \
             patch.object(mistral_ocr, "process_document", return_value=payload) as mock_proc, \
             redirect_stdout(json_stdout), \
             redirect_stderr(json_stderr):
            self.assertIsNone(mistral_ocr.main())

        mock_proc.assert_called_once_with(
            "doc.pdf", model="mistral-ocr-custom", timeout=mistral_ocr.HTTP_TIMEOUT_SECONDS
        )
        self.assertEqual(json.loads(json_stdout.getvalue()), payload)
        self.assertEqual(json_stderr.getvalue(), "")

        out_path = self.root / "result.md"
        file_stdout = io.StringIO()
        file_stderr = io.StringIO()
        with patch.object(sys, "argv", ["mistral_ocr.py", "doc.pdf", "-o", "result.md"]), \
             patch.object(mistral_ocr, "process_document", return_value=payload), \
             redirect_stdout(file_stdout), \
             redirect_stderr(file_stderr):
            self.assertIsNone(mistral_ocr.main())

        self.assertEqual(out_path.read_text(encoding="utf-8"), "# Page 1\n\n---\n\nBody text")
        self.assertEqual(file_stdout.getvalue(), "")
        self.assertIn(f"OCR output written to {out_path.resolve()}", file_stderr.getvalue())

    def test_main_exits_one_when_api_key_missing_without_http_call(self):
        stderr = io.StringIO()
        with patch.dict(os.environ, {}, clear=True), \
             patch("pathlib.Path.home", return_value=self.root), \
             patch.object(sys, "argv", ["mistral_ocr.py", "https://example.com/doc.pdf"]), \
             patch("urllib.request.urlopen", side_effect=AssertionError("unexpected HTTP call")) as mock_urlopen, \
             redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as ctx:
                mistral_ocr.main()

        self.assertEqual(ctx.exception.code, 1)
        self.assertIn("MISTRAL_API_KEY not found", stderr.getvalue())
        mock_urlopen.assert_not_called()

    def test_main_exits_one_on_process_error_and_output_oserror(self):
        proc_stderr = io.StringIO()
        with patch.object(sys, "argv", ["mistral_ocr.py", "doc.pdf"]), \
             patch.object(mistral_ocr, "process_document", side_effect=RuntimeError("upstream OCR failure")), \
             redirect_stderr(proc_stderr):
            with self.assertRaises(SystemExit) as proc_ctx:
                mistral_ocr.main()

        self.assertEqual(proc_ctx.exception.code, 1)
        self.assertIn("Error: upstream OCR failure", proc_stderr.getvalue())

        out_dir = self.root / "existing_dir"
        out_dir.mkdir()
        for bad_out in (out_dir, self.root / "missing_parent" / "out.md"):
            with self.subTest(bad_out=bad_out):
                preflight_stderr = io.StringIO()
                with patch.object(sys, "argv", ["mistral_ocr.py", "doc.pdf", "-o", str(bad_out)]), \
                     patch.object(mistral_ocr, "process_document") as mock_proc, \
                     redirect_stderr(preflight_stderr):
                    with self.assertRaises(SystemExit) as preflight_ctx:
                        mistral_ocr.main()
                self.assertEqual(preflight_ctx.exception.code, 1)
                self.assertIn("Error:", preflight_stderr.getvalue())
                mock_proc.assert_not_called()

        write_stderr = io.StringIO()
        with patch.object(sys, "argv", ["mistral_ocr.py", "doc.pdf", "-o", str(self.root / "out.md")]), \
             patch.object(mistral_ocr, "process_document", return_value={"pages": [{"markdown": "ok"}]}), \
             patch.object(Path, "write_text", side_effect=PermissionError("read-only target")), \
             redirect_stderr(write_stderr):
            with self.assertRaises(SystemExit) as write_ctx:
                mistral_ocr.main()

        self.assertEqual(write_ctx.exception.code, 1)
        self.assertIn("Error: read-only target", write_stderr.getvalue())

        null_stderr = io.StringIO()
        with patch.object(sys, "argv", ["mistral_ocr.py", "doc.pdf"]), \
             patch.object(mistral_ocr, "process_document", return_value={"pages": None}), \
             redirect_stderr(null_stderr):
            with self.assertRaises(SystemExit) as null_ctx:
                mistral_ocr.main()

        self.assertEqual(null_ctx.exception.code, 1)
        self.assertIn("Error:", null_stderr.getvalue())

    def test_main_exits_two_on_invalid_cli_flags(self):
        stderr = io.StringIO()
        with patch.object(sys, "argv", ["mistral_ocr.py", "--invalid-flag"]), \
             redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as ctx:
                mistral_ocr.main()

        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
