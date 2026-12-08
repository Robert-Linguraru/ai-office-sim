import { useCallback, useEffect, useRef, useState } from "react";
import { OfficeCanvas } from "./components/OfficeCanvas";
import { SoundEffects } from "./engine/SoundEffects";
import type {
  AgentState,
  LLMUsageMetric,
  OrchestrationMode,
  PresetScenario,
  ReplayDocument,
  ReplayIndexItem,
  SpeechBubble,
  SimulationSnapshot,
  TaskNode,
  TelemetryRunSummary,
  TelemetrySnapshot,
  WorldManifest,
  ZoneQueueState,
} from "./types/sim";

const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";
const WS_URL = import.meta.env.VITE_WS_URL || "ws://localhost:8000/ws/sim";

const PRESET_SCENARIOS: PresetScenario[] = [
  {
    id: "launch-ecommerce-checkout",
    label: "E-Commerce Checkout",
    prompt: "Launch E-Commerce Checkout System",
    description: "Standard 8-task balanced workflow.",
  },
  {
    id: "patch-zero-day-auth",
    label: "Zero-Day Auth Patch",
    prompt: "Patch Critical Zero-Day Auth Vulnerability",
    description: "High-urgency Backend and DevOps focused.",
  },
  {
    id: "ship-analytics-dashboard",
    label: "Analytics Dashboard",
    prompt: "Ship Real-Time Data Analytics Dashboard",
    description: "Data Engineering and Frontend heavy.",
  },
];

function getComparisonRuns(runs: TelemetryRunSummary[]) {
  const byPrompt = new Map<string, Partial<Record<OrchestrationMode, TelemetryRunSummary>>>();
  const latestByMode: Partial<Record<OrchestrationMode, TelemetryRunSummary>> = {};
  for (const run of runs) {
    latestByMode[run.orchestration_mode] = run;
    const pair = byPrompt.get(run.goal_prompt) || {};
    pair[run.orchestration_mode] = run;
    byPrompt.set(run.goal_prompt, pair);
  }

  const matched = [...byPrompt.entries()]
    .filter(([, pair]) => pair.CENTRALIZED && pair.PEER_AUCTION)
    .sort((left, right) => {
      const leftDate = Math.max(
        Date.parse(left[1].CENTRALIZED!.finished_at || ""),
        Date.parse(left[1].PEER_AUCTION!.finished_at || ""),
      );
      const rightDate = Math.max(
        Date.parse(right[1].CENTRALIZED!.finished_at || ""),
        Date.parse(right[1].PEER_AUCTION!.finished_at || ""),
      );
      return rightDate - leftDate;
    })[0];

  return matched
    ? {
        centralized: matched[1].CENTRALIZED,
        peerAuction: matched[1].PEER_AUCTION,
        samePrompt: true,
      }
    : {
        centralized: latestByMode.CENTRALIZED,
        peerAuction: latestByMode.PEER_AUCTION,
        samePrompt: false,
      };
}

