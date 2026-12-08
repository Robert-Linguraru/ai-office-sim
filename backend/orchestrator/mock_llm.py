from typing import Dict, List, Optional
from orchestrator.models import AgentRole, GoalDecompositionResponse, TaskNode

PRESET_SCENARIOS: Dict[str, dict] = {
    "launch-ecommerce-checkout": {
        "id": "launch-ecommerce-checkout",
        "label": "E-Commerce Checkout",
        "prompt": "Launch E-Commerce Checkout System",
        "description": "Standard 8-task balanced workflow.",
    },
    "patch-zero-day-auth": {
        "id": "patch-zero-day-auth",
        "label": "Zero-Day Auth Patch",
        "prompt": "Patch Critical Zero-Day Auth Vulnerability",
        "description": "Urgent backend and DevOps focused security patch.",
    },
    "ship-analytics-dashboard": {
        "id": "ship-analytics-dashboard",
        "label": "Analytics Dashboard",
        "prompt": "Ship Real-Time Data Analytics Dashboard",
        "description": "Data engineering and frontend heavy workflow.",
    },
}


def list_preset_scenarios() -> List[dict]:
    return [dict(scenario) for scenario in PRESET_SCENARIOS.values()]


def get_preset_scenario(preset_id: str) -> Optional[dict]:
    scenario = PRESET_SCENARIOS.get(preset_id)
    return dict(scenario) if scenario else None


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


def generate_preset_dag(preset_id: str) -> GoalDecompositionResponse:
    scenario = get_preset_scenario(preset_id)
    if scenario is None:
        raise ValueError(f"Unknown preset scenario: {preset_id}")

    if preset_id == "launch-ecommerce-checkout":
        tasks = [
            ("Define checkout scope and acceptance criteria", AgentRole.PM, 35, [], "planning_room", 0),
            ("Design checkout, payment, and fraud contracts", AgentRole.ARCH, 45, ["TASK-01"], "planning_room", 0),
            ("Implement checkout and cart APIs", AgentRole.DEV_BACKEND, 70, ["TASK-02"], "qa_bench", 0),
            ("Integrate payment provider and idempotency", AgentRole.DEV_BACKEND, 65, ["TASK-02"], "qa_bench", 0),
            ("Build checkout and payment UI", AgentRole.DEV_FRONTEND, 70, ["TASK-02"], "qa_bench", 0),
            ("Implement fraud scoring pipeline", AgentRole.DEV_DATA, 60, ["TASK-02"], "qa_bench", 0),
            ("Verify checkout, payment, and fraud flows", AgentRole.QA, 45, ["TASK-03", "TASK-04", "TASK-05", "TASK-06"], "qa_bench", 0),
            ("Release checkout services", AgentRole.DEVOPS, 35, ["TASK-07"], "release_terminal", 0),
        ]
    elif preset_id == "patch-zero-day-auth":
        tasks = [
            ("Contain zero-day exposure and define patch scope", AgentRole.PM, 25, [], "planning_room", 100),
            ("Design emergency credential and session fix", AgentRole.ARCH, 30, ["TASK-01"], "planning_room", 100),
            ("Patch vulnerable authentication endpoint", AgentRole.DEV_BACKEND, 55, ["TASK-02"], "qa_bench", 100),
            ("Rotate compromised secrets and tokens", AgentRole.DEVOPS, 45, ["TASK-01"], "release_terminal", 90),
            ("Add regression tests for authentication bypass", AgentRole.DEV_BACKEND, 45, ["TASK-03"], "qa_bench", 90),
            ("Audit affected sessions and security events", AgentRole.DEV_DATA, 35, ["TASK-01"], "qa_bench", 80),
            ("Run focused security and integration verification", AgentRole.QA, 35, ["TASK-03", "TASK-04", "TASK-05", "TASK-06"], "qa_bench", 100),
            ("Deploy emergency authentication patch", AgentRole.DEVOPS, 30, ["TASK-07"], "release_terminal", 100),
        ]
    else:
        tasks = [
            ("Define dashboard metrics and acceptance criteria", AgentRole.PM, 30, [], "planning_room", 0),
            ("Design streaming events and analytics contracts", AgentRole.ARCH, 40, ["TASK-01"], "planning_room", 0),
            ("Build real-time ingestion and aggregation", AgentRole.DEV_DATA, 70, ["TASK-02"], "qa_bench", 0),
            ("Create analytics warehouse models", AgentRole.DEV_DATA, 65, ["TASK-02"], "qa_bench", 0),
            ("Implement dashboard query API", AgentRole.DEV_BACKEND, 50, ["TASK-03"], "qa_bench", 0),
            ("Build real-time charts and dashboard filters", AgentRole.DEV_FRONTEND, 75, ["TASK-03", "TASK-04", "TASK-05"], "qa_bench", 0),
            ("Verify dashboard freshness and data accuracy", AgentRole.QA, 40, ["TASK-05", "TASK-06"], "qa_bench", 0),
            ("Deploy analytics dashboard and streaming workers", AgentRole.DEVOPS, 35, ["TASK-07"], "release_terminal", 0),
        ]

    nodes = [
        TaskNode(
            id=f"TASK-{index:02d}",
            title=title,
            description=f"{scenario['prompt']}: {title.lower()}.",
            required_role=role,
            estimated_ticks=ticks,
            depends_on=dependencies,
            target_zone=zone,
            priority=priority,
        )
        for index, (title, role, ticks, dependencies, zone, priority) in enumerate(tasks, start=1)
    ]
    return GoalDecompositionResponse(goal_summary=scenario["prompt"], tasks=nodes)