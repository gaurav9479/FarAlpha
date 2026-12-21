"""Small Flask API backed by an authenticated MongoDB database."""

import os
from datetime import datetime, timezone

from flask import Flask, jsonify, request
from pymongo import MongoClient
from pymongo.errors import PyMongoError


def create_app(mongo_client=None):
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024  # 1 MiB JSON requests

    if mongo_client is None:
        options = {"serverSelectionTimeoutMS": 3000, "connectTimeoutMS": 3000}
        uri = os.environ.get("MONGODB_URI")
        if uri:
            mongo_client = MongoClient(uri, **options)
        else:
            mongo_client = MongoClient(
                host=os.environ["MONGO_HOST"],
                port=int(os.environ.get("MONGO_PORT", "27017")),
                username=os.environ["MONGO_USERNAME"],
                password=os.environ["MONGO_PASSWORD"],
                authSource=os.environ.get("MONGO_AUTH_DB", "flask_db"),
                **options,
            )

    database = mongo_client[os.environ.get("MONGO_DB", "flask_db")]
    collection = database["data"]

    @app.get("/")
    def index():
        timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        return f"Welcome to the Flask app! The current time is: {timestamp}\n"

    @app.post("/data")
    def insert_data():
        document = request.get_json()
        if not isinstance(document, dict):
            return jsonify({"error": "Send a JSON object."}), 400
        try:
            collection.insert_one(document)
        except PyMongoError:
            app.logger.exception("MongoDB insert failed")
            return jsonify({"error": "Database unavailable."}), 503
        return jsonify({"status": "Data inserted"}), 201

    @app.get("/data")
    def get_data():
        try:
            documents = list(collection.find({}, {"_id": 0}))
        except PyMongoError:
            app.logger.exception("MongoDB read failed")
            return jsonify({"error": "Database unavailable."}), 503
        return jsonify(documents)

    @app.get("/health/live")
    def liveness():
        return jsonify({"status": "ok"})

    @app.get("/health/ready")
    def readiness():
        try:
            mongo_client.admin.command("ping")
        except PyMongoError:
            return jsonify({"status": "database unavailable"}), 503
        return jsonify({"status": "ready"})

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
