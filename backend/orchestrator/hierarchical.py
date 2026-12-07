from typing import Dict, Iterable, List, Sequence

from orchestrator.assignment import AgentCandidate, AssignmentDecision
from orchestrator.models import AgentRole, OrchestrationMode, TaskNode

ROLE_CAPABILITIES: Dict[AgentRole, frozenset[AgentRole]] = {
    role: frozenset({role}) for role in AgentRole
}


class HierarchicalRouter:
    """Central PM routing with strict role matching and roster-order tie breaks."""

    def assign(
        self,
        ready_tasks: Iterable[TaskNode],
        available_agents: Sequence[AgentCandidate],
    ) -> List[AssignmentDecision]:
        agents = list(available_agents)
        assignments: List[AssignmentDecision] = []

        for task in sorted(ready_tasks, key=lambda item: (-item.priority, item.id)):
            capabilities = ROLE_CAPABILITIES[task.required_role]
            agent = next((candidate for candidate in agents if candidate.role in capabilities), None)
            if agent is None:
                continue
            agents.remove(agent)
            assignments.append(AssignmentDecision(
                task_id=task.id,
                agent_id=agent.id,
                mode=OrchestrationMode.CENTRALIZED,
                reason=(
                    f"PM routed priority {task.priority} by exact {task.required_role.name} role; "
                    "first available agent in roster order."
                ),
            ))
        return assignments
