from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sim.grid import SHARED_ZONES, build_office_grid, is_walkable
from sim.queues import ZoneQueueManager


def test_zone_queue_enforces_capacity_and_advances_fifo_waiters():
    manager = ZoneQueueManager(build_office_grid())
    capacity = SHARED_ZONES["qa_bench"]["capacity"]
    agents = [f"agent_{index}" for index in range(capacity + 2)]

    for agent_id in agents:
        manager.request("qa_bench", agent_id)
    manager.advance_tick()

    state = next(zone for zone in manager.snapshot() if zone["id"] == "qa_bench")
    assert state["occupied"] == capacity
    assert state["queue_count"] == 2
    assert [entry["agent_id"] for entry in state["queue"]] == agents[capacity:]

    positions = [tuple(entry["position"]) for entry in state["occupants"] + state["queue"]]
    assert len(positions) == len(set(positions))
    assert all(is_walkable(build_office_grid(), x, y) for x, y in positions)
    assert all(entry["wait_ticks"] == 1 for entry in state["queue"])

    manager.release(agents[0])
    manager.advance_tick()

    assert manager.is_occupying(agents[capacity])
    assert manager.assignment(agents[capacity]).wait_ticks == 2
    assert manager.assignment(agents[capacity + 1]).queue_position == 1


def test_zone_manager_reports_all_shared_zone_capacities():
    manager = ZoneQueueManager(build_office_grid())

    assert {zone["id"]: zone["capacity"] for zone in manager.snapshot()} == {
        "planning_room": 4,
        "qa_bench": 2,
        "coffee_lounge": 4,
        "release_terminal": 1,
    }
