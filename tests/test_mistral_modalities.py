"""Tests for mistral_ocr.py specialised modality script."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
import sys
import tempfile
import unittest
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

    def test_policy_blocks_hosted_removed(self):
        self.assertFalse(hasattr(mistral_ocr, "policy_blocks_hosted"))

    def test_main_markdown_stdout_ignores_legacy_agents_markers(self):
        (self.root / "AGENTS.md").write_text(
            "Privacy: on-device\nReview: local-only\n",
            encoding="utf-8",
        )
        payload = {"pages": [{"markdown": "# Page 1"}, {"markdown": "## Page 2"}]}
        stdout = io.StringIO()
        stderr = io.StringIO()
        with patch.object(Path, "cwd", return_value=self.root), \
             patch.object(sys, "argv", ["mistral_ocr.py", "doc.pdf"]), \
             patch.object(mistral_ocr, "process_document", return_value=payload) as mock_proc, \
             redirect_stdout(stdout), \
             redirect_stderr(stderr):
            result = mistral_ocr.main()

        self.assertIsNone(result)
        mock_proc.assert_called_once_with("doc.pdf", model="mistral-ocr-latest")
        self.assertEqual(stdout.getvalue(), "# Page 1\n\n---\n\n## Page 2\n")
        self.assertEqual(stderr.getvalue(), "")

    def test_main_json_and_output_file_modes_ignore_legacy_agents_markers(self):
        (self.root / "AGENTS.md").write_text(
            "Privacy: on-device\nReview: local-only\n",
            encoding="utf-8",
        )
        payload = {"pages": [{"markdown": "# Page 1"}, {"markdown": "Body text"}]}

        json_stdout = io.StringIO()
        json_stderr = io.StringIO()
        with patch.object(Path, "cwd", return_value=self.root), \
             patch.object(sys, "argv", ["mistral_ocr.py", "--json", "--model", "mistral-ocr-custom", "doc.pdf"]), \
             patch.object(mistral_ocr, "process_document", return_value=payload) as mock_proc, \
             redirect_stdout(json_stdout), \
             redirect_stderr(json_stderr):
            self.assertIsNone(mistral_ocr.main())

        mock_proc.assert_called_once_with("doc.pdf", model="mistral-ocr-custom")
        self.assertEqual(json.loads(json_stdout.getvalue()), payload)
        self.assertEqual(json_stderr.getvalue(), "")

        out_path = self.root / "result.md"
        file_stdout = io.StringIO()
        file_stderr = io.StringIO()
        with patch.object(Path, "cwd", return_value=self.root), \
             patch.object(sys, "argv", ["mistral_ocr.py", "doc.pdf", "-o", str(out_path)]), \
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
             patch.object(Path, "cwd", return_value=self.root), \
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
        with patch.object(Path, "cwd", return_value=self.root), \
             patch.object(sys, "argv", ["mistral_ocr.py", "doc.pdf"]), \
             patch.object(mistral_ocr, "process_document", side_effect=RuntimeError("upstream OCR failure")), \
             redirect_stderr(proc_stderr):
            with self.assertRaises(SystemExit) as proc_ctx:
                mistral_ocr.main()

        self.assertEqual(proc_ctx.exception.code, 1)
        self.assertIn("Error: upstream OCR failure", proc_stderr.getvalue())

        out_dir = self.root / "existing_dir"
        out_dir.mkdir()
        write_stderr = io.StringIO()
        with patch.object(Path, "cwd", return_value=self.root), \
             patch.object(sys, "argv", ["mistral_ocr.py", "doc.pdf", "-o", str(out_dir)]), \
             patch.object(mistral_ocr, "process_document", return_value={"pages": [{"markdown": "ok"}]}), \
             redirect_stderr(write_stderr):
            with self.assertRaises(SystemExit) as write_ctx:
                mistral_ocr.main()

        self.assertEqual(write_ctx.exception.code, 1)
        self.assertIn("Error:", write_stderr.getvalue())

    def test_main_exits_two_on_invalid_cli_flags(self):
        stderr = io.StringIO()
        with patch.object(sys, "argv", ["mistral_ocr.py", "--invalid-flag"]), \
             redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as ctx:
                mistral_ocr.main()

        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
