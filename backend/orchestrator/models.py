from enum import Enum
from typing import Dict, List, Optional
from pydantic import BaseModel, Field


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
    DONE = "DONE"
    BLOCKED = "BLOCKED"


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


class SpeechBubble(BaseModel):
    agent_id: str
    text: str
    duration_ticks: int = 50
    is_thought: bool = False


class GoalDecompositionResponse(BaseModel):
    goal_summary: str
    tasks: List[TaskNode]


class SimulationSnapshot(BaseModel):
    tick: int
    timestamp: float
    agents: Dict[str, dict]
    tasks: List[TaskNode]
    active_bubbles: List[SpeechBubble]
    system_status: str
    speed_multiplier: int = 1
    goal_prompt: str = ""