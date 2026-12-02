"""Tests for mistral_ocr.py specialised modality script."""

from contextlib import redirect_stderr
import io
import json
import os
import subprocess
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

    def test_policy_blocks_hosted_detects_markers_up_to_repo_root(self):
        repo = self.root / "repo"
        sub = repo / "nested"
        sub.mkdir(parents=True)
        (self.root / "AGENTS.md").write_text("Privacy: on-device\n", encoding="utf-8")

        completed = subprocess.CompletedProcess(
            ["git", "rev-parse", "--show-toplevel"], 0, stdout=f"{repo}\n", stderr=""
        )
        with patch("subprocess.run", return_value=completed):
            self.assertIsNone(mistral_ocr.policy_blocks_hosted(sub))
            (repo / "AGENTS.md").write_text("Privacy: on-device\n", encoding="utf-8")
            self.assertEqual(mistral_ocr.policy_blocks_hosted(sub), "Privacy: on-device")
            (repo / "AGENTS.md").write_text("Review: local-only\n", encoding="utf-8")
            self.assertEqual(mistral_ocr.policy_blocks_hosted(sub), "Review: local-only")

    def test_policy_blocks_hosted_returns_none_without_markers(self):
        repo = self.root / "repo"
        sub = repo / "nested"
        sub.mkdir(parents=True)
        (repo / "AGENTS.md").write_text("# Policy\n\nFollow standard governance.\n", encoding="utf-8")

        completed = subprocess.CompletedProcess(
            ["git", "rev-parse", "--show-toplevel"], 0, stdout=f"{repo}\n", stderr=""
        )
        with patch("subprocess.run", return_value=completed):
            self.assertIsNone(mistral_ocr.policy_blocks_hosted(sub))

    def test_main_refuses_hosted_dispatch_when_policy_blocks(self):
        repo = self.root / "repo"
        sub = repo / "nested"
        sub.mkdir(parents=True)
        (repo / "AGENTS.md").write_text("Privacy: on-device\n", encoding="utf-8")

        completed = subprocess.CompletedProcess(
            ["git", "rev-parse", "--show-toplevel"], 0, stdout=f"{repo}\n", stderr=""
        )
        stderr = io.StringIO()
        with patch("subprocess.run", return_value=completed), \
             patch.object(Path, "cwd", return_value=sub), \
             patch.object(sys, "argv", ["mistral_ocr.py", "doc.pdf"]), \
             patch("urllib.request.urlopen") as mock_urlopen, \
             redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as ctx:
                mistral_ocr.main()

        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("hosted Mistral dispatch refused", stderr.getvalue())
        mock_urlopen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
