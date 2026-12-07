from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from orchestrator.models import AgentRole, OrchestrationMode, TaskNode, TaskStatus
from sim.engine import SimulationEngine


def build_task(
    task_id: str,
    role: AgentRole = AgentRole.DEV_BACKEND,
    status: TaskStatus = TaskStatus.TODO,
    assigned_agent_id: str | None = None,
) -> TaskNode:
    return TaskNode(
        id=task_id,
        title=f"Task {task_id}",
        description="Chaos recovery test task",
        required_role=role,
        status=status,
        assigned_agent_id=assigned_agent_id,
        target_zone="qa_bench",
        estimated_ticks=50,
    )


def test_urgent_hotfix_is_assigned_ahead_of_normal_backlog_in_both_modes():
    for mode in (OrchestrationMode.CENTRALIZED, OrchestrationMode.PEER_AUCTION):
        engine = SimulationEngine()
        normal_task = build_task("TASK-NORMAL")
        engine.dag.load_tasks([normal_task])
        engine.agents["agent_be_2"].status = "WORKING"
        engine.set_orchestration_mode(mode.value)

        hotfix = engine.inject_urgent_hotfix()

        assert hotfix.priority > normal_task.priority
        assert hotfix.assigned_agent_id == "agent_be_1"
        assert hotfix.assignment_mode == mode
        assert normal_task.status == TaskStatus.TODO
        assert any("Urgent hotfix" in event for event in engine.snapshot()["system_events"])


def test_offline_agent_releases_zone_and_redelegates_under_each_mode():
    for mode in (OrchestrationMode.CENTRALIZED, OrchestrationMode.PEER_AUCTION):
        engine = SimulationEngine()
        task = build_task(
            "TASK-ACTIVE",
            status=TaskStatus.IN_PROGRESS,
            assigned_agent_id="agent_be_1",
        )
        task.progress_ticks = 23
        engine.dag.load_tasks([task])
        engine.set_orchestration_mode(mode.value)

        agent = engine.agents["agent_be_1"]
        agent.current_task_id = task.id
        agent.current_task_title = task.title
        agent.task_assignment_kind = "builder"
        agent.status = "WORKING"
        engine.zone_queues.request("qa_bench", agent.id)
        assert engine.zone_queues.is_occupying(agent.id)

        assert engine.set_agent_offline(agent.id, True)

        assert agent.to_dict()["status"] == "OFFLINE"
        assert not engine.zone_queues.is_occupying(agent.id)
        assert agent.current_task_id is None
        assert task.progress_ticks == 0
        assert task.status == TaskStatus.ASSIGNED
        assert task.assigned_agent_id == "agent_be_2"
        assert task.assignment_mode == mode
        assert any(event.startswith("[CHAOS]") for event in engine.system_events)
        assert any(event.startswith("[RECOVERY]") for event in engine.system_events)


def test_forced_qa_rejection_requeues_developer_and_emits_feedback():
    engine = SimulationEngine()
    task = build_task(
        "TASK-REVIEW",
        role=AgentRole.DEV_FRONTEND,
        status=TaskStatus.IN_REVIEW,
        assigned_agent_id="agent_fe_1",
    )
    task.progress_ticks = task.estimated_ticks
    task.review_ticks = 4
    task.reviewer_agent_id = "agent_qa_1"
    engine.dag.load_tasks([task])
    engine.system_status = "RUNNING"

    builder = engine.agents["agent_fe_1"]
    builder.current_task_id = task.id
    builder.current_task_title = task.title
    builder.task_assignment_kind = "waiting_review"
    builder.status = "WAITING_REVIEW"
    reviewer = engine.agents["agent_qa_1"]
    reviewer.current_task_id = task.id
    reviewer.current_task_title = task.title
    reviewer.task_assignment_kind = "reviewer"
    reviewer.status = "WORKING"
    engine.zone_queues.request("qa_bench", reviewer.id)
    assignment = engine.zone_queues.assignment(reviewer.id)
    assert assignment is not None
    reviewer.x, reviewer.y = map(float, assignment.position)
    reviewer._zone_target = assignment.position

    assert engine.force_qa_rejection() == task.id

    assert task.status == TaskStatus.IN_PROGRESS
    assert task.progress_ticks == 0
    assert task.review_ticks == 0
    assert task.revision == 1
    assert task.rejection_count == 1
    assert task.reviewer_agent_id is None
    assert builder.current_task_id == task.id
    assert builder.task_assignment_kind == "builder"
    assert any("QA found a bug" in bubble.text for bubble in engine.bubbles)
    assert any("Rejected TASK-REVIEW" in bubble.text for bubble in engine.bubbles)
    assert any(event.startswith("[CHAOS]") for event in engine.system_events)
    assert any("sent back for fixes" in event for event in engine.system_events)

    engine.step()
    assert task.progress_ticks == 1


def test_forced_rejection_arms_the_next_task_to_reach_qa():
    engine = SimulationEngine()
    task = build_task(
        "TASK-NEXT-REVIEW",
        role=AgentRole.DEV_FRONTEND,
        status=TaskStatus.IN_PROGRESS,
        assigned_agent_id="agent_fe_1",
    )
    task.estimated_ticks = 1
    task.progress_ticks = 1
    engine.dag.load_tasks([task])
    builder = engine.agents["agent_fe_1"]
    builder.current_task_id = task.id
    builder.task_assignment_kind = "handoff"
    engine.zone_queues.request("qa_bench", builder.id)
    assignment = engine.zone_queues.assignment(builder.id)
    assert assignment is not None
    builder.x, builder.y = map(float, assignment.position)

    assert engine.force_qa_rejection() is None
    engine._step_agent(builder)

    assert task.status == TaskStatus.IN_REVIEW
    assert task.review_outcome == "REJECTED"
    assert engine.pending_qa_rejections == 0

    engine._dispatch_reviewers()
    assert task.reviewer_agent_id is not None
    reviewer = engine.agents[task.reviewer_agent_id]
    engine._finish_review(task, reviewer)

    assert task.status == TaskStatus.IN_PROGRESS
    assert task.rejection_count == 1
    assert task.revision == 1
