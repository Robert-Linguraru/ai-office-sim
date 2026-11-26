import asyncio
import json
import time
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="2D Multi-Agent Office Simulation API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health_check():
    return {"status": "ok", "tick_rate_hz": 20}


@app.websocket("/ws/sim")
async def simulation_websocket(websocket: WebSocket):
    await websocket.accept()
    tick = 0
    try:
        while True:
            tick += 1
            payload = {
                "event_type": "TICK_DELTA",
                "timestamp": time.time(),
                "tick_index": tick,
                "system_status": "RUNNING",
                "agents": [],
            }
            await websocket.send_text(json.dumps(payload))
            await asyncio.sleep(0.05)  # 20 Hz tick rate
    except WebSocketDisconnect:
        pass