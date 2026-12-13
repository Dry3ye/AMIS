"""Campaign, job and tool endpoints over HTTP."""

from __future__ import annotations

from typing import Any

API = "/api/v1/research"


def _create(client: Any, campaign_id: str = "cmp.api", **overrides: Any) -> dict:
    payload = {
        "campaign_id": campaign_id,
        "name": "Opening break exploration",
        "hypothesis_id": "H-2026-001-v1",
        "max_trials": 20,
        **overrides,
    }
    response = client.post(f"{API}/campaigns", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


class TestHypothesesEndpoint:
    def test_lists_every_registered_hypothesis(self, client: Any) -> None:
        payload = client.get(f"{API}/hypotheses").json()
        ids = [item["hypothesis_id"] for item in payload["hypotheses"]]
        assert ids == ["H-2026-001-v1", "H-2026-002-v1", "H-2026-003-v1"]

    def test_filters_by_model(self, client: Any) -> None:
        payload = client.get(f"{API}/hypotheses", params={"model": "sweep_reclaim"}).json()
        assert payload["hypotheses"][0]["hypothesis_id"] == "H-2026-003-v1"

    def test_unknown_model_is_a_404(self, client: Any) -> None:
        response = client.get(f"{API}/hypotheses", params={"model": "magic"})
        assert response.status_code == 404
        assert "no hypothesis" in response.json()["detail"]

    def test_records_carry_kill_criteria(self, client: Any) -> None:
        payload = client.get(f"{API}/hypotheses").json()
        for record in payload["hypotheses"]:
            assert record["kill_criteria"], record["hypothesis_id"]
            assert record["phase"] == "explore"


class TestToolsEndpoint:
    def test_returns_both_dialects(self, client: Any) -> None:
        payload = client.get(f"{API}/tools").json()
        assert len(payload["tools"]) == 8
        assert len(payload["openai"]) == 8
        assert len(payload["ollama"]) == 8
        assert payload["openai"][0]["type"] == "function"

    def test_execution_tools_are_declared_forbidden(self, client: Any) -> None:
        payload = client.get(f"{API}/tools").json()
        assert payload["execution_tools_allowed"] is False
        assert all(tool["kind"] in ("read", "submit") for tool in payload["tools"])

    def test_submit_tool_is_the_only_writer(self, client: Any) -> None:
        payload = client.get(f"{API}/tools").json()
        submitters = [tool["name"] for tool in payload["tools"] if tool["kind"] == "submit"]
        assert submitters == ["submit_campaign_job"]


class TestCampaignEndpoints:
    def test_create_and_read_back(self, client: Any) -> None:
        _create(client)
        payload = client.get(f"{API}/campaigns/cmp.api").json()
        assert payload["campaign"]["status"] == "open"
        assert payload["campaign"]["hypothesis_id"] == "H-2026-001-v1"
        assert payload["trials"] == []
        assert payload["remaining_trials"] == 20

    def test_duplicate_campaign_is_a_409(self, client: Any) -> None:
        _create(client)
        response = client.post(
            f"{API}/campaigns",
            json={"campaign_id": "cmp.api", "name": "x", "hypothesis_id": "H-2026-001-v1"},
        )
        assert response.status_code == 409

    def test_invalid_phase_is_a_422(self, client: Any) -> None:
        response = client.post(
            f"{API}/campaigns",
            json={
                "campaign_id": "cmp.x",
                "name": "x",
                "hypothesis_id": "H-1",
                "phase": "gamble",
            },
        )
        assert response.status_code == 422

    def test_unknown_fields_are_rejected(self, client: Any) -> None:
        # extra="forbid": a client cannot smuggle in a field the service ignores.
        response = client.post(
            f"{API}/campaigns",
            json={
                "campaign_id": "cmp.x",
                "name": "x",
                "hypothesis_id": "H-1",
                "live_trading": True,
            },
        )
        assert response.status_code == 422

    def test_list_and_close(self, client: Any) -> None:
        _create(client)
        assert len(client.get(f"{API}/campaigns").json()["campaigns"]) == 1
        closed = client.post(f"{API}/campaigns/cmp.api/close")
        assert closed.status_code == 200
        assert closed.json()["status"] == "closed"

    def test_closing_twice_is_a_409(self, client: Any) -> None:
        _create(client)
        client.post(f"{API}/campaigns/cmp.api/close")
        assert client.post(f"{API}/campaigns/cmp.api/close").status_code == 409

    def test_unknown_campaign_is_a_404(self, client: Any) -> None:
        assert client.get(f"{API}/campaigns/cmp.nope").status_code == 404


class TestJobEndpoints:
    def test_submit_and_poll(self, client: Any) -> None:
        _create(client)
        response = client.post(
            f"{API}/campaigns/cmp.api/jobs",
            json={"job_id": "job.1", "job_type": "optimise", "total": 4},
        )
        assert response.status_code == 201
        assert response.json()["status"] == "queued"
        assert client.get(f"{API}/jobs/job.1").json()["status"] == "queued"

    def test_unknown_job_type_is_a_422(self, client: Any) -> None:
        _create(client)
        response = client.post(
            f"{API}/campaigns/cmp.api/jobs",
            json={"job_id": "job.1", "job_type": "place_trades"},
        )
        assert response.status_code == 422

    def test_cancel_sets_the_flag(self, client: Any) -> None:
        _create(client)
        client.post(
            f"{API}/campaigns/cmp.api/jobs",
            json={"job_id": "job.1", "job_type": "monte_carlo"},
        )
        response = client.post(f"{API}/jobs/job.1/cancel")
        assert response.status_code == 200
        assert response.json()["cancel_requested"] is True

    def test_cancelling_a_finished_job_is_a_409(self, client: Any) -> None:
        _create(client)
        client.post(
            f"{API}/campaigns/cmp.api/jobs",
            json={"job_id": "job.1", "job_type": "monte_carlo"},
        )
        # Drive it to a terminal state directly through the service.
        from atos.api.deps import get_settings
        from atos.db.campaign_repository import JobRepository

        settings = get_settings()
        repo = JobRepository(settings.db_path)
        repo.claim("job.1")
        repo.finish("job.1", status="completed")
        assert client.post(f"{API}/jobs/job.1/cancel").status_code == 409

    def test_resumable_route_is_not_shadowed_by_the_id_route(self, client: Any) -> None:
        # Static routes must be declared before "{job_id}" or FastAPI answers
        # with "job not found: resumable". This pins the ordering.
        response = client.get(f"{API}/jobs/resumable")
        assert response.status_code == 200
        assert response.json() == {"jobs": []}

    def test_list_filters(self, client: Any) -> None:
        _create(client)
        client.post(
            f"{API}/campaigns/cmp.api/jobs",
            json={"job_id": "job.1", "job_type": "optimise"},
        )
        assert len(client.get(f"{API}/jobs", params={"campaign_id": "cmp.api"}).json()["jobs"]) == 1
        assert client.get(f"{API}/jobs", params={"status": "completed"}).json()["jobs"] == []

    def test_unknown_job_is_a_404(self, client: Any) -> None:
        assert client.get(f"{API}/jobs/job.nope").status_code == 404
