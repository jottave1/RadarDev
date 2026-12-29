import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

import core
import server


class RadarFlow(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        core.DB_PATH = Path(self.temp.name) / "test.db"
        self.context = TestClient(server.app)
        self.client = self.context.__enter__()

    def tearDown(self):
        self.context.__exit__(None, None, None)
        self.temp.cleanup()

    def register(self, email="dev@example.com"):
        self.assertEqual(self.client.post("/api/register", json={"email": email, "name": "Dev", "password": "portfolio-test-2026"}).status_code, 200)

    def test_tracker_ingestion_and_report(self):
        self.register()
        site = self.client.post("/api/sites", json={"name": "Portfólio", "origin": "https://portfolio.example"}).json()["id"]
        link = self.client.post(f"/api/sites/{site}/links", json={"label": "Candidatura"}).json()["id"]
        payload = {"site": site, "visit": "visit-example-123", "kind": "visit", "name": "Página", "ref": link, "nonce": "nonce-example-123"}
        response = self.client.post("/api/events", json=payload, headers={"Origin": "https://portfolio.example"})
        self.assertEqual(response.status_code, 200, response.text)
        self.client.post("/api/events", json=payload, headers={"Origin": "https://portfolio.example"})
        payload.update(kind="attention", name="Mesa", seconds=18, nonce="nonce-example-456")
        self.client.post("/api/events", json=payload, headers={"Origin": "https://portfolio.example"})
        data = self.client.get(f"/api/sites/{site}/overview").json()
        self.assertEqual(data["visits"], 1)
        self.assertEqual(data["projects"][0]["name"], "Mesa")
        self.assertEqual(data["projects"][0]["seconds"], 18)
        self.assertEqual(data["attention"], 18)
        self.assertEqual(len(self.client.get(f"/api/sites/{site}/timeline/{link}").json()), 2)
        with core.database() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM mail").fetchone()[0], 1)
        exported = self.client.get(f"/api/sites/{site}/export")
        self.assertEqual(exported.status_code, 200)
        self.assertIn("Mesa", exported.text)

    def test_ownership_and_visitor_origin(self):
        self.register()
        sid = self.client.post("/api/sites", json={"name": "A", "origin": "https://a.example"}).json()["id"]
        bad_event = {"site": sid, "visit": "visitor-12345", "kind": "visit", "nonce": "event-123456"}
        self.assertEqual(self.client.post("/api/events", json=bad_event, headers={"Origin":"https://b.example"}).status_code, 403)
        self.register("other@example.com")
        self.assertEqual(self.client.get(f"/api/sites/{sid}/overview").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/sites/{sid}").status_code, 404)

    def test_privacy_flags_and_safe_payment_demo(self):
        self.client.post("/api/demo")
        with core.database() as db:
            before = db.execute("SELECT count(*) FROM events").fetchone()[0]
        event = {"site":"demo","visit":"private-123456","kind":"visit","nonce":"private-event-12345"}
        response = self.client.post("/api/events",json=event,headers={"Origin":"http://localhost:8101","DNT":"1"})
        self.assertEqual(response.status_code, 204)
        with core.database() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0], before)
        self.assertTrue(self.client.post("/api/donations",json={"amount":1000}).json()["demo"])

    def test_invalid_origin_and_missing_login(self):
        self.assertEqual(self.client.get("/api/sites").status_code, 401)
        self.register()
        self.assertEqual(self.client.post("/api/sites",json={"name":"Bad","origin":"https://example.com/path"}).status_code, 422)
        self.assertEqual(self.client.post("/api/sites",json={"name":"Bad","origin":"https://example.com"},headers={"Origin":"https://evil.example"}).status_code, 403)
        self.assertEqual(self.client.post("/api/events",content="x" * 9000).status_code, 413)


if __name__ == "__main__":
    unittest.main()
