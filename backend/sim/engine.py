import time
from typing import Dict, List, Optional
from orchestrator.dag import TaskDAGManager
from orchestrator.decomposer import decompose_goal
from orchestrator.models import AgentRole, SpeechBubble, TaskNode, TaskStatus
from sim.grid import AGENT_ROSTER, SHARED_ZONES, build_office_grid
from sim.pathfinding import find_path

ROLE_MAP: Dict[str, AgentRole] = {
    "PM": AgentRole.PM,
    "ARCH": AgentRole.ARCH,
    "DEV_FRONTEND": AgentRole.DEV_FRONTEND,
    "DEV_BACKEND": AgentRole.DEV_BACKEND,
    "DEV_DATA": AgentRole.DEV_DATA,
    "QA": AgentRole.QA,
    "DEVOPS": AgentRole.DEVOPS,
}


class OfficeAgent:
    def __init__(self, spec: dict) -> None:
        self.id: str = spec["id"]
        self.name: str = spec["name"]
        self.role_code: str = spec["role"]
        self.role: AgentRole = ROLE_MAP[spec["role"]]
        self.role_label: str = spec.get("role_label", self.role.value)
        self.desk_id: str = spec["desk_id"]
        self.seat_pos = tuple(spec["seat_pos"])
        self.x: float = float(self.seat_pos[0])
        self.y: float = float(self.seat_pos[1])
        self.color: str = spec["color"]
        self.status: str = "IDLE"
        self.path: List[tuple] = []
        self.current_task_id: Optional[str] = None
        self.current_task_title: Optional[str] = None
        self.history: List[str] = []

    def log(self, msg: str) -> None:
        self.history.append(msg)
        if len(self.history) > 25:
            self.history.pop(0)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "role": self.role_code,
            "role_label": self.role_label,
            "desk_id": self.desk_id,
            "x": round(self.x, 3),
            "y": round(self.y, 3),
            "status": self.status,
            "color": self.color,
            "current_task_id": self.current_task_id,
            "current_task": self.current_task_title,
            "history": self.history[-8:],
        }


