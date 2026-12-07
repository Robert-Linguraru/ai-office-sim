from dataclasses import dataclass
from pathlib import Path
import sys
from typing import Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from orchestrator.auction import PeerAuctionEngine
from orchestrator.hierarchical import HierarchicalRouter
from orchestrator.models import AgentRole, OrchestrationMode, TaskNode, TaskStatus
from sim.engine import SimulationEngine


@dataclass
class Candidate:
    id: str
    role: AgentRole
    x: float
    y: float
    seat_pos: Tuple[int, int]
    zone_wait_ticks: int = 0


def build_task(task_id: str, role: AgentRole = AgentRole.DEV_FRONTEND) -> TaskNode:
    return TaskNode(
        id=task_id,
        title=f"Task {task_id}",
        description="Router test task",
        required_role=role,
        status=TaskStatus.TODO,
        target_zone="qa_bench",
    )


def test_hierarchical_router_is_deterministic_and_strictly_role_gated():
    router = HierarchicalRouter()
    tasks = [build_task("TASK-02"), build_task("TASK-01")]
    agents = [
        Candidate("agent_backend", AgentRole.DEV_BACKEND, 18, 5, (18, 5)),
        Candidate("agent_fe_2", AgentRole.DEV_FRONTEND, 14, 5, (14, 5)),
        Candidate("agent_fe_1", AgentRole.DEV_FRONTEND, 10, 5, (10, 5)),
    ]

    assignments = router.assign(tasks, agents)

    assert [(assignment.task_id, assignment.agent_id) for assignment in assignments] == [
        ("TASK-01", "agent_fe_2"),
        ("TASK-02", "agent_fe_1"),
    ]
    assert all(assignment.mode == OrchestrationMode.CENTRALIZED for assignment in assignments)
    assert "exact DEV_FRONTEND role" in assignments[0].reason


def test_peer_auction_scores_distance_and_queue_wait_penalties():
    auction = PeerAuctionEngine()
    task = build_task("TASK-01")
    agents = [
        Candidate("near", AgentRole.DEV_FRONTEND, 18, 4, (18, 4)),
        Candidate("far", AgentRole.DEV_FRONTEND, 17, 4, (17, 4)),
        Candidate("wrong_role", AgentRole.DEV_BACKEND, 19, 4, (19, 4)),
    ]

    nearest_wins = auction.assign([task], agents, {"near": 0, "far": 0})
    assert nearest_wins[0].agent_id == "near"
    assert nearest_wins[0].bid_score == 48
    assert nearest_wins[0].bid_distance == 1
    assert nearest_wins[0].bid_queue_wait_ticks == 0

    queue_penalty_changes_winner = auction.assign([task], agents, {"near": 5, "far": 0})
    assert queue_penalty_changes_winner[0].agent_id == "far"
    assert queue_penalty_changes_winner[0].bid_score == 46
    assert queue_penalty_changes_winner[0].bid_distance == 2
    assert queue_penalty_changes_winner[0].bid_queue_wait_ticks == 0
    assert len(auction.assign([task], [agents[2]], {})) == 0


def test_engine_mode_switch_changes_ready_task_assignment_and_snapshot():
    engine = SimulationEngine()
    task = build_task("TASK-01")
    engine.dag.load_tasks([task])

    engine.set_orchestration_mode("PEER_AUCTION")
    engine._assign_ready_tasks()

    assert task.assigned_agent_id == "agent_fe_2"
    assert task.assignment_mode == OrchestrationMode.PEER_AUCTION
    assert task.bid_score == 38
    assert engine.snapshot()["orchestration_mode"] == "PEER_AUCTION"
    assert "score 38" in (task.assignment_reason or "")

