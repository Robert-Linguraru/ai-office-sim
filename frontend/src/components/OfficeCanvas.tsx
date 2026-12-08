import { useCallback, useEffect, useRef, useState } from "react";
import * as PIXI from "pixi.js";
import { SimulationTicker } from "../engine/PixiTicker";
import type { AgentState, OfficeCanvasTask, SpeechBubble, WorldManifest } from "../types/sim";

const TILE = 44;

interface Props {
  world: WorldManifest;
  agents: AgentState[];
  tasks?: OfficeCanvasTask[];
  bubbles?: SpeechBubble[];
  onSelectAgent?: (id: string) => void;
}

function ledColorForStatus(status: string): number {
  switch (status) {
    case "WORKING":
      return 0x38bdf8;
    case "DONE":
      return 0x22c55e;
    case "BLOCKED":
      return 0xef4444;
    default:
      return 0x64748b;
  }
}

function drawDashedConnection(
  graphics: PIXI.Graphics,
  from: { x: number; y: number },
  to: { x: number; y: number },
  phase: number,
  color: number,
) {
  graphics.clear();
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const length = Math.hypot(dx, dy);
  if (length < 1) return;

  const dashLength = 8;
  const period = 16;
  const offset = (phase * 2) % period;
  graphics.moveTo(from.x, from.y).lineTo(to.x, to.y).stroke({
    width: 5,
    color,
    alpha: 0.13,
  });
  for (let start = -offset; start < length; start += period) {
    const segmentStart = Math.max(0, start);
    const segmentEnd = Math.min(length, start + dashLength);
    if (segmentEnd <= segmentStart) continue;
    graphics
      .moveTo(from.x + (dx / length) * segmentStart, from.y + (dy / length) * segmentStart)
      .lineTo(from.x + (dx / length) * segmentEnd, from.y + (dy / length) * segmentEnd)
      .stroke({ width: 2, color, alpha: 0.9 });
  }
}

