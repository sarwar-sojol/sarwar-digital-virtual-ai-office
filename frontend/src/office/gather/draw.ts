import { MAP_COLS, MAP_ROWS, ROOMS, type RoomRect } from "../map";
import { DOORS, STATIC_DESK_ANCHORS, WORLD_TILE, regionAt } from "./mapData";

export type Facing = "down" | "up" | "left" | "right";

const SCALE = 2; // 2x offscreen resolution (64 px per tile, 1920x1152)
const T = WORLD_TILE;

const HAIR_PALETTE = [
  "#3b2a22",
  "#1e1b24",
  "#7c4a2d",
  "#5a3825",
  "#2f3640",
  "#9a6324",
];

function hashString(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return Math.abs(h);
}

function outlineRect(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  fill: string,
  stroke = "#3a2e25",
  radius = 3,
  shadow = false
) {
  if (shadow) {
    ctx.fillStyle = "rgba(32, 26, 20, 0.18)";
    ctx.beginPath();
    ctx.roundRect(x + 2, y + 3, w, h, radius);
    ctx.fill();
  }
  ctx.fillStyle = fill;
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, radius);
  ctx.fill();
  ctx.strokeStyle = stroke;
  ctx.lineWidth = 1.5;
  ctx.stroke();
}

function drawWoodPlanks(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  c1: string,
  c2: string,
  seam: string
) {
  ctx.save();
  ctx.beginPath();
  ctx.rect(x, y, w, h);
  ctx.clip();
  const ph = 8;
  for (let py = 0; py < h; py += ph) {
    const row = py / ph;
    ctx.fillStyle = row % 2 === 0 ? c1 : c2;
    ctx.fillRect(x, y + py, w, ph);
    ctx.fillStyle = seam;
    ctx.fillRect(x, y + py + ph - 1, w, 1);
    const offset = (row % 2) * 20 + ((row * 7) % 12);
    for (let px = offset; px < w; px += 40) {
      ctx.fillRect(x + px, y + py, 1, ph);
    }
  }
  ctx.restore();
}

function drawCarpet(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  base: string,
  speck: string
) {
  ctx.fillStyle = base;
  ctx.fillRect(x, y, w, h);
  ctx.fillStyle = speck;
  for (let py = 4; py < h; py += 8) {
    for (let px = (py % 16 === 4 ? 4 : 8); px < w; px += 12) {
      ctx.fillRect(x + px, y + py, 2, 2);
    }
  }
}

function drawChecker(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  c1: string,
  c2: string,
  grid = 16
) {
  for (let py = 0; py < h; py += grid) {
    for (let px = 0; px < w; px += grid) {
      const even = ((px / grid) + (py / grid)) % 2 === 0;
      ctx.fillStyle = even ? c1 : c2;
      ctx.fillRect(x + px, y + py, Math.min(grid, w - px), Math.min(grid, h - py));
    }
  }
}

