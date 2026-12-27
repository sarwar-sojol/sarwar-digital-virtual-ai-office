import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Agent } from "../../lib/officeApi";
import { ROOMS, shortRoleLabel } from "../map";
import {
  buildStaticLayer,
  drawAvatar,
  drawDynamicProps,
  statusDotColor,
  type Facing,
} from "./draw";
import {
  SOJOL_START,
  WORLD_H,
  WORLD_TILE,
  WORLD_W,
  agentTargetTile,
  buildSolidSet,
  canStep,
  findPath,
  tileKey,
  type TilePos,
} from "./mapData";

interface GatherOfficeProps {
  agents: Agent[];
  selectedAgentId: string | null;
  onSelectAgent: (agentId: string) => void;
  rightSlot?: ReactNode;
}

interface AgentActor {
  x: number; // world px (feet)
  y: number;
  facing: Facing;
  targetTileKey: string;
  path: TilePos[];
}

const ROOM_PILLS = [
  { id: "all", label: "All" },
  { id: "boss_desk", label: "Sojol Suite" },
  { id: "meeting_room", label: "Meeting" },
  { id: "design_studio", label: "Design" },
  { id: "engineering", label: "Engineering" },
  { id: "qa_lab", label: "QA Lab" },
  { id: "devops_ops", label: "DevOps" },
  { id: "lounge", label: "Lounge" },
];

const MINI_W = 180;
const MINI_H = 108;

function tileCenter(tx: number, ty: number): { x: number; y: number } {
  return { x: (tx + 0.5) * WORLD_TILE, y: (ty + 0.72) * WORLD_TILE };
}

function isTypingOrModalOpen(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  const tag = el?.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
  if (document.querySelector('[role="dialog"]')) return true;
  return false;
}

function drawRoundedPill(
  ctx: CanvasRenderingContext2D,
  cx: number,
  topY: number,
  text: string,
  opts: {
    bg: string;
    border: string;
    textColor: string;
    dotColor?: string;
    font: string;
    padX?: number;
    height?: number;
    radius?: number;
  }
): { x: number; y: number; w: number; h: number } {
  const padX = opts.padX ?? 9;
  const h = opts.height ?? 21;
  const r = opts.radius ?? h / 2;
  ctx.font = opts.font;
  const tw = ctx.measureText(text).width;
  const dotSpace = opts.dotColor ? 11 : 0;
  const w = tw + padX * 2 + dotSpace;
  const x = cx - w / 2;
  const y = topY;

  ctx.fillStyle = opts.bg;
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, r);
  ctx.fill();
  ctx.strokeStyle = opts.border;
  ctx.lineWidth = 1.25;
  ctx.stroke();

  if (opts.dotColor) {
    ctx.fillStyle = opts.dotColor;
    ctx.beginPath();
    ctx.arc(x + padX + 3, y + h / 2, 3.5, 0, Math.PI * 2);
    ctx.fill();
  }

  ctx.fillStyle = opts.textColor;
  ctx.textBaseline = "middle";
  ctx.textAlign = "left";
  ctx.fillText(text, x + padX + dotSpace, y + h / 2 + 0.5);
  return { x, y, w, h };
}

function drawSpeechBubble(
  ctx: CanvasRenderingContext2D,
  cx: number,
  bottomY: number,
  text: string,
  opts: { bg: string; border: string; textColor: string; font: string }
) {
  ctx.font = opts.font;
  const tw = ctx.measureText(text).width;
  const w = tw + 18;
  const h = 23;
  const x = cx - w / 2;
  const y = bottomY - h - 5;

  ctx.save();
  ctx.shadowColor = "rgba(15, 18, 36, 0.28)";
  ctx.shadowBlur = 6;
  ctx.fillStyle = opts.bg;
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, 9);
  ctx.fill();
  ctx.restore();

  ctx.strokeStyle = opts.border;
  ctx.lineWidth = 1.2;
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, 9);
  ctx.stroke();

  // Bubble tail
  ctx.fillStyle = opts.bg;
  ctx.beginPath();
  ctx.moveTo(cx - 4, y + h - 0.5);
  ctx.lineTo(cx, y + h + 5);
  ctx.lineTo(cx + 4, y + h - 0.5);
  ctx.closePath();
  ctx.fill();

  ctx.fillStyle = opts.textColor;
  ctx.textBaseline = "middle";
  ctx.textAlign = "center";
  ctx.fillText(text, cx, y + h / 2 + 0.5);
  ctx.textAlign = "left";
}

