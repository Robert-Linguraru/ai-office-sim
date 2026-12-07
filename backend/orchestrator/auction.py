from typing import Dict, Iterable, List, Mapping, Sequence, Tuple

from orchestrator.assignment import AgentCandidate, AssignmentDecision
from orchestrator.models import OrchestrationMode, TaskNode
from sim.grid import SHARED_ZONES

SKILL_MATCH_WEIGHT = 1.0
SKILL_MATCH_WEIGHTS = {"exact_role": SKILL_MATCH_WEIGHT}


class PeerAuctionEngine:
    """Greedy peer bidding with strict role gating and stable tie breaks."""

    def _bid(
        self,
        task: TaskNode,
        agent: AgentCandidate,
        queue_wait_ticks: int,
    ) -> Tuple[float, float, int]:
        if task.target_zone in SHARED_ZONES:
            target = tuple(SHARED_ZONES[task.target_zone]["access_point"])
        else:
            target = agent.seat_pos
        distance = abs(agent.x - target[0]) + abs(agent.y - target[1])
        wait_ticks = max(0, queue_wait_ticks)
        skill_weight = SKILL_MATCH_WEIGHTS["exact_role"]
        score = (skill_weight * 50) - (distance * 2) - wait_ticks
        return score, distance, wait_ticks

    def assign(
        self,
        ready_tasks: Iterable[TaskNode],
        available_agents: Sequence[AgentCandidate],
        queue_wait_by_agent: Mapping[str, int],
    ) -> List[AssignmentDecision]:
        pending = {task.id: task for task in ready_tasks}
        agents: Dict[str, AgentCandidate] = {agent.id: agent for agent in available_agents}
        assignments: List[AssignmentDecision] = []

        while pending and agents:
            priority = max(task.priority for task in pending.values())
            priority_tasks = {
                task_id: task
                for task_id, task in pending.items()
                if task.priority == priority
            }
            bids: List[Tuple[float, str, str, float, int]] = []
            for task in priority_tasks.values():
                for agent in agents.values():
                    if agent.role != task.required_role:
                        continue
                    wait_ticks = queue_wait_by_agent.get(agent.id, agent.zone_wait_ticks)
                    score, distance, wait_ticks = self._bid(task, agent, wait_ticks)
                    bids.append((score, task.id, agent.id, distance, wait_ticks))

            if not bids:
                for task_id in priority_tasks:
                    pending.pop(task_id)
                continue

            score, task_id, agent_id, distance, wait_ticks = min(
                bids,
                key=lambda bid: (-bid[0], bid[1], bid[2]),
            )
            task = pending.pop(task_id)
            agent = agents.pop(agent_id)
            assignments.append(AssignmentDecision(
                task_id=task_id,
                agent_id=agent_id,
                mode=OrchestrationMode.PEER_AUCTION,
                reason=(
                    f"Peer auction won priority {task.priority}: exact-role weight {SKILL_MATCH_WEIGHT:g}, "
                    f"distance {distance:g}, queue wait {wait_ticks}; score {score:g}."
                ),
                bid_score=score,
                bid_distance=distance,
                bid_queue_wait_ticks=wait_ticks,
            ))
        return assignments
