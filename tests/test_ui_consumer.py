"""UI-01 and UI-02 consumer contract tests for optional dashboard SSR, headless toggle, and static/app.js."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient

from api.app import create_app
from config import SETTINGS


class UIConsumerTests(unittest.TestCase):
    """Contract tests covering UI-01 headless toggle + SSR threshold and UI-02 JS v1 consumer."""

    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="ui_consumer_test_"))
        self.db_path = self.tmp_dir / "ui_consumer.db"
        self.model_path = self.tmp_dir / "intent_pipeline.joblib"
        self.app = create_app(
            db_path=str(self.db_path),
            confidence_threshold=0.65,
            model_path=str(self.model_path),
            serve_web_ui=True,
        )
        self.admin_key = self.app.state.db.create_api_key(
            name="ui-consumer-admin",
            role="admin",
            pepper=SETTINGS.api_key_pepper,
        )["api_key"]
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_ui01_persisted_threshold_ssr_and_headless_mode(self) -> None:
        patch_resp = self.client.patch(
            "/api/v1/settings",
            headers={"X-API-Key": self.admin_key},
            json={"confidence_threshold": 0.80},
        )
        self.assertEqual(patch_resp.status_code, 200)
        self.assertEqual(patch_resp.json()["confidence_threshold"], 0.80)

        restarted_app = create_app(
            db_path=str(self.db_path),
            confidence_threshold=None,
            model_path=str(self.model_path),
            serve_web_ui=True,
        )
        with TestClient(restarted_app) as restarted_client:
            index_resp = restarted_client.get("/")
            self.assertEqual(index_resp.status_code, 200)
            self.assertIn("text/html", index_resp.headers.get("content-type", ""))
            html = index_resp.text

            self.assertIn('id="thresholdSliderVal" class="mono-num">0.80</strong>', html)
            self.assertIn('id="thresholdSlider"', html)
            self.assertIn('value="0.80"', html)
            self.assertIn('id="confThresholdText" class="mono-num">0.80</span>', html)
            self.assertIn('id="confThresholdMarker" class="conf-threshold-marker" style="left: 80%;"', html)
            self.assertNotIn('id="thresholdSliderVal" class="mono-num">0.65</strong>', html)

            self.assertIn('id="apiKeyInput"', html)
            self.assertIn('id="saveApiKeyBtn"', html)
            self.assertIn('id="clearApiKeyBtn"', html)
            self.assertIsNone(re.search(r"rai_(?:adm|agt|cst)_", html))

        headless_app = create_app(
            db_path=str(self.tmp_dir / "headless_ui.db"),
            model_path=str(self.model_path),
            serve_web_ui=False,
        )
        self.assertFalse(headless_app.state.serve_web_ui)
        with TestClient(headless_app) as headless_client:
            for disabled_path in ("/", "/static/app.js"):
                resp = headless_client.get(disabled_path)
                self.assertEqual(resp.status_code, 404)
                body = resp.json()
                self.assertEqual(body["error"]["code"], "NOT_FOUND")
                self.assertEqual(body["error"]["request_id"], resp.headers["x-request-id"])

            for api_doc_path in ("/api/v1/health", "/docs", "/redoc", "/openapi.json"):
                resp = headless_client.get(api_doc_path)
                self.assertEqual(resp.status_code, 200, f"Expected 200 for {api_doc_path}")

    def test_ui02_static_js_v1_consumer_contracts_and_syntax(self) -> None:
        js = (ROOT_DIR / "static" / "app.js").read_text(encoding="utf-8")
        html = (ROOT_DIR / "templates" / "index.html").read_text(encoding="utf-8")

        expected_endpoints = (
            "/api/v1/health",
            "/api/v1/customers",
            "/api/v1/conversations/",
            "/api/v1/chat",
            "/api/v1/surveys",
            "/api/v1/handoffs",
            "/api/v1/proactive/alerts",
            "/api/v1/proactive/scan",
            "/api/v1/analytics",
            "/api/v1/model/retrain",
            "/api/v1/jobs/",
            "/api/v1/settings",
            "/api/v1/demo/reset",
            "/api/v1/stream",
        )
        for endpoint in expected_endpoints:
            self.assertIn(endpoint, js)

        self.assertIn('"resolveai-api-key"', js)
        self.assertIn('"X-API-Key"', js)
        self.assertIn("getReader", js)
        self.assertIn("ReadableStream" if "ReadableStream" in js else "res.body.getReader", js)
        self.assertNotIn("new EventSource", js)
        self.assertIn("res.status === 401 || res.status === 403", js)
        self.assertIn("data.items", js)
        self.assertIn('"PATCH"', js)
        self.assertIn("data?.error?.message", js)
        self.assertIn("loadCustomers", js)
        self.assertIn("refreshBadges", js)
        self.assertIn("err.status === 403", js)
        self.assertIn("err.status !== 403", js)

        self.assertIsNone(
            re.search(r'["\'\x60]/api/(?!v1/)', js),
            "Unexpected legacy unversioned /api/ URL in static/app.js",
        )
        self.assertIsNone(re.search(r"rai_(?:adm|agt|cst)_", js))
        self.assertIsNone(re.search(r"rai_(?:adm|agt|cst)_", html))

        inline_handler_re = re.compile(r"(?<![.\w])on[a-z]+\s*=", re.I)
        self.assertIsNone(inline_handler_re.search(js))
        self.assertIsNone(inline_handler_re.search(html))

        node_bin = shutil.which("node")
        if node_bin:
            proc = subprocess.run(
                [node_bin, "--check", str(ROOT_DIR / "static" / "app.js")],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"node --check static/app.js failed: {proc.stderr or proc.stdout}",
            )


if __name__ == "__main__":
    unittest.main()
