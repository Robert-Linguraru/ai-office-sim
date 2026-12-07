import { useEffect, useRef, useState } from "react";
import { OfficeCanvas } from "./components/OfficeCanvas";
import type {
  AgentState,
  OrchestrationMode,
  SpeechBubble,
  SimulationSnapshot,
  TaskNode,
  WorldManifest,
  ZoneQueueState,
} from "./types/sim";

const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";
const WS_URL = import.meta.env.VITE_WS_URL || "ws://localhost:8000/ws/sim";

export default function App() {
  const [world, setWorld] = useState<WorldManifest | null>(null);
  const [agents, setAgents] = useState<AgentState[]>([]);
  const [tasks, setTasks] = useState<TaskNode[]>([]);
  const [bubbles, setBubbles] = useState<SpeechBubble[]>([]);
  const [zones, setZones] = useState<ZoneQueueState[]>([]);
  const [systemEvents, setSystemEvents] = useState<string[]>([]);
  const [tick, setTick] = useState<number>(0);
  const [simStatus, setSimStatus] = useState<string>("IDLE");
  const [speed, setSpeed] = useState<number>(1);
  const [orchestrationMode, setOrchestrationMode] = useState<OrchestrationMode>("CENTRALIZED");
  const [chaosAgentId, setChaosAgentId] = useState<string>("agent_fe_1");
  const [goalInput, setGoalInput] = useState<string>("Build Real-Time E-Commerce Checkout & Fraud Monitor");
  const [selectedAgentId, setSelectedAgentId] = useState<string>("agent_pm");
  const [wsStatus, setWsStatus] = useState<"connecting" | "connected" | "disconnected">("connecting");

  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    fetch(`${API_URL}/api/world`)
      .then((res) => res.json())
      .then((data: WorldManifest) => setWorld(data));
  }, []);

  useEffect(() => {
    let closed = false;
    const connect = () => {
      if (closed) return;
      const socket = new WebSocket(WS_URL);
      wsRef.current = socket;
      socket.onopen = () => !closed && setWsStatus("connected");
      socket.onmessage = (event) => {
        const msg = JSON.parse(event.data) as SimulationSnapshot;
        if (msg.event_type === "TICK_DELTA") {
          setTick(msg.tick_index);
          setSimStatus(msg.system_status);
          setSpeed(msg.speed_multiplier || 1);
          setOrchestrationMode(msg.orchestration_mode || "CENTRALIZED");
          setAgents(msg.agents || []);
          setTasks(msg.tasks || []);
          setBubbles(msg.active_bubbles || []);
          setZones(msg.zones || []);
          setSystemEvents(msg.system_events || []);
        }
      };
      socket.onclose = () => {
        if (!closed) {
          setWsStatus("disconnected");
          setTimeout(connect, 1500);
        }
      };
    };
    connect();
    return () => {
      closed = true;
      wsRef.current?.close();
    };
  }, []);

  const sendCmd = (command: string, payload: Record<string, unknown> = {}) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ command, payload }));
    }
  };

  const selectedAgent = agents.find((a) => a.id === selectedAgentId) || agents[0];
  const chaosAgent = agents.find((a) => a.id === chaosAgentId);

  return (
    <div className="w-full h-screen overflow-hidden bg-slate-950 text-slate-100 p-3 flex flex-col gap-2.5 box-border">
      <header className="w-full flex items-center justify-between gap-3 border-b border-slate-800 pb-2 shrink-0">
        <div className="min-w-0">
          <h1 className="text-base font-bold tracking-tight truncate">2D Multi-Agent Office Simulation</h1>
          <p className="text-[11px] text-slate-400 truncate">
            Decoupled Dual-Loop Engine • Task DAG Orchestration • 20 Hz / 60 FPS
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <span className="inline-flex items-center gap-1.5 text-xs font-mono bg-slate-900 px-2.5 py-1 rounded-md border border-slate-700">
            <span className={`h-2 w-2 rounded-full ${wsStatus === "connected" ? "bg-emerald-400" : "bg-amber-400"}`} />
            WS: {wsStatus}
          </span>
          <span className="text-xs font-mono bg-slate-900 px-2.5 py-1 rounded-md border border-slate-700">
            State: {simStatus}
          </span>
          <span className="text-xs font-mono bg-slate-900 px-2.5 py-1 rounded-md border border-slate-700">
            Mode: {orchestrationMode === "CENTRALIZED" ? "Hierarchical" : "Peer Auction"}
          </span>
          <span className="text-xs font-mono bg-slate-800 px-2.5 py-1 rounded-md border border-slate-700">
            Tick: {tick}
          </span>
        </div>
      </header>

      <main className="w-full flex-1 min-h-0 grid grid-cols-[minmax(0,3fr)_minmax(0,1fr)] gap-3 overflow-hidden">
        {/* Left: 3/4 Office Canvas */}
        <section className="w-full h-full min-w-0 min-h-0 overflow-hidden">
          {world ? (
            <OfficeCanvas
              world={world}
              agents={agents}
              bubbles={bubbles}
              onSelectAgent={(id: string) => setSelectedAgentId(id)}
            />
          ) : (
            <div className="w-full h-full flex items-center justify-center rounded-xl border border-slate-800 bg-slate-900 text-sm text-slate-400">
              Loading office floorplan...
            </div>
          )}
        </section>

        {/* Right: 1/4 Control HUD, Task DAG Kanban & Agent Inspector */}
        <aside className="w-full h-full min-w-0 min-h-0 flex flex-col gap-2.5 overflow-y-auto overflow-x-hidden">
          <div className="bg-slate-900 border border-slate-800 rounded-xl p-3 flex flex-col gap-2 shrink-0">
            <h2 className="text-[11px] font-bold uppercase tracking-wider text-slate-400">Project Control</h2>
            <input
              type="text"
              value={goalInput}
              onChange={(e) => setGoalInput(e.target.value)}
              placeholder="Enter high-level software goal..."
              className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-sky-500"
            />
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={() => sendCmd("INJECT_GOAL", { prompt: goalInput })}
                className="px-2.5 py-1 rounded-lg bg-sky-600 hover:bg-sky-500 text-xs font-semibold text-white cursor-pointer"
              >
                Run Goal
              </button>
              <button
                type="button"
                onClick={() => sendCmd("SET_STATUS", { status: simStatus === "PAUSED" ? "RUNNING" : "PAUSED" })}
                className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-semibold cursor-pointer"
              >
                {simStatus === "PAUSED" ? "Resume" : "Pause"}
              </button>
              <button
                type="button"
                onClick={() => sendCmd("RESET")}
                className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-rose-300 cursor-pointer"
              >
                Reset
              </button>
              <select
                aria-label="Orchestration mode"
                value={orchestrationMode}
                onChange={(e) => sendCmd("SET_MODE", { mode: e.target.value })}
                className="bg-slate-950 border border-slate-700 rounded px-2 py-1 text-xs"
              >
                <option value="CENTRALIZED">Hierarchical PM</option>
                <option value="PEER_AUCTION">Peer Auction</option>
              </select>
              <div className="ml-auto flex items-center gap-1">
                {[1, 2, 4].map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => sendCmd("SET_SPEED", { speed: s })}
                    className={`px-2 py-0.5 rounded text-xs font-mono cursor-pointer ${
                      speed === s ? "bg-emerald-600 text-white" : "bg-slate-800 text-slate-300"
                    }`}
                  >
                    {s}x
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="bg-slate-900 border border-rose-900/60 rounded-xl p-3 flex flex-col gap-2 shrink-0">
            <h2 className="text-[11px] font-bold uppercase tracking-wider text-rose-300">Chaos Injector</h2>
            <label className="flex items-center justify-between gap-2 text-[11px] text-slate-400">
              <span>Target agent</span>
              <select
                aria-label="Chaos target agent"
                value={chaosAgentId}
                onChange={(e) => setChaosAgentId(e.target.value)}
                className="min-w-0 bg-slate-950 border border-slate-700 rounded px-2 py-1 text-xs text-slate-200"
              >
                {agents.map((agent) => (
                  <option key={agent.id} value={agent.id}>
                    {agent.name}{agent.is_offline ? " (OFFLINE)" : ""}
                  </option>
                ))}
              </select>
            </label>
            <div className="grid grid-cols-1 gap-1.5">
              <button
                type="button"
                onClick={() => sendCmd("INJECT_URGENT_HOTFIX")}
                className="px-2.5 py-1.5 rounded-lg bg-rose-700 hover:bg-rose-600 text-xs font-semibold text-white cursor-pointer"
              >
                Inject Urgent Hotfix
              </button>
              <button
                type="button"
                disabled={!chaosAgent}
                onClick={() => chaosAgent && sendCmd("SET_AGENT_OFFLINE", {
                  agent_id: chaosAgent.id,
                  offline: !chaosAgent.is_offline,
                })}
                className="px-2.5 py-1.5 rounded-lg bg-amber-700 hover:bg-amber-600 text-xs font-semibold text-white cursor-pointer disabled:opacity-50"
              >
                {chaosAgent?.is_offline ? "Return Agent Online" : "Agent Out Sick"}
              </button>
              <button
                type="button"
                onClick={() => sendCmd("FORCE_QA_REJECTION")}
                className="px-2.5 py-1.5 rounded-lg bg-orange-700 hover:bg-orange-600 text-xs font-semibold text-white cursor-pointer"
              >
                Force QA Rejection
              </button>
            </div>
            <div className="border-t border-slate-800 pt-2">
              <h3 className="text-[10px] font-bold uppercase tracking-wider text-slate-400 mb-1">System Event Log</h3>
              <div className="max-h-24 overflow-y-auto space-y-1 text-[10px] font-mono text-slate-300">
                {systemEvents.length === 0 ? (
                  <p className="text-slate-500">No chaos or recovery events yet.</p>
                ) : (
                  systemEvents.slice(-6).reverse().map((event, index) => <div key={`${event}-${index}`}>{event}</div>)
                )}
              </div>
            </div>
          </div>

          <div className="bg-slate-900 border border-slate-800 rounded-xl p-3 flex flex-col gap-2 min-h-[160px] max-h-[260px] overflow-y-auto shrink-0">
            <h2 className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
              Task DAG ({tasks.filter((t) => t.status === "DONE").length}/{tasks.length} Done)
            </h2>
            {tasks.length === 0 ? (
              <p className="text-xs text-slate-500">Click "Run Goal" to decompose a project into a task DAG.</p>
            ) : (
              <div className="flex flex-col gap-1.5">
                {tasks.map((t) => (
                  <div
                    key={t.id}
                    className="bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs flex items-center justify-between gap-2"
                  >
                    <div className="min-w-0">
                      <div className="font-semibold truncate">
                        {t.priority != null && t.priority > 0 && (
                          <span className="text-rose-400 font-mono mr-1.5">URGENT</span>
                        )}
                        <span className="text-sky-400 font-mono mr-1.5">{t.id}</span>
                        {t.title}
                      </div>
                      <div className="text-[11px] text-slate-400 truncate" title={t.assignment_reason || undefined}>
                        Role: {t.required_role}
                        {t.assigned_agent_id ? ` • ${t.assigned_agent_id}` : ""}
                        {t.bid_score != null ? ` • Bid ${t.bid_score.toFixed(1)}` : ""}
                        {t.depends_on.length > 0 ? ` • Deps: ${t.depends_on.join(", ")}` : ""}
                      </div>
                    </div>
                    <span
                      className={`shrink-0 px-2 py-0.5 rounded font-mono text-[10px] font-bold ${
                        t.status === "DONE"
                          ? "bg-emerald-950 text-emerald-400 border border-emerald-800"
                          : t.status === "IN_PROGRESS" || t.status === "IN_REVIEW" || t.status === "RELEASING"
                          ? "bg-sky-950 text-sky-300 border border-sky-800"
                          : "bg-slate-800 text-slate-300"
                      }`}
                    >
                      {t.status}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="bg-slate-900 border border-slate-800 rounded-xl p-3 shrink-0">
            <h2 className="text-[11px] font-bold uppercase tracking-wider text-slate-400 mb-2">Shared Zones</h2>
            <div className="flex flex-col gap-1.5">
              {zones.map((zone) => (
                <div key={zone.id} className="flex items-start justify-between gap-2 text-[11px]">
                  <span className="min-w-0 truncate text-slate-300">{zone.name}</span>
                  <span className="shrink-0 font-mono text-slate-400">
                    {zone.occupied}/{zone.capacity} · {zone.queue_count} waiting
                    {zone.queue.length > 0 && ` · ${zone.queue[0].wait_ticks}t`}
                  </span>
                </div>
              ))}
            </div>
          </div>

          {selectedAgent && (
            <div className="bg-slate-900 border border-slate-800 rounded-xl p-3 flex flex-col gap-2 flex-1 min-h-[150px]">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-[11px] font-bold uppercase tracking-wider text-slate-400">Agent Inspector</h2>
                <select
                  value={selectedAgent.id}
                  onChange={(e) => setSelectedAgentId(e.target.value)}
                  className="bg-slate-950 border border-slate-700 rounded px-2 py-1 text-xs min-w-0"
                >
                  {agents.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.desk_id} — {a.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="text-xs space-y-0.5">
                <div className="truncate">
                  <span className="text-slate-400">Role:</span> {selectedAgent.role_label || selectedAgent.role}
                </div>
                <div>
                  <span className="text-slate-400">Status:</span>{" "}
                  <span className="font-mono text-emerald-400">{selectedAgent.status}</span>
                </div>
                <div className="truncate">
                  <span className="text-slate-400">Active Task:</span>{" "}
                  {selectedAgent.current_task || "None (Awaiting assignment)"}
                </div>
              </div>
              <div className="mt-1 bg-slate-950 border border-slate-800 rounded-lg p-2 flex-1 overflow-y-auto text-[11px] font-mono text-slate-300 space-y-1">
                {(selectedAgent.history || []).length === 0 ? (
                  <div className="text-slate-500">No events logged yet.</div>
                ) : (
                  selectedAgent.history!.map((line, i) => <div key={i}>{line}</div>)
                )}
              </div>
            </div>
          )}
        </aside>
      </main>
    </div>
  );
}