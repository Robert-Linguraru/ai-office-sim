import asyncio
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from orchestrator.decomposer import decompose_goal
from orchestrator.mock_llm import list_preset_scenarios
from orchestrator.models import AgentRole, TaskStatus
from replay.engine import ReplayEngine


EXPECTED_PRESETS = {
    "launch-ecommerce-checkout": "Launch E-Commerce Checkout System",
    "patch-zero-day-auth": "Patch Critical Zero-Day Auth Vulnerability",
    "ship-analytics-dashboard": "Ship Real-Time Data Analytics Dashboard",
}


def test_preset_scenarios_generate_curated_offline_workflows(monkeypatch):
    from orchestrator import decomposer

    def reject_live_call(**_kwargs):
        raise AssertionError("Preset scenarios must not call the live LLM")

    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("OPENAI_API_KEY", "configured-test-key")
    monkeypatch.setattr(decomposer, "acompletion", reject_live_call)

    assert {item["id"]: item["prompt"] for item in list_preset_scenarios()} == EXPECTED_PRESETS

    for preset_id, expected_prompt in EXPECTED_PRESETS.items():
        response = asyncio.run(decompose_goal(expected_prompt, preset_id=preset_id))
        assert response.goal_summary == expected_prompt
        assert len(response.tasks) == 8
        assert response.llm_usage.tokens_estimated is True
        assert all(task.status == TaskStatus.TODO for task in response.tasks)
        assert all(
            dependency in {task.id for task in response.tasks}
            for task in response.tasks
            for dependency in task.depends_on
        )

    urgent_tasks = asyncio.run(
        decompose_goal(
            EXPECTED_PRESETS["patch-zero-day-auth"],
            preset_id="patch-zero-day-auth",
        )
    ).tasks
    assert max(task.priority for task in urgent_tasks) >= 90
    assert sum(task.required_role == AgentRole.DEV_BACKEND for task in urgent_tasks) >= 2
    assert sum(task.required_role == AgentRole.DEVOPS for task in urgent_tasks) >= 2

    analytics_tasks = asyncio.run(
        decompose_goal(
            EXPECTED_PRESETS["ship-analytics-dashboard"],
            preset_id="ship-analytics-dashboard",
        )
    ).tasks
    assert sum(task.required_role == AgentRole.DEV_DATA for task in analytics_tasks) == 2
    assert any(task.required_role == AgentRole.DEV_FRONTEND for task in analytics_tasks)


def test_replay_engine_records_compressed_full_snapshot_stream(tmp_path):
    replay_engine = ReplayEngine(storage_dir=tmp_path)
    replay_id = replay_engine.begin_recording(
        "golden-checkout",
        "Golden Checkout",
        EXPECTED_PRESETS["launch-ecommerce-checkout"],
        is_golden=True,
        preset_id="launch-ecommerce-checkout",
    )
    snapshot = {
        "event_type": "TICK_DELTA",
        "timestamp": 1.0,
        "tick_index": 1,
        "system_status": "RUNNING",
        "speed_multiplier": 1,
        "goal_prompt": EXPECTED_PRESETS["launch-ecommerce-checkout"],
        "orchestration_mode": "CENTRALIZED",
        "agents": [{"id": "agent_pm", "x": 2.0, "y": 5.0}],
        "tasks": [{"id": "TASK-01", "status": "IN_PROGRESS"}],
        "active_bubbles": [],
        "zones": [],
        "system_events": [],
    }

    replay_engine.record_snapshot(snapshot)
    snapshot["tick_index"] = 2
    replay_engine.record_snapshot(snapshot)
    replay_engine.record_snapshot(snapshot)
    summary = replay_engine.complete_recording()

    assert replay_id == "golden-checkout"
    assert summary is not None
    assert summary["frame_count"] == 2
    assert summary["duration_ticks"] == 2
    path = tmp_path / "golden-checkout.json.gz"
    assert path.is_file()
    with gzip.open(path, "rt", encoding="utf-8") as replay_file:
        persisted = json.load(replay_file)
    assert len(persisted["frames"]) == 2
    assert persisted["frames"][0]["tick_index"] == 1
    assert persisted["frames"][1]["tick_index"] == 2
    assert replay_engine.load_replay(replay_id)["is_golden"] is True
    assert replay_engine.list_replays()[0]["replay_id"] == replay_id


def test_golden_preset_replay_is_generated_without_running_live_simulation(tmp_path, monkeypatch):
    from orchestrator import decomposer

    def reject_live_call(**_kwargs):
        raise AssertionError("Golden replay generation must use preset DAGs")

    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("OPENAI_API_KEY", "configured-test-key")
    monkeypatch.setattr(decomposer, "acompletion", reject_live_call)

    replay_engine = ReplayEngine(storage_dir=tmp_path)
    scenarios = list_preset_scenarios()
    asyncio.run(replay_engine.ensure_golden_replays(scenarios))

    catalog = replay_engine.list_replays()
    assert len(catalog) == len(scenarios)
    for scenario in scenarios:
        replay = replay_engine.load_replay(f"golden-{scenario['id']}")
        assert replay["is_golden"] is True
        assert replay["goal_prompt"] == scenario["prompt"]
        assert replay["frame_count"] > 1
        assert replay["frames"][-1]["system_status"] == "COMPLETED"
        assert replay["frames"][-1]["tasks"]
