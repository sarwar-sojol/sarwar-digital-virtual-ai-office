import type { Agent } from "../../lib/officeApi";
import { MAP_COLS, MAP_ROWS, ROOMS, ROOM_WAYPOINTS } from "../map";

export const WORLD_TILE = 32;
export const WORLD_W = MAP_COLS * WORLD_TILE; // 960
export const WORLD_H = MAP_ROWS * WORLD_TILE; // 576
export const SOJOL_START = { x: 4, y: 4 };

export interface TilePos {
  x: number;
  y: number;
}

export interface DoorSpec {
  id: string;
  a: TilePos; // inside tile
  b: TilePos; // corridor tile
  roomId: string;
  side: "top" | "bottom" | "left" | "right";
}

export function tileKey(x: number, y: number): string {
  return `${x},${y}`;
}

export function inBounds(x: number, y: number): boolean {
  return x >= 0 && y >= 0 && x < MAP_COLS && y < MAP_ROWS;
}

/** Room ID containing tile (tx, ty), or "corridor" if in the walkway gap. */
export function regionAt(tx: number, ty: number): string {
  for (const r of ROOMS) {
    if (tx >= r.x && tx < r.x + r.w && ty >= r.y && ty < r.y + r.h) {
      return r.id;
    }
  }
  return "corridor";
}

/**
 * 2-tile doorway openings connecting every room to an adjacent corridor tile.
 * Each room has at least one 2-tile opening facing a corridor gap tile.
 */
