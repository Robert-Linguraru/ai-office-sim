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
  current_task?: string;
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