"""Route tests that do not require a running MongoDB server."""

import os
import unittest
from unittest.mock import MagicMock

from pymongo.errors import ServerSelectionTimeoutError

os.environ.setdefault("MONGO_HOST", "example.invalid")
os.environ.setdefault("MONGO_USERNAME", "test-user")
os.environ.setdefault("MONGO_PASSWORD", "test-password")

from app import create_app  # noqa: E402 - environment is set before app import


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.mongo = MagicMock()
        self.collection = self.mongo.__getitem__.return_value.__getitem__.return_value
        self.app = create_app(self.mongo)
        self.client = self.app.test_client()

    def test_welcome_has_utc_timestamp(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Welcome to the Flask app! The current time is:", response.text)
        self.assertIn("+00:00", response.text)

    def test_insert_and_read_documents(self):
        response = self.client.post("/data", json={"sampleKey": "sampleValue"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json, {"status": "Data inserted"})
        self.collection.insert_one.assert_called_once_with({"sampleKey": "sampleValue"})

        self.collection.find.return_value = [{"sampleKey": "sampleValue"}]
        response = self.client.get("/data")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, [{"sampleKey": "sampleValue"}])
        self.collection.find.assert_called_once_with({}, {"_id": 0})

    def test_post_requires_json_object(self):
        response = self.client.post("/data", json=[1, 2])
        self.assertEqual(response.status_code, 400)
        self.collection.insert_one.assert_not_called()

    def test_database_errors_are_reported_without_secrets(self):
        self.collection.insert_one.side_effect = ServerSelectionTimeoutError("unavailable")
        response = self.client.post("/data", json={"a": 1})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json, {"error": "Database unavailable."})

    def test_readiness_checks_database(self):
        self.assertEqual(self.client.get("/health/ready").status_code, 200)
        self.mongo.admin.command.side_effect = ServerSelectionTimeoutError("unavailable")
        self.assertEqual(self.client.get("/health/ready").status_code, 503)


if __name__ == "__main__":
    unittest.main()