export const DOORS: DoorSpec[] = [
  // Boss Executive Suite (x:1..8, y:1..5) -> bottom corridor y:6
  { id: "boss-1", a: { x: 4, y: 5 }, b: { x: 4, y: 6 }, roomId: "boss_desk", side: "bottom" },
  { id: "boss-2", a: { x: 5, y: 5 }, b: { x: 5, y: 6 }, roomId: "boss_desk", side: "bottom" },

  // War & Meeting Room (x:10..19, y:1..5) -> bottom corridor y:6
  { id: "meet-1", a: { x: 14, y: 5 }, b: { x: 14, y: 6 }, roomId: "meeting_room", side: "bottom" },
  { id: "meet-2", a: { x: 15, y: 5 }, b: { x: 15, y: 6 }, roomId: "meeting_room", side: "bottom" },

  // Design & Docs Studio (x:21..28, y:1..5) -> bottom corridor y:6
  { id: "design-1", a: { x: 24, y: 5 }, b: { x: 24, y: 6 }, roomId: "design_studio", side: "bottom" },
  { id: "design-2", a: { x: 25, y: 5 }, b: { x: 25, y: 6 }, roomId: "design_studio", side: "bottom" },

  // Engineering Floor (x:1..15, y:7..13) -> top corridor y:6 & right corridor x:16
  { id: "eng-top-1", a: { x: 7, y: 7 }, b: { x: 7, y: 6 }, roomId: "engineering", side: "top" },
  { id: "eng-top-2", a: { x: 8, y: 7 }, b: { x: 8, y: 6 }, roomId: "engineering", side: "top" },
  { id: "eng-right-1", a: { x: 15, y: 10 }, b: { x: 16, y: 10 }, roomId: "engineering", side: "right" },
  { id: "eng-right-2", a: { x: 15, y: 11 }, b: { x: 16, y: 11 }, roomId: "engineering", side: "right" },
  // Engineering Floor -> bottom corridor y:14 (towards lobby)
  { id: "eng-bot-1", a: { x: 7, y: 13 }, b: { x: 7, y: 14 }, roomId: "engineering", side: "bottom" },
  { id: "eng-bot-2", a: { x: 8, y: 13 }, b: { x: 8, y: 14 }, roomId: "engineering", side: "bottom" },

  // QA & Security Lab (x:17..22, y:7..11) -> left corridor x:16 & bottom corridor y:12
  { id: "qa-left-1", a: { x: 17, y: 9 }, b: { x: 16, y: 9 }, roomId: "qa_lab", side: "left" },
  { id: "qa-left-2", a: { x: 17, y: 10 }, b: { x: 16, y: 10 }, roomId: "qa_lab", side: "left" },
  { id: "qa-bot-1", a: { x: 19, y: 11 }, b: { x: 19, y: 12 }, roomId: "qa_lab", side: "bottom" },
  { id: "qa-bot-2", a: { x: 20, y: 11 }, b: { x: 20, y: 12 }, roomId: "qa_lab", side: "bottom" },

  // DevOps & Server Ops (x:24..28, y:7..11) -> bottom corridor y:12 & top corridor y:6
  { id: "ops-top-1", a: { x: 25, y: 7 }, b: { x: 25, y: 6 }, roomId: "devops_ops", side: "top" },
  { id: "ops-top-2", a: { x: 26, y: 7 }, b: { x: 26, y: 6 }, roomId: "devops_ops", side: "top" },
  { id: "ops-bot-1", a: { x: 25, y: 11 }, b: { x: 25, y: 12 }, roomId: "devops_ops", side: "bottom" },
  { id: "ops-bot-2", a: { x: 26, y: 11 }, b: { x: 26, y: 12 }, roomId: "devops_ops", side: "bottom" },

  // Café & Game Lounge (x:17..28, y:13..16) -> top corridor y:12 & left corridor x:16
  { id: "lounge-top-1", a: { x: 20, y: 13 }, b: { x: 20, y: 12 }, roomId: "lounge", side: "top" },
  { id: "lounge-top-2", a: { x: 21, y: 13 }, b: { x: 21, y: 12 }, roomId: "lounge", side: "top" },
  { id: "lounge-left-1", a: { x: 17, y: 14 }, b: { x: 16, y: 14 }, roomId: "lounge", side: "left" },
  { id: "lounge-left-2", a: { x: 17, y: 15 }, b: { x: 16, y: 15 }, roomId: "lounge", side: "left" },

  // Sarwar Digital HQ Lobby (x:1..15, y:15..16) -> top corridor y:14 & right corridor x:16
  { id: "lobby-top-1", a: { x: 7, y: 15 }, b: { x: 7, y: 14 }, roomId: "lobby", side: "top" },
  { id: "lobby-top-2", a: { x: 8, y: 15 }, b: { x: 8, y: 14 }, roomId: "lobby", side: "top" },
  { id: "lobby-right-1", a: { x: 15, y: 15 }, b: { x: 16, y: 15 }, roomId: "lobby", side: "right" },
  { id: "lobby-right-2", a: { x: 15, y: 16 }, b: { x: 16, y: 16 }, roomId: "lobby", side: "right" },
];

const DOOR_EDGE_SET = new Set<string>();
for (const d of DOORS) {
  DOOR_EDGE_SET.add(`${d.a.x},${d.a.y}|${d.b.x},${d.b.y}`);
  DOOR_EDGE_SET.add(`${d.b.x},${d.b.y}|${d.a.x},${d.a.y}`);
}

export function isDoorEdge(a: TilePos, b: TilePos): boolean {
  return DOOR_EDGE_SET.has(`${a.x},${a.y}|${b.x},${b.y}`);
}

/**
 * Default desk coordinates for the 15 seeded role-named agents.
 * Seat tiles (desk_x, desk_y) stay walkable; desks sit immediately above at (desk_x, desk_y - 1).
 */
export const STATIC_DESK_ANCHORS: TilePos[] = [
  // Design & Docs Studio
  { x: 23, y: 3 },
  { x: 26, y: 3 },
  // Engineering Floor
  { x: 3, y: 9 },
  { x: 6, y: 9 },
  { x: 9, y: 9 },
  { x: 12, y: 9 },
  { x: 3, y: 12 },
  { x: 6, y: 12 },
  { x: 9, y: 12 },
  // QA & Security Lab
  { x: 18, y: 9 },
  { x: 21, y: 9 },
  // DevOps & Server Ops
  { x: 25, y: 9 },
];