function MetricRunCard({
  title,
  run,
}: {
  title: string;
  run?: TelemetryRunSummary;
}) {
  if (!run) {
    return (
      <section className="rounded-xl border border-slate-800 bg-slate-950 p-4">
        <h3 className="text-sm font-bold text-slate-200">{title}</h3>
        <p className="mt-3 text-xs text-slate-500">No completed run for this mode yet.</p>
      </section>
    );
  }

  const usage: LLMUsageMetric = run.llm_usage;
  return (
    <section className="rounded-xl border border-slate-800 bg-slate-950 p-4">
      <h3 className="text-sm font-bold text-slate-200">{title}</h3>
      <p className="mt-1 min-h-8 text-[11px] text-slate-400" title={run.goal_prompt}>
        {run.goal_prompt}
      </p>
      <dl className="mt-3 grid grid-cols-2 gap-3 text-xs">
        <div>
          <dt className="text-slate-500">Makespan</dt>
          <dd className="font-mono text-slate-100">{run.total_ticks} ticks · {run.simulated_seconds.toFixed(1)} sim s</dd>
        </div>
        <div>
          <dt className="text-slate-500">Speed-adjusted duration</dt>
          <dd className="font-mono text-slate-100">{run.duration_seconds.toFixed(2)} s</dd>
        </div>
        <div>
          <dt className="text-slate-500">Wall duration</dt>
          <dd className="font-mono text-slate-100">{run.wall_duration_seconds.toFixed(2)} s</dd>
        </div>
        <div>
          <dt className="text-slate-500">Agent utilization</dt>
          <dd className="font-mono text-slate-100">{run.overall_utilization_percent.toFixed(1)}%</dd>
        </div>
        <div>
          <dt className="text-slate-500">Average queue wait</dt>
          <dd className="font-mono text-slate-100">{run.average_queue_wait_ticks.toFixed(1)} ticks</dd>
        </div>
        <div>
          <dt className="text-slate-500">Hops / reassignments</dt>
          <dd className="font-mono text-slate-100">{run.delegation_hops} / {run.context_reassignments}</dd>
        </div>
        <div>
          <dt className="text-slate-500">LLM tokens</dt>
          <dd className="font-mono text-slate-100">
            {usage.total_tokens.toLocaleString()}{usage.tokens_estimated ? " (est.)" : ""}
          </dd>
        </div>
        <div>
          <dt className="text-slate-500">LLM latency</dt>
          <dd className="font-mono text-slate-100">
            {usage.latency_seconds.toFixed(2)} s{usage.latency_estimated ? " (est.)" : ""}
          </dd>
        </div>
        <div>
          <dt className="text-slate-500">LLM cost</dt>
          <dd className="font-mono text-slate-100">
            ${usage.cost_usd.toFixed(4)}{usage.cost_estimated ? " (est.)" : ""}
          </dd>
        </div>
      </dl>
    </section>
  );
}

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
  const [telemetry, setTelemetry] = useState<TelemetrySnapshot | null>(null);
  const [telemetryError, setTelemetryError] = useState<string | null>(null);
  const [metricsOpen, setMetricsOpen] = useState(false);
  const [replayCatalog, setReplayCatalog] = useState<ReplayIndexItem[]>([]);
  const [selectedReplayId, setSelectedReplayId] = useState("");
  const [activeReplay, setActiveReplay] = useState<ReplayDocument | null>(null);
  const [replayFrameIndex, setReplayFrameIndex] = useState(0);
  const [replayPlaying, setReplayPlaying] = useState(false);
  const [replaySpeed, setReplaySpeed] = useState<1 | 2 | 4>(1);
  const [replayError, setReplayError] = useState<string | null>(null);
  const [presetError, setPresetError] = useState<string | null>(null);
  const [soundEnabled, setSoundEnabled] = useState(false);
  const [goalInput, setGoalInput] = useState<string>("Build Real-Time E-Commerce Checkout & Fraud Monitor");
  const [selectedAgentId, setSelectedAgentId] = useState<string>("agent_pm");
  const [wsStatus, setWsStatus] = useState<"connecting" | "connected" | "disconnected">("connecting");

  const wsRef = useRef<WebSocket | null>(null);
  const previousStatusRef = useRef<string>("IDLE");
  const replayModeRef = useRef(false);
  const replayFrameIndexRef = useRef(0);
  const goldenReplaysReadyRef = useRef(false);
  const soundEffectsRef = useRef<SoundEffects | null>(null);
  const soundStateRef = useRef<{
    initialized: boolean;
    taskStatuses: Record<string, string>;
    events: Set<string>;
  }>({ initialized: false, taskStatuses: {}, events: new Set() });
  if (soundEffectsRef.current === null) soundEffectsRef.current = new SoundEffects();

  const observeSoundCues = useCallback((snapshot: SimulationSnapshot) => {
    const soundState = soundStateRef.current;
    const nextTaskStatuses = Object.fromEntries(snapshot.tasks.map((task) => [task.id, task.status]));
    if (soundState.initialized) {
      const taskCompleted = Object.entries(nextTaskStatuses).some(
        ([taskId, status]) => status === "DONE" && soundState.taskStatuses[taskId] !== "DONE",
      );
      if (taskCompleted) soundEffectsRef.current?.play("task-complete");

      const chaosInjected = snapshot.system_events.some(
        (event) => event.startsWith("[CHAOS]") && !soundState.events.has(event),
      );
      if (chaosInjected) soundEffectsRef.current?.play("chaos");
    }

    soundState.initialized = true;
    soundState.taskStatuses = nextTaskStatuses;
    soundState.events = new Set(snapshot.system_events);
  }, []);

  useEffect(() => {
    fetch(`${API_URL}/api/world`)
      .then((res) => res.json())
      .then((data: WorldManifest) => setWorld(data));
  }, []);

  useEffect(() => {
    fetch(`${API_URL}/api/telemetry`)
      .then((res) => {
        if (!res.ok) throw new Error(`Telemetry request failed (${res.status})`);
        return res.json() as Promise<TelemetrySnapshot>;
      })
      .then((data) => {
        setTelemetry(data);
        setTelemetryError(null);
      })
      .catch((error: unknown) => {
        setTelemetryError(error instanceof Error ? error.message : "Could not load telemetry.");
      });
  }, []);

  useEffect(() => {
    let cancelled = false;
    const refreshCatalog = () => {
      fetch(`${API_URL}/api/replays`)
        .then((res) => {
          if (!res.ok) throw new Error(`Replay catalog request failed (${res.status})`);
          return res.json() as Promise<ReplayIndexItem[]>;
        })
        .then((items) => {
          if (cancelled) return;
          setReplayCatalog(items);
          goldenReplaysReadyRef.current = items.filter((item) => item.is_golden).length >= PRESET_SCENARIOS.length;
          setReplayError(null);
        })
        .catch((error: unknown) => {
          if (!cancelled) {
            setReplayError(error instanceof Error ? error.message : "Could not load replays.");
          }
        });
    };
    refreshCatalog();
    const pollId = window.setInterval(() => {
      if (!goldenReplaysReadyRef.current) refreshCatalog();
    }, 2000);
    return () => {
      cancelled = true;
      window.clearInterval(pollId);
    };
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
        if (msg.event_type === "TICK_DELTA" && !replayModeRef.current) {
          setTick(msg.tick_index);
          setSimStatus(msg.system_status);
          setSpeed(msg.speed_multiplier || 1);
          setOrchestrationMode(msg.orchestration_mode || "CENTRALIZED");
          setAgents(msg.agents || []);
          setTasks(msg.tasks || []);
          setBubbles(msg.active_bubbles || []);
          setZones(msg.zones || []);
          setSystemEvents(msg.system_events || []);
          if (msg.telemetry) {
            setTelemetry((previous) => ({
              current_run: msg.telemetry || null,
              completed_runs: previous?.completed_runs || [],
            }));
          }
          const justCompleted = msg.system_status === "COMPLETED" && previousStatusRef.current !== "COMPLETED";
          observeSoundCues(msg);
          previousStatusRef.current = msg.system_status;
          if (justCompleted) {
            fetch(`${API_URL}/api/telemetry`)
              .then((res) => {
                if (!res.ok) throw new Error(`Telemetry request failed (${res.status})`);
                return res.json() as Promise<TelemetrySnapshot>;
              })
              .then((data) => {
                setTelemetry(data);
                setTelemetryError(null);
              })
              .catch((error: unknown) => {
                setTelemetryError(error instanceof Error ? error.message : "Could not load telemetry.");
              });
            fetch(`${API_URL}/api/replays`)
              .then((res) => {
                if (!res.ok) throw new Error(`Replay catalog request failed (${res.status})`);
                return res.json() as Promise<ReplayIndexItem[]>;
              })
              .then((items) => {
                setReplayCatalog(items);
                goldenReplaysReadyRef.current = items.filter((item) => item.is_golden).length >= PRESET_SCENARIOS.length;
              })
              .catch((error: unknown) => {
                setReplayError(error instanceof Error ? error.message : "Could not refresh replays.");
              });
          }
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
  }, [observeSoundCues]);

  const displayReplayFrame = useCallback((frame: SimulationSnapshot) => {
    setTick(frame.tick_index);
    setSimStatus(frame.system_status);
    setSpeed(frame.speed_multiplier || 1);
    setOrchestrationMode(frame.orchestration_mode || "CENTRALIZED");
    setAgents(frame.agents || []);
    setTasks(frame.tasks || []);
    setBubbles(frame.active_bubbles || []);
    setZones(frame.zones || []);
    setSystemEvents(frame.system_events || []);
    setTelemetry((previous) => ({
      current_run: frame.telemetry || null,
      completed_runs: previous?.completed_runs || [],
    }));
    observeSoundCues(frame);
    previousStatusRef.current = frame.system_status;
  }, [observeSoundCues]);

  useEffect(() => {
    if (!activeReplay || !replayPlaying) return;
    const intervalId = window.setInterval(() => {
      const nextIndex = Math.min(replayFrameIndexRef.current + 1, activeReplay.frames.length - 1);
      replayFrameIndexRef.current = nextIndex;
      setReplayFrameIndex(nextIndex);
      displayReplayFrame(activeReplay.frames[nextIndex]);
      if (nextIndex >= activeReplay.frames.length - 1) setReplayPlaying(false);
    }, Math.max(1, Math.round(50 / replaySpeed)));
    return () => window.clearInterval(intervalId);
  }, [activeReplay, displayReplayFrame, replayPlaying, replaySpeed]);

  const sendCmd = (command: string, payload: Record<string, unknown> = {}) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ command, payload }));
    }
  };

  const runPreset = (preset: PresetScenario) => {
    replayModeRef.current = false;
    setActiveReplay(null);
    setReplayPlaying(false);
    setGoalInput(preset.prompt);
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({
        command: "RUN_PRESET",
        payload: { preset_id: preset.id },
      }));
      setPresetError(null);
    } else {
      setPresetError("Connect to the simulation before starting a preset.");
    }
  };

  const loadReplay = async () => {
    if (!selectedReplayId) return;
    try {
      const response = await fetch(`${API_URL}/api/replays/${encodeURIComponent(selectedReplayId)}`);
      if (!response.ok) throw new Error(`Replay load failed (${response.status})`);
      const document = await response.json() as ReplayDocument;
      if (!Array.isArray(document.frames) || document.frames.length === 0) {
        throw new Error("This replay contains no snapshot frames.");
      }
      replayModeRef.current = true;
      setActiveReplay(document);
      replayFrameIndexRef.current = 0;
      setReplayFrameIndex(0);
      setReplayPlaying(true);
      displayReplayFrame(document.frames[0]);
      setReplayError(null);
    } catch (error) {
      setReplayError(error instanceof Error ? error.message : "Could not load the selected replay.");
    }
  };

  const returnToLive = () => {
    replayModeRef.current = false;
    replayFrameIndexRef.current = 0;
    setActiveReplay(null);
    setReplayPlaying(false);
    setReplayError(null);
  };

  const selectedAgent = agents.find((a) => a.id === selectedAgentId) || agents[0];
  const chaosAgent = agents.find((a) => a.id === chaosAgentId);
  const comparisonRuns = getComparisonRuns(telemetry?.completed_runs || []);

  return (
    <div className="w-full h-screen overflow-hidden bg-slate-950 text-slate-100 p-3 2xl:p-5 flex flex-col gap-2.5 2xl:gap-4 box-border">
      <header className="w-full flex items-center justify-between gap-3 border-b border-slate-800 pb-2 2xl:pb-3 shrink-0">
        <div className="min-w-0">
          <h1 className="text-base 2xl:text-2xl font-bold tracking-tight truncate">2D Multi-Agent Office Simulation</h1>
          <p className="text-[11px] 2xl:text-sm text-slate-400 truncate">
            Decoupled Dual-Loop Engine • Task DAG Orchestration • 20 Hz / 60 FPS
          </p>
        </div>
        <div className="flex items-center gap-2 2xl:gap-3 shrink-0">
          <span className="inline-flex items-center gap-1.5 text-xs 2xl:text-sm font-mono bg-slate-900 px-2.5 py-1 rounded-md border border-slate-700">
            <span className={`h-2 w-2 rounded-full ${wsStatus === "connected" ? "bg-emerald-400" : "bg-amber-400"}`} />
            WS: {wsStatus}
          </span>
          <span className="text-xs 2xl:text-sm font-mono bg-slate-900 px-2.5 py-1 rounded-md border border-slate-700">
            State: {simStatus}
          </span>
          <span className="text-xs 2xl:text-sm font-mono bg-slate-900 px-2.5 py-1 rounded-md border border-slate-700">
            Mode: {orchestrationMode === "CENTRALIZED" ? "Hierarchical" : "Peer Auction"}
          </span>
          {activeReplay && (
            <span className="text-xs font-mono bg-violet-950 px-2.5 py-1 rounded-md border border-violet-800 text-violet-200">
              Replay
            </span>
          )}
          <span className="text-xs 2xl:text-sm font-mono bg-slate-800 px-2.5 py-1 rounded-md border border-slate-700">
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
              tasks={tasks}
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
        <aside className="w-full h-full min-w-0 min-h-0 flex flex-col gap-2.5 2xl:gap-3 overflow-y-auto overflow-x-hidden">
          <div className="bg-slate-900 border border-slate-800 rounded-xl p-3 2xl:p-4 flex flex-col gap-2 2xl:gap-3 shrink-0">
            <h2 className="text-[11px] font-bold uppercase tracking-wider text-slate-400">Project Control</h2>
            <input
              type="text"
              value={goalInput}
              onChange={(e) => setGoalInput(e.target.value)}
              placeholder="Enter high-level software goal..."
              className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-sky-500"
            />
            <div className="grid grid-cols-3 gap-1">
              {PRESET_SCENARIOS.map((preset) => (
                <button
                  key={preset.id}
                  type="button"
                  title={preset.description}
                  onClick={() => runPreset(preset)}
                  className="min-w-0 rounded-lg border border-slate-700 bg-slate-800 px-1.5 py-1.5 text-[10px] font-semibold leading-tight text-slate-200 hover:border-sky-500 hover:bg-slate-700"
                >
                  {preset.label}
                </button>
              ))}
            </div>
            {presetError && <p role="alert" className="text-[10px] text-rose-300">{presetError}</p>}
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={() => {
                  replayModeRef.current = false;
                  setActiveReplay(null);
                  setReplayPlaying(false);
                  sendCmd("INJECT_GOAL", { prompt: goalInput });
                }}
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
              <button
                type="button"
                onClick={() => setMetricsOpen(true)}
                className="px-2.5 py-1 rounded-lg bg-indigo-700 hover:bg-indigo-600 text-xs font-semibold text-white cursor-pointer"
              >
                Metrics
              </button>
              <button
                type="button"
                aria-pressed={soundEnabled}
                onClick={() => {
                  const nextEnabled = !soundEnabled;
                  setSoundEnabled(nextEnabled);
                  soundEffectsRef.current?.setEnabled(nextEnabled);
                }}
                className={`px-2.5 py-1 rounded-lg text-xs font-semibold cursor-pointer ${
                  soundEnabled ? "bg-emerald-700 text-white hover:bg-emerald-600" : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                }`}
              >
                Sound: {soundEnabled ? "On" : "Off"}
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

          <div className="bg-slate-900 border border-violet-900/60 rounded-xl p-3 flex flex-col gap-2 shrink-0">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-[11px] font-bold uppercase tracking-wider text-violet-300">Golden Replay</h2>
              {activeReplay && (
                <span className="rounded bg-violet-950 px-1.5 py-0.5 text-[10px] font-mono text-violet-200">
                  {activeReplay.is_golden ? "GOLDEN" : "RECORDED"}
                </span>
              )}
            </div>
            <div className="flex gap-1.5">
              <select
                aria-label="Select recorded replay"
                value={selectedReplayId}
                onChange={(event) => setSelectedReplayId(event.target.value)}
                className="min-w-0 flex-1 bg-slate-950 border border-slate-700 rounded px-2 py-1 text-[11px]"
              >
                <option value="">Select a replay…</option>
                {replayCatalog.map((replay) => (
                  <option key={replay.replay_id} value={replay.replay_id}>
                    {replay.is_golden ? "Golden · " : ""}{replay.title}
                  </option>
                ))}
              </select>
              <button
                type="button"
                disabled={!selectedReplayId}
                onClick={loadReplay}
                className="rounded bg-violet-700 px-2 py-1 text-[11px] font-semibold hover:bg-violet-600 disabled:opacity-50"
              >
                Load
              </button>
            </div>
            {activeReplay && (
              <>
                <p className="truncate text-[10px] text-slate-400" title={activeReplay.goal_prompt}>
                  {activeReplay.goal_prompt}
                </p>
                <input
                  aria-label="Replay timeline"
                  type="range"
                  min={0}
                  max={activeReplay.frames.length - 1}
                  value={replayFrameIndex}
                  onChange={(event) => {
                    const nextIndex = Number(event.target.value);
                    replayFrameIndexRef.current = nextIndex;
                    setReplayFrameIndex(nextIndex);
                    displayReplayFrame(activeReplay.frames[nextIndex]);
                    setReplayPlaying(false);
                  }}
                  className="w-full accent-violet-500"
                />
                <div className="flex items-center justify-between gap-1">
                  <div className="flex gap-1">
                    <button
                      type="button"
                      onClick={() => {
                        if (replayFrameIndex >= activeReplay.frames.length - 1) {
                          setReplayFrameIndex(0);
                          setReplayPlaying(true);
                        } else {
                          setReplayPlaying((playing) => !playing);
                        }
                      }}
                      className="rounded bg-slate-800 px-2 py-1 text-[10px] font-semibold hover:bg-slate-700"
                    >
                      {replayPlaying ? "Pause" : replayFrameIndex >= activeReplay.frames.length - 1 ? "Replay" : "Play"}
                    </button>
                    {[1, 2, 4].map((playbackSpeed) => (
                      <button
                        key={playbackSpeed}
                        type="button"
                        aria-label={`Replay at ${playbackSpeed}x`}
                        onClick={() => setReplaySpeed(playbackSpeed as 1 | 2 | 4)}
                        className={`rounded px-1.5 py-1 text-[10px] font-mono ${
                          replaySpeed === playbackSpeed ? "bg-violet-700 text-white" : "bg-slate-800 text-slate-300"
                        }`}
                      >
                        {playbackSpeed}x
                      </button>
                    ))}
                  </div>
                  <button
                    type="button"
                    onClick={returnToLive}
                    className="rounded bg-slate-800 px-2 py-1 text-[10px] font-semibold text-slate-300 hover:bg-slate-700"
                  >
                    Live View
                  </button>
                </div>
                <p className="text-right font-mono text-[10px] text-slate-500">
                  Frame {replayFrameIndex + 1}/{activeReplay.frames.length} · Tick {activeReplay.frames[replayFrameIndex]?.tick_index ?? 0}
                </p>
              </>
            )}
            {replayError && <p role="alert" className="text-[10px] text-rose-300">{replayError}</p>}
            {!activeReplay && !replayError && replayCatalog.length === 0 && (
              <p className="text-[10px] text-slate-500">Preparing offline golden recordings…</p>
            )}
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

      {metricsOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setMetricsOpen(false);
          }}
        >
          <section
            role="dialog"
            aria-modal="true"
            aria-labelledby="metrics-title"
            className="max-h-[90vh] w-full max-w-5xl overflow-y-auto rounded-2xl border border-slate-700 bg-slate-900 p-5 shadow-2xl"
          >
            <div className="mb-4 flex items-start justify-between gap-4">
              <div>
                <h2 id="metrics-title" className="text-lg font-bold text-slate-100">Metrics / Comparison</h2>
                <p className="mt-1 text-xs text-slate-400">
                  Run durations include the selected speed multiplier; simulation seconds are tick-based.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setMetricsOpen(false)}
                className="rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-semibold text-slate-200 hover:bg-slate-700"
              >
                Close
              </button>
            </div>

            {telemetryError && (
              <p role="alert" className="mb-3 rounded-lg border border-rose-900 bg-rose-950/50 p-2 text-xs text-rose-300">
                {telemetryError}
              </p>
            )}

            {telemetry?.current_run && (
              <section className="mb-4 rounded-xl border border-sky-900 bg-sky-950/30 p-3">
                <h3 className="text-xs font-bold uppercase tracking-wider text-sky-300">Current run</h3>
                <p className="mt-1 text-xs text-slate-200">{telemetry.current_run.goal_prompt}</p>
                <p className="mt-1 font-mono text-[11px] text-slate-400">
                  {telemetry.current_run.total_ticks} ticks · {telemetry.current_run.simulated_seconds.toFixed(1)} sim s ·
                  {" "}{telemetry.current_run.duration_seconds.toFixed(2)} s speed-adjusted ·
                  {" "}{telemetry.current_run.wall_duration_seconds.toFixed(2)} s wall ·
                  {" "}{telemetry.current_run.overall_utilization_percent.toFixed(1)}% utilization ·
                  {" "}{telemetry.current_run.orchestration_mode}
                </p>
              </section>
            )}

            <div className="mb-2 flex items-center justify-between gap-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">Latest completed runs</h3>
              <span className="text-[11px] text-slate-500">
                {comparisonRuns.samePrompt ? "Same goal prompt" : "Most recent run per mode"}
              </span>
            </div>
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <MetricRunCard title="Hierarchical PM · CENTRALIZED" run={comparisonRuns.centralized} />
              <MetricRunCard title="Peer Auction · PEER_AUCTION" run={comparisonRuns.peerAuction} />
            </div>
            {(!telemetry || telemetry.completed_runs.length === 0) && !telemetryError && (
              <p className="mt-4 text-center text-xs text-slate-500">
                Completed runs will appear here after the first goal finishes.
              </p>
            )}
          </section>
        </div>
      )}
    </div>
  );
}