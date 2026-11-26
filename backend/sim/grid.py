from enum import IntEnum
import json
from pathlib import Path
from typing import Dict, List, Tuple

GRID_COLS = 24
GRID_ROWS = 16


class TileType(IntEnum):
    FLOOR = 0
    WALL = 1
    DESK = 2
    SHARED_ZONE = 3


SHARED_ZONES: Dict[str, dict] = {
    "planning_room": {
        "id": "planning_room",
        "name": "Planning & War Room",
        "bounds": {"x1": 1, "y1": 1, "x2": 6, "y2": 3},
        "access_point": (4, 4),
        "capacity": 4,
        "color": "#63B3ED",
    },
    "qa_bench": {
        "id": "qa_bench",
        "name": "Code Review & QA Bench",
        "bounds": {"x1": 17, "y1": 1, "x2": 22, "y2": 3},
        "access_point": (19, 4),
        "capacity": 2,
        "color": "#68D391",
    },
    "coffee_lounge": {
        "id": "coffee_lounge",
        "name": "Coffee & Unblock Lounge",
        "bounds": {"x1": 1, "y1": 12, "x2": 6, "y2": 14},
        "access_point": (4, 11),
        "capacity": 4,
        "color": "#F6AD55",
    },
    "release_terminal": {
        "id": "release_terminal",
        "name": "Release & Deploy Terminal",
        "bounds": {"x1": 17, "y1": 12, "x2": 22, "y2": 14},
        "access_point": (19, 11),
        "capacity": 1,
        "color": "#F687B3",
    },
}

# Exact 10-agent roster with role-coded colors matching Epic 1.3.2
AGENT_ROSTER: List[dict] = [
    {"id": "agent_pm", "name": "Alex (PM)", "role": "PM", "role_label": "Product Manager", "desk_id": "D01", "desk_pos": (2, 6), "seat_pos": (2, 5), "color": "#EAB308"},       # Gold
    {"id": "agent_arch", "name": "Elena (Arch)", "role": "ARCH", "role_label": "Systems Architect", "desk_id": "D02", "desk_pos": (6, 6), "seat_pos": (6, 5), "color": "#805AD5"},   # Purple
    {"id": "agent_fe_1", "name": "Sofia (FE-1)", "role": "DEV_FRONTEND", "role_label": "Frontend Engineer", "desk_id": "D03", "desk_pos": (10, 6), "seat_pos": (10, 5), "color": "#06B6D4"}, # Cyan
    {"id": "agent_fe_2", "name": "Maya (FE-2)", "role": "DEV_FRONTEND", "role_label": "UI/UX & Frontend Eng.", "desk_id": "D04", "desk_pos": (14, 6), "seat_pos": (14, 5), "color": "#06B6D4"}, # Cyan
    {"id": "agent_be_1", "name": "Marcus (BE-1)", "role": "DEV_BACKEND", "role_label": "Backend Engineer", "desk_id": "D05", "desk_pos": (18, 6), "seat_pos": (18, 5), "color": "#3B82F6"}, # Blue
    {"id": "agent_be_2", "name": "Radu (BE-2)", "role": "DEV_BACKEND", "role_label": "Backend Engineer", "desk_id": "D06", "desk_pos": (21, 6), "seat_pos": (21, 5), "color": "#3B82F6"}, # Blue
    {"id": "agent_data_1", "name": "Darius (Data)", "role": "DEV_DATA", "role_label": "Data Engineer", "desk_id": "D07", "desk_pos": (2, 9), "seat_pos": (2, 10), "color": "#6366F1"},     # Indigo
    {"id": "agent_qa_1", "name": "Liam (QA-1)", "role": "QA", "role_label": "QA Engineer", "desk_id": "D08", "desk_pos": (6, 9), "seat_pos": (6, 10), "color": "#22C55E"},             # Green
    {"id": "agent_qa_2", "name": "Nadia (QA-2)", "role": "QA", "role_label": "QA Engineer", "desk_id": "D10", "desk_pos": (14, 9), "seat_pos": (14, 10), "color": "#22C55E"},         # Green
    {"id": "agent_devops", "name": "Victor (Ops)", "role": "DEVOPS", "role_label": "DevOps Engineer", "desk_id": "D09", "desk_pos": (10, 9), "seat_pos": (10, 10), "color": "#F97316"},   # Orange
]


def get_queue_adjacent_tiles() -> set[Tuple[int, int]]:
    """Tiles immediately adjacent to shared zone access points (cost 1.5)."""
    adjacent: set[Tuple[int, int]] = set()
    for zone in SHARED_ZONES.values():
        ax, ay = zone["access_point"]
        for dx, dy in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
            tx, ty = ax + dx, ay + dy
            if 0 <= tx < GRID_COLS and 0 <= ty < GRID_ROWS:
                adjacent.add((tx, ty))
    return adjacent


def build_office_grid() -> List[List[int]]:
    grid = [[int(TileType.FLOOR) for _ in range(GRID_COLS)] for _ in range(GRID_ROWS)]

    for x in range(GRID_COLS):
        grid[0][x] = int(TileType.WALL)
        grid[GRID_ROWS - 1][x] = int(TileType.WALL)
    for y in range(GRID_ROWS):
        grid[y][0] = int(TileType.WALL)
        grid[y][GRID_COLS - 1] = int(TileType.WALL)

    for zone in SHARED_ZONES.values():
        b = zone["bounds"]
        for y in range(b["y1"], b["y2"] + 1):
            for x in range(b["x1"], b["x2"] + 1):
                grid[y][x] = int(TileType.SHARED_ZONE)

    for agent in AGENT_ROSTER:
        dx, dy = agent["desk_pos"]
        grid[dy][dx] = int(TileType.DESK)

    return grid


def build_cell_metadata(grid: List[List[int]]) -> List[List[dict]]:
    queue_tiles = get_queue_adjacent_tiles()
    zone_lookup: Dict[Tuple[int, int], str] = {}
    for z_id, zone in SHARED_ZONES.items():
        b = zone["bounds"]
        for y in range(b["y1"], b["y2"] + 1):
            for x in range(b["x1"], b["x2"] + 1):
                zone_lookup[(x, y)] = z_id

    meta: List[List[dict]] = []
    for y in range(GRID_ROWS):
        row: List[dict] = []
        for x in range(GRID_COLS):
            t = TileType(grid[y][x])
            walkable = t == TileType.FLOOR
            cost = 1.5 if (walkable and (x, y) in queue_tiles) else (1.0 if walkable else None)
            row.append({
                "x": x,
                "y": y,
                "tile_type": int(t),
                "tile_name": t.name,
                "walkable": walkable,
                "collision": not walkable,
                "zone_id": zone_lookup.get((x, y)),
                "base_cost": cost,
            })
        meta.append(row)
    return meta


def is_walkable(grid: List[List[int]], x: int, y: int) -> bool:
    if not (0 <= x < GRID_COLS and 0 <= y < GRID_ROWS):
        return False
    return grid[y][x] == int(TileType.FLOOR)


def get_world_manifest() -> dict:
    grid = build_office_grid()
    return {
        "cols": GRID_COLS,
        "rows": GRID_ROWS,
        "grid": grid,
        "metadata": build_cell_metadata(grid),
        "zones": list(SHARED_ZONES.values()),
        "agents": AGENT_ROSTER,
    }


def export_tilemap_json(output_path: str = "/app/data/tilemap.json") -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(get_world_manifest(), indent=2), encoding="utf-8")
    return path