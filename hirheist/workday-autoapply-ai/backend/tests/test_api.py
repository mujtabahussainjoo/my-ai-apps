def test_health(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_profile_crud(client):
    payload = {
        "full_name": "Jane Doe",
        "email": "jane@example.com",
        "skills": ["python", "fastapi"],
        "years_of_experience": 5,
    }
    created = client.post("/api/v1/profiles", json=payload)
    assert created.status_code == 201
    profile_id = created.json()["id"]

    fetched = client.get(f"/api/v1/profiles/{profile_id}")
    assert fetched.status_code == 200
    assert fetched.json()["full_name"] == "Jane Doe"

    updated = client.put(f"/api/v1/profiles/{profile_id}", json={"location": "Berlin"})
    assert updated.status_code == 200
    assert updated.json()["location"] == "Berlin"

    deleted = client.delete(f"/api/v1/profiles/{profile_id}")
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/profiles/{profile_id}").status_code == 404


def test_create_and_list_application(client):
    payload = {
        "job_title": "Backend Engineer",
        "company": "acme",
        "job_url": "https://acme.myworkdayjobs.com/careers/123",
    }
    created = client.post("/api/v1/applications", json=payload)
    assert created.status_code == 201
    assert created.json()["status"] == "pending"

    listed = client.get("/api/v1/applications")
    assert listed.status_code == 200
    assert any(a["job_title"] == "Backend Engineer" for a in listed.json())


def test_apply_requires_pending(client):
    response = client.post(
        "/api/v1/applications/apply",
        json={"auto_submit": False, "application_ids": [99999]},
    )
    assert response.status_code == 400


def test_apply_dry_run(client):
    response = client.post(
        "/api/v1/applications/apply",
        json={"auto_submit": False, "generate_cover_letters": False},
    )
    if response.status_code == 400:
        assert "No pending applications" in response.json()["detail"]
    else:
        assert response.status_code == 200
        for app in response.json():
            assert app["status"] == "pending"


def test_search_requires_company(client):
    response = client.post("/api/v1/jobs/search", json={"keywords": "python"})
    assert response.status_code == 400