/**
 * Solid furniture tiles that characters cannot walk through.
 * Carefully placed so every seat tile, doorway, and ROOM_WAYPOINT stays reachable.
 */
export const SOLID_TILES = new Set<string>();

function markSolid(x: number, y: number, w = 1, h = 1) {
  for (let dx = 0; dx < w; dx++) {
    for (let dy = 0; dy < h; dy++) {
      SOLID_TILES.add(tileKey(x + dx, y + dy));
    }
  }
}

// Boss Executive Suite: executive desk & bookshelf (keeps y=4,3.8 walkable)
markSolid(3, 2, 3, 1); // Boss executive desk
markSolid(7, 1, 2, 1); // Bookshelf

// War & Meeting Room: conference table (y=3, x=12..17; keeps y=2 & y=4 walkable!)
markSolid(12, 3, 6, 1);

// Design & Docs Studio desks (above seats 23,3 and 26,3)
markSolid(23, 2, 2, 1);
markSolid(26, 2, 2, 1);

// Engineering Floor desks (above seats)
for (const d of [
  { x: 3, y: 9 },
  { x: 6, y: 9 },
  { x: 9, y: 9 },
  { x: 12, y: 9 },
  { x: 3, y: 12 },
  { x: 6, y: 12 },
  { x: 9, y: 12 },
]) {
  markSolid(d.x, d.y - 1, 2, 1);
}

// QA & Security Lab desks (above seats 18,9 and 21,9)
markSolid(18, 8, 2, 1);
markSolid(21, 8, 2, 1);

// DevOps & Server Ops: server racks row along top wall (y=8, leaving y=7 door edge clear at x=25..26 -> put racks at y=8 x=27..28 & x=24)
markSolid(24, 8, 1, 1);
markSolid(27, 8, 2, 1);

// Café & Game Lounge: coffee bar, sofa, arcade, ping-pong (keeps y=15 walkable!)
markSolid(18, 14, 2, 1); // Espresso bar
markSolid(21, 14, 3, 1); // Cozy sofa
markSolid(25, 14, 1, 1); // Retro arcade
markSolid(27, 14, 2, 1); // Ping-pong table

// Add dynamic desk blockers for newly hired agents (never blocks an existing seat tile)
export function buildSolidSet(agents: Agent[]): Set<string> {
  const seatSet = new Set(agents.map((a) => tileKey(a.desk_x, a.desk_y)));
  const out = new Set(SOLID_TILES);
  for (const a of agents) {
    const r = regionAt(a.desk_x, a.desk_y);
    if (r === "engineering" || r === "design_studio" || r === "qa_lab") {
      const candidates: TilePos[] = [
        { x: a.desk_x, y: a.desk_y - 1 },
        { x: a.desk_x + 1, y: a.desk_y - 1 },
      ];
      for (const c of candidates) {
        if (!inBounds(c.x, c.y)) continue;
        if (regionAt(c.x, c.y) !== r) continue;
        const k = tileKey(c.x, c.y);
        if (seatSet.has(k)) continue;
        // Don't block doorway inside tiles
        if (DOORS.some((d) => d.a.x === c.x && d.a.y === c.y)) continue;
        out.add(k);
      }
    }
  }
  return out;
}

export function isSolidTile(x: number, y: number, solid: Set<string> = SOLID_TILES): boolean {
  return !inBounds(x, y) || solid.has(tileKey(x, y));
}

export function canStep(
  a: TilePos,
  b: TilePos,
  solid: Set<string> = SOLID_TILES
): boolean {
  if (!inBounds(b.x, b.y)) return false;
  if (Math.abs(a.x - b.x) + Math.abs(a.y - b.y) !== 1) return false;
  if (solid.has(tileKey(b.x, b.y))) return false;
  const regA = regionAt(a.x, a.y);
  const regB = regionAt(b.x, b.y);
  if (regA !== regB) {
    return isDoorEdge(a, b);
  }
  return true;
}

const DIRS: TilePos[] = [
  { x: 1, y: 0 },
  { x: -1, y: 0 },
  { x: 0, y: 1 },
  { x: 0, y: -1 },
];