export default function GatherOffice({
  agents,
  selectedAgentId,
  onSelectAgent,
  rightSlot,
}: GatherOfficeProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const miniRef = useRef<HTMLCanvasElement | null>(null);

  const agentsRef = useRef<Agent[]>(agents);
  const selectedRef = useRef<string | null>(selectedAgentId);
  const onSelectRef = useRef(onSelectAgent);
  const solidRef = useRef<Set<string>>(buildSolidSet(agents));

  agentsRef.current = agents;
  selectedRef.current = selectedAgentId;
  onSelectRef.current = onSelectAgent;
  solidRef.current = buildSolidSet(agents);

  const [activeRoom, setActiveRoom] = useState("all");
  const [zoomPct, setZoomPct] = useState(100);
  const [followMe, setFollowMe] = useState(false);
  const followRef = useRef(false);
  followRef.current = followMe;

  const [nearbyAgent, setNearbyAgent] = useState<{ id: string; role: string } | null>(null);
  const nearbyRef = useRef<{ id: string; role: string } | null>(null);
  const [hovered, setHovered] = useState<{ role: string; status: string; x: number; y: number } | null>(null);

  // Camera state (world coordinates at screen centre + zoom factor)
  const camRef = useRef({ x: WORLD_W / 2, y: WORLD_H / 2, zoom: 1 });
  const camGoalRef = useRef<{ x: number; y: number; zoom: number } | null>(null);
  const viewSizeRef = useRef({ w: 960, h: 576 });

  // Player (Sojol) state
  const startCenter = tileCenter(SOJOL_START.x, SOJOL_START.y);
  const sojolRef = useRef({
    x: startCenter.x,
    y: startCenter.y,
    facing: "down" as Facing,
    path: [] as TilePos[],
    moving: false,
  });
  const actorsRef = useRef<Record<string, AgentActor>>({});
  const keysRef = useRef<Set<string>>(new Set());

  // Hit-boxes of screen-space name tags (CSS px) for click selection
  const tagHitsRef = useRef<{ id: string; x: number; y: number; w: number; h: number }[]>([]);
  const dragRef = useRef<{ active: boolean; startX: number; startY: number; camX: number; camY: number; moved: boolean }>({
    active: false,
    startX: 0,
    startY: 0,
    camX: 0,
    camY: 0,
    moved: false,
  });

  const clampZoom = (z: number) => Math.max(0.5, Math.min(3, z));

  const computeFitZoom = (w: number, h: number) =>
    clampZoom(Math.min(w / WORLD_W, h / WORLD_H) * 0.98);

  const fitAll = (instant = false) => {
    const { w, h } = viewSizeRef.current;
    const z = computeFitZoom(w, h);
    setActiveRoom("all");
    setFollowMe(false);
    if (instant) {
      camRef.current = { x: WORLD_W / 2, y: WORLD_H / 2, zoom: z };
      camGoalRef.current = null;
    } else {
      camGoalRef.current = { x: WORLD_W / 2, y: WORLD_H / 2, zoom: z };
    }
    setZoomPct(Math.round(z * 100));
  };

  const focusRoom = (roomId: string) => {
    setActiveRoom(roomId);
    setFollowMe(false);
    if (roomId === "all") {
      fitAll(false);
      return;
    }
    const r = ROOMS.find((rm) => rm.id === roomId);
    if (!r) return;
    const { w, h } = viewSizeRef.current;
    const cx = (r.x + r.w / 2) * WORLD_TILE;
    const cy = (r.y + r.h / 2) * WORLD_TILE;
    const z = clampZoom(Math.min(w / (r.w * WORLD_TILE), h / (r.h * WORLD_TILE)) * 0.86);
    camGoalRef.current = { x: cx, y: cy, zoom: z };
    setZoomPct(Math.round(z * 100));
  };

  const stepZoom = (factor: number) => {
    const next = clampZoom(camRef.current.zoom * factor);
    camGoalRef.current = { x: camRef.current.x, y: camRef.current.y, zoom: next };
    setZoomPct(Math.round(next * 100));
  };

  useEffect(() => {
    const container = containerRef.current;
    const canvas = canvasRef.current;
    if (!container || !canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const staticLayer = buildStaticLayer();

    const resize = () => {
      const rect = container.getBoundingClientRect();
      const w = Math.max(100, rect.width);
      const h = Math.max(100, rect.height);
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      viewSizeRef.current = { w, h };
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      canvas.style.width = `${w}px`;
      canvas.style.height = `${h}px`;
      if (activeRoom === "all" && camRef.current.x === WORLD_W / 2 && camRef.current.y === WORLD_H / 2) {
        const z = computeFitZoom(w, h);
        camRef.current.zoom = z;
        setZoomPct(Math.round(z * 100));
      }
    };

    const ro = new ResizeObserver(resize);
    ro.observe(container);
    resize();
    fitAll(true);

    const onKeyDown = (e: KeyboardEvent) => {
      if (isTypingOrModalOpen(e.target)) return;
      const k = e.key.toLowerCase();
      if (["w", "a", "s", "d", "arrowup", "arrowdown", "arrowleft", "arrowright"].includes(k)) {
        if (keysRef.current.size === 0 && !followRef.current) {
          setFollowMe(true);
        }
        keysRef.current.add(k);
        sojolRef.current.path = [];
        camGoalRef.current = null;
      } else if (k === "x" || k === "enter") {
        if (nearbyRef.current) {
          onSelectRef.current(nearbyRef.current.id);
        }
      }
    };
    const onKeyUp = (e: KeyboardEvent) => {
      keysRef.current.delete(e.key.toLowerCase());
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);

    let raf = 0;
    let lastTime = performance.now();
    let tick = 0;
    let lastZoomReport = 0;

    const frame = (now: number) => {
      const dt = Math.min(0.05, Math.max(0.001, (now - lastTime) / 1000));
      lastTime = now;
      tick += 1;

      const solid = solidRef.current;
      const sojol = sojolRef.current;
      const keys = keysRef.current;

      // 1. Update Sojol movement (WASD / Arrows or BFS click-path)
      let vx = 0;
      let vy = 0;
      if (keys.has("w") || keys.has("arrowup")) vy -= 1;
      if (keys.has("s") || keys.has("arrowdown")) vy += 1;
      if (keys.has("a") || keys.has("arrowleft")) vx -= 1;
      if (keys.has("d") || keys.has("arrowright")) vx += 1;

      const playerSpeed = 4 * WORLD_TILE * dt;
      if (vx !== 0 || vy !== 0) {
        const len = Math.hypot(vx, vy);
        const dx = (vx / len) * playerSpeed;
        const dy = (vy / len) * playerSpeed;
        sojol.moving = true;
        if (Math.abs(vx) >= Math.abs(vy)) {
          sojol.facing = vx < 0 ? "left" : "right";
        } else {
          sojol.facing = vy < 0 ? "up" : "down";
        }
        const curTile = { x: Math.floor(sojol.x / WORLD_TILE), y: Math.floor(sojol.y / WORLD_TILE) };
        const tryX = sojol.x + dx;
        const nextTileX = { x: Math.floor(tryX / WORLD_TILE), y: curTile.y };
        if (
          tryX > 8 &&
          tryX < WORLD_W - 8 &&
          (nextTileX.x === curTile.x || canStep(curTile, nextTileX, solid))
        ) {
          sojol.x = tryX;
        }
        const curTile2 = { x: Math.floor(sojol.x / WORLD_TILE), y: Math.floor(sojol.y / WORLD_TILE) };
        const tryY = sojol.y + dy;
        const nextTileY = { x: curTile2.x, y: Math.floor(tryY / WORLD_TILE) };
        if (
          tryY > 12 &&
          tryY < WORLD_H - 6 &&
          (nextTileY.y === curTile2.y || canStep(curTile2, nextTileY, solid))
        ) {
          sojol.y = tryY;
        }
      } else if (sojol.path.length > 0) {
        const tgt = tileCenter(sojol.path[0].x, sojol.path[0].y);
        const dx = tgt.x - sojol.x;
        const dy = tgt.y - sojol.y;
        const dist = Math.hypot(dx, dy);
        if (dist <= playerSpeed + 1) {
          sojol.x = tgt.x;
          sojol.y = tgt.y;
          sojol.path.shift();
        } else {
          sojol.x += (dx / dist) * playerSpeed;
          sojol.y += (dy / dist) * playerSpeed;
          if (Math.abs(dx) >= Math.abs(dy)) sojol.facing = dx < 0 ? "left" : "right";
          else sojol.facing = dy < 0 ? "up" : "down";
        }
        sojol.moving = true;
      } else {
        sojol.moving = false;
      }

      // 2. Update AI Agents along BFS paths (with radial offset for shared target tiles)
      const currentAgents = agentsRef.current;
      const targetBuckets = new Map<string, number>();
      const agentTargets: { agent: Agent; tile: TilePos; offsetIdx: number; bucketSize: number }[] = [];
      currentAgents.forEach((a, i) => {
        const tile = agentTargetTile(a, i);
        const k = tileKey(tile.x, tile.y);
        const c = targetBuckets.get(k) ?? 0;
        targetBuckets.set(k, c + 1);
        agentTargets.push({ agent: a, tile, offsetIdx: c, bucketSize: 1 });
      });
      for (const item of agentTargets) {
        item.bucketSize = targetBuckets.get(tileKey(item.tile.x, item.tile.y)) ?? 1;
      }

      const activeDeskSeats = new Set<string>();
      const agentSpeed = 3 * WORLD_TILE * dt;

      for (const item of agentTargets) {
        const { agent, tile, offsetIdx, bucketSize } = item;
        if (agent.state === "coding" || agent.state === "reviewing") {
          activeDeskSeats.add(tileKey(agent.desk_x, agent.desk_y));
        }
        const tk = tileKey(tile.x, tile.y);
        let actor = actorsRef.current[agent.id];
        if (!actor) {
          const c = tileCenter(tile.x, tile.y);
          actor = { x: c.x, y: c.y, facing: "down", targetTileKey: tk, path: [] };
          actorsRef.current[agent.id] = actor;
        } else if (actor.targetTileKey !== tk) {
          const curTile = { x: Math.floor(actor.x / WORLD_TILE), y: Math.floor(actor.y / WORLD_TILE) };
          actor.path = findPath(curTile, tile, solid);
          actor.targetTileKey = tk;
        }

        if (actor.path.length > 0) {
          const tgt = tileCenter(actor.path[0].x, actor.path[0].y);
          const dx = tgt.x - actor.x;
          const dy = tgt.y - actor.y;
          const dist = Math.hypot(dx, dy);
          if (dist <= agentSpeed + 1) {
            actor.x = tgt.x;
            actor.y = tgt.y;
            actor.path.shift();
          } else {
            actor.x += (dx / dist) * agentSpeed;
            actor.y += (dy / dist) * agentSpeed;
            if (Math.abs(dx) >= Math.abs(dy)) actor.facing = dx < 0 ? "left" : "right";
            else actor.facing = dy < 0 ? "up" : "down";
          }
        } else {
          // Gentle radial spacing when sharing a tile
          const base = tileCenter(tile.x, tile.y);
          const ox = bucketSize > 1 ? Math.cos((offsetIdx * Math.PI * 2) / bucketSize) * 10 : 0;
          const oy = bucketSize > 1 ? Math.sin((offsetIdx * Math.PI * 2) / bucketSize) * 6 : 0;
          actor.x += (base.x + ox - actor.x) * 0.14;
          actor.y += (base.y + oy - actor.y) * 0.14;
          actor.facing = "down";
        }
      }

      // 3. Proximity detection (2.5 tiles around Sojol)
      let nearest: { id: string; role: string; dist: number } | null = null;
      const proxRadius = 2.5 * WORLD_TILE;
      for (const a of currentAgents) {
        const actor = actorsRef.current[a.id];
        if (!actor) continue;
        const d = Math.hypot(actor.x - sojol.x, actor.y - sojol.y);
        if (d <= proxRadius && (!nearest || d < nearest.dist)) {
          nearest = { id: a.id, role: a.role, dist: d };
        }
      }
      const nextNear = nearest ? { id: nearest.id, role: nearest.role } : null;
      if (nextNear?.id !== nearbyRef.current?.id) {
        nearbyRef.current = nextNear;
        setNearbyAgent(nextNear);
      }

      // 4. Camera smoothing
      const cam = camRef.current;
      if (camGoalRef.current) {
        const g = camGoalRef.current;
        cam.x += (g.x - cam.x) * 0.14;
        cam.y += (g.y - cam.y) * 0.14;
        cam.zoom += (g.zoom - cam.zoom) * 0.14;
        if (
          Math.abs(g.x - cam.x) < 0.6 &&
          Math.abs(g.y - cam.y) < 0.6 &&
          Math.abs(g.zoom - cam.zoom) < 0.004
        ) {
          cam.x = g.x;
          cam.y = g.y;
          cam.zoom = g.zoom;
          camGoalRef.current = null;
        }
      } else if (followRef.current) {
        cam.x += (sojol.x - cam.x) * 0.1;
        cam.y += (sojol.y - cam.y) * 0.1;
      }

      if (now - lastZoomReport > 140) {
        lastZoomReport = now;
        const pct = Math.round(cam.zoom * 100);
        setZoomPct((prev) => (prev === pct ? prev : pct));
      }

      // 5. Render world layer
      const { w: cssW, h: cssH } = viewSizeRef.current;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.fillStyle = "#5aa433";
      ctx.fillRect(0, 0, cssW, cssH);

      const toScreenX = (wx: number) => (wx - cam.x) * cam.zoom + cssW / 2;
      const toScreenY = (wy: number) => (wy - cam.y) * cam.zoom + cssH / 2;

      ctx.save();
      ctx.translate(cssW / 2 - cam.x * cam.zoom, cssH / 2 - cam.y * cam.zoom);
      ctx.scale(cam.zoom, cam.zoom);
      ctx.imageSmoothingEnabled = true;
      ctx.drawImage(staticLayer, 0, 0, WORLD_W, WORLD_H);

      drawDynamicProps(ctx, tick, activeDeskSeats);

      // Subtle dashed proximity circle around Sojol
      ctx.save();
      ctx.strokeStyle = nearbyRef.current
        ? "rgba(108, 114, 255, 0.55)"
        : "rgba(255, 255, 255, 0.35)";
      ctx.lineWidth = 1.5 / Math.max(0.6, cam.zoom);
      ctx.setLineDash([5, 5]);
      ctx.beginPath();
      ctx.arc(sojol.x, sojol.y - 10, proxRadius, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();

      // Draw all characters depth-sorted by feet Y
      const drawList: { y: number; draw: () => void }[] = [
        {
          y: sojol.y,
          draw: () =>
            drawAvatar(ctx, sojol.x, sojol.y, {
              id: "sojol-ceo",
              role: "Founder & CEO",
              shirtColor: "#7c3aed",
              facing: sojol.facing,
              moving: sojol.moving,
              selected: false,
              needsHuman: false,
              isSojol: true,
              tick,
            }),
        },
      ];

      for (const a of currentAgents) {
        const actor = actorsRef.current[a.id];
        if (!actor) continue;
        const moving = actor.path.length > 0;
        const isSel = selectedRef.current === a.id || nearbyRef.current?.id === a.id;
        drawList.push({
          y: actor.y,
          draw: () =>
            drawAvatar(ctx, actor.x, actor.y, {
              id: a.id,
              role: a.role,
              shirtColor: a.color,
              facing: actor.facing,
              moving,
              selected: isSel,
              needsHuman: a.state === "needs_human",
              tick,
            }),
        });
      }
      drawList.sort((a, b) => a.y - b.y);
      for (const item of drawList) item.draw();
      ctx.restore();

      // 6. Screen-space crisp text layer (constant readable size at any zoom)
      if (cam.zoom * WORLD_TILE >= 18) {
        for (const r of ROOMS) {
          if (r.id === "lobby") continue;
          const sx = toScreenX(r.x * WORLD_TILE + 8);
          const sy = toScreenY(r.y * WORLD_TILE + 24);
          if (sx > cssW + 80 || sy > cssH + 30 || sx < -140 || sy < -30) continue;
          const text = `${r.icon} ${r.shortLabel}`;
          ctx.font = "700 11px ui-sans-serif, system-ui, sans-serif";
          const tw = ctx.measureText(text).width + 14;
          ctx.fillStyle = "rgba(20, 22, 40, 0.84)";
          ctx.beginPath();
          ctx.roundRect(sx, sy, tw, 20, 6);
          ctx.fill();
          ctx.strokeStyle = "rgba(255,255,255,0.18)";
          ctx.lineWidth = 1;
          ctx.stroke();
          ctx.fillStyle = "#f8fafc";
          ctx.textBaseline = "middle";
          ctx.fillText(text, sx + 7, sy + 10.5);
        }
      }

      // Name tags & speech bubbles
      const hits: { id: string; x: number; y: number; w: number; h: number }[] = [];
      for (const a of currentAgents) {
        const actor = actorsRef.current[a.id];
        if (!actor) continue;
        const sx = toScreenX(actor.x);
        const sy = toScreenY(actor.y);
        if (sx < -80 || sx > cssW + 80 || sy < -80 || sy > cssH + 60) continue;
        const tag = drawRoundedPill(ctx, sx, sy + 4, shortRoleLabel(a.role), {
          bg:
            selectedRef.current === a.id
              ? "rgba(48, 54, 102, 0.96)"
              : "rgba(20, 22, 40, 0.88)",
          border:
            selectedRef.current === a.id ? "#fde047" : "rgba(255,255,255,0.16)",
          textColor: "#ffffff",
          dotColor: statusDotColor(a.state),
          font: "600 12px ui-sans-serif, system-ui, sans-serif",
        });
        hits.push({ id: a.id, ...tag });

        if (a.state !== "idle" || a.status_text === "Need Sojol!") {
          const headY = toScreenY(actor.y - 36);
          if (a.state === "needs_human") {
            const bobY = Math.sin(tick * 0.22) * 3;
            drawSpeechBubble(ctx, sx, headY + bobY, "⚠ Need Sojol!", {
              bg: "#ff5c7a",
              border: "#fecdd3",
              textColor: "#ffffff",
              font: "700 12px ui-sans-serif, system-ui, sans-serif",
            });
          } else if (a.state === "handover") {
            drawSpeechBubble(ctx, sx, headY, "✓ Ready!", {
              bg: "#06d6a0",
              border: "#d1fae5",
              textColor: "#062c22",
              font: "700 12px ui-sans-serif, system-ui, sans-serif",
            });
          } else {
            drawSpeechBubble(ctx, sx, headY, a.status_text.slice(0, 26), {
              bg: "#ffffff",
              border: "#cbd5e1",
              textColor: "#1e293b",
              font: "600 12px ui-sans-serif, system-ui, sans-serif",
            });
          }
        }
      }
      tagHitsRef.current = hits;

      // Sojol's gold-bordered name tag
      drawRoundedPill(ctx, toScreenX(sojol.x), toScreenY(sojol.y) + 4, "Sojol (You)", {
        bg: "rgba(38, 28, 72, 0.94)",
        border: "#fbbf24",
        textColor: "#ffffff",
        dotColor: "#06d6a0",
        font: "700 12px ui-sans-serif, system-ui, sans-serif",
      });

      // 7. Minimap
      const mini = miniRef.current;
      if (mini) {
        const mctx = mini.getContext("2d");
        if (mctx) {
          const sx = MINI_W / WORLD_W;
          const sy = MINI_H / WORLD_H;
          mctx.fillStyle = "#5aa433";
          mctx.fillRect(0, 0, MINI_W, MINI_H);
          for (const r of ROOMS) {
            mctx.fillStyle =
              r.id === "boss_desk" || r.id === "design_studio" || r.id === "lounge"
                ? "#c89f6e"
                : r.id === "meeting_room"
                ? "#8fa3bf"
                : r.id === "engineering"
                ? "#e3e9f0"
                : r.id === "qa_lab"
                ? "#5fb3a8"
                : r.id === "devops_ops"
                ? "#3b4466"
                : "#efe7dc";
            mctx.fillRect(
              r.x * WORLD_TILE * sx,
              r.y * WORLD_TILE * sy,
              r.w * WORLD_TILE * sx,
              r.h * WORLD_TILE * sy
            );
          }
          for (const a of currentAgents) {
            const actor = actorsRef.current[a.id];
            if (!actor) continue;
            mctx.fillStyle = a.color;
            mctx.beginPath();
            mctx.arc(actor.x * sx, actor.y * sy, 2.3, 0, Math.PI * 2);
            mctx.fill();
          }
          // Sojol crown dot
          mctx.fillStyle = "#fbbf24";
          mctx.beginPath();
          mctx.arc(sojol.x * sx, sojol.y * sy, 3.2, 0, Math.PI * 2);
          mctx.fill();
          mctx.strokeStyle = "#1e1b4b";
          mctx.lineWidth = 1;
          mctx.stroke();

          // Camera viewport rectangle
          const vx0 = (cam.x - cssW / (2 * cam.zoom)) * sx;
          const vy0 = (cam.y - cssH / (2 * cam.zoom)) * sy;
          const vw = (cssW / cam.zoom) * sx;
          const vh = (cssH / cam.zoom) * sy;
          mctx.strokeStyle = "#ffffff";
          mctx.lineWidth = 1.5;
          mctx.strokeRect(vx0, vy0, vw, vh);
        }
      }

      raf = window.requestAnimationFrame(frame);
    };

    raf = window.requestAnimationFrame(frame);
    return () => {
      window.cancelAnimationFrame(raf);
      ro.disconnect();
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
    };
  }, []);

  const toLocalCss = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const rect = canvasRef.current!.getBoundingClientRect();
    return { lx: e.clientX - rect.left, ly: e.clientY - rect.top };
  };

  const toWorld = (lx: number, ly: number) => {
    const { w, h } = viewSizeRef.current;
    const cam = camRef.current;
    return {
      wx: (lx - w / 2) / cam.zoom + cam.x,
      wy: (ly - h / 2) / cam.zoom + cam.y,
    };
  };

  const hitTestAgent = (lx: number, ly: number): Agent | null => {
    // Check crisp name tags first
    for (let i = tagHitsRef.current.length - 1; i >= 0; i--) {
      const h = tagHitsRef.current[i];
      if (lx >= h.x && lx <= h.x + h.w && ly >= h.y && ly <= h.y + h.h) {
        return agentsRef.current.find((a) => a.id === h.id) ?? null;
      }
    }
    // Then check avatar bodies (feet within 18 world px)
    const { wx, wy } = toWorld(lx, ly);
    for (const a of agentsRef.current) {
      const actor = actorsRef.current[a.id];
      if (!actor) continue;
      if (Math.hypot(wx - actor.x, wy - (actor.y - 12)) < 20) {
        return a;
      }
    }
    return null;
  };

  const handleWheel = (e: React.WheelEvent<HTMLCanvasElement>) => {
    e.preventDefault();
    const { lx, ly } = toLocalCss(e);
    const { w, h } = viewSizeRef.current;
    const cam = camRef.current;
    const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
    const nextZoom = clampZoom(cam.zoom * factor);
    const wx = (lx - w / 2) / cam.zoom + cam.x;
    const wy = (ly - h / 2) / cam.zoom + cam.y;
    cam.x = wx - (lx - w / 2) / nextZoom;
    cam.y = wy - (ly - h / 2) / nextZoom;
    cam.zoom = nextZoom;
    camGoalRef.current = null;
    setZoomPct(Math.round(nextZoom * 100));
  };

  const handleMouseDown = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (e.button !== 0) return;
    dragRef.current = {
      active: true,
      startX: e.clientX,
      startY: e.clientY,
      camX: camRef.current.x,
      camY: camRef.current.y,
      moved: false,
    };
  };

  const handleMouseMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (dragRef.current.active) {
      const dx = e.clientX - dragRef.current.startX;
      const dy = e.clientY - dragRef.current.startY;
      if (Math.hypot(dx, dy) > 4) {
        dragRef.current.moved = true;
        setFollowMe(false);
        camGoalRef.current = null;
        camRef.current.x = dragRef.current.camX - dx / camRef.current.zoom;
        camRef.current.y = dragRef.current.camY - dy / camRef.current.zoom;
        return;
      }
    }
    const { lx, ly } = toLocalCss(e);
    const hit = hitTestAgent(lx, ly);
    if (hit) {
      setHovered({ role: hit.role, status: hit.status_text, x: lx, y: ly });
    } else {
      setHovered(null);
    }
  };

  const handleMouseUp = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (!dragRef.current.active) return;
    const wasDrag = dragRef.current.moved;
    dragRef.current.active = false;
    if (wasDrag) return;
    const { lx, ly } = toLocalCss(e);
    const hit = hitTestAgent(lx, ly);
    if (hit) {
      onSelectRef.current(hit.id);
      return;
    }
    const { wx, wy } = toWorld(lx, ly);
    const goal = { x: Math.floor(wx / WORLD_TILE), y: Math.floor(wy / WORLD_TILE) };
    const start = {
      x: Math.floor(sojolRef.current.x / WORLD_TILE),
      y: Math.floor(sojolRef.current.y / WORLD_TILE),
    };
    sojolRef.current.path = findPath(start, goal, solidRef.current);
  };

  const handleMinimapClick = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const rect = miniRef.current!.getBoundingClientRect();
    const wx = ((e.clientX - rect.left) / MINI_W) * WORLD_W;
    const wy = ((e.clientY - rect.top) / MINI_H) * WORLD_H;
    setFollowMe(false);
    camGoalRef.current = { x: wx, y: wy, zoom: camRef.current.zoom };
  };

  return (
    <div
      ref={containerRef}
      className="gather-text relative h-full w-full flex-1 overflow-hidden bg-gather-bg select-none"
    >
      <canvas
        ref={canvasRef}
        onWheel={handleWheel}
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={handleMouseUp}
        onMouseLeave={() => {
          dragRef.current.active = false;
          setHovered(null);
        }}
        className="block cursor-grab active:cursor-grabbing"
      />

      {/* Top-Left Room Jump Pills */}
      <div className="absolute left-3 top-3 z-20 flex max-w-[78%] flex-wrap gap-1 rounded-xl border border-gather-line bg-gather-panel/90 p-1.5 shadow-xl backdrop-blur-md">
        {ROOM_PILLS.map((rm) => (
          <button
            key={rm.id}
            type="button"
            onClick={() => focusRoom(rm.id)}
            className={`rounded-lg px-2.5 py-1 text-[11px] font-semibold transition ${
              activeRoom === rm.id
                ? "bg-gather-accent text-white shadow"
                : "text-gather-muted hover:bg-gather-raised hover:text-white"
            }`}
          >
            {rm.label}
          </button>
        ))}
      </div>

      {/* Hover Tooltip */}
      {hovered && (
        <div
          className="pointer-events-none absolute z-30 -translate-x-1/2 -translate-y-full rounded-xl border border-gather-line bg-gather-panel/95 px-3 py-1.5 text-xs shadow-xl backdrop-blur"
          style={{ left: hovered.x, top: Math.max(54, hovered.y - 18) }}
        >
          <p className="font-bold text-white">{hovered.role}</p>
          <p className="text-[11px] text-gather-mint">{hovered.status}</p>
        </div>
      )}

      {/* Proximity Talk Hint Pill */}
      {nearbyAgent && (
        <button
          type="button"
          onClick={() => onSelectRef.current(nearbyAgent.id)}
          className="absolute bottom-[4.75rem] left-1/2 z-20 -translate-x-1/2 rounded-full border border-gather-accent/80 bg-gather-panel/95 px-4 py-1.5 text-xs font-medium text-white shadow-xl backdrop-blur-md transition hover:bg-gather-raised"
        >
          Press <kbd className="mx-1 rounded bg-gather-raised px-1.5 py-0.5 font-bold text-amber-300">X</kbd> to talk to{" "}
          <span className="font-bold text-gather-mint">{nearbyAgent.role}</span>
        </button>
      )}

      {/* Bottom-Centre Gather Dock */}
      <div className="absolute bottom-3 left-1/2 z-20 flex -translate-x-1/2 items-center gap-2 rounded-2xl border border-gather-line bg-gather-panel/95 px-3 py-2 text-xs text-slate-100 shadow-2xl backdrop-blur-md">
        <div className="flex items-center gap-2 pr-2">
          <span className="flex h-7 w-7 items-center justify-center rounded-full border border-amber-400 bg-violet-700 text-sm">
            👑
          </span>
          <div className="leading-tight">
            <p className="text-xs font-bold text-white">Sojol</p>
            <p className="flex items-center gap-1 text-[10px] text-gather-mint">
              <span className="h-1.5 w-1.5 rounded-full bg-gather-mint" />
              Available
            </p>
          </div>
        </div>

        <span className="h-6 w-px bg-gather-line" />

        <div className="flex items-center gap-1">
          <button
            type="button"
            aria-label="Zoom out"
            onClick={() => stepZoom(1 / 1.15)}
            className="rounded-lg bg-gather-raised px-2 py-1 font-bold hover:bg-gather-line"
          >
            −
          </button>
          <span className="min-w-[42px] text-center font-mono text-[11px] text-gather-muted">
            {zoomPct}%
          </span>
          <button
            type="button"
            aria-label="Zoom in"
            onClick={() => stepZoom(1.15)}
            className="rounded-lg bg-gather-raised px-2 py-1 font-bold hover:bg-gather-line"
          >
            +
          </button>
          <button
            type="button"
            onClick={() => fitAll(false)}
            className="ml-1 rounded-lg bg-gather-raised px-2.5 py-1 text-[11px] font-semibold hover:bg-gather-line"
          >
            Fit
          </button>
          <button
            type="button"
            onClick={() => setFollowMe((v) => !v)}
            className={`rounded-lg px-2.5 py-1 text-[11px] font-semibold transition ${
              followMe
                ? "bg-gather-accent text-white"
                : "bg-gather-raised text-gather-muted hover:bg-gather-line hover:text-white"
            }`}
          >
            Follow me
          </button>
        </div>

        {rightSlot && (
          <>
            <span className="h-6 w-px bg-gather-line" />
            {rightSlot}
          </>
        )}
      </div>

      {/* Bottom-Right Minimap */}
      <div className="absolute bottom-3 right-3 z-20 overflow-hidden rounded-xl border border-gather-line bg-gather-panel/90 p-1 shadow-2xl backdrop-blur-md">
        <canvas
          ref={miniRef}
          width={MINI_W}
          height={MINI_H}
          onClick={handleMinimapClick}
          title="Click to jump camera"
          className="block cursor-pointer rounded-lg"
        />
      </div>
    </div>
  );
}
