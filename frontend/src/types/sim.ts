export interface ZoneSpec {
  id: string;
  name: string;
  bounds: { x1: number; y1: number; x2: number; y2: number };
  access_point: [number, number];
  capacity: number;
  color: string;
}

export type OrchestrationMode = "CENTRALIZED" | "PEER_AUCTION";

export interface QueueWaitMetric {
  total_wait_ticks: number;
  queue_visits: number;
  average_wait_ticks: number;
}

export interface AgentUtilizationMetric {
  active_ticks: number;
  utilization_percent: number;
}

export interface LLMUsageMetric {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  latency_seconds: number;
  cost_usd: number;
  tokens_estimated: boolean;
  latency_estimated: boolean;
  cost_estimated: boolean;
}

export interface ModeTelemetrySummary {
  total_ticks: number;
  duration_seconds: number;
  simulated_seconds: number;
  overall_utilization_percent: number;
  agent_utilization: Record<string, AgentUtilizationMetric>;
  queue_wait_by_zone: Record<string, QueueWaitMetric>;
  average_queue_wait_ticks: number;
  delegation_hops: number;
  context_reassignments: number;
  llm_usage: LLMUsageMetric;
}

export interface TelemetryRunSummary extends ModeTelemetrySummary {
  run_id: string;
  goal_prompt: string;
  orchestration_mode: OrchestrationMode;
  started_at: string;
  finished_at: string | null;
  status: "RUNNING" | "COMPLETED";
  tick_rate_hz: number;
  wall_duration_seconds: number;
  average_speed_multiplier: number;
  mode_metrics: Record<OrchestrationMode, ModeTelemetrySummary>;
  persistence_status?: "persisted" | "failed";
  persistence_error?: string;
}

export interface TelemetrySnapshot {
  current_run: TelemetryRunSummary | null;
  completed_runs: TelemetryRunSummary[];
}

export interface PresetScenario {
  id: string;
  label: string;
  prompt: string;
  description: string;
}

export interface ReplayIndexItem {
  replay_id: string;
  title: string;
  goal_prompt: string;
  created_at: string;
  completed_at: string;
  frame_count: number;
  duration_ticks: number;
  is_golden: boolean;
  preset_id?: string | null;
}

export interface ReplayDocument extends ReplayIndexItem {
  frames: SimulationSnapshot[];
}

export interface AgentState {
  id: string;
  name: string;
  role: string;
  role_label?: string;
  desk_id: string;
  x: number;
  y: number;
  status: "IDLE" | "WALKING" | "WORKING" | "QUEUED" | "WAITING_REVIEW" | "OFFLINE" | "BLOCKED" | string;
  is_offline?: boolean;
  color: string;
  current_task_id?: string | null;
  current_task?: string | null;
  history?: string[];
  zone_id?: string | null;
  zone_queue_position?: number | null;
  zone_wait_ticks?: number;
}

export interface TaskNode {
  id: string;
  title: string;
  description: string;
  required_role: string;
  estimated_ticks: number;
  progress_ticks: number;
  depends_on: string[];
  status: "TODO" | "ASSIGNED" | "IN_PROGRESS" | "IN_REVIEW" | "RELEASING" | "DONE" | "BLOCKED";
  assigned_agent_id?: string | null;
  target_zone?: string | null;
  reviewer_agent_id?: string | null;
  deployment_agent_id?: string | null;
  review_ticks: number;
  deployment_ticks: number;
  revision: number;
  rejection_count: number;
  review_outcome?: "APPROVED" | "REJECTED" | null;
  assignment_mode?: OrchestrationMode | null;
  assignment_reason?: string | null;
  bid_score?: number | null;
  bid_distance?: number | null;
  bid_queue_wait_ticks?: number | null;
  priority?: number;
}

export type OfficeCanvasTask = Pick<
  TaskNode,
  "id" | "status" | "assigned_agent_id" | "reviewer_agent_id" | "deployment_agent_id"
>;

export interface ZoneQueueState {
  id: string;
  name: string;
  capacity: number;
  occupied: number;
  occupants: { agent_id: string; position: [number, number] }[];
  queue_count: number;
  queue: {
    agent_id: string;
    position: [number, number];
    queue_position: number;
    wait_ticks: number;
  }[];
}

export interface SimulationSnapshot {
  event_type: "TICK_DELTA";
  timestamp: number;
  tick_index: number;
  system_status: string;
  speed_multiplier: number;
  goal_prompt: string;
  agents: AgentState[];
  tasks: TaskNode[];
  active_bubbles: SpeechBubble[];
  zones: ZoneQueueState[];
  orchestration_mode: OrchestrationMode;
  system_events: string[];
  telemetry?: TelemetryRunSummary | null;
}

export interface SpeechBubble {
  agent_id: string;
  text: string;
  duration_ticks: number;
  is_thought: boolean;
}

export interface WorldManifest {
  cols: number;
  rows: number;
  grid: number[][];
  zones: ZoneSpec[];
  agents: {
    id: string;
    name: string;
    role: string;
    role_label?: string;
    desk_id: string;
    desk_pos: [number, number];
    seat_pos: [number, number];
    color: string;
  }[];
}