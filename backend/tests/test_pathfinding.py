import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sim.grid import TileType, build_office_grid
from sim.pathfinding import find_path, step_cost


def test_path_navigates_around_desks_without_diagonal_clipping():
    grid = build_office_grid()
    start = (1, 5)
    goal = (3, 5)
    path = find_path(grid, start, goal)

    assert len(path) > 0
    prev = start
    for step in path:
        assert grid[step[1]][step[0]] == int(TileType.FLOOR)
        # Strict Manhattan step of 1 prevents diagonal corner cutting
        assert abs(step[0] - prev[0]) + abs(step[1] - prev[1]) == 1
        prev = step


def test_occupied_tile_has_infinite_cost_and_is_routed_around():
    grid = build_office_grid()
    blocked_tile = (5, 5)
    assert step_cost(grid, blocked_tile, occupied={blocked_tile}) == float("inf")

    path = find_path(grid, (4, 5), (6, 5), occupied={blocked_tile})
    assert blocked_tile not in path
    assert path[-1] == (6, 5)


def test_queue_adjacent_tile_costs_one_point_five():
    grid = build_office_grid()
    q_tile = (4, 5)  # adjacent to planning_room access_point (4, 4)
    assert step_cost(grid, q_tile, queue_adjacent={q_tile}) == 1.5
    assert step_cost(grid, (5, 5), queue_adjacent={q_tile}) == 1.0