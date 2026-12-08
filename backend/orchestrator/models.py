from enum import Enum
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field, PrivateAttr


class AgentRole(str, Enum):
    PM = "Product Manager"
    ARCH = "System Architect"
    DEV_FRONTEND = "Frontend Developer"
    DEV_BACKEND = "Backend Developer"
    DEV_DATA = "Data Engineer"
    QA = "QA Engineer"
    DEVOPS = "DevOps Engineer"


class TaskStatus(str, Enum):
    TODO = "TODO"
    ASSIGNED = "ASSIGNED"
    IN_PROGRESS = "IN_PROGRESS"
    IN_REVIEW = "IN_REVIEW"
    RELEASING = "RELEASING"
    DONE = "DONE"
    BLOCKED = "BLOCKED"


class OrchestrationMode(str, Enum):
    CENTRALIZED = "CENTRALIZED"
    PEER_AUCTION = "PEER_AUCTION"


class TaskNode(BaseModel):
    id: str
    title: str
    description: str
    required_role: AgentRole
    estimated_ticks: int = 80
    progress_ticks: int = 0
    depends_on: List[str] = Field(default_factory=list)
    status: TaskStatus = TaskStatus.TODO
    assigned_agent_id: Optional[str] = None
    target_zone: Optional[str] = None
    reviewer_agent_id: Optional[str] = None
    deployment_agent_id: Optional[str] = None
    review_ticks: int = 0
    deployment_ticks: int = 0
    revision: int = 0
    rejection_count: int = 0
    review_outcome: Optional[Literal["APPROVED", "REJECTED"]] = None
    assignment_mode: Optional[OrchestrationMode] = None
    assignment_reason: Optional[str] = None
    bid_score: Optional[float] = None
    bid_distance: Optional[float] = None
    bid_queue_wait_ticks: Optional[int] = None
    priority: int = 0


class SpeechBubble(BaseModel):
    agent_id: str
    text: str
    duration_ticks: int = 50
    is_thought: bool = False


class GoalDecompositionResponse(BaseModel):
    goal_summary: str
    tasks: List[TaskNode]
    _llm_usage: "LLMUsage" = PrivateAttr(default_factory=lambda: LLMUsage())

    @property
    def llm_usage(self) -> "LLMUsage":
        return self._llm_usage

    def set_llm_usage(self, usage: "LLMUsage") -> None:
        self._llm_usage = usage


class LLMUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    latency_seconds: float = 0.0
    cost_usd: float = 0.0
    tokens_estimated: bool = True
    latency_estimated: bool = True
    cost_estimated: bool = True


class SimulationSnapshot(BaseModel):
    tick: int
    timestamp: float
    agents: Dict[str, dict]
    tasks: List[TaskNode]
    active_bubbles: List[SpeechBubble]
    system_status: str
    speed_multiplier: int = 1
    goal_prompt: str = ""
    zones: List[dict] = Field(default_factory=list)
    orchestration_mode: OrchestrationMode = OrchestrationMode.CENTRALIZED
    system_events: List[str] = Field(default_factory=list)