/**
 * BFS pathfinding over the 30x18 office grid.
 * If the exact target is unreachable, returns a path to the nearest reachable tile.
 */
export function findPath(
  from: TilePos,
  to: TilePos,
  solid: Set<string> = SOLID_TILES
): TilePos[] {
  const start: TilePos = {
    x: Math.max(0, Math.min(MAP_COLS - 1, Math.round(from.x))),
    y: Math.max(0, Math.min(MAP_ROWS - 1, Math.round(from.y))),
  };
  const goal: TilePos = {
    x: Math.max(0, Math.min(MAP_COLS - 1, Math.round(to.x))),
    y: Math.max(0, Math.min(MAP_ROWS - 1, Math.round(to.y))),
  };
  if (start.x === goal.x && start.y === goal.y) return [];

  const queue: TilePos[] = [start];
  const visited = new Set<string>([tileKey(start.x, start.y)]);
  const parent = new Map<string, TilePos | null>();
  parent.set(tileKey(start.x, start.y), null);

  let bestNode = start;
  let bestDist = Math.abs(start.x - goal.x) + Math.abs(start.y - goal.y);
  let found = false;

  while (queue.length > 0) {
    const cur = queue.shift()!;
    if (cur.x === goal.x && cur.y === goal.y) {
      bestNode = cur;
      found = true;
      break;
    }
    for (const d of DIRS) {
      const nxt = { x: cur.x + d.x, y: cur.y + d.y };
      const nk = tileKey(nxt.x, nxt.y);
      if (visited.has(nk)) continue;
      if (!canStep(cur, nxt, solid)) continue;
      visited.add(nk);
      parent.set(nk, cur);
      queue.push(nxt);
      const dist = Math.abs(nxt.x - goal.x) + Math.abs(nxt.y - goal.y);
      if (dist < bestDist) {
        bestDist = dist;
        bestNode = nxt;
      }
    }
  }

  const target = found ? goal : bestNode;
  const path: TilePos[] = [];
  let cursor: TilePos | null = target;
  while (cursor && !(cursor.x === start.x && cursor.y === start.y)) {
    path.push(cursor);
    cursor = parent.get(tileKey(cursor.x, cursor.y)) ?? null;
  }
  path.reverse();
  return path;
}

export function homeRoomOf(agent: Agent): string {
  return regionAt(agent.desk_x, agent.desk_y);
}

export function agentTargetTile(agent: Agent, idx: number): TilePos {
  const home = homeRoomOf(agent);
  if (agent.room === home) {
    return { x: agent.desk_x, y: agent.desk_y };
  }
  const wps = ROOM_WAYPOINTS[agent.room];
  if (wps && wps.length > 0) {
    const wp = wps[idx % wps.length];
    return { x: Math.floor(wp.x), y: Math.floor(wp.y) };
  }
  return { x: agent.desk_x, y: agent.desk_y };
}

// Dev-only reachability self-check from Sojol's starting tile.
if (import.meta.env.DEV) {
  const checks: { label: string; pos: TilePos }[] = [];
  for (const [roomId, wps] of Object.entries(ROOM_WAYPOINTS)) {
    wps.forEach((wp, i) => {
      checks.push({
        label: `waypoint ${roomId}[${i}]`,
        pos: { x: Math.floor(wp.x), y: Math.floor(wp.y) },
      });
    });
  }
  for (const seat of STATIC_DESK_ANCHORS) {
    checks.push({ label: `seat (${seat.x},${seat.y})`, pos: seat });
  }
  for (const c of checks) {
    const p = findPath(SOJOL_START, c.pos, SOLID_TILES);
    const end = p.length > 0 ? p[p.length - 1] : SOJOL_START;
    if (end.x !== c.pos.x || end.y !== c.pos.y) {
      console.warn(
        `[GatherOffice] Unreachable ${c.label} at (${c.pos.x},${c.pos.y}) from Sojol start (${SOJOL_START.x},${SOJOL_START.y}); nearest=(${end.x},${end.y})`
      );
    }
  }
}
