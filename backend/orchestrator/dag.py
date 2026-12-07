from typing import Dict, List, Optional
import networkx as nx
from orchestrator.models import TaskNode, TaskStatus

VALID_TRANSITIONS = {
    TaskStatus.TODO: {TaskStatus.ASSIGNED, TaskStatus.BLOCKED},
    TaskStatus.ASSIGNED: {TaskStatus.IN_PROGRESS, TaskStatus.TODO, TaskStatus.BLOCKED},
    TaskStatus.IN_PROGRESS: {TaskStatus.IN_REVIEW, TaskStatus.DONE, TaskStatus.BLOCKED, TaskStatus.TODO},
    TaskStatus.IN_REVIEW: {TaskStatus.DONE, TaskStatus.IN_PROGRESS, TaskStatus.BLOCKED},
    TaskStatus.BLOCKED: {TaskStatus.TODO, TaskStatus.ASSIGNED, TaskStatus.IN_PROGRESS},
    TaskStatus.DONE: set(),
}


class TaskDAGManager:
    def __init__(self) -> None:
        self.graph = nx.DiGraph()
        self.tasks: Dict[str, TaskNode] = {}

    def load_tasks(self, task_list: List[TaskNode]) -> None:
        g = nx.DiGraph()
        task_map: Dict[str, TaskNode] = {}

        for t in task_list:
            task_map[t.id] = t
            g.add_node(t.id)

        for t in task_list:
            valid_deps = [dep for dep in t.depends_on if dep in task_map and dep != t.id]
            t.depends_on = valid_deps
            for dep in valid_deps:
                g.add_edge(dep, t.id)

        if not nx.is_directed_acyclic_graph(g):
            for cycle in list(nx.simple_cycles(g)):
                u, v = cycle[-1], cycle[0]
                if g.has_edge(u, v):
                    g.remove_edge(u, v)
                    task_map[v].depends_on = [d for d in task_map[v].depends_on if d != u]

        self.graph = g
        self.tasks = task_map

    def get_ready_tasks(self) -> List[TaskNode]:
        ready: List[TaskNode] = []
        for task in self.tasks.values():
            if task.status != TaskStatus.TODO:
                continue
            deps_done = all(
                self.tasks[dep_id].status == TaskStatus.DONE
                for dep_id in task.depends_on
                if dep_id in self.tasks
            )
            if deps_done:
                ready.append(task)
        return ready

    def transition(self, task_id: str, new_status: TaskStatus) -> bool:
        task = self.tasks.get(task_id)
        if not task or new_status not in VALID_TRANSITIONS.get(task.status, set()):
            return False
        task.status = new_status
        return True

    def all_done(self) -> bool:
        return len(self.tasks) > 0 and all(t.status == TaskStatus.DONE for t in self.tasks.values())

    def all_tasks(self) -> List[TaskNode]:
        return list(self.tasks.values())