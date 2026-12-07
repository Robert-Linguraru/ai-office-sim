from dataclasses import dataclass
from typing import Optional, Protocol, Tuple

from orchestrator.models import AgentRole, OrchestrationMode

Coord = Tuple[int, int]


class AgentCandidate(Protocol):
    id: str
    role: AgentRole
    x: float
    y: float
    seat_pos: Coord
    zone_wait_ticks: int


@dataclass(frozen=True)
class AssignmentDecision:
    task_id: str
    agent_id: str
    mode: OrchestrationMode
    reason: str
    bid_score: Optional[float] = None
    bid_distance: Optional[float] = None
    bid_queue_wait_ticks: Optional[int] = None
