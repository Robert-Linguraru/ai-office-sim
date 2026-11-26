import heapq
from typing import Dict, Iterable, List, Optional, Set, Tuple
from sim.grid import get_queue_adjacent_tiles, is_walkable

Coord = Tuple[int, int]
ORTHOGONAL_DIRS: Tuple[Coord, ...] = ((1, 0), (-1, 0), (0, 1), (0, -1))


def manhattan(a: Coord, b: Coord) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def step_cost(
    grid: List[List[int]],
    coord: Coord,
    occupied: Optional[Set[Coord]] = None,
    queue_adjacent: Optional[Set[Coord]] = None,
) -> float:
    x, y = coord
    if not is_walkable(grid, x, y):
        return float("inf")
    if occupied and coord in occupied:
        return float("inf")
    if queue_adjacent and coord in queue_adjacent:
        return 1.5
    return 1.0


def find_path(
    grid: List[List[int]],
    start: Coord,
    goal: Coord,
    occupied: Optional[Iterable[Coord]] = None,
    queue_adjacent: Optional[Iterable[Coord]] = None,
) -> List[Coord]:
    if start == goal:
        return []
    if not is_walkable(grid, goal[0], goal[1]):
        return []

    occupied_set: Set[Coord] = set(occupied) if occupied else set()
    occupied_set.discard(start)
    occupied_set.discard(goal)

    queue_set: Set[Coord] = set(queue_adjacent) if queue_adjacent else get_queue_adjacent_tiles()

    open_heap: List[Tuple[float, Coord]] = [(0.0, start)]
    came_from: Dict[Coord, Optional[Coord]] = {start: None}
    g_score: Dict[Coord, float] = {start: 0.0}

    while open_heap:
        _, current = heapq.heappop(open_heap)
        if current == goal:
            path: List[Coord] = []
            node: Optional[Coord] = current
            while node is not None and node != start:
                path.append(node)
                node = came_from[node]
            path.reverse()
            return path

        for dx, dy in ORTHOGONAL_DIRS:
            nxt: Coord = (current[0] + dx, current[1] + dy)
            cost = step_cost(grid, nxt, occupied=occupied_set, queue_adjacent=queue_set)
            if cost == float("inf"):
                continue
            tentative_g = g_score[current] + cost
            if tentative_g < g_score.get(nxt, float("inf")):
                came_from[nxt] = current
                g_score[nxt] = tentative_g
                f_score = tentative_g + float(manhattan(nxt, goal))
                heapq.heappush(open_heap, (f_score, nxt))

    return []