import asyncio
import json
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sim.engine import SimulationEngine
from sim.grid import export_tilemap_json, get_world_manifest

app = FastAPI(title="2D Multi-Agent Office Simulation API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

ENGINE = SimulationEngine()


@app.on_event("startup")
async def on_startup():
    try:
        export_tilemap_json("/app/data/tilemap.json")
    except OSError:
        pass


@app.get("/health")
async def health_check():
    return {
        "status": "ok",
        "tick_rate_hz": 20,
        "system_status": ENGINE.system_status,
        "speed_multiplier": ENGINE.speed_multiplier,
    }


@app.get("/api/world")
async def world_manifest():
    return get_world_manifest()


@app.websocket("/ws/sim")
async def simulation_websocket(websocket: WebSocket):
    await websocket.accept()

    async def receiver():
        try:
            while True:
                raw = await websocket.receive_text()
                msg = json.loads(raw)
                cmd = msg.get("command")
                payload = msg.get("payload") or {}

                if cmd == "INJECT_GOAL":
                    prompt = str(payload.get("prompt", "")).strip()
                    await ENGINE.inject_goal(prompt)
                elif cmd == "SET_STATUS":
                    status = payload.get("status")
                    if status in ("RUNNING", "PAUSED"):
                        ENGINE.system_status = status
                elif cmd == "SET_SPEED":
                    speed = int(payload.get("speed", 1))
                    if speed in (1, 2, 4):
                        ENGINE.speed_multiplier = speed
                elif cmd == "RESET":
                    ENGINE.reset()
        except (WebSocketDisconnect, json.JSONDecodeError):
            pass

    recv_task = asyncio.create_task(receiver())
    try:
        while True:
            ENGINE.step()
            await websocket.send_text(json.dumps(ENGINE.snapshot()))
            await asyncio.sleep(0.05)  # 20 Hz tick rate
    except WebSocketDisconnect:
        pass
    finally:
        recv_task.cancel()
        try:
            await recv_task
        except asyncio.CancelledError:
            pass