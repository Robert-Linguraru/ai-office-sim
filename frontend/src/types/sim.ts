export interface ZoneSpec {
  id: string;
  name: string;
  bounds: { x1: number; y1: number; x2: number; y2: number };
  access_point: [number, number];
  capacity: number;
  color: string;
}

export type OrchestrationMode = "CENTRALIZED" | "PEER_AUCTION";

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