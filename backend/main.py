import asyncio
import json
import logging
from typing import Optional
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sim.engine import SimulationEngine
from sim.grid import export_tilemap_json, get_world_manifest
from orchestrator.mock_llm import get_preset_scenario, list_preset_scenarios
from replay.engine import ReplayEngine

app = FastAPI(title="2D Multi-Agent Office Simulation API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

ENGINE = SimulationEngine()
REPLAY_ENGINE = ReplayEngine()
ENGINE.replay_engine = REPLAY_ENGINE
logger = logging.getLogger(__name__)
GOLDEN_REPLAY_TASK: Optional[asyncio.Task[None]] = None


async def _prepare_golden_replays():
    try:
        await REPLAY_ENGINE.ensure_golden_replays(list_preset_scenarios())
    except Exception:
        logger.exception("Could not prepare golden benchmark replays")


@app.on_event("startup")
async def on_startup():
    global GOLDEN_REPLAY_TASK
    try:
        export_tilemap_json("/app/data/tilemap.json")
    except OSError:
        pass
    GOLDEN_REPLAY_TASK = asyncio.create_task(_prepare_golden_replays())


@app.get("/health")
async def health_check():
    return {
        "status": "ok",
        "tick_rate_hz": 20,
        "system_status": ENGINE.system_status,
        "speed_multiplier": ENGINE.speed_multiplier,
        "orchestration_mode": ENGINE.orchestration_mode.value,
    }


@app.get("/api/world")
async def world_manifest():
    return get_world_manifest()


@app.get("/api/telemetry")
async def telemetry_snapshot():
    return ENGINE.telemetry.snapshot()


@app.get("/api/presets")
async def preset_scenarios():
    return list_preset_scenarios()


@app.get("/api/replays")
async def list_replays():
    return REPLAY_ENGINE.list_replays()


@app.get("/api/replays/{replay_id}")
async def load_replay(replay_id: str):
    try:
        return REPLAY_ENGINE.load_replay(replay_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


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
                elif cmd == "RUN_PRESET":
                    preset_id = payload.get("preset_id")
                    preset = get_preset_scenario(preset_id) if isinstance(preset_id, str) else None
                    if preset is not None:
                        await ENGINE.inject_goal(preset["prompt"], preset_id=preset["id"])
                elif cmd == "SET_STATUS":
                    status = payload.get("status")
                    if status in ("RUNNING", "PAUSED"):
                        ENGINE.system_status = status
                elif cmd == "SET_SPEED":
                    speed = int(payload.get("speed", 1))
                    if speed in (1, 2, 4):
                        ENGINE.speed_multiplier = speed
                elif cmd == "SET_MODE":
                    mode = payload.get("mode")
                    if mode in ("CENTRALIZED", "PEER_AUCTION"):
                        ENGINE.set_orchestration_mode(mode)
                elif cmd == "INJECT_URGENT_HOTFIX":
                    ENGINE.inject_urgent_hotfix()
                elif cmd == "SET_AGENT_OFFLINE":
                    agent_id = payload.get("agent_id")
                    offline = payload.get("offline")
                    if isinstance(agent_id, str) and isinstance(offline, bool):
                        ENGINE.set_agent_offline(agent_id, offline)
                elif cmd == "FORCE_QA_REJECTION":
                    ENGINE.force_qa_rejection()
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