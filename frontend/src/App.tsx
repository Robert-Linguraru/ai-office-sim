import { useEffect, useState } from "react";
import { OfficeCanvas } from "./components/OfficeCanvas";
import type { AgentState, WorldManifest } from "./types/sim";

const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";
const WS_URL = import.meta.env.VITE_WS_URL || "ws://localhost:8000/ws/sim";

export default function App() {
  const [world, setWorld] = useState<WorldManifest | null>(null);
  const [agents, setAgents] = useState<AgentState[]>([]);
  const [tick, setTick] = useState<number>(0);
  const [wsStatus, setWsStatus] = useState<"connecting" | "connected" | "disconnected">("connecting");

  useEffect(() => {
    let active = true;
    const loadWorld = () => {
      fetch(`${API_URL}/api/world`)
        .then((res) => res.json())
        .then((data: WorldManifest) => {
          if (active) setWorld(data);
        })
        .catch(() => {
          if (active) setTimeout(loadWorld, 1500);
        });
    };
    loadWorld();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let closedByCleanup = false;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let ws: WebSocket | null = null;

    const connect = () => {
      if (closedByCleanup) return;
      setWsStatus("connecting");
      const socket = new WebSocket(WS_URL);
      ws = socket;

      socket.onopen = () => {
        if (!closedByCleanup) setWsStatus("connected");
      };

      socket.onmessage = (event) => {
        const msg = JSON.parse(event.data);
        if (msg.event_type === "TICK_DELTA") {
          setTick(msg.tick_index);
          setAgents(msg.agents);
        }
      };

      socket.onclose = () => {
        if (!closedByCleanup) {
          setWsStatus("disconnected");
          reconnectTimer = setTimeout(connect, 1500);
        }
      };
    };

    connect();

    return () => {
      closedByCleanup = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
        ws.close();
      }
    };
  }, []);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col items-center justify-center p-6 gap-4">
      <div className="w-full max-w-[1056px] flex items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold tracking-tight">2D Multi-Agent Office Simulation</h1>
          <p className="text-xs text-slate-400">24×16 Spatial Grid • 10 Assigned Desks • 20 Hz Tick / 60 FPS Render</p>
        </div>
        <div className="flex items-center gap-3 shrink-0">
          <span className="inline-flex items-center gap-2 text-xs font-mono bg-slate-900 px-3 py-1.5 rounded-md border border-slate-700">
            <span
              className={`h-2 w-2 rounded-full ${
                wsStatus === "connected"
                  ? "bg-emerald-400"
                  : wsStatus === "connecting"
                  ? "bg-amber-400"
                  : "bg-rose-400"
              }`}
            />
            WS: {wsStatus}
          </span>
          <span className="text-xs font-mono bg-slate-800 px-3 py-1.5 rounded-md border border-slate-700">
            Tick: {tick}
          </span>
        </div>
      </div>

      {world ? (
        <OfficeCanvas world={world} agents={agents} />
      ) : (
        <div className="text-sm text-slate-400">Loading office floorplan...</div>
      )}
    </div>
  );
}