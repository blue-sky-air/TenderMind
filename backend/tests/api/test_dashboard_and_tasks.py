"""Integration tests for dashboard summary and task status updates."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import Database
from app.worker import Worker
from tests.api.helpers import create_project, create_project_with_documents


def _run_analysis(
    client: TestClient, settings: Settings, database: Database, project_id: str
) -> None:
    created = client.post(
        f"/api/v1/projects/{project_id}/analysis",
        json={"base_date": "2025-08-28"},
    )
    assert created.status_code == 201, created.text
    processed = Worker(settings=settings, database=database).run_once()
    assert processed == created.json()["id"]


def test_dashboard_summary_tracks_projects_analysis_reviews_and_risks(
    client: TestClient,
    settings: Settings,
    database: Database,
) -> None:
    empty = client.get("/api/v1/dashboard/summary")
    assert empty.status_code == 200
    assert empty.json() == {
        "project_count": 0,
        "analyzed_project_count": 0,
        "pending_review_count": 0,
        "high_risk_count": 0,
    }

    flow = create_project_with_documents(client)
    project_id = flow["project"]["id"]
    create_project(client, name="尚未分析的项目", project_code="TEST-2025-002")

    summary = client.get("/api/v1/dashboard/summary")
    assert summary.status_code == 200
    assert summary.json() == {
        "project_count": 2,
        "analyzed_project_count": 0,
        "pending_review_count": 0,
        "high_risk_count": 0,
    }

    _run_analysis(client, settings, database, project_id)
    matches = client.get(f"/api/v1/projects/{project_id}/matches").json()
    risks = client.get(f"/api/v1/projects/{project_id}/risks").json()
    expected_pending = sum(
        1 for match in matches if match["review_status"] == "unreviewed"
    )
    expected_high = sum(1 for risk in risks if risk["severity"] in {"critical", "high"})
    assert expected_pending >= 1
    assert expected_high >= 1

    after = client.get("/api/v1/dashboard/summary").json()
    assert after == {
        "project_count": 2,
        "analyzed_project_count": 1,
        "pending_review_count": expected_pending,
        "high_risk_count": expected_high,
    }

    target = next(
        match for match in matches if match["review_status"] == "unreviewed"
    )
    reviewed = client.post(
        f"/api/v1/matches/{target['id']}/review",
        json={"review_status": "confirmed", "review_note": "人工确认"},
    )
    assert reviewed.status_code == 200, reviewed.text
    reduced = client.get("/api/v1/dashboard/summary").json()
    assert reduced["pending_review_count"] == expected_pending - 1

    # A new active job clears previous results, so the project is no longer "analyzed".
    relaunch = client.post(f"/api/v1/projects/{project_id}/analysis", json={})
    assert relaunch.status_code == 201, relaunch.text
    active = client.get("/api/v1/dashboard/summary").json()
    assert active == {
        "project_count": 2,
        "analyzed_project_count": 0,
        "pending_review_count": 0,
        "high_risk_count": 0,
    }


def test_task_status_update_persists_and_is_project_scoped(
    client: TestClient,
    settings: Settings,
    database: Database,
) -> None:
    flow = create_project_with_documents(client)
    project_id = flow["project"]["id"]
    other = create_project(client, name="另一个项目", project_code="TEST-2025-003")
    _run_analysis(client, settings, database, project_id)

    tasks = client.get(f"/api/v1/projects/{project_id}/tasks").json()
    assert len(tasks) == 1
    task = tasks[0]
    assert task["status"] == "todo"

    updated = client.patch(
        f"/api/v1/projects/{project_id}/tasks/{task['id']}",
        json={"status": "in_progress"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["status"] == "in_progress"
    assert updated.json()["id"] == task["id"]

    completed = client.patch(
        f"/api/v1/projects/{project_id}/tasks/{task['id']}",
        json={"status": "completed"},
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"

    listed = client.get(f"/api/v1/projects/{project_id}/tasks").json()
    assert listed[0]["status"] == "completed"
    filtered = client.get(
        f"/api/v1/projects/{project_id}/tasks", params={"status": "completed"}
    ).json()
    assert [item["id"] for item in filtered] == [task["id"]]

    reset = client.patch(
        f"/api/v1/projects/{project_id}/tasks/{task['id']}",
        json={"status": "todo"},
    )
    assert reset.status_code == 200
    assert reset.json()["status"] == "todo"

    invalid = client.patch(
        f"/api/v1/projects/{project_id}/tasks/{task['id']}",
        json={"status": "bogus"},
    )
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "validation_error"

    extra_field = client.patch(
        f"/api/v1/projects/{project_id}/tasks/{task['id']}",
        json={"status": "todo", "priority": "low"},
    )
    assert extra_field.status_code == 422
    assert extra_field.json()["code"] == "validation_error"

    wrong_project = client.patch(
        f"/api/v1/projects/{other['id']}/tasks/{task['id']}",
        json={"status": "in_progress"},
    )
    assert wrong_project.status_code == 404
    assert wrong_project.json()["code"] == "task_not_found"

    unknown_task = client.patch(
        f"/api/v1/projects/{project_id}/tasks/task_missing",
        json={"status": "in_progress"},
    )
    assert unknown_task.status_code == 404
    assert unknown_task.json()["code"] == "task_not_found"

    unknown_project = client.patch(
        "/api/v1/projects/proj_missing/tasks/task_missing",
        json={"status": "in_progress"},
    )
    assert unknown_project.status_code == 404
    assert unknown_project.json()["code"] == "project_not_found"
