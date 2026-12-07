from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from orchestrator.models import AgentRole, TaskNode, TaskStatus
from sim.engine import SimulationEngine


def run_task(review_outcome: str | None = None) -> tuple[SimulationEngine, TaskNode]:
    engine = SimulationEngine()
    task = TaskNode(
        id="TASK-TEST",
        title="Implement test feature",
        description="A small test workflow",
        required_role=AgentRole.DEV_FRONTEND,
        estimated_ticks=1,
        review_outcome=review_outcome,
    )
    engine.dag.load_tasks([task])
    engine.system_status = "RUNNING"
    engine.speed_multiplier = 4

    for _ in range(160):
        engine.step()
        if task.status == TaskStatus.DONE:
            break
    return engine, task


def test_approved_workflow_uses_qa_and_release_zone_before_done():
    engine, task = run_task()

    assert task.status == TaskStatus.DONE
    assert task.review_ticks == 20
    assert task.deployment_ticks == 15
    assert task.rejection_count == 0
    assert task.reviewer_agent_id == "agent_qa_1"
    assert task.deployment_agent_id == "agent_devops"
    assert {zone["id"] for zone in engine.snapshot()["zones"]} == {
        "planning_room",
        "qa_bench",
        "coffee_lounge",
        "release_terminal",
    }


def test_rejected_review_resets_build_and_retries_before_deployment():
    engine, task = run_task("REJECTED")

    assert task.status == TaskStatus.DONE
    assert task.revision == 1
    assert task.rejection_count == 1
    assert task.review_outcome is None
    assert task.deployment_ticks == 15
    assert any(
        "Rejected TASK-TEST" in event
        for agent in engine.agents.values()
        for event in agent.history
    )
