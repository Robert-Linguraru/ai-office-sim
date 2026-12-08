import time
from typing import Dict, List, Optional, Tuple
from orchestrator.dag import TaskDAGManager
from orchestrator.decomposer import decompose_goal
from orchestrator.mock_llm import get_preset_scenario
from orchestrator.auction import PeerAuctionEngine
from orchestrator.hierarchical import HierarchicalRouter
from orchestrator.models import AgentRole, OrchestrationMode, SpeechBubble, TaskNode, TaskStatus
from sim.grid import AGENT_ROSTER, build_office_grid
from sim.pathfinding import find_path
from sim.queues import ZoneAssignment, ZoneQueueManager
from telemetry.tracker import TelemetryTracker

Coord = Tuple[int, int]
REVIEW_DURATION_TICKS = 20
DEPLOYMENT_DURATION_TICKS = 15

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
        self.seat_pos: Coord = tuple(spec["seat_pos"])
        self.x: float = float(self.seat_pos[0])
        self.y: float = float(self.seat_pos[1])
        self.color: str = spec["color"]
        self.status: str = "IDLE"
        self.is_offline: bool = False
        self.path: List[Coord] = []
        self.current_task_id: Optional[str] = None
        self.current_task_title: Optional[str] = None
        self.task_assignment_kind: Optional[str] = None
        self.zone_id: Optional[str] = None
        self.zone_queue_position: Optional[int] = None
        self.zone_wait_ticks: int = 0
        self._zone_target: Optional[Coord] = None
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
            "status": "OFFLINE" if self.is_offline else self.status,
            "is_offline": self.is_offline,
            "color": self.color,
            "current_task_id": self.current_task_id,
            "current_task": self.current_task_title,
            "history": self.history[-8:],
            "zone_id": self.zone_id,
            "zone_queue_position": self.zone_queue_position,
            "zone_wait_ticks": self.zone_wait_ticks,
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
        self.zone_queues = ZoneQueueManager(self.grid)
        self.orchestration_mode = OrchestrationMode.CENTRALIZED
        self.hierarchical_router = HierarchicalRouter()
        self.peer_auction_engine = PeerAuctionEngine()
        self.system_events: List[str] = []
        self.pending_qa_rejections: int = 0
        self._hotfix_sequence: int = 0
        self.telemetry = TelemetryTracker()
        self.replay_engine = None

    def emit_bubble(self, agent_id: str, text: str, duration: int = 55, is_thought: bool = False) -> None:
        self.bubbles = [b for b in self.bubbles if b.agent_id != agent_id]
        self.bubbles.append(
            SpeechBubble(agent_id=agent_id, text=text[:68], duration_ticks=duration, is_thought=is_thought)
        )
        if agent_id in self.agents:
            self.agents[agent_id].log(f"[T{self.tick}] {text}")

    def _log_system_event(self, category: str, text: str) -> None:
        self.system_events.append(f"[{category}] [T{self.tick}] {text}")
        self.system_events = self.system_events[-30:]

    async def inject_goal(
        self,
        prompt: str,
        preset_id: Optional[str] = None,
        replay_id: Optional[str] = None,
        is_golden: bool = False,
        replay_title: Optional[str] = None,
    ) -> None:
        self.reset()
        self.goal_prompt = prompt.strip() or "Build Real-Time Multi-Agent Dashboard"
        self.telemetry.start_run(
            self.goal_prompt,
            self.orchestration_mode,
            self.agents.keys(),
            self.zone_queues.telemetry_metrics(),
        )
        self.system_status = "RUNNING"

        pm = self.agents["agent_pm"]
        self._request_zone(pm, "planning_room")
        self.emit_bubble("agent_pm", "Decomposing goal into task DAG...", duration=65, is_thought=True)

        decomp = await decompose_goal(self.goal_prompt, preset_id=preset_id)
        self.telemetry.record_llm_usage(decomp.llm_usage)
        self.dag.load_tasks(decomp.tasks)
        self._release_zone(pm)
        self._route_to(pm, pm.seat_pos)
        self.emit_bubble("agent_pm", f"Created {len(decomp.tasks)} tasks. Assigning team!", duration=65)
        if self.replay_engine is not None:
            preset = get_preset_scenario(preset_id) if preset_id else None
            title = replay_title or (
                f"Golden Run: {preset['label']}"
                if is_golden and preset
                else self.goal_prompt
            )
            self.replay_engine.begin_recording(
                replay_id,
                title,
                self.goal_prompt,
                is_golden=is_golden,
                preset_id=preset_id,
            )

    def reset(self) -> None:
        if self.replay_engine is not None:
            self.replay_engine.abort_recording()
        self.telemetry.discard_current_run()
        self.agents = {a["id"]: OfficeAgent(a) for a in AGENT_ROSTER}
        self.dag = TaskDAGManager()
        self.bubbles = []
        self.tick = 0
        self.system_status = "IDLE"
        self.goal_prompt = ""
        self.zone_queues = ZoneQueueManager(self.grid)
        self.system_events = []
        self.pending_qa_rejections = 0
        self._hotfix_sequence = 0

    def set_orchestration_mode(self, mode: str) -> None:
        new_mode = OrchestrationMode(mode)
        if new_mode == self.orchestration_mode:
            return
        self.orchestration_mode = new_mode
        self.emit_bubble("agent_pm", f"Orchestration mode changed to {new_mode.value}.", duration=65)

    def _release_task_agents(self, task: TaskNode) -> None:
        for agent in self.agents.values():
            if agent.current_task_id != task.id:
                continue
            self._release_zone(agent)
            agent.current_task_id = None
            agent.current_task_title = None
            agent.task_assignment_kind = None
            if agent.is_offline:
                agent.path = []
                agent.status = "OFFLINE"
                continue
            self._route_to(agent, agent.seat_pos)
            agent.status = "WALKING" if agent.path else "IDLE"

    def _requeue_task_for_redelegation(self, task: TaskNode) -> bool:
        if not self.dag.requeue(task.id):
            return False
        self._release_task_agents(task)
        self._log_system_event("RECOVERY", f"{task.id} returned to TODO with progress and locks cleared.")
        return True

    def set_agent_offline(self, agent_id: str, offline: bool) -> bool:
        agent = self.agents.get(agent_id)
        if agent is None:
            self._log_system_event("CHAOS", f"Offline request rejected: unknown agent {agent_id}.")
            return False
        if agent.is_offline == offline:
            return False

        if offline:
            agent.is_offline = True
            affected_tasks = [
                task
                for task in self.dag.all_tasks()
                if task.status in (
                    TaskStatus.ASSIGNED,
                    TaskStatus.IN_PROGRESS,
                    TaskStatus.IN_REVIEW,
                    TaskStatus.RELEASING,
                )
                and (
                    task.assigned_agent_id == agent_id
                    or task.reviewer_agent_id == agent_id
                    or task.deployment_agent_id == agent_id
                    or task.id == agent.current_task_id
                )
            ]
            for task in affected_tasks:
                self._requeue_task_for_redelegation(task)

            self._release_zone(agent)
            agent.current_task_id = None
            agent.current_task_title = None
            agent.task_assignment_kind = None
            agent.path = []
            agent.x, agent.y = map(float, agent.seat_pos)
            agent.status = "OFFLINE"
            self._log_system_event(
                "CHAOS",
                f"{agent.name} is out sick; {len(affected_tasks)} active task(s) released.",
            )
            self.emit_bubble(agent_id, "Out sick; active work has been reassigned.", duration=80)
            self._assign_ready_tasks()
            self._log_system_event("RECOVERY", f"Ready work re-evaluated in {self.orchestration_mode.value} mode.")
            return True

        agent.is_offline = False
        agent.path = []
        agent.x, agent.y = map(float, agent.seat_pos)
        agent.status = "IDLE"
        self._log_system_event("RECOVERY", f"{agent.name} returned online and is available for work.")
        self.emit_bubble(agent_id, "Back online and ready for work.", duration=65)
        self._assign_ready_tasks()
        return True

    def inject_urgent_hotfix(self) -> TaskNode:
        if self.telemetry.current_snapshot() is None:
            self.telemetry.start_run(
                "Urgent production hotfix",
                self.orchestration_mode,
                self.agents.keys(),
                self.zone_queues.telemetry_metrics(),
            )
        self._hotfix_sequence += 1
        task_id = f"HOTFIX-{self._hotfix_sequence:04d}"
        while task_id in self.dag.tasks:
            self._hotfix_sequence += 1
            task_id = f"HOTFIX-{self._hotfix_sequence:04d}"
        task = TaskNode(
            id=task_id,
            title="Urgent production hotfix",
            description="Implement and verify an urgent production issue fix.",
            required_role=AgentRole.DEV_BACKEND,
            estimated_ticks=25,
            target_zone="qa_bench",
            priority=1000,
        )
        self.dag.add_task(task)
        self._log_system_event("CHAOS", f"Urgent hotfix {task.id} inserted at priority {task.priority}.")
        self.emit_bubble("agent_pm", f"Urgent hotfix {task.id} added to the DAG.", duration=70)
        if self.system_status in ("IDLE", "COMPLETED"):
            self.system_status = "RUNNING"
        self._assign_ready_tasks()
        return task

    def force_qa_rejection(self) -> Optional[str]:
        reviewing = sorted(
            (task for task in self.dag.all_tasks() if task.status == TaskStatus.IN_REVIEW),
            key=lambda task: task.id,
        )
        if not reviewing:
            self.pending_qa_rejections += 1
            self._log_system_event(
                "CHAOS",
                "Forced QA rejection armed for the next task reaching review.",
            )
            return None

        task = reviewing[0]
        task.review_outcome = "REJECTED"
        reviewer = self.agents.get(task.reviewer_agent_id or "")
        self._log_system_event("CHAOS", f"Forced QA rejection triggered for {task.id}.")
        if reviewer is None or reviewer.is_offline:
            task.reviewer_agent_id = None
            self.emit_bubble(
                task.assigned_agent_id or "agent_pm",
                f"QA rejection armed for {task.id}; waiting for an available reviewer.",
                duration=70,
            )
            return task.id

        self._finish_review(task, reviewer)
        return task.id

    def _route_to(self, agent: OfficeAgent, target: Coord) -> None:
        current = (int(round(agent.x)), int(round(agent.y)))
        agent.path = find_path(self.grid, current, target)

    def _request_zone(self, agent: OfficeAgent, zone_id: str) -> None:
        self.zone_queues.request(zone_id, agent.id)

    def _release_zone(self, agent: OfficeAgent) -> None:
        self.zone_queues.release(agent.id)
        agent.zone_id = None
        agent.zone_queue_position = None
        agent._zone_target = None

    def _sync_zone_routes(self) -> None:
        for agent in self.agents.values():
            assignment = self.zone_queues.assignment(agent.id)
            if assignment is None:
                agent.zone_id = None
                agent.zone_queue_position = None
                agent._zone_target = None
                continue

            agent.zone_id = assignment.zone_id
            agent.zone_queue_position = assignment.queue_position
            agent.zone_wait_ticks = self.zone_queues.wait_ticks(agent.id)
            if agent._zone_target != assignment.position:
                agent._zone_target = assignment.position
                self._route_to(agent, assignment.position)
                if agent.path:
                    agent.status = "WALKING"

    def _at_zone_position(self, agent: OfficeAgent, zone_id: str) -> bool:
        assignment = self.zone_queues.assignment(agent.id)
        return (
            assignment is not None
            and assignment.zone_id == zone_id
            and assignment.state == "OCCUPIED"
            and not agent.path
            and (int(round(agent.x)), int(round(agent.y))) == assignment.position
        )

    def _assign_ready_tasks(self) -> None:
        available_agents = [
            agent
            for agent in self.agents.values()
            if not agent.is_offline
            and agent.status == "IDLE"
            and agent.current_task_id is None
            and not agent.path
            and agent.zone_id is None
            and (int(round(agent.x)), int(round(agent.y))) == agent.seat_pos
        ]
        ready_tasks = self.dag.get_ready_tasks()
        if self.orchestration_mode == OrchestrationMode.CENTRALIZED:
            decisions = self.hierarchical_router.assign(ready_tasks, available_agents)
        else:
            queue_waits = {
                agent.id: self.zone_queues.wait_ticks(agent.id)
                for agent in available_agents
            }
            decisions = self.peer_auction_engine.assign(ready_tasks, available_agents, queue_waits)

        for decision in decisions:
            task = self.dag.tasks[decision.task_id]
            agent = self.agents[decision.agent_id]
            if not self.dag.transition(task.id, TaskStatus.ASSIGNED):
                continue
            task.assigned_agent_id = agent.id
            task.assignment_mode = decision.mode
            task.assignment_reason = decision.reason
            task.bid_score = decision.bid_score
            task.bid_distance = decision.bid_distance
            task.bid_queue_wait_ticks = decision.bid_queue_wait_ticks
            self.telemetry.record_assignment(task.id, decision.mode)
            agent.current_task_id = task.id
            agent.current_task_title = f"{task.id}: {task.title}"
            agent.task_assignment_kind = "builder"
            self._route_to(agent, agent.seat_pos)

            self.agents["agent_pm"].log(
                f"[T{self.tick}] {decision.mode.value}: {task.id} -> {agent.id}; {decision.reason}"
            )
            if decision.mode == OrchestrationMode.PEER_AUCTION:
                if (
                    decision.bid_score is None
                    or decision.bid_distance is None
                    or decision.bid_queue_wait_ticks is None
                ):
                    raise RuntimeError(f"Peer-auction assignment for {task.id} is missing bid details")
                bubble = (
                    f"Won {task.id} bid {decision.bid_score:g} "
                    f"(d={decision.bid_distance:g}, q={decision.bid_queue_wait_ticks})."
                )
            else:
                bubble = f"PM routed {task.id} by exact role to {agent.id}."
            self.emit_bubble(agent.id, bubble, duration=60)

    def _dispatch_reviewers(self) -> None:
        for task in self.dag.all_tasks():
            if task.status != TaskStatus.IN_REVIEW or task.reviewer_agent_id is not None:
                continue
            reviewers = [
                agent
                for agent in self.agents.values()
                if agent.role == AgentRole.QA
                and not agent.is_offline
                and agent.id != task.assigned_agent_id
                and agent.current_task_id is None
                and not agent.path
                and agent.zone_id is None
            ]
            if not reviewers:
                continue
            reviewer = reviewers[0]
            task.reviewer_agent_id = reviewer.id
            reviewer.current_task_id = task.id
            reviewer.current_task_title = f"QA: {task.id} {task.title}"
            reviewer.task_assignment_kind = "reviewer"
            self._request_zone(reviewer, "qa_bench")
            self.emit_bubble(reviewer.id, f"Reviewing {task.id} at the QA bench.", duration=50)

    def _dispatch_deployments(self) -> None:
        for task in self.dag.all_tasks():
            if task.status != TaskStatus.RELEASING or task.deployment_agent_id is not None:
                continue
            deployers = [
                agent
                for agent in self.agents.values()
                if agent.role == AgentRole.DEVOPS
                and not agent.is_offline
                and agent.current_task_id is None
                and not agent.path
                and agent.zone_id is None
            ]
            if not deployers:
                continue
            deployer = deployers[0]
            task.deployment_agent_id = deployer.id
            deployer.current_task_id = task.id
            deployer.current_task_title = f"Deploy: {task.id} {task.title}"
            deployer.task_assignment_kind = "deployer"
            self._request_zone(deployer, "release_terminal")
            self.emit_bubble(deployer.id, f"Deploying {task.id} to the release terminal.", duration=50)

    def _finish_review(self, task: TaskNode, reviewer: OfficeAgent) -> None:
        outcome = task.review_outcome or "APPROVED"
        task.review_outcome = None
        self._release_zone(reviewer)
        reviewer.current_task_id = None
        reviewer.current_task_title = None
        reviewer.task_assignment_kind = None
        self._route_to(reviewer, reviewer.seat_pos)

        builder = self.agents.get(task.assigned_agent_id or "")
        if outcome == "REJECTED":
            self.telemetry.record_context_reassignment(self.orchestration_mode)
            task.reviewer_agent_id = None
            self.dag.transition(task.id, TaskStatus.IN_PROGRESS)
            task.progress_ticks = 0
            task.review_ticks = 0
            task.revision += 1
            task.rejection_count += 1
            if builder is not None:
                builder.task_assignment_kind = "builder"
                self._route_to(builder, builder.seat_pos)
                self.emit_bubble(
                    builder.id,
                    f"QA found a bug in {task.id}; fixing revision {task.revision}.",
                    duration=70,
                )
            self._log_system_event(
                "RECOVERY",
                f"QA rejected {task.id}; revision {task.revision} sent back for fixes.",
            )
            self.emit_bubble(
                reviewer.id,
                f"Rejected {task.id}: fixes needed for revision {task.revision}.",
                duration=65,
            )
            return

        self.dag.transition(task.id, TaskStatus.RELEASING)
        if builder is not None:
            builder.current_task_id = None
            builder.current_task_title = None
            builder.task_assignment_kind = None
            self._route_to(builder, builder.seat_pos)
        self.emit_bubble(reviewer.id, f"Approved {task.id}; handing off for deployment.", duration=55)

    def _finish_deployment(self, task: TaskNode, deployer: OfficeAgent) -> None:
        self._release_zone(deployer)
        self.dag.transition(task.id, TaskStatus.DONE)
        deployer.current_task_id = None
        deployer.current_task_title = None
        deployer.task_assignment_kind = None
        self._route_to(deployer, deployer.seat_pos)
        self.emit_bubble(deployer.id, f"Deployed {task.id}; task complete!", duration=55)

    def _set_zone_wait_status(self, agent: OfficeAgent) -> None:
        assignment: Optional[ZoneAssignment] = self.zone_queues.assignment(agent.id)
        if assignment is not None and assignment.state == "QUEUED" and not agent.path:
            agent.status = "QUEUED"
        elif not agent.path:
            agent.status = "WALKING"

    def _step_agent(self, agent: OfficeAgent) -> None:
        if agent.is_offline:
            agent.status = "OFFLINE"
            return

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
        if task is None:
            agent.current_task_id = None
            agent.current_task_title = None
            agent.task_assignment_kind = None
            agent.status = "IDLE"
            return

        if agent.task_assignment_kind == "builder":
            if task.status == TaskStatus.ASSIGNED:
                self.dag.transition(task.id, TaskStatus.IN_PROGRESS)
                agent.status = "WORKING"
                self.emit_bubble(agent.id, f"Working on {task.title}...", duration=45, is_thought=True)
            elif task.status == TaskStatus.IN_PROGRESS:
                agent.status = "WORKING"
                if task.progress_ticks < task.estimated_ticks:
                    task.progress_ticks += 1
                if task.progress_ticks >= task.estimated_ticks:
                    agent.task_assignment_kind = "handoff"
                    self._request_zone(agent, "qa_bench")
                    self.emit_bubble(agent.id, "Build complete; walking to QA for handoff.", duration=50)
            return

        if agent.task_assignment_kind == "handoff":
            if self._at_zone_position(agent, "qa_bench"):
                self.dag.transition(task.id, TaskStatus.IN_REVIEW)
                agent.task_assignment_kind = "waiting_review"
                if self.pending_qa_rejections:
                    self.pending_qa_rejections -= 1
                    task.review_outcome = "REJECTED"
                    self._log_system_event("CHAOS", f"Queued forced QA rejection for {task.id}.")
                self._release_zone(agent)
                self._route_to(agent, agent.seat_pos)
                self.emit_bubble(agent.id, f"Handed {task.id} to QA.", duration=45)
            else:
                self._set_zone_wait_status(agent)
            return

        if agent.task_assignment_kind == "waiting_review":
            agent.status = "WAITING_REVIEW"
            return

        if agent.task_assignment_kind == "reviewer":
            if self._at_zone_position(agent, "qa_bench"):
                agent.status = "WORKING"
                task.review_ticks += 1
                if task.review_ticks >= REVIEW_DURATION_TICKS:
                    self._finish_review(task, agent)
            else:
                self._set_zone_wait_status(agent)
            return

        if agent.task_assignment_kind == "deployer":
            if self._at_zone_position(agent, "release_terminal"):
                agent.status = "WORKING"
                task.deployment_ticks += 1
                if task.deployment_ticks >= DEPLOYMENT_DURATION_TICKS:
                    self._finish_deployment(task, agent)
            else:
                self._set_zone_wait_status(agent)

    def step(self) -> None:
        if self.system_status != "RUNNING":
            return

        for _ in range(self.speed_multiplier):
            self.tick += 1
            self.zone_queues.advance_tick()
            self._sync_zone_routes()
            self._assign_ready_tasks()
            self._dispatch_reviewers()
            self._dispatch_deployments()
            for agent in self.agents.values():
                self._step_agent(agent)

            self.telemetry.record_tick(
                mode=self.orchestration_mode,
                speed_multiplier=self.speed_multiplier,
                active_agent_ids=(
                    agent.id
                    for agent in self.agents.values()
                    if agent.status in ("WORKING", "WALKING", "QUEUED")
                    and not agent.is_offline
                ),
                queue_metrics=self.zone_queues.telemetry_metrics(),
            )

            next_bubbles: List[SpeechBubble] = []
            for bubble in self.bubbles:
                bubble.duration_ticks -= 1
                if bubble.duration_ticks > 0:
                    next_bubbles.append(bubble)
            self.bubbles = next_bubbles

            agents_returned = all(
                not agent.path and agent.current_task_id is None and agent.zone_id is None
                for agent in self.agents.values()
            )
            if self.dag.all_done() and agents_returned:
                self.system_status = "COMPLETED"
                self.telemetry.complete_run()
                self.emit_bubble("agent_pm", "All DAG tasks shipped! Goal complete.", duration=120)
            if self.replay_engine is not None:
                self.replay_engine.record_snapshot(self.snapshot())
                if self.system_status == "COMPLETED":
                    self.replay_engine.complete_recording()
            if self.system_status == "COMPLETED":
                break
                break

    def snapshot(self) -> dict:
        return {
            "event_type": "TICK_DELTA",
            "timestamp": time.time(),
            "tick_index": self.tick,
            "system_status": self.system_status,
            "speed_multiplier": self.speed_multiplier,
            "goal_prompt": self.goal_prompt,
            "orchestration_mode": self.orchestration_mode.value,
            "system_events": self.system_events[-12:],
            "telemetry": self.telemetry.current_snapshot(),
            "agents": [agent.to_dict() for agent in self.agents.values()],
            "tasks": [task.model_dump() for task in self.dag.all_tasks()],
            "active_bubbles": [bubble.model_dump() for bubble in self.bubbles],
            "zones": self.zone_queues.snapshot(),
        }