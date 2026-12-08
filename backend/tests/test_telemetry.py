import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from orchestrator.decomposer import decompose_goal
from orchestrator.models import AgentRole, LLMUsage, TaskNode
from sim.engine import SimulationEngine
from sim.grid import SHARED_ZONES, build_office_grid
from sim.queues import ZoneQueueManager
from telemetry.tracker import TelemetryTracker


def test_tracker_records_makespan_utilization_queue_wait_and_reassignments(tmp_path):
    current_time = [100.0]
    tracker = TelemetryTracker(
        storage_dir=tmp_path,
        tick_rate_hz=20,
        clock=lambda: current_time[0],
    )
    tracker.start_run("Telemetry test", "CENTRALIZED", ["agent_a", "agent_b"])
    queue_metrics = {
        "qa_bench": {"total_wait_ticks": 1, "queue_visits": 1},
    }

    tracker.record_tick("CENTRALIZED", 1, ["agent_a"], queue_metrics)
    queue_metrics["qa_bench"]["total_wait_ticks"] = 2
    tracker.record_tick("CENTRALIZED", 4, ["agent_a", "agent_b"], queue_metrics)
    tracker.record_assignment("TASK-01", "CENTRALIZED")
    tracker.record_assignment("TASK-01", "PEER_AUCTION")
    tracker.record_context_reassignment("CENTRALIZED")
    tracker.record_llm_usage(
        LLMUsage(
            prompt_tokens=12,
            completion_tokens=8,
            total_tokens=20,
            latency_seconds=0.75,
            cost_usd=0.002,
            tokens_estimated=False,
            latency_estimated=False,
            cost_estimated=False,
        )
    )
    current_time[0] = 102.0

    summary = tracker.complete_run()

    assert summary is not None
    assert summary["total_ticks"] == 2
    assert summary["simulated_seconds"] == 0.1
    assert summary["duration_seconds"] == 0.0625
    assert summary["wall_duration_seconds"] == 2.0
    assert summary["average_speed_multiplier"] == 1.6
    assert summary["agent_utilization"]["agent_a"] == {
        "active_ticks": 2,
        "utilization_percent": 100.0,
    }
    assert summary["agent_utilization"]["agent_b"]["utilization_percent"] == 50.0
    assert summary["overall_utilization_percent"] == 75.0
    assert summary["queue_wait_by_zone"]["qa_bench"] == {
        "total_wait_ticks": 2,
        "queue_visits": 1,
        "average_wait_ticks": 2.0,
    }
    assert summary["average_queue_wait_ticks"] == 2.0
    assert summary["delegation_hops"] == 3
    assert summary["context_reassignments"] == 2
    assert summary["llm_usage"]["total_tokens"] == 20
    assert summary["llm_usage"]["latency_seconds"] == 0.75
    assert summary["llm_usage"]["cost_usd"] == 0.002
    assert summary["mode_metrics"]["CENTRALIZED"]["total_ticks"] == 2
    assert summary["mode_metrics"]["PEER_AUCTION"]["delegation_hops"] == 1
    assert summary["persistence_status"] == "persisted"

    persisted = json.loads((tmp_path / f"{summary['run_id']}.json").read_text(encoding="utf-8"))
    assert persisted["run_id"] == summary["run_id"]
    assert TelemetryTracker(storage_dir=tmp_path).completed_runs == [persisted]


def test_zone_queue_wait_metrics_are_counted_per_zone():
    manager = ZoneQueueManager(build_office_grid())
    capacity = SHARED_ZONES["qa_bench"]["capacity"]
    agents = [f"agent-{index}" for index in range(capacity + 1)]
    for agent_id in agents:
        manager.request("qa_bench", agent_id)

    manager.advance_tick()
    manager.release(agents[0])
    manager.advance_tick()

    assert manager.telemetry_metrics()["qa_bench"] == {
        "total_wait_ticks": 2,
        "queue_visits": 1,
    }


def test_mock_decomposition_populates_estimated_llm_usage(monkeypatch):
    monkeypatch.setenv("LLM_MODE", "mock")
    response = asyncio.run(decompose_goal("Create a telemetry test goal"))

    assert response.llm_usage.prompt_tokens > 0
    assert response.llm_usage.completion_tokens > 0
    assert response.llm_usage.total_tokens == (
        response.llm_usage.prompt_tokens + response.llm_usage.completion_tokens
    )
    assert response.llm_usage.latency_seconds > 0
    assert response.llm_usage.tokens_estimated is True
    assert response.llm_usage.latency_estimated is True
    assert response.llm_usage.cost_usd == 0.0
    assert "llm_usage" not in response.model_dump()


def test_live_decomposition_uses_litellm_usage_metadata(monkeypatch):
    from orchestrator import decomposer

    raw_response = json.dumps({
        "goal_summary": "Live usage test",
        "tasks": [{
            "id": "TASK-01",
            "title": "Implement API",
            "description": "Build an API endpoint.",
            "required_role": "Backend Developer",
            "estimated_ticks": 1,
        }],
    })
    fake_response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=raw_response))],
        usage=SimpleNamespace(prompt_tokens=21, completion_tokens=13, total_tokens=34),
        _hidden_params={"response_cost": 0.003},
    )

    async def fake_acompletion(**_kwargs):
        return fake_response

    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(decomposer, "acompletion", fake_acompletion)

    response = asyncio.run(decompose_goal("Build an API"))

    assert response.llm_usage.prompt_tokens == 21
    assert response.llm_usage.completion_tokens == 13
    assert response.llm_usage.total_tokens == 34
    assert response.llm_usage.latency_seconds > 0
    assert response.llm_usage.cost_usd == 0.003
    assert response.llm_usage.tokens_estimated is False
    assert response.llm_usage.latency_estimated is False
    assert response.llm_usage.cost_estimated is False


def test_engine_persists_metrics_when_a_run_completes(tmp_path):
    engine = SimulationEngine()
    engine.telemetry = TelemetryTracker(storage_dir=tmp_path)
    engine.telemetry.start_run("One task", engine.orchestration_mode, engine.agents.keys())
    task = TaskNode(
        id="TASK-TELEMETRY",
        title="Telemetry workflow",
        description="Exercise the existing QA and deployment flow.",
        required_role=AgentRole.DEV_FRONTEND,
        estimated_ticks=1,
    )
    engine.dag.load_tasks([task])
    engine.system_status = "RUNNING"
    engine.speed_multiplier = 4

    for _ in range(160):
        engine.step()
        if engine.system_status == "COMPLETED":
            break

    assert engine.system_status == "COMPLETED"
    assert len(engine.telemetry.completed_runs) == 1
    summary = engine.telemetry.completed_runs[0]
    assert summary["total_ticks"] == engine.tick
    assert summary["delegation_hops"] == 1
    assert summary["persistence_status"] == "persisted"
    assert (tmp_path / f"{summary['run_id']}.json").exists()
