"""End-to-end smoke tests through the HTTP API. Later plan steps extend this file."""

import uuid


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "db": True}


def test_unknown_api_path_is_json_404(client):
    r = client.get("/api/does-not-exist")
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/json")


def test_job_lifecycle(client):
    company = f"Acme-{uuid.uuid4().hex[:8]}"
    r = client.post("/api/jobs", json={"title": "Data Engineer", "company": company})
    assert r.status_code == 200
    job = r.json()
    assert job["status"] == "Saved"

    assert any(j["id"] == job["id"] for j in client.get("/api/jobs").json())

    r = client.patch(f"/api/jobs/{job['id']}", json={"status": "Applied"})
    assert r.status_code == 200
    updated = r.json()
    assert updated["status"] == "Applied"
    assert "Applied" in [h["status"] for h in updated["history"]]

    assert client.delete(f"/api/jobs/{job['id']}").status_code == 200
    assert client.get(f"/api/jobs/{job['id']}").status_code == 404


def test_stats_and_settings(client):
    stats = client.get("/api/stats")
    assert stats.status_code == 200
    assert isinstance(stats.json()["total"], int)

    settings = client.get("/api/settings")
    assert settings.status_code == 200
    assert "follow_up_days" in settings.json()


def test_scrape_requires_url(client):
    assert client.post("/api/jobs/scrape", json={"url": "  "}).status_code == 400
