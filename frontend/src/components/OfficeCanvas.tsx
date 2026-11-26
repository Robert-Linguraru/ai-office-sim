import { useEffect, useRef, useState } from "react";
import * as PIXI from "pixi.js";
import { SimulationTicker } from "../engine/PixiTicker";
import type { AgentState, WorldManifest } from "../types/sim";

const TILE = 44;

interface Props {
  world: WorldManifest;
  agents: AgentState[];
}

function ledColorForStatus(status: string): number {
  switch (status) {
    case "WORKING":
      return 0x38bdf8; // Blue
    case "DONE":
      return 0x22c55e; // Green
    case "BLOCKED":
      return 0xef4444; // Red
    default:
      return 0x64748b; // Gray (Idle / Offline)
  }
}

export function OfficeCanvas({ world, agents }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const targetsRef = useRef<Record<string, AgentState>>({});
  const viewportRef = useRef<PIXI.Container | null>(null);
  const [hoveredInfo, setHoveredInfo] = useState<string | null>(null);
  const [zoomPct, setZoomPct] = useState<number>(100);

  useEffect(() => {
    const map: Record<string, AgentState> = {};
    for (const a of agents) map[a.id] = a;
    targetsRef.current = map;
  }, [agents]);

  const applyZoom = (nextScale: number) => {
    const vp = viewportRef.current;
    if (!vp) return;
    const clamped = Math.max(0.65, Math.min(1.8, nextScale));
    vp.scale.set(clamped);
    setZoomPct(Math.round(clamped * 100));
  };

  const resetView = () => {
    const vp = viewportRef.current;
    if (!vp) return;
    vp.scale.set(1);
    vp.position.set(0, 0);
    setZoomPct(100);
  };

  useEffect(() => {
    const host = containerRef.current;
    if (!host) return;

    let cancelled = false;
    let initialized = false;
    const app = new PIXI.Application();
    const tickerEngine = new SimulationTicker(0.35);

    const deskLeds: Record<string, PIXI.Graphics> = {};
    const spriteNodes: Record<
      string,
      {
        root: PIXI.Container;
        body: PIXI.Container;
        badgeBg: PIXI.Graphics;
        badgeText: PIXI.Text;
      }
    > = {};

    (async () => {
      await app.init({
        width: world.cols * TILE,
        height: world.rows * TILE,
        backgroundColor: 0x0f172a,
        antialias: true,
      });

      initialized = true;

      if (cancelled || !containerRef.current) {
        app.destroy(true, { children: true });
        return;
      }

      containerRef.current.innerHTML = "";
      containerRef.current.appendChild(app.canvas);

      const viewport = new PIXI.Container();
      viewport.eventMode = "static";
      app.stage.addChild(viewport);
      viewportRef.current = viewport;

      // Pan support via pointer drag on viewport
      let dragging = false;
      let dragStart = { x: 0, y: 0 };
      viewport.on("pointerdown", (e) => {
        dragging = true;
        dragStart = { x: e.global.x - viewport.x, y: e.global.y - viewport.y };
      });
      viewport.on("pointermove", (e) => {
        if (!dragging) return;
        viewport.x = e.global.x - dragStart.x;
        viewport.y = e.global.y - dragStart.y;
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

        const label = new PIXI.Text({
          text: z.name,
          style: { fontSize: 11, fontWeight: "700", fill: 0x0f172a },
        });
        label.x = zx + 10;
        label.y = zy + 8;
        viewport.addChild(label);
      }

      // 3. 10 Assigned Desks + Status LED Monitors + Hover Tooltips
      for (const a of world.agents) {
        const [dx, dy] = a.desk_pos;
        const [sx, sy] = a.seat_pos;

        const seat = new PIXI.Graphics();
        seat.circle((sx + 0.5) * TILE, (sy + 0.5) * TILE, 9)
          .fill({ color: a.color, alpha: 0.16 })
          .stroke({ width: 1, color: a.color, alpha: 0.45 });
        viewport.addChild(seat);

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
          style: { fontSize: 9, fontWeight: "700", fill: 0xffffff },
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
        viewport.addChild(hitArea);
      }

      // 4. Role-Coded Agent Sprites + Overhead Status Badges
      for (const a of world.agents) {
        const root = new PIXI.Container();
        const body = new PIXI.Container();

        const circle = new PIXI.Graphics();
        circle.circle(0, 0, 13)
          .fill(0x1e293b)
          .stroke({ width: 3, color: a.color });
        body.addChild(circle);

        const inner = new PIXI.Graphics();
        inner.circle(0, 0, 8).fill({ color: a.color, alpha: 0.35 });
        body.addChild(inner);

        const badgeBg = new PIXI.Graphics();
        badgeBg.roundRect(-22, -26, 44, 12, 4).fill(0x0f172a).stroke({ width: 1, color: a.color });
        body.addChild(badgeBg);

        const badgeText = new PIXI.Text({
          text: "IDLE",
          style: { fontSize: 7.5, fontWeight: "700", fill: 0xf8fafc },
        });
        badgeText.anchor.set(0.5);
        badgeText.x = 0;
        badgeText.y = -20;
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

        viewport.addChild(root);
        spriteNodes[a.id] = { root, body, badgeBg, badgeText };
      }

      // 5. 60 FPS Linear Interpolation & Animation Ticker
      app.ticker.add((ticker) => {
        const phase = tickerEngine.advance(ticker.deltaTime);
        const targets = targetsRef.current;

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
          }
        }
      });
    })();

    return () => {
      cancelled = true;
      if (initialized) {
        try {
          app.destroy(true, { children: true });
        } catch {
          // Ignore teardown errors during StrictMode remount
        }
      }
    };
  }, [world]);

  return (
    <div
      className="relative inline-block rounded-xl overflow-hidden shadow-2xl border border-slate-700"
      onWheel={(e) => {
        e.preventDefault();
        const currentScale = viewportRef.current?.scale.x ?? 1;
        applyZoom(currentScale + (e.deltaY < 0 ? 0.1 : -0.1));
      }}
    >
      <div ref={containerRef} className="cursor-grab active:cursor-grabbing" />

      <div className="absolute top-3 right-3 flex items-center gap-1.5 bg-slate-900/90 px-2 py-1 rounded-md border border-slate-700 text-xs">
        <button
          type="button"
          onClick={() => applyZoom((viewportRef.current?.scale.x ?? 1) - 0.15)}
          className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200"
        >
          -
        </button>
        <span className="font-mono text-slate-300 w-11 text-center">{zoomPct}%</span>
        <button
          type="button"
          onClick={() => applyZoom((viewportRef.current?.scale.x ?? 1) + 0.15)}
          className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200"
        >
          +
        </button>
        <button
          type="button"
          onClick={resetView}
          className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300"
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