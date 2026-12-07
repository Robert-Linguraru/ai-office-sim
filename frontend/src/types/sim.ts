export interface ZoneSpec {
  id: string;
  name: string;
  bounds: { x1: number; y1: number; x2: number; y2: number };
  access_point: [number, number];
  capacity: number;
  color: string;
}

export interface AgentState {
  id: string;
  name: string;
  role: string;
  role_label?: string;
  desk_id: string;
  x: number;
  y: number;
  status: "IDLE" | "WALKING" | "WORKING" | "BLOCKED" | string;
  color: string;
  current_task_id?: string | null;
  current_task?: string | null;
  history?: string[];
}

export interface TaskNode {
  id: string;
  title: string;
  description: string;
  required_role: string;
  estimated_ticks: number;
  progress_ticks: number;
  depends_on: string[];
  status: "TODO" | "ASSIGNED" | "IN_PROGRESS" | "IN_REVIEW" | "DONE" | "BLOCKED";
  assigned_agent_id?: string | null;
  target_zone?: string | null;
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