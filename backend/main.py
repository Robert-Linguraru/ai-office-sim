import asyncio
import json
import random
import time
from typing import Dict, List
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sim.grid import AGENT_ROSTER, SHARED_ZONES, build_office_grid, get_world_manifest
from sim.pathfinding import find_path

app = FastAPI(title="2D Multi-Agent Office Simulation API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

GRID = build_office_grid()
ZONE_LIST = list(SHARED_ZONES.values())


class AgentRuntime:
    def __init__(self, spec: dict):
        self.id: str = spec["id"]
        self.name: str = spec["name"]
        self.role: str = spec["role"]
        self.desk_id: str = spec["desk_id"]
        self.seat_pos = tuple(spec["seat_pos"])
        self.x: float = float(self.seat_pos[0])
        self.y: float = float(self.seat_pos[1])
        self.color: str = spec["color"]
        self.status: str = "IDLE"
        self.path: List[tuple] = []
        self.cooldown_ticks: int = random.randint(20, 80)

    def step(self):
        # Sprint 1 demo patrol: walk to a random zone, work briefly, return to desk
        if not self.path:
            if self.cooldown_ticks > 0:
                self.cooldown_ticks -= 1
                self.status = "WORKING" if (int(round(self.x)), int(round(self.y))) == self.seat_pos else "IDLE"
                return
            cur = (int(round(self.x)), int(round(self.y)))
            if cur == self.seat_pos:
                zone = random.choice(ZONE_LIST)
                target = tuple(zone["access_point"])
            else:
                target = self.seat_pos
            self.path = find_path(GRID, cur, target)
            self.cooldown_ticks = random.randint(40, 100)
            return

        self.status = "WALKING"
        nx, ny = self.path[0]
        speed = 0.25  # 5 tiles/sec at 20 Hz
        dx, dy = nx - self.x, ny - self.y
        dist = (dx * dx + dy * dy) ** 0.5
        if dist <= speed:
            self.x, self.y = float(nx), float(ny)
            self.path.pop(0)
        else:
            self.x += (dx / dist) * speed
            self.y += (dy / dist) * speed

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "role": self.role,
            "desk_id": self.desk_id,
            "x": round(self.x, 3),
            "y": round(self.y, 3),
            "status": self.status,
            "color": self.color,
        }


AGENTS: Dict[str, AgentRuntime] = {a["id"]: AgentRuntime(a) for a in AGENT_ROSTER}


@app.get("/health")
async def health_check():
    return {"status": "ok", "tick_rate_hz": 20}


@app.get("/api/world")
async def world_manifest():
    return get_world_manifest()


@app.websocket("/ws/sim")
async def simulation_websocket(websocket: WebSocket):
    await websocket.accept()
    tick = 0
    try:
        while True:
            tick += 1
            for agent in AGENTS.values():
                agent.step()

            payload = {
                "event_type": "TICK_DELTA",
                "timestamp": time.time(),
                "tick_index": tick,
                "system_status": "RUNNING",
                "agents": [a.to_dict() for a in AGENTS.values()],
            }
            await websocket.send_text(json.dumps(payload))
            await asyncio.sleep(0.05)  # 20 Hz
    except WebSocketDisconnect:
        pass