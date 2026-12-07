from typing import List
from orchestrator.models import AgentRole, GoalDecompositionResponse, TaskNode


def generate_mock_dag(goal_prompt: str) -> GoalDecompositionResponse:
    short_goal = (goal_prompt.strip() or "Full-Stack Feature Delivery")[:48]
    tasks: List[TaskNode] = [
        TaskNode(
            id="TASK-01",
            title="Scope & Milestone Breakdown",
            description=f"Define acceptance criteria for: {short_goal}",
            required_role=AgentRole.PM,
            estimated_ticks=45,
            depends_on=[],
            target_zone="planning_room",
        ),
        TaskNode(
            id="TASK-02",
            title="System & API Contract Design",
            description="Design service boundaries, schemas, and data flow",
            required_role=AgentRole.ARCH,
            estimated_ticks=60,
            depends_on=["TASK-01"],
            target_zone="planning_room",
        ),
        TaskNode(
            id="TASK-03",
            title="Core Backend API Implementation",
            description="Build REST/WebSocket endpoints and core logic",
            required_role=AgentRole.DEV_BACKEND,
            estimated_ticks=85,
            depends_on=["TASK-02"],
            target_zone="qa_bench",
        ),
        TaskNode(
            id="TASK-04",
            title="Database & Telemetry Pipeline",
            description="Configure PostgreSQL persistence and analytics hooks",
            required_role=AgentRole.DEV_DATA,
            estimated_ticks=75,
            depends_on=["TASK-02"],
            target_zone="qa_bench",
        ),
        TaskNode(
            id="TASK-05",
            title="Interactive Frontend State & Views",
            description="Implement React components and state synchronization",
            required_role=AgentRole.DEV_FRONTEND,
            estimated_ticks=80,
            depends_on=["TASK-02"],
            target_zone="qa_bench",
        ),
        TaskNode(
            id="TASK-06",
            title="UI/UX Polish & Responsive Layout",
            description="Refine visual feedback, accessibility, and styling",
            required_role=AgentRole.DEV_FRONTEND,
            estimated_ticks=65,
            depends_on=["TASK-05"],
            target_zone="qa_bench",
        ),
        TaskNode(
            id="TASK-07",
            title="End-to-End Integration & QA Suite",
            description="Verify workflows and run automated regression checks",
            required_role=AgentRole.QA,
            estimated_ticks=70,
            depends_on=["TASK-03", "TASK-04", "TASK-06"],
            target_zone="qa_bench",
        ),
        TaskNode(
            id="TASK-08",
            title="Container Build & Production Release",
            description="Verify Docker healthchecks and deploy final release",
            required_role=AgentRole.DEVOPS,
            estimated_ticks=60,
            depends_on=["TASK-07"],
            target_zone="release_terminal",
        ),
    ]
    return GoalDecompositionResponse(goal_summary=short_goal, tasks=tasks)