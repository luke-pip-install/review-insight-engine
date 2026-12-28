"""Local Flask site for finding hotels and analyzing guest reviews."""

import json
import sys
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from urllib.parse import urlsplit
from uuid import uuid4

from flask import Flask, jsonify, render_template, request

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import pipeline


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 4096
reports_dir = pipeline.INSTANCE / "reports"
# Concurrent model runs would compete for the same GPU memory.
worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="reviews")
lock = Lock()
jobs = OrderedDict()
properties = OrderedDict()


def iso_time(timestamp=None):
    if timestamp is None:
        return datetime.now(timezone.utc).isoformat()
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()


def load_saved_reports():
    for path in sorted(reports_dir.glob("*.json"), key=lambda path: path.stat().st_mtime):
        try:
            result = json.loads(path.read_text(encoding="utf-8"))
            if result.get("status") == "ready" and result.get("id") == path.stem:
                jobs[path.stem] = result
        except (OSError, ValueError):
            app.logger.exception("Cannot read %s", path)


load_saved_reports()


def crown_entry():
    if pipeline.CROWN_INSIGHTS.is_file() and pipeline.CROWN_ASPECTS.is_file():
        return {
            "id": "crown", "status": "ready", "hotel": pipeline.CROWN,
            "updated": iso_time(pipeline.CROWN_INSIGHTS.stat().st_mtime),
        }


@lru_cache(maxsize=1)
def crown_report(version):
    return pipeline.saved_crown_report()


@app.get("/")
def home():
    return render_template("index.html", crown=crown_entry())


@lru_cache(maxsize=64)
def lookup(query):
    from app.hotel_search import search_hotels

    return search_hotels(query)


@app.get("/api/hotels")
def hotels():
    query = " ".join(request.args.get("q", "").split())
    if not 2 <= len(query) <= 140:
        return jsonify(error="Enter a hotel name or city using 2 to 140 characters."), 400
    try:
        matches = lookup(query.casefold())
    except Exception:
        app.logger.exception("Google Travel search failed")
        return jsonify(error="Google Travel search is unavailable. Try again or open a saved report."), 503

    results = []
    with lock:
        for hotel in matches:
            url = urlsplit(hotel["url"])
            if url.scheme != "https" or url.hostname not in ("www.google.com", "google.com"):
                continue
            key = next((k for k, item in properties.items() if item["url"] == hotel["url"]), None)
            key = key or uuid4().hex
            properties[key] = hotel
            properties.move_to_end(key)
            results.append({"id": key, "name": hotel["name"], "location": hotel["location"]})
        while len(properties) > 512:
            properties.popitem(last=False)
    return jsonify(hotels=results)


def save_report(result):
    reports_dir.mkdir(parents=True, exist_ok=True)
    destination = reports_dir / (result["id"] + ".json")
    with NamedTemporaryFile(dir=reports_dir, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_text(json.dumps(result, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def run_job(job_id, hotel):
    def progress(stage, message):
        with lock:
            jobs[job_id].update(stage=stage, message=message)

    try:
        report = pipeline.analyze_hotel(hotel, progress)
        result = {
            "id": job_id, "status": "ready", "hotel": hotel, "updated": iso_time(),
            "report": report,
        }
        save_report(result)
        with lock:
            jobs[job_id] = result
    except pipeline.NoReviews as error:
        with lock:
            jobs[job_id].update(status="empty", message=str(error))
    except Exception:
        app.logger.exception("Review job %s failed", job_id)
        with lock:
            if jobs[job_id]["stage"] == "collect":
                message = "Google Travel couldn’t load the reviews. Check the connection and retry."
            else:
                message = "The analysis couldn’t finish. Check the local models and the server log, then retry."
            jobs[job_id].update(status="failed", message=message)


@app.post("/api/reports")
def start_report():
    payload = request.get_json(silent=True)
    key = payload.get("hotel_id") if isinstance(payload, dict) else None
    if not isinstance(key, str):
        return jsonify(error="Select a property from the search suggestions."), 400
    with lock:
        # The client can only refer to properties returned by the crawler or saved locally.
        hotel = properties.get(key) or jobs.get(key, {}).get("hotel")
        if key == "crown":
            hotel = pipeline.CROWN
        if not hotel:
            return jsonify(error="This search has expired. Search for the hotel again."), 404
        for job in jobs.values():
            if job["status"] == "running" and job["hotel"]["url"] == hotel["url"]:
                return jsonify(id=job["id"]), 202

        job_id = uuid4().hex
        jobs[job_id] = {
            "id": job_id, "status": "running", "hotel": hotel, "updated": iso_time(),
            "stage": "queued", "message": "Waiting for the review analyzer…",
        }
        worker.submit(run_job, job_id, hotel)
    return jsonify(id=job_id), 202


@app.get("/api/reports")
def recent_reports():
    with lock:
        entries = [
            {key: item[key] for key in ("id", "hotel", "status", "updated")}
            for item in reversed(jobs.values()) if item["status"] in ("running", "ready")
        ][:12]
    crown = crown_entry()
    if crown:
        entries.append(crown)
    return jsonify(reports=entries)


@app.get("/api/reports/<job_id>")
def get_report(job_id):
    if job_id == "crown" and (entry := crown_entry()):
        try:
            return jsonify(**entry, report=crown_report(entry["updated"]))
        except Exception:
            app.logger.exception("Unable to load local Crown predictions")
            return jsonify(error="The saved Crown report couldn’t be read. Check the processed review files."), 503
    with lock:
        if job_id not in jobs:
            return jsonify(error="This report is unavailable. Search again to build a new one."), 404
        return jsonify(jobs[job_id])


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, threaded=True)
