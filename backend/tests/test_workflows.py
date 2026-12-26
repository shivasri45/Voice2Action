"""Integration tests for workflow management API endpoints."""

import uuid
from typing import Any

from fastapi.testclient import TestClient

from tests.test_workflow_spec import sample_workflow_dict


def _create_sample_workflow(client: TestClient, name: str | None = None) -> dict[str, Any]:
    definition = sample_workflow_dict()
    if name is not None:
        definition["name"] = name
    response = client.post("/api/v1/workflows", json={"definition": definition})
    assert response.status_code == 201
    return response.json()


def test_create_workflow_creates_draft_v1(client: TestClient) -> None:
    created = _create_sample_workflow(client)
    assert created["name"] == "GitHub Issue Monitor"
    assert created["status"] == "draft"
    assert created["current_version_number"] == 1
    assert created["current_definition"]["version"] == 1


def test_create_invalid_workflow_returns_422(client: TestClient) -> None:
    invalid_def = sample_workflow_dict()
    invalid_def["edges"].append({"source": "fetch_issues", "target": "fetch_issues"})
    response = client.post("/api/v1/workflows", json={"definition": invalid_def})
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "request_validation_error"
    assert "correlation_id" in body["error"]


def test_get_workflow_and_not_found(client: TestClient) -> None:
    created = _create_sample_workflow(client)
    workflow_id = created["id"]

    res = client.get(f"/api/v1/workflows/{workflow_id}")
    assert res.status_code == 200
    assert res.json()["id"] == workflow_id

    missing = client.get(f"/api/v1/workflows/{uuid.uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"

    invalid_id = client.get("/api/v1/workflows/not-a-uuid")
    assert invalid_id.status_code == 422


def test_list_workflows_with_pagination(client: TestClient) -> None:
    for i in range(5):
        _create_sample_workflow(client, name=f"Workflow {i}")

    page1 = client.get("/api/v1/workflows?limit=2&offset=0")
    assert page1.status_code == 200
    data1 = page1.json()
    assert data1["total"] == 5
    assert len(data1["items"]) == 2

    page2 = client.get("/api/v1/workflows?limit=2&offset=2")
    assert page2.status_code == 200
    data2 = page2.json()
    assert len(data2["items"]) == 2
    assert {item["id"] for item in data1["items"]}.isdisjoint(
        {item["id"] for item in data2["items"]}
    )


def test_metadata_update_does_not_create_new_version(client: TestClient) -> None:
    created = _create_sample_workflow(client)
    workflow_id = created["id"]

    updated = client.patch(
        f"/api/v1/workflows/{workflow_id}",
        json={"name": "Renamed Monitor", "description": "Updated description"},
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["name"] == "Renamed Monitor"
    assert body["description"] == "Updated description"
    assert body["current_version_number"] == 1

    versions = client.get(f"/api/v1/workflows/{workflow_id}/versions")
    assert versions.status_code == 200
    assert versions.json()["total"] == 1


def test_definition_update_creates_new_version_and_preserves_history(
    client: TestClient,
) -> None:
    created = _create_sample_workflow(client)
    workflow_id = created["id"]

    new_def = sample_workflow_dict()
    new_def["nodes"][1]["condition"]["right"] = 10

    updated = client.patch(
        f"/api/v1/workflows/{workflow_id}",
        json={"definition": new_def},
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["current_version_number"] == 2
    assert body["current_definition"]["nodes"][1]["condition"]["right"] == 10

    versions_res = client.get(f"/api/v1/workflows/{workflow_id}/versions")
    assert versions_res.status_code == 200
    versions_data = versions_res.json()
    assert versions_data["total"] == 2
    v2, v1 = versions_data["items"]
    assert v2["version_number"] == 2
    assert v1["version_number"] == 1
    assert v1["definition"]["nodes"][1]["condition"]["right"] == 5


def test_archive_workflow_behavior(client: TestClient) -> None:
    created = _create_sample_workflow(client)
    workflow_id = created["id"]

    archived = client.delete(f"/api/v1/workflows/{workflow_id}")
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"

    default_list = client.get("/api/v1/workflows")
    assert default_list.status_code == 200
    assert default_list.json()["total"] == 0

    with_archived = client.get("/api/v1/workflows?include_archived=true")
    assert with_archived.status_code == 200
    assert with_archived.json()["total"] == 1

    patch_archived = client.patch(
        f"/api/v1/workflows/{workflow_id}",
        json={"name": "Should Fail"},
    )
    assert patch_archived.status_code == 409
    assert patch_archived.json()["error"]["code"] == "conflict"
