from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from sim.grid import AGENT_ROSTER, SHARED_ZONES, is_walkable

Coord = Tuple[int, int]


@dataclass(frozen=True)
class ZoneAssignment:
    zone_id: str
    position: Coord
    state: str
    queue_position: Optional[int]
    wait_ticks: int


@dataclass
class _QueueEntry:
    agent_id: str
    wait_ticks: int = 0


class ZoneQueueManager:
    """Lease distinct station pads and FIFO queue pads around each shared zone."""

    def __init__(self, grid: List[List[int]]) -> None:
        self._zones = SHARED_ZONES
        self._station_tiles: Dict[str, List[Coord]] = {}
        self._queue_tiles: Dict[str, List[Coord]] = {}
        self._occupants: Dict[str, Dict[str, Coord]] = {zone_id: {} for zone_id in SHARED_ZONES}
        self._waiting: Dict[str, List[_QueueEntry]] = {zone_id: [] for zone_id in SHARED_ZONES}
        self._agent_zones: Dict[str, str] = {}
        self._total_wait_ticks: Dict[str, int] = {}
        self._zone_wait_ticks: Dict[str, int] = {zone_id: 0 for zone_id in SHARED_ZONES}
        self._queue_visits: Dict[str, int] = {zone_id: 0 for zone_id in SHARED_ZONES}

        reserved_seats = {tuple(agent["seat_pos"]) for agent in AGENT_ROSTER}
        for zone_id, zone in SHARED_ZONES.items():
            access = tuple(zone["access_point"])
            candidates = [
                (x, y)
                for y, row in enumerate(grid)
                for x, _ in enumerate(row)
                if is_walkable(grid, x, y) and (x, y) not in reserved_seats
            ]
            candidates.sort(key=lambda pos: (abs(pos[0] - access[0]) + abs(pos[1] - access[1]), pos[1], pos[0]))
            capacity = int(zone["capacity"])
            self._station_tiles[zone_id] = candidates[:capacity]
            self._queue_tiles[zone_id] = candidates[capacity:]

    def request(self, zone_id: str, agent_id: str) -> None:
        if zone_id not in self._zones:
            raise ValueError(f"Unknown shared zone: {zone_id}")
        current_zone = self._agent_zones.get(agent_id)
        if current_zone == zone_id:
            return
        if current_zone is not None:
            raise ValueError(f"Agent {agent_id} already has a reservation in {current_zone}")
        capacity = int(self._zones[zone_id]["capacity"])
        if len(self._occupants[zone_id]) < capacity:
            occupied_tiles = set(self._occupants[zone_id].values())
            station = next(
                (tile for tile in self._station_tiles[zone_id] if tile not in occupied_tiles),
                None,
            )
            if station is not None:
                self._agent_zones[agent_id] = zone_id
                self._occupants[zone_id][agent_id] = station
                self._total_wait_ticks.setdefault(agent_id, 0)
                return
        if len(self._waiting[zone_id]) >= len(self._queue_tiles[zone_id]):
            raise RuntimeError(f"No physical queue tile available for {agent_id} at {zone_id}")
        self._agent_zones[agent_id] = zone_id
        self._total_wait_ticks.setdefault(agent_id, 0)
        self._waiting[zone_id].append(_QueueEntry(agent_id))
        self._queue_visits[zone_id] += 1

    def release(self, agent_id: str) -> None:
        zone_id = self._agent_zones.pop(agent_id, None)
        if zone_id is None:
            return
        self._occupants[zone_id].pop(agent_id, None)
        self._waiting[zone_id] = [entry for entry in self._waiting[zone_id] if entry.agent_id != agent_id]

    def advance_tick(self) -> None:
        for zone_id, queue in self._waiting.items():
            for entry in queue:
                entry.wait_ticks += 1
                self._total_wait_ticks[entry.agent_id] = self._total_wait_ticks.get(entry.agent_id, 0) + 1
                self._zone_wait_ticks[zone_id] += 1

            capacity = int(self._zones[zone_id]["capacity"])
            while queue and len(self._occupants[zone_id]) < capacity:
                occupied_tiles = set(self._occupants[zone_id].values())
                station = next(
                    (tile for tile in self._station_tiles[zone_id] if tile not in occupied_tiles),
                    None,
                )
                if station is None:
                    break
                entry = queue.pop(0)
                self._occupants[zone_id][entry.agent_id] = station

    def assignment(self, agent_id: str) -> Optional[ZoneAssignment]:
        zone_id = self._agent_zones.get(agent_id)
        if zone_id is None:
            return None

        station = self._occupants[zone_id].get(agent_id)
        if station is not None:
            return ZoneAssignment(
                zone_id=zone_id,
                position=station,
                state="OCCUPIED",
                queue_position=None,
                wait_ticks=self._total_wait_ticks.get(agent_id, 0),
            )

        queue = self._waiting[zone_id]
        index = next(i for i, entry in enumerate(queue) if entry.agent_id == agent_id)
        entry = queue[index]
        return ZoneAssignment(
            zone_id=zone_id,
            position=self._queue_tiles[zone_id][index],
            state="QUEUED",
            queue_position=index + 1,
            wait_ticks=entry.wait_ticks,
        )

    def is_occupying(self, agent_id: str) -> bool:
        zone_id = self._agent_zones.get(agent_id)
        return zone_id is not None and agent_id in self._occupants[zone_id]

    def wait_ticks(self, agent_id: str) -> int:
        return self._total_wait_ticks.get(agent_id, 0)

    def telemetry_metrics(self) -> Dict[str, dict]:
        return {
            zone_id: {
                "total_wait_ticks": self._zone_wait_ticks[zone_id],
                "queue_visits": self._queue_visits[zone_id],
            }
            for zone_id in self._zones
        }

    def snapshot(self) -> List[dict]:
        result: List[dict] = []
        for zone_id, zone in self._zones.items():
            occupants = [
                {"agent_id": agent_id, "position": list(position)}
                for agent_id, position in self._occupants[zone_id].items()
            ]
            queue = [
                {
                    "agent_id": entry.agent_id,
                    "position": list(self._queue_tiles[zone_id][index]),
                    "queue_position": index + 1,
                    "wait_ticks": entry.wait_ticks,
                }
                for index, entry in enumerate(self._waiting[zone_id])
            ]
            result.append({
                "id": zone_id,
                "name": zone["name"],
                "capacity": int(zone["capacity"]),
                "occupied": len(occupants),
                "occupants": occupants,
                "queue_count": len(queue),
                "queue": queue,
            })
        return result