function drawPlant(ctx: CanvasRenderingContext2D, cx: number, cy: number, big = false) {
  const s = big ? 1.25 : 1;
  // Shadow
  ctx.fillStyle = "rgba(30,25,18,0.2)";
  ctx.beginPath();
  ctx.ellipse(cx, cy + 7 * s, 9 * s, 4 * s, 0, 0, Math.PI * 2);
  ctx.fill();
  // Terracotta pot
  ctx.fillStyle = "#c96f4a";
  ctx.strokeStyle = "#5c2e1c";
  ctx.lineWidth = 1.4;
  ctx.beginPath();
  ctx.roundRect(cx - 6 * s, cy - 1 * s, 12 * s, 9 * s, 2);
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = "#dd855c";
  ctx.fillRect(cx - 7 * s, cy - 2 * s, 14 * s, 3 * s);
  ctx.strokeRect(cx - 7 * s, cy - 2 * s, 14 * s, 3 * s);
  // Layered green leaves
  const leaves: [number, number, number, string][] = [
    [-5, -6, 6, "#2d8a4e"],
    [5, -6, 6, "#2d8a4e"],
    [0, -10, 7, "#3ea85e"],
    [-3, -12, 4.5, "#67c976"],
    [3, -9, 4, "#67c976"],
  ];
  for (const [ox, oy, rad, col] of leaves) {
    ctx.fillStyle = col;
    ctx.beginPath();
    ctx.arc(cx + ox * s, cy + oy * s, rad * s, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.strokeStyle = "#1d5b34";
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.arc(cx, cy - 8 * s, 9 * s, 0, Math.PI * 2);
  ctx.stroke();
}

function drawChair(ctx: CanvasRenderingContext2D, cx: number, cy: number, color = "#5b6ea8") {
  ctx.fillStyle = "rgba(30,25,18,0.18)";
  ctx.beginPath();
  ctx.ellipse(cx, cy + 4, 8, 5, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = color;
  ctx.strokeStyle = "#2b3048";
  ctx.lineWidth = 1.2;
  ctx.beginPath();
  ctx.arc(cx, cy, 7.5, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = "rgba(255,255,255,0.22)";
  ctx.beginPath();
  ctx.arc(cx - 2, cy - 2, 3, 0, Math.PI * 2);
  ctx.fill();
}

export function drawDeskUnit(
  ctx: CanvasRenderingContext2D,
  tx: number,
  ty: number,
  dual = true,
  wood = "#c48a54"
) {
  const x = tx * T + 2;
  const y = ty * T + 3;
  const w = T * 2 - 4;
  const h = T - 6;
  outlineRect(ctx, x, y, w, h, wood, "#5b3b1e", 4, true);
  // Top bevel highlight
  ctx.fillStyle = "rgba(255,245,220,0.35)";
  ctx.fillRect(x + 3, y + 2, w - 6, 4);
  // Monitors
  const mons = dual ? [x + 10, x + 34] : [x + 21];
  for (const mx of mons) {
    ctx.fillStyle = "#273044";
    ctx.fillRect(mx, y + 5, 16, 11);
    ctx.fillStyle = "#8bd3f7";
    ctx.fillRect(mx + 2, y + 7, 12, 7);
    // Stand
    ctx.fillStyle = "#4b5563";
    ctx.fillRect(mx + 6, y + 16, 4, 3);
  }
  // Keyboard pad
  ctx.fillStyle = "#f1f5f9";
  ctx.fillRect(x + 19, y + 20, 22, 4);
  // Tiny mug
  ctx.fillStyle = "#fff";
  ctx.beginPath();
  ctx.arc(x + w - 7, y + 18, 2.8, 0, Math.PI * 2);
  ctx.fill();
  ctx.strokeStyle = "#6b7280";
  ctx.lineWidth = 0.8;
  ctx.stroke();
  // Round desk chair at seat tile below
  drawChair(ctx, tx * T + T * 0.5, (ty + 1) * T + 18, "#4c5c96");
}

function drawWindow(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number) {
  outlineRect(ctx, x, y, w, h, "#a5dcfa", "#6c5a49", 2);
  // Sunlit glass streak
  ctx.fillStyle = "rgba(255,255,255,0.55)";
  ctx.beginPath();
  ctx.moveTo(x + 4, y + h - 2);
  ctx.lineTo(x + 11, y + 2);
  ctx.lineTo(x + 16, y + 2);
  ctx.lineTo(x + 9, y + h - 2);
  ctx.closePath();
  ctx.fill();
  // Mullion
  ctx.fillStyle = "#6c5a49";
  ctx.fillRect(x + w / 2 - 1, y, 2, h);
}

function drawFramedArt(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, accent: string) {
  outlineRect(ctx, x, y, w, h, "#f8fafc", "#5b4a3a", 2);
  ctx.fillStyle = accent;
  ctx.fillRect(x + 3, y + 3, w - 6, h - 6);
  ctx.fillStyle = "rgba(255,255,255,0.55)";
  ctx.beginPath();
  ctx.arc(x + w * 0.38, y + h * 0.45, 3, 0, Math.PI * 2);
  ctx.fill();
}

function drawWallClock(ctx: CanvasRenderingContext2D, cx: number, cy: number) {
  ctx.fillStyle = "#fff";
  ctx.strokeStyle = "#5b4a3a";
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.arc(cx, cy, 6.5, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();
  ctx.beginPath();
  ctx.moveTo(cx, cy);
  ctx.lineTo(cx, cy - 4);
  ctx.moveTo(cx, cy);
  ctx.lineTo(cx + 3.5, cy + 1);
  ctx.stroke();
}

function drawRoomFloor(ctx: CanvasRenderingContext2D, r: RoomRect) {
  const x = r.x * T;
  const y = r.y * T;
  const w = r.w * T;
  const h = r.h * T;
  switch (r.id) {
    case "boss_desk":
    case "design_studio":
    case "lounge":
      drawWoodPlanks(ctx, x, y, w, h, "#c89f6e", "#b88d5e", "rgba(91,63,34,0.28)");
      break;
    case "meeting_room":
      drawCarpet(ctx, x, y, w, h, "#8fa3bf", "rgba(62,79,107,0.25)");
      break;
    case "engineering":
      drawChecker(ctx, x, y, w, h, "#e3e9f0", "#d3dbe6", 20);
      break;
    case "qa_lab":
      drawCarpet(ctx, x, y, w, h, "#5fb3a8", "rgba(42,102,94,0.24)");
      break;
    case "devops_ops":
      drawChecker(ctx, x, y, w, h, "#3b4466", "#343c5c", 16);
      break;
    case "lobby":
      drawChecker(ctx, x, y, w, h, "#efe7dc", "#e5dac9", 24);
      break;
    default:
      drawWoodPlanks(ctx, x, y, w, h, "#c89f6e", "#b88d5e", "rgba(91,63,34,0.25)");
  }
}

function drawWallsAndDoors(ctx: CanvasRenderingContext2D, r: RoomRect) {
  const x = r.x * T;
  const y = r.y * T;
  const w = r.w * T;
  const h = r.h * T;
  const wallH = Math.round(T * 0.6); // cream top wall face
  const cap = 6;
  const roomDoors = DOORS.filter((d) => d.roomId === r.id);

  // Cream top wall face (split around top doors)
  ctx.fillStyle = "#efe3cf";
  ctx.fillRect(x, y, w, wallH);
  // Baseboard
  ctx.fillStyle = "#c9b69a";
  ctx.fillRect(x, y + wallH - 3, w, 3);
  // Subtle wall shadow onto floor
  ctx.fillStyle = "rgba(40, 28, 18, 0.14)";
  ctx.fillRect(x, y + wallH, w, 4);

  // Top dark cap with openings for top doors
  ctx.fillStyle = "#5b4a3a";
  for (let gx = r.x; gx < r.x + r.w; gx++) {
    const isDoor = roomDoors.some((d) => d.side === "top" && d.a.x === gx);
    if (!isDoor) {
      ctx.fillRect(gx * T, y, T, cap);
    } else {
      // Opening cut through cream face too
      ctx.fillStyle = "#d9b98c";
      ctx.fillRect(gx * T, y, T, wallH);
      // Doormat
      ctx.fillStyle = "#a87d51";
      ctx.fillRect(gx * T + 3, y + 6, T - 6, 10);
      ctx.fillStyle = "#5b4a3a";
    }
  }

  // Bottom wall with openings
  for (let gx = r.x; gx < r.x + r.w; gx++) {
    const isDoor = roomDoors.some((d) => d.side === "bottom" && d.a.x === gx);
    if (!isDoor) {
      ctx.fillStyle = "#5b4a3a";
      ctx.fillRect(gx * T, y + h - cap, T, cap);
    } else {
      ctx.fillStyle = "#a87d51";
      ctx.fillRect(gx * T + 3, y + h - 8, T - 6, 7);
    }
  }

  // Left wall with openings
  for (let gy = r.y; gy < r.y + r.h; gy++) {
    const isDoor = roomDoors.some((d) => d.side === "left" && d.a.y === gy);
    if (!isDoor) {
      ctx.fillStyle = "#5b4a3a";
      ctx.fillRect(x, gy * T, cap, T);
    } else {
      ctx.fillStyle = "#a87d51";
      ctx.fillRect(x + 1, gy * T + 3, 7, T - 6);
    }
  }

  // Right wall with openings
  for (let gy = r.y; gy < r.y + r.h; gy++) {
    const isDoor = roomDoors.some((d) => d.side === "right" && d.a.y === gy);
    if (!isDoor) {
      ctx.fillStyle = "#5b4a3a";
      ctx.fillRect(x + w - cap, gy * T, cap, T);
    } else {
      ctx.fillStyle = "#a87d51";
      ctx.fillRect(x + w - 8, gy * T + 3, 7, T - 6);
    }
  }

  // Top-wall decor (windows, framed art, clock)
  if (r.id === "boss_desk") {
    drawWindow(ctx, x + 28, y + 6, 36, 12);
    drawFramedArt(ctx, x + 106, y + 6, 22, 11, "#7c3aed");
    drawWallClock(ctx, x + 165, y + 12);
  } else if (r.id === "meeting_room") {
    drawWindow(ctx, x + 28, y + 6, 36, 12);
    // Whiteboard
    outlineRect(ctx, x + 102, y + 5, 112, 13, "#ffffff", "#5b4a3a", 2);
    ctx.fillStyle = "#fde047";
    ctx.fillRect(x + 108, y + 8, 9, 6);
    ctx.fillStyle = "#38bdf8";
    ctx.fillRect(x + 120, y + 8, 9, 6);
    ctx.fillStyle = "#fb7185";
    ctx.fillRect(x + 132, y + 8, 9, 6);
    ctx.fillStyle = "#06d6a0";
    ctx.fillRect(x + 164, y + 11, 8, 5);
    ctx.fillRect(x + 175, y + 8, 8, 8);
    ctx.fillRect(x + 186, y + 9, 8, 7);
    drawWallClock(ctx, x + 250, y + 12);
  } else if (r.id === "design_studio") {
    drawWindow(ctx, x + 22, y + 6, 34, 12);
    drawFramedArt(ctx, x + 122, y + 6, 24, 11, "#e879f9");
    drawFramedArt(ctx, x + 154, y + 6, 24, 11, "#ffb547");
    drawFramedArt(ctx, x + 186, y + 6, 24, 11, "#06d6a0");
  } else if (r.id === "engineering") {
    drawWindow(ctx, x + 36, y + 6, 40, 12);
    drawWindow(ctx, x + 122, y + 6, 40, 12);
    drawWindow(ctx, x + 306, y + 6, 40, 12);
    drawWindow(ctx, x + 390, y + 6, 40, 12);
  } else if (r.id === "qa_lab") {
    drawFramedArt(ctx, x + 26, y + 6, 26, 11, "#06d6a0");
    drawWallClock(ctx, x + 145, y + 12);
  } else if (r.id === "lounge") {
    drawWindow(ctx, x + 28, y + 6, 38, 12);
    drawFramedArt(ctx, x + 210, y + 6, 28, 11, "#ffb547");
    drawWindow(ctx, x + 296, y + 6, 42, 12);
  }
}

function drawFurnitureStatic(ctx: CanvasRenderingContext2D) {
  // --- Boss Executive Suite ---
  // Purple/gold rug
  outlineRect(ctx, 2.1 * T, 2.1 * T, 5.4 * T, 2.9 * T, "#6d4298", "#e5b84b", 6);
  ctx.strokeStyle = "rgba(253, 224, 71, 0.5)";
  ctx.lineWidth = 1.2;
  ctx.strokeRect(2.1 * T + 5, 2.1 * T + 5, 5.4 * T - 10, 2.9 * T - 10);
  // Boss executive desk at (3,2, w=3)
  outlineRect(ctx, 3 * T + 2, 2 * T + 3, 3 * T - 4, T - 4, "#7a4424", "#3d1e0c", 5, true);
  ctx.fillStyle = "rgba(255,235,200,0.28)";
  ctx.fillRect(3 * T + 5, 2 * T + 5, 3 * T - 10, 5);
  ctx.fillStyle = "#1e293b";
  ctx.fillRect(3.6 * T, 2.18 * T, 18, 11);
  ctx.fillStyle = "#fde047";
  ctx.fillRect(3.6 * T + 2, 2.18 * T + 2, 14, 7);
  ctx.fillStyle = "#1e293b";
  ctx.fillRect(4.5 * T, 2.18 * T, 18, 11);
  ctx.fillStyle = "#93c5fd";
  ctx.fillRect(4.5 * T + 2, 2.18 * T + 2, 14, 7);
  drawChair(ctx, 4.5 * T, 1.82 * T, "#5b21b6");
  // Bookshelf at (7,1, w=2)
  outlineRect(ctx, 7 * T + 2, 1 * T + 10, 2 * T - 4, 18, "#6d4226", "#3d1e0c", 3, true);
  ["#ef4444", "#3b82f6", "#fbbf24", "#10b981", "#a855f7", "#f97316"].forEach((c, i) => {
    ctx.fillStyle = c;
    ctx.fillRect(7 * T + 6 + i * 9, 1 * T + 13, 6, 12);
  });
  drawPlant(ctx, 1.65 * T, 4.9 * T, true);
  drawPlant(ctx, 8.2 * T, 4.9 * T);

  // --- War & Meeting Room ---
  // Chairs north & south of conference table (table is at y=3, x=12..17)
  for (let i = 0; i < 4; i++) {
    drawChair(ctx, (12.6 + i * 1.45) * T, 2.58 * T, "#47608a");
    drawChair(ctx, (12.6 + i * 1.45) * T, 4.42 * T, "#47608a");
  }
  outlineRect(ctx, 12 * T + 2, 3 * T + 2, 6 * T - 4, T - 4, "#b98a5a", "#5b3b1e", 10, true);
  ctx.fillStyle = "rgba(255,245,220,0.28)";
  ctx.fillRect(12 * T + 10, 3 * T + 5, 6 * T - 20, 4);
  // Laptops & mugs on conference table
  [12.7, 14.3, 15.8, 17.0].forEach((lx) => {
    ctx.fillStyle = "#334155";
    ctx.fillRect(lx * T, 3.3 * T, 14, 10);
    ctx.fillStyle = "#bae6fd";
    ctx.fillRect(lx * T + 2, 3.3 * T + 2, 10, 6);
  });
  drawPlant(ctx, 10.65 * T, 4.9 * T);
  drawPlant(ctx, 19.3 * T, 4.9 * T);

  // --- Design & Docs Studio ---
  // Soft pastel rug
  outlineRect(ctx, 22.3 * T, 3.4 * T, 5.2 * T, 1.8 * T, "rgba(232,121,249,0.22)", "#b06cc4", 8);
  drawPlant(ctx, 21.65 * T, 4.8 * T);
  drawPlant(ctx, 28.25 * T, 4.8 * T);
  // Beanbag
  ctx.fillStyle = "#c084fc";
  ctx.strokeStyle = "#6b21a8";
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.arc(22.1 * T, 4.6 * T, 12, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  // --- Engineering Floor ---
  // Subtle welcoming centre rug
  outlineRect(ctx, 3.5 * T, 10.0 * T, 8.8 * T, 1.4 * T, "rgba(99,102,241,0.12)", "rgba(99,102,241,0.3)", 8);
  // Water cooler
  outlineRect(ctx, 14.9 * T, 7.8 * T, 18, 22, "#e2e8f0", "#475569", 3, true);
  ctx.fillStyle = "#7dd3fc";
  ctx.fillRect(14.9 * T + 3, 7.8 * T - 6, 12, 10);
  drawPlant(ctx, 1.65 * T, 8.0 * T, true);
  drawPlant(ctx, 1.65 * T, 13.0 * T);
  drawPlant(ctx, 14.9 * T, 13.0 * T);

  // --- All Static Desk Units (Design, Engineering, QA, DevOps) ---
  for (const anchor of STATIC_DESK_ANCHORS) {
    drawDeskUnit(ctx, anchor.x, anchor.y - 1, true, anchor.y <= 4 ? "#d49b6a" : "#c48a54");
  }

  // --- QA & Security Lab ---
  drawPlant(ctx, 22.35 * T, 11.1 * T);
  drawPlant(ctx, 17.6 * T, 11.1 * T);

  // --- DevOps Server Racks (at solid tiles (24,8) and (27..28,8)) ---
  const racks = [
    { x: 24 * T + 4, y: 8 * T - 8 },
    { x: 27 * T + 4, y: 8 * T - 8 },
    { x: 28 * T + 2, y: 8 * T - 8 },
  ];
  for (const rk of racks) {
    outlineRect(ctx, rk.x, rk.y, 24, 38, "#1e2336", "#0b0e18", 3, true);
    for (let i = 0; i < 4; i++) {
      ctx.fillStyle = "#2b3250";
      ctx.fillRect(rk.x + 3, rk.y + 4 + i * 8, 18, 6);
    }
  }

  // --- Café & Game Lounge ---
  // Coffee bar at (18..19, 14)
  outlineRect(ctx, 18 * T + 2, 14 * T + 2, 2 * T - 4, T - 4, "#7a4a2a", "#3d2210", 4, true);
  outlineRect(ctx, 18 * T + 7, 14 * T + 5, 16, 14, "#374151", "#111827", 2);
  ctx.fillStyle = "#fff";
  ctx.beginPath();
  ctx.arc(19.2 * T, 14.45 * T, 4, 0, Math.PI * 2);
  ctx.fill();
  ctx.beginPath();
  ctx.arc(19.55 * T, 14.5 * T, 4, 0, Math.PI * 2);
  ctx.fill();
  // Cozy sofa at (21..23, 14)
  outlineRect(ctx, 21 * T + 2, 14 * T + 2, 3 * T - 4, T - 4, "#d97736", "#6b3210", 7, true);
  ctx.fillStyle = "#eb9052";
  ctx.beginPath();
  ctx.roundRect(21 * T + 6, 14 * T + 9, 3 * T - 12, T - 14, 4);
  ctx.fill();
  // Retro arcade cabinet at (25, 14)
  outlineRect(ctx, 25 * T + 3, 14 * T - 6, 26, 36, "#4338ca", "#1e1b4b", 4, true);
  ctx.fillStyle = "#38bdf8";
  ctx.fillRect(25 * T + 6, 14 * T - 1, 20, 12);
  ctx.fillStyle = "#fde047";
  ctx.fillRect(25 * T + 12, 14 * T + 3, 6, 5);
  ctx.fillStyle = "#ef4444";
  ctx.beginPath();
  ctx.arc(25 * T + 11, 14 * T + 18, 2.5, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = "#22c55e";
  ctx.beginPath();
  ctx.arc(25 * T + 21, 14 * T + 18, 2.5, 0, Math.PI * 2);
  ctx.fill();
  // Ping-pong table at (27..28, 14)
  outlineRect(ctx, 27 * T + 2, 14 * T + 2, 2 * T - 4, T - 2, "#15803d", "#0a4220", 4, true);
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(28 * T - 1, 14 * T + 2, 2, T - 2);
  drawPlant(ctx, 17.5 * T, 16.3 * T);
  drawPlant(ctx, 28.4 * T, 16.3 * T);

  // --- Sarwar Digital HQ Lobby ---
  outlineRect(ctx, 5.2 * T, 15.6 * T, 6.6 * T, 1.0 * T, "#2b325c", "#f5c542", 8, true);
  ctx.fillStyle = "#fef08a";
  ctx.font = "bold 12px ui-sans-serif, system-ui, sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText("★  SARWAR DIGITAL HQ  ★", 8.5 * T, 16.1 * T);
  ctx.textAlign = "left";
  ctx.textBaseline = "alphabetic";
  drawPlant(ctx, 1.7 * T, 16.1 * T, true);
  drawPlant(ctx, 15.2 * T, 16.1 * T, true);
}

/** Build the 2x resolution static offscreen canvas (1920x1152). */
export function buildStaticLayer(): HTMLCanvasElement {
  const canvas = document.createElement("canvas");
  canvas.width = MAP_COLS * T * SCALE;
  canvas.height = MAP_ROWS * T * SCALE;
  const ctx = canvas.getContext("2d")!;
  ctx.scale(SCALE, SCALE);

  // 1. Outside sunny grass with darker tufts
  ctx.fillStyle = "#7ec850";
  ctx.fillRect(0, 0, MAP_COLS * T, MAP_ROWS * T);
  ctx.fillStyle = "#69b13d";
  for (let y = 0; y < MAP_ROWS * T; y += 16) {
    for (let x = ((y / 16) % 2) * 10; x < MAP_COLS * T; x += 28) {
      ctx.fillRect(x + 2, y + 6, 3, 2);
      ctx.fillRect(x + 5, y + 4, 2, 4);
      ctx.fillRect(x + 7, y + 6, 2, 2);
    }
  }
  // Stone walkway to the lobby entrance
  for (let i = 0; i < 4; i++) {
    outlineRect(ctx, 7.2 * T + i * 24, 17.1 * T, 20, 20, "#d6cfc2", "#9c9484", 4);
  }

  // 2. Corridor oak planks (all gap tiles inside the building footprint 1..28 x 1..16)
  for (let gy = 1; gy <= 16; gy++) {
    for (let gx = 1; gx <= 28; gx++) {
      if (regionAt(gx, gy) === "corridor") {
        drawWoodPlanks(ctx, gx * T, gy * T, T, T, "#d9b98c", "#cfae80", "rgba(110,80,45,0.22)");
      }
    }
  }

  // 3. Room floors
  for (const r of ROOMS) {
    drawRoomFloor(ctx, r);
  }

  // 4. Walls, doorways, and wall decor
  for (const r of ROOMS) {
    drawWallsAndDoors(ctx, r);
  }

  // 5. Furniture, desks, chairs, rugs, plants, lobby sign
  drawFurnitureStatic(ctx);

  return canvas;
}

/** Dynamic animations rendered each frame in world coordinates. */
export function drawDynamicProps(
  ctx: CanvasRenderingContext2D,
  tick: number,
  activeDeskSeats: Set<string>
) {
  // Blinking server LEDs
  const racks = [
    { x: 24 * T + 4, y: 8 * T - 8 },
    { x: 27 * T + 4, y: 8 * T - 8 },
    { x: 28 * T + 2, y: 8 * T - 8 },
  ];
  racks.forEach((rk, ri) => {
    for (let row = 0; row < 4; row++) {
      const on = Math.sin(tick * 0.16 + ri * 2.3 + row * 1.1) > 0;
      ctx.fillStyle = row === 3 ? (on ? "#ffb547" : "#6b4715") : on ? "#06d6a0" : "#1e3a5f";
      ctx.fillRect(rk.x + 5, rk.y + 6 + row * 8, 4, 2);
      ctx.fillStyle = on ? "#38bdf8" : "#2b3250";
      ctx.fillRect(rk.x + 12, rk.y + 6 + row * 8, 5, 2);
    }
  });

  // Monitor glow for desks whose owner is coding or reviewing
  for (const anchor of STATIC_DESK_ANCHORS) {
    if (!activeDeskSeats.has(`${anchor.x},${anchor.y}`)) continue;
    const x = anchor.x * T + 2;
    const y = (anchor.y - 1) * T + 3;
    const pulse = 0.55 + 0.35 * Math.sin(tick * 0.15);
    ctx.fillStyle = `rgba(6, 214, 160, ${pulse * 0.38})`;
    ctx.beginPath();
    ctx.ellipse(x + 30, y + 12, 26, 12, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#06d6a0";
    ctx.globalAlpha = pulse;
    ctx.fillRect(x + 12, y + 7, 12, 7);
    ctx.fillRect(x + 36, y + 7, 12, 7);
    ctx.globalAlpha = 1;
  }

  // Rising coffee steam at Café bar
  for (let i = 0; i < 2; i++) {
    const prog = ((tick + i * 16) % 32) / 32;
    const sx = 18.4 * T + i * 8 + Math.sin(tick * 0.08 + i) * 2.5;
    const sy = 14.2 * T - prog * 16;
    ctx.fillStyle = `rgba(255, 255, 255, ${(1 - prog) * 0.65})`;
    ctx.beginPath();
    ctx.arc(sx, sy, 2 + prog * 2, 0, Math.PI * 2);
    ctx.fill();
  }
}

/** Cute Gather-style chibi avatar drawn around feet position (x, y) in world px. */
export function drawAvatar(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  opts: {
    id: string;
    role: string;
    shirtColor: string;
    facing: Facing;
    moving: boolean;
    selected: boolean;
    needsHuman: boolean;
    isSojol?: boolean;
    tick: number;
  }
) {
  const { id, role, shirtColor, facing, moving, selected, needsHuman, isSojol, tick } = opts;
  const rLower = role.toLowerCase();
  const hair = HAIR_PALETTE[hashString(id) % HAIR_PALETTE.length];
  const walkFrame = moving ? Math.floor(tick / 8) % 2 : 0;
  const bob = moving ? Math.abs(Math.sin(tick * 0.34)) * 2.5 : 0;

  // Selection or needs-human ring under feet
  if (needsHuman) {
    const p = 0.55 + 0.45 * Math.sin(tick * 0.22);
    ctx.strokeStyle = `rgba(255, 92, 122, ${p})`;
    ctx.lineWidth = 2.6;
    ctx.beginPath();
    ctx.ellipse(x, y, 16 + p * 2, 8 + p, 0, 0, Math.PI * 2);
    ctx.stroke();
  } else if (selected) {
    const p = 0.6 + 0.4 * Math.sin(tick * 0.16);
    ctx.strokeStyle = `rgba(253, 224, 71, ${p})`;
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.ellipse(x, y, 15, 7.5, 0, 0, Math.PI * 2);
    ctx.stroke();
  }

  // Ground shadow
  ctx.fillStyle = "rgba(20, 18, 30, 0.28)";
  ctx.beginPath();
  ctx.ellipse(x, y + 1, 10, 4.5, 0, 0, Math.PI * 2);
  ctx.fill();

  const legL = walkFrame === 0 && moving ? -1.5 : 0;
  const legR = walkFrame === 1 && moving ? -1.5 : 0;

  // Shoes & dark pants
  ctx.fillStyle = "#2b3048";
  ctx.fillRect(x - 5.5, y - 6 + legL, 4.5, 5.5);
  ctx.fillRect(x + 1, y - 6 + legR, 4.5, 5.5);
  ctx.fillStyle = "#18181b";
  ctx.fillRect(x - 6, y - 1.5 + legL, 5.5, 2.5);
  ctx.fillRect(x + 0.5, y - 1.5 + legR, 5.5, 2.5);

  // Shirt / torso
  ctx.fillStyle = shirtColor;
  ctx.strokeStyle = "#1f2438";
  ctx.lineWidth = 1.4;
  ctx.beginPath();
  ctx.roundRect(x - 8, y - 16 - bob, 16, 12, 4);
  ctx.fill();
  ctx.stroke();

  // Security shield badge
  if (rLower.includes("security")) {
    ctx.fillStyle = "#facc15";
    ctx.fillRect(x - 2.5, y - 12 - bob, 5, 5.5);
    ctx.strokeStyle = "#713f12";
    ctx.lineWidth = 0.8;
    ctx.strokeRect(x - 2.5, y - 12 - bob, 5, 5.5);
  }

  // Big round chibi head
  const hy = y - 24 - bob;
  ctx.fillStyle = "#f2c9a0";
  ctx.strokeStyle = "#1f2438";
  ctx.lineWidth = 1.4;
  ctx.beginPath();
  ctx.arc(x, hy, 9.5, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  // Hair / Headgear
  if (isSojol) {
    // Hair base
    ctx.fillStyle = "#2c1e16";
    ctx.beginPath();
    ctx.arc(x, hy - 2.5, 9, Math.PI, 0);
    ctx.fill();
    // Gold crown
    ctx.fillStyle = "#fbbf24";
    ctx.strokeStyle = "#78350f";
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    ctx.moveTo(x - 7, hy - 8);
    ctx.lineTo(x - 7, hy - 14.5);
    ctx.lineTo(x - 2.5, hy - 11);
    ctx.lineTo(x, hy - 16);
    ctx.lineTo(x + 2.5, hy - 11);
    ctx.lineTo(x + 7, hy - 14.5);
    ctx.lineTo(x + 7, hy - 8);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  } else if (rLower.includes("ui") || rLower.includes("design")) {
    // Creative beret
    ctx.fillStyle = "#c026d3";
    ctx.strokeStyle = "#4a044e";
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    ctx.ellipse(x + 1, hy - 8, 9.5, 4.5, -0.15, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  } else if (rLower.includes("devops") || rLower.includes("sre")) {
    // Baseball cap
    ctx.fillStyle = "#312e81";
    ctx.beginPath();
    ctx.arc(x, hy - 3, 9.5, Math.PI, 0);
    ctx.fill();
    ctx.fillRect(facing === "left" ? x - 12 : x - 2, hy - 4, 12, 3);
  } else {
    ctx.fillStyle = hair;
    ctx.beginPath();
    ctx.arc(x, hy - 2.5, 9.5, Math.PI, 0);
    ctx.fill();
    if (facing === "up") {
      ctx.fillRect(x - 9, hy - 3, 18, 8);
    }
  }

  // Face features (hidden when facing up)
  if (facing !== "up") {
    const exOff = facing === "left" ? -2.2 : facing === "right" ? 2.2 : 0;
    ctx.fillStyle = "#18181b";
    ctx.beginPath();
    ctx.arc(x - 3 + exOff, hy + 0.5, 1.35, 0, Math.PI * 2);
    ctx.arc(x + 3 + exOff, hy + 0.5, 1.35, 0, Math.PI * 2);
    ctx.fill();
    // Rosy cheeks
    ctx.fillStyle = "rgba(244, 114, 182, 0.45)";
    ctx.beginPath();
    ctx.arc(x - 5.5 + exOff, hy + 3, 1.8, 0, Math.PI * 2);
    ctx.arc(x + 5.5 + exOff, hy + 3, 1.8, 0, Math.PI * 2);
    ctx.fill();

    // Glasses for architect / reviewer / analyst
    if (rLower.includes("architect") || rLower.includes("review") || rLower.includes("analyst")) {
      ctx.strokeStyle = "#1e293b";
      ctx.lineWidth = 1.1;
      ctx.strokeRect(x - 5.5 + exOff, hy - 1.5, 4.5, 4);
      ctx.strokeRect(x + 1 + exOff, hy - 1.5, 4.5, 4);
      ctx.beginPath();
      ctx.moveTo(x - 1 + exOff, hy + 0.5);
      ctx.lineTo(x + 1 + exOff, hy + 0.5);
      ctx.stroke();
    }
  }

  // Headphones for frontend / mobile / AI
  if (rLower.includes("frontend") || rLower.includes("mobile") || rLower.includes("ai")) {
    ctx.fillStyle = "#f1f5f9";
    ctx.strokeStyle = "#334155";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.roundRect(x - 11, hy - 3, 3.2, 6.5, 1.5);
    ctx.fill();
    ctx.stroke();
    ctx.beginPath();
    ctx.roundRect(x + 7.8, hy - 3, 3.2, 6.5, 1.5);
    ctx.fill();
    ctx.stroke();
  }
}

export function statusDotColor(state: string): string {
  switch (state) {
    case "coding":
    case "reviewing":
    case "testing":
      return "#ffb547"; // amber
    case "meeting":
      return "#6c72ff"; // indigo
    case "needs_human":
      return "#ff5c7a"; // red
    case "handover":
      return "#22c55e"; // green
    default:
      return "#06d6a0"; // mint (idle)
  }
}