class SimulationEngine:
    def __init__(self) -> None:
        self.grid = build_office_grid()
        self.agents: Dict[str, OfficeAgent] = {a["id"]: OfficeAgent(a) for a in AGENT_ROSTER}
        self.dag = TaskDAGManager()
        self.bubbles: List[SpeechBubble] = []
        self.tick: int = 0
        self.system_status: str = "IDLE"  # IDLE | RUNNING | PAUSED | COMPLETED
        self.speed_multiplier: int = 1
        self.goal_prompt: str = ""

    def emit_bubble(self, agent_id: str, text: str, duration: int = 55, is_thought: bool = False) -> None:
        self.bubbles = [b for b in self.bubbles if b.agent_id != agent_id]
        self.bubbles.append(
            SpeechBubble(agent_id=agent_id, text=text[:68], duration_ticks=duration, is_thought=is_thought)
        )
        if agent_id in self.agents:
            self.agents[agent_id].log(f"[T{self.tick}] {text}")

    async def inject_goal(self, prompt: str) -> None:
        self.reset()
        self.goal_prompt = prompt.strip() or "Build Real-Time Multi-Agent Dashboard"
        self.system_status = "RUNNING"

        pm = self.agents["agent_pm"]
        pm_zone = SHARED_ZONES["planning_room"]["access_point"]
        pm.path = find_path(self.grid, (int(round(pm.x)), int(round(pm.y))), tuple(pm_zone))
        self.emit_bubble("agent_pm", "Decomposing goal into task DAG...", duration=65, is_thought=True)

        decomp = await decompose_goal(self.goal_prompt)
        self.dag.load_tasks(decomp.tasks)
        self.emit_bubble("agent_pm", f"Created {len(decomp.tasks)} tasks. Assigning team!", duration=65)

    def reset(self) -> None:
        self.agents = {a["id"]: OfficeAgent(a) for a in AGENT_ROSTER}
        self.dag = TaskDAGManager()
        self.bubbles = []
        self.tick = 0
        self.system_status = "IDLE"
        self.goal_prompt = ""

    def _assign_ready_tasks(self) -> None:
        ready = self.dag.get_ready_tasks()
        for task in ready:
            # Find idle agent matching required_role (or any idle dev fallback)
            candidates = [
                a for a in self.agents.values()
                if a.current_task_id is None and a.role == task.required_role
            ]
            if not candidates:
                continue

            agent = candidates[0]
            self.dag.transition(task.id, TaskStatus.ASSIGNED)
            task.assigned_agent_id = agent.id
            agent.current_task_id = task.id
            agent.current_task_title = f"{task.id}: {task.title}"

            # Walk to desk first to execute core work
            cur = (int(round(agent.x)), int(round(agent.y)))
            agent.path = find_path(self.grid, cur, agent.seat_pos)
            self.emit_bubble(agent.id, f"Claimed {task.id}: {task.title}", duration=55)

    def _step_agent(self, agent: OfficeAgent) -> None:
        # Move along A* path if active
        if agent.path:
            agent.status = "WALKING"
            nx, ny = agent.path[0]
            speed = 0.25
            dx, dy = nx - agent.x, ny - agent.y
            dist = (dx * dx + dy * dy) ** 0.5
            if dist <= speed:
                agent.x, agent.y = float(nx), float(ny)
                agent.path.pop(0)
            else:
                agent.x += (dx / dist) * speed
                agent.y += (dy / dist) * speed
            return

        if not agent.current_task_id:
            agent.status = "IDLE"
            return

        task: Optional[TaskNode] = self.dag.tasks.get(agent.current_task_id)
        if not task:
            agent.current_task_id = None
            agent.current_task_title = None
            agent.status = "IDLE"
            return

        if task.status == TaskStatus.ASSIGNED:
            self.dag.transition(task.id, TaskStatus.IN_PROGRESS)
            agent.status = "WORKING"
            self.emit_bubble(agent.id, f"Working on {task.title}...", duration=45, is_thought=True)
            return

        if task.status == TaskStatus.IN_PROGRESS:
            agent.status = "WORKING"
            task.progress_ticks += 1
            if task.progress_ticks >= task.estimated_ticks:
                self.dag.transition(task.id, TaskStatus.IN_REVIEW)
                zone_key = task.target_zone if task.target_zone in SHARED_ZONES else "qa_bench"
                zone = SHARED_ZONES[zone_key]
                cur = (int(round(agent.x)), int(round(agent.y)))
                agent.path = find_path(self.grid, cur, tuple(zone["access_point"]))
                self.emit_bubble(agent.id, f"Heading to {zone['name']} for handoff!", duration=50)
            return

        if task.status == TaskStatus.IN_REVIEW:
            agent.status = "WORKING"
            task.progress_ticks += 1
            if task.progress_ticks >= task.estimated_ticks + 20:
                self.dag.transition(task.id, TaskStatus.DONE)
                self.emit_bubble(agent.id, f"Completed {task.id}!", duration=45)
                agent.current_task_id = None
                agent.current_task_title = None
                cur = (int(round(agent.x)), int(round(agent.y)))
                agent.path = find_path(self.grid, cur, agent.seat_pos)
                agent.status = "IDLE"

    def step(self) -> None:
        if self.system_status != "RUNNING":
            return

        for _ in range(self.speed_multiplier):
            self.tick += 1
            self._assign_ready_tasks()
            for agent in self.agents.values():
                self._step_agent(agent)

            # Decay speech bubbles
            next_bubbles: List[SpeechBubble] = []
            for b in self.bubbles:
                b.duration_ticks -= 1
                if b.duration_ticks > 0:
                    next_bubbles.append(b)
            self.bubbles = next_bubbles

            if self.dag.all_done():
                self.system_status = "COMPLETED"
                self.emit_bubble("agent_pm", "All DAG tasks shipped! Goal complete.", duration=120)
                break

    def snapshot(self) -> dict:
        return {
            "event_type": "TICK_DELTA",
            "timestamp": time.time(),
            "tick_index": self.tick,
            "system_status": self.system_status,
            "speed_multiplier": self.speed_multiplier,
            "goal_prompt": self.goal_prompt,
            "agents": [a.to_dict() for a in self.agents.values()],
            "tasks": [t.model_dump() for t in self.dag.all_tasks()],
            "active_bubbles": [b.model_dump() for b in self.bubbles],
        }