export function OfficeCanvas({ world, agents, tasks = [], bubbles = [], onSelectAgent }: Props) {
  const outerRef = useRef<HTMLDivElement | null>(null);
  const canvasHostRef = useRef<HTMLDivElement | null>(null);
  const targetsRef = useRef<Record<string, AgentState>>({});
  const tasksRef = useRef<OfficeCanvasTask[]>([]);
  const bubblesRef = useRef<Record<string, SpeechBubble>>({});
  const onSelectRef = useRef<((id: string) => void) | undefined>(onSelectAgent);
  const appRef = useRef<PIXI.Application | null>(null);
  const viewportRef = useRef<PIXI.Container | null>(null);
  const manualZoomRef = useRef<number | null>(null);
  const panOffsetRef = useRef<{ x: number; y: number }>({ x: 0, y: 0 });

  const [hoveredInfo, setHoveredInfo] = useState<string | null>(null);
  const [zoomPct, setZoomPct] = useState<number>(100);

  const worldWidth = world.cols * TILE;
  const worldHeight = world.rows * TILE;

  useEffect(() => {
    onSelectRef.current = onSelectAgent;
  }, [onSelectAgent]);

  useEffect(() => {
    const map: Record<string, AgentState> = {};
    for (const a of agents) map[a.id] = a;
    targetsRef.current = map;
  }, [agents]);

  useEffect(() => {
    tasksRef.current = tasks;
  }, [tasks]);

  useEffect(() => {
    const map: Record<string, SpeechBubble> = {};
    for (const b of bubbles) map[b.agent_id] = b;
    bubblesRef.current = map;
  }, [bubbles]);

  const fitViewportToContainer = useCallback(
    (overrideZoom?: number | null) => {
      const outer = outerRef.current;
      const app = appRef.current;
      const viewport = viewportRef.current;
      if (!outer || !app || !viewport) return;

      const rect = outer.getBoundingClientRect();
      const availW = Math.max(240, Math.floor(rect.width));
      const availH = Math.max(200, Math.floor(rect.height));

      app.renderer.resize(availW, availH);

      const fitScale = Math.min(availW / worldWidth, availH / worldHeight);
      const scale = overrideZoom != null ? Math.max(0.25, Math.min(2.5, overrideZoom)) : fitScale;

      viewport.scale.set(scale);
      const scaledW = worldWidth * scale;
      const scaledH = worldHeight * scale;

      viewport.x = (availW - scaledW) / 2 + panOffsetRef.current.x;
      viewport.y = (availH - scaledH) / 2 + panOffsetRef.current.y;

      setZoomPct(Math.round((scale / fitScale) * 100));
    },
    [worldWidth, worldHeight]
  );

  const applyZoom = (delta: number) => {
    const outer = outerRef.current;
    const viewport = viewportRef.current;
    if (!outer || !viewport) return;
    const rect = outer.getBoundingClientRect();
    const fitScale = Math.min(
      Math.max(240, rect.width) / worldWidth,
      Math.max(200, rect.height) / worldHeight
    );
    const current = manualZoomRef.current ?? viewport.scale.x;
    const next = Math.max(fitScale * 0.5, Math.min(fitScale * 2.5, current + delta));
    manualZoomRef.current = next;
    fitViewportToContainer(next);
  };

  const resetView = () => {
    manualZoomRef.current = null;
    panOffsetRef.current = { x: 0, y: 0 };
    fitViewportToContainer(null);
  };

  useEffect(() => {
    const host = canvasHostRef.current;
    const outer = outerRef.current;
    if (!host || !outer) return;

    let cancelled = false;
    let initialized = false;
    const app = new PIXI.Application();
    const tickerEngine = new SimulationTicker(0.35);

    const deskLeds: Record<string, PIXI.Graphics> = {};
    const deskGlows: Record<string, PIXI.Graphics> = {};
    const spriteNodes: Record<
      string,
      {
        root: PIXI.Container;
        body: PIXI.Container;
        badgeText: PIXI.Text;
        bubbleBox: PIXI.Container;
        bubbleBg: PIXI.Graphics;
        bubbleText: PIXI.Text;
      }
    > = {};
    const connectionLines: PIXI.Graphics[] = [];

    (async () => {
      const rect = outer.getBoundingClientRect();
      await app.init({
        width: Math.max(240, Math.floor(rect.width || worldWidth)),
        height: Math.max(200, Math.floor(rect.height || worldHeight)),
        backgroundColor: 0x0f172a,
        antialias: true,
        resolution: window.devicePixelRatio || 1,
        autoDensity: true,
      });

      initialized = true;
      appRef.current = app;

      if (cancelled || !canvasHostRef.current) {
        app.destroy(true, { children: true });
        return;
      }

      canvasHostRef.current.innerHTML = "";
      canvasHostRef.current.appendChild(app.canvas);

      const viewport = new PIXI.Container();
      viewport.eventMode = "static";
      app.stage.addChild(viewport);
      viewportRef.current = viewport;

      let dragging = false;
      let dragOrigin = { x: 0, y: 0 };
      viewport.on("pointerdown", (e) => {
        dragging = true;
        dragOrigin = {
          x: e.global.x - panOffsetRef.current.x,
          y: e.global.y - panOffsetRef.current.y,
        };
      });
      viewport.on("pointermove", (e) => {
        if (!dragging) return;
        panOffsetRef.current = {
          x: e.global.x - dragOrigin.x,
          y: e.global.y - dragOrigin.y,
        };
        fitViewportToContainer(manualZoomRef.current);
      });
      viewport.on("pointerup", () => {
        dragging = false;
      });
      viewport.on("pointerupoutside", () => {
        dragging = false;
      });

      // 1. Floor & Walls
      const mapLayer = new PIXI.Graphics();
      for (let r = 0; r < world.rows; r++) {
        for (let c = 0; c < world.cols; c++) {
          const tile = world.grid[r][c];
          const fill = tile === 1 ? 0x0f172a : (r + c) % 2 === 0 ? 0xf8fafc : 0xf1f5f9;
          mapLayer.rect(c * TILE, r * TILE, TILE, TILE).fill(fill);
          if (tile !== 1) {
            mapLayer.rect(c * TILE, r * TILE, TILE, TILE).stroke({ width: 1, color: 0xe2e8f0, alpha: 0.55 });
          }
        }
      }
      viewport.addChild(mapLayer);

      // 2. Shared Collaborative Zones + Props
      for (const z of world.zones) {
        const { x1, y1, x2, y2 } = z.bounds;
        const zx = x1 * TILE;
        const zy = y1 * TILE;
        const zw = (x2 - x1 + 1) * TILE;
        const zh = (y2 - y1 + 1) * TILE;

        const g = new PIXI.Graphics();
        g.roundRect(zx + 3, zy + 3, zw - 6, zh - 6, 10)
          .fill({ color: z.color, alpha: 0.22 })
          .stroke({ width: 2, color: z.color });
        viewport.addChild(g);

        const props = new PIXI.Graphics();
        if (z.id === "planning_room") {
          props.roundRect(zx + 36, zy + 42, zw - 72, 42, 8).fill({ color: 0x94a3b8, alpha: 0.45 });
        } else if (z.id === "qa_bench") {
          props.roundRect(zx + 42, zy + 46, 54, 34, 4).fill(0x1e293b);
          props.roundRect(zx + 112, zy + 46, 54, 34, 4).fill(0x1e293b);
          props.circle(zx + 69, zy + 63, 5).fill(0x34d399);
          props.circle(zx + 139, zy + 63, 5).fill(0x34d399);
        } else if (z.id === "coffee_lounge") {
          props.circle(zx + 65, zy + 68, 16).fill({ color: 0xd97706, alpha: 0.35 });
          props.roundRect(zx + 115, zy + 48, 36, 36, 6).fill(0x78350f);
          props.circle(zx + 133, zy + 66, 6).fill(0xfbbf24);
        } else if (z.id === "release_terminal") {
          props.roundRect(zx + 55, zy + 40, 120, 52, 6).fill(0x1e293b);
          props.circle(zx + 76, zy + 58, 4).fill(0x38bdf8);
          props.circle(zx + 92, zy + 58, 4).fill(0x34d399);
          props.circle(zx + 108, zy + 58, 4).fill(0xf472b6);
        }
        viewport.addChild(props);

        const label = new PIXI.Text({
          text: z.name,
          style: { fontSize: 14, fontWeight: "800", fill: 0x0f172a },
        });
        const labelBg = new PIXI.Graphics();
        labelBg.roundRect(zx + 7, zy + 6, Math.min(zw - 14, label.width + 16), 24, 6)
          .fill({ color: 0xffffff, alpha: 0.88 })
          .stroke({ width: 1.5, color: z.color, alpha: 0.95 });
        label.x = zx + 15;
        label.y = zy + 10;
        viewport.addChild(labelBg);
        viewport.addChild(label);
      }

      // 3. 10 Assigned Desks + Monitors + Hover Tooltips
      for (const a of world.agents) {
        const [dx, dy] = a.desk_pos;
        const [sx, sy] = a.seat_pos;

        const seat = new PIXI.Graphics();
        seat.circle((sx + 0.5) * TILE, (sy + 0.5) * TILE, 9)
          .fill({ color: a.color, alpha: 0.16 })
          .stroke({ width: 1, color: a.color, alpha: 0.45 });
        viewport.addChild(seat);

        const glow = new PIXI.Graphics();
        glow.roundRect(dx * TILE + 8, dy * TILE + 5, TILE - 16, 24, 7)
          .fill({ color: 0x38bdf8, alpha: 0.16 })
          .stroke({ width: 3, color: 0x38bdf8, alpha: 0.65 });
        glow.visible = false;
        viewport.addChild(glow);
        deskGlows[a.id] = glow;

        const desk = new PIXI.Graphics();
        desk.roundRect(dx * TILE + 4, dy * TILE + 5, TILE - 8, TILE - 10, 6)
          .fill(0xb45309)
          .stroke({ width: 2, color: a.color });
        desk.roundRect(dx * TILE + 11, dy * TILE + 9, TILE - 22, 13, 3).fill(0x0f172a);
        viewport.addChild(desk);

        const led = new PIXI.Graphics();
        led.rect(dx * TILE + 14, dy * TILE + 12, TILE - 28, 7).fill(0x64748b);
        viewport.addChild(led);
        deskLeds[a.id] = led;

        const tag = new PIXI.Text({
          text: a.desk_id,
          style: { fontSize: 10, fontWeight: "800", fill: 0xffffff, stroke: { color: 0x451a03, width: 2 } },
        });
        tag.x = dx * TILE + 12;
        tag.y = dy * TILE + 25;
        viewport.addChild(tag);

        const hitArea = new PIXI.Graphics();
        hitArea.rect(dx * TILE + 4, dy * TILE + 5, TILE - 8, TILE - 10).fill({ color: 0xffffff, alpha: 0.001 });
        hitArea.eventMode = "static";
        hitArea.cursor = "pointer";
        hitArea.on("pointerover", () => {
          const live = targetsRef.current[a.id];
          const taskTitle = live?.current_task || "Desk Patrol / Awaiting DAG Task";
          setHoveredInfo(`${a.desk_id} • ${a.name} | Role: ${a.role_label || a.role} | Task: ${taskTitle}`);
        });
        hitArea.on("pointerout", () => setHoveredInfo(null));
        hitArea.on("pointertap", () => onSelectRef.current?.(a.id));
        viewport.addChild(hitArea);
      }

      // 4. Animated agent collaboration paths
      const connectionLayer = new PIXI.Container();
      for (let index = 0; index < 12; index += 1) {
        const line = new PIXI.Graphics();
        connectionLines.push(line);
        connectionLayer.addChild(line);
      }
      viewport.addChild(connectionLayer);

      // 5. Role-Coded Agent Sprites + Status Badges + Speech Bubbles
      const bubbleLayer = new PIXI.Container();

      for (const a of world.agents) {
        const root = new PIXI.Container();
        const body = new PIXI.Container();

        const circle = new PIXI.Graphics();
        circle.circle(0, 0, 13).fill(0x1e293b).stroke({ width: 3, color: a.color });
        body.addChild(circle);

        const inner = new PIXI.Graphics();
        inner.circle(0, 0, 8).fill({ color: a.color, alpha: 0.35 });
        body.addChild(inner);

        const badgeBg = new PIXI.Graphics();
        badgeBg.roundRect(-42, -29, 84, 16, 5).fill(0x020617).stroke({ width: 1.5, color: a.color });
        body.addChild(badgeBg);

        const badgeText = new PIXI.Text({
          text: "IDLE",
          style: { fontSize: 9, fontWeight: "800", fill: 0xffffff },
        });
        badgeText.anchor.set(0.5);
        badgeText.x = 0;
        badgeText.y = -21;
        body.addChild(badgeText);

        root.addChild(body);
        root.x = (a.seat_pos[0] + 0.5) * TILE;
        root.y = (a.seat_pos[1] + 0.5) * TILE;
        root.eventMode = "static";
        root.cursor = "pointer";
        root.on("pointerover", () => {
          const live = targetsRef.current[a.id];
          const taskTitle = live?.current_task || "Desk Patrol / Awaiting DAG Task";
          setHoveredInfo(`${a.name} | Role: ${a.role_label || a.role} | Task: ${taskTitle}`);
        });
        root.on("pointerout", () => setHoveredInfo(null));
        root.on("pointertap", () => onSelectRef.current?.(a.id));

        viewport.addChild(root);

        const bubbleBox = new PIXI.Container();
        bubbleBox.visible = false;
        const bubbleBg = new PIXI.Graphics();
        const bubbleText = new PIXI.Text({
          text: "",
          style: { fontSize: 12, fontWeight: "700", fill: 0x0f172a },
        });
        bubbleText.anchor.set(0.5);
        bubbleBox.addChild(bubbleBg);
        bubbleBox.addChild(bubbleText);
        bubbleLayer.addChild(bubbleBox);

        spriteNodes[a.id] = { root, body, badgeText, bubbleBox, bubbleBg, bubbleText };
      }

      viewport.addChild(bubbleLayer);
      fitViewportToContainer(null);

      const resizeObserver = new ResizeObserver(() => {
        fitViewportToContainer(manualZoomRef.current);
      });
      resizeObserver.observe(outer);

      // 6. 60 FPS Linear Interpolation & Animation Ticker
      app.ticker.add((ticker) => {
        const phase = tickerEngine.advance(ticker.deltaTime);
        const targets = targetsRef.current;
        const activeBubbles = bubblesRef.current;
        const liveAgents = Object.values(targets);

        for (const [id, node] of Object.entries(spriteNodes)) {
          const t = targets[id];
          if (!t) continue;

          const nextPos = tickerEngine.stepPosition(
            { x: node.root.x, y: node.root.y },
            { x: (t.x + 0.5) * TILE, y: (t.y + 0.5) * TILE },
            ticker.deltaTime
          );
          node.root.x = nextPos.x;
          node.root.y = nextPos.y;

          const status = t.status || "IDLE";
          node.badgeText.text = status;

          if (status === "WALKING") {
            node.body.y = Math.sin(phase * 1.8) * 3;
            node.body.rotation = Math.sin(phase * 1.8) * 0.08;
          } else if (status === "WORKING") {
            node.body.y = Math.abs(Math.sin(phase * 1.2)) * -1.5;
            node.body.rotation = 0;
          } else {
            node.body.y = 0;
            node.body.rotation = 0;
          }

          const led = deskLeds[id];
          if (led) {
            led.tint = ledColorForStatus(status);
            led.alpha = status === "WORKING" ? 1 : 0.72;
          }
          const glow = deskGlows[id];
          if (glow) {
            glow.visible = status === "WORKING";
            glow.alpha = 0.6 + (Math.sin(phase * 2.8) + 1) * 0.2;
          }

          const bubble = activeBubbles[id];
          if (bubble && bubble.text) {
            node.bubbleBox.visible = true;
            node.bubbleText.text = bubble.is_thought ? `💭 ${bubble.text}` : bubble.text;
            const padX = 18;
            const w = Math.max(84, node.bubbleText.width + padX);
            const h = 26;
            node.bubbleBg.clear();
            node.bubbleBg
              .roundRect(-w / 2, -h / 2, w, h, 6)
              .fill(bubble.is_thought ? 0xe0f2fe : 0xfef9c3)
              .stroke({ width: 2, color: 0x0f172a });
            node.bubbleBox.x = Math.max(w / 2 + 6, Math.min(worldWidth - w / 2 - 6, node.root.x));
            node.bubbleBox.y = Math.max(20, node.root.y - 44);
          } else {
            node.bubbleBox.visible = false;
          }
        }

        const collaborations: Array<{ from: AgentState; to: AgentState; color: number }> = [];
        for (const task of tasksRef.current) {
          if (!task.assigned_agent_id) continue;
          const builder = targets[task.assigned_agent_id];
          if (!builder) continue;
          if (task.status === "IN_REVIEW" && task.reviewer_agent_id) {
            const reviewer = targets[task.reviewer_agent_id];
            if (reviewer && !reviewer.is_offline) {
              collaborations.push({ from: builder, to: reviewer, color: 0x22c55e });
            }
          } else if (task.status === "RELEASING" && task.deployment_agent_id) {
            const deployer = targets[task.deployment_agent_id];
            if (deployer && !deployer.is_offline) {
              collaborations.push({ from: builder, to: deployer, color: 0xf472b6 });
            }
          } else if (task.status === "ASSIGNED" || task.status === "IN_PROGRESS") {
            const reviewer = liveAgents
              .filter((agent) => agent.role === "QA" && !agent.is_offline && agent.id !== builder.id)
              .sort((left, right) => {
                const leftDistance = Math.abs(left.x - builder.x) + Math.abs(left.y - builder.y);
                const rightDistance = Math.abs(right.x - builder.x) + Math.abs(right.y - builder.y);
                return leftDistance - rightDistance || left.id.localeCompare(right.id);
              })[0];
            if (reviewer) collaborations.push({ from: builder, to: reviewer, color: 0x38bdf8 });
          }
        }

        connectionLines.forEach((line, index) => {
          const collaboration = collaborations[index];
          if (!collaboration) {
            line.visible = false;
            return;
          }
          line.visible = true;
          drawDashedConnection(
            line,
            { x: (collaboration.from.x + 0.5) * TILE, y: (collaboration.from.y + 0.5) * TILE },
            { x: (collaboration.to.x + 0.5) * TILE, y: (collaboration.to.y + 0.5) * TILE },
            phase,
            collaboration.color,
          );
        });
      });

      return () => {
        resizeObserver.disconnect();
      };
    })();

    return () => {
      cancelled = true;
      appRef.current = null;
      viewportRef.current = null;
      if (initialized) {
        try {
          app.destroy(true, { children: true });
        } catch {
          // Ignore teardown errors during React StrictMode remount
        }
      }
    };
  }, [world, fitViewportToContainer, worldWidth, worldHeight]);

  return (
    <div
      ref={outerRef}
      className="relative w-full h-full rounded-xl overflow-hidden shadow-2xl border border-slate-700 bg-slate-950"
      onWheel={(e) => {
        e.preventDefault();
        applyZoom(e.deltaY < 0 ? 0.12 : -0.12);
      }}
    >
      <div ref={canvasHostRef} className="w-full h-full cursor-grab active:cursor-grabbing" />

      <div className="absolute top-3 right-3 flex items-center gap-1.5 bg-slate-900/90 px-2 py-1 rounded-md border border-slate-700 text-xs">
        <button
          type="button"
          onClick={() => applyZoom(-0.15)}
          className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer"
        >
          -
        </button>
        <span className="font-mono text-slate-300 w-12 text-center">{zoomPct}%</span>
        <button
          type="button"
          onClick={() => applyZoom(0.15)}
          className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer"
        >
          +
        </button>
        <button
          type="button"
          onClick={resetView}
          className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 cursor-pointer"
        >
          Reset
        </button>
      </div>

      {hoveredInfo && (
        <div className="absolute top-3 left-3 bg-slate-900/95 text-white text-xs px-3 py-1.5 rounded-md border border-slate-600 pointer-events-none">
          {hoveredInfo}
        </div>
      )}
    </div>
  );
}