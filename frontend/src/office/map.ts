export const TILE = 36;
export const MAP_COLS = 30;
export const MAP_ROWS = 18;
export const CANVAS_W = MAP_COLS * TILE;
export const CANVAS_H = MAP_ROWS * TILE;

export interface RoomRect {
  id: string;
  label: string;
  shortLabel: string;
  icon: string;
  x: number;
  y: number;
  w: number;
  h: number;
  floor: string;
  floorAlt: string;
  border: string;
  glow: string;
  labelBg: string;
  wood?: boolean;
}

export const ROOMS: RoomRect[] = [
  {
    id: "boss_desk",
    label: "SOJOL'S EXECUTIVE SUITE",
    shortLabel: "Sojol Suite",
    icon: "👑",
    x: 1,
    y: 1,
    w: 8,
    h: 5,
    floor: "#443028",
    floorAlt: "#513930",
    border: "#d8b4fe",
    glow: "rgba(251,191,36,0.22)",
    labelBg: "#581c87",
    wood: true,
  },
  {
    id: "meeting_room",
    label: "WAR & MEETING ROOM",
    shortLabel: "Meeting",
    icon: "🗣️",
    x: 10,
    y: 1,
    w: 10,
    h: 5,
    floor: "#1e3247",
    floorAlt: "#243b54",
    border: "#38bdf8",
    glow: "rgba(56,189,248,0.22)",
    labelBg: "#0c4a6e",
  },
  {
    id: "design_studio",
    label: "DESIGN & DOCS STUDIO",
    shortLabel: "Design",
    icon: "🎨",
    x: 21,
    y: 1,
    w: 8,
    h: 5,
    floor: "#332545",
    floorAlt: "#3d2c52",
    border: "#e879f9",
    glow: "rgba(232,121,249,0.22)",
    labelBg: "#701a75",
  },
  {
    id: "engineering",
    label: "ENGINEERING FLOOR",
    shortLabel: "Engineering",
    icon: "💻",
    x: 1,
    y: 7,
    w: 15,
    h: 7,
    floor: "#182d36",
    floorAlt: "#1e3742",
    border: "#34d399",
    glow: "rgba(52,211,153,0.18)",
    labelBg: "#065f46",
  },
  {
    id: "qa_lab",
    label: "QA & SECURITY LAB",
    shortLabel: "QA Lab",
    icon: "🧪",
    x: 17,
    y: 7,
    w: 6,
    h: 5,
    floor: "#301f32",
    floorAlt: "#3b273e",
    border: "#fb7185",
    glow: "rgba(251,113,133,0.22)",
    labelBg: "#9f1239",
  },
  {
    id: "devops_ops",
    label: "DEVOPS & SERVER OPS",
    shortLabel: "DevOps",
    icon: "🚀",
    x: 24,
    y: 7,
    w: 5,
    h: 5,
    floor: "#1b2442",
    floorAlt: "#222e54",
    border: "#818cf8",
    glow: "rgba(129,140,248,0.24)",
    labelBg: "#3730a3",
  },
  {
    id: "lounge",
    label: "CAFÉ & GAME LOUNGE",
    shortLabel: "Lounge",
    icon: "☕",
    x: 17,
    y: 13,
    w: 12,
    h: 4,
    floor: "#433025",
    floorAlt: "#4f392c",
    border: "#fbbf24",
    glow: "rgba(251,191,36,0.22)",
    labelBg: "#92400e",
    wood: true,
  },
  {
    id: "lobby",
    label: "SARWAR DIGITAL HQ",
    shortLabel: "HQ Lobby",
    icon: "✨",
    x: 1,
    y: 15,
    w: 15,
    h: 2,
    floor: "#222a3e",
    floorAlt: "#29334b",
    border: "#fde047",
    glow: "rgba(253,224,71,0.18)",
    labelBg: "#854d0e",
  },
];

export const ROOM_WAYPOINTS: Record<string, { x: number; y: number }[]> = {
  boss_desk: [
    { x: 4.5, y: 4.6 },
    { x: 6.4, y: 4.6 },
    { x: 2.9, y: 4.6 },
    { x: 5.5, y: 3.8 },
  ],
  meeting_room: [
    { x: 11.8, y: 4.3 },
    { x: 14.2, y: 4.3 },
    { x: 16.6, y: 4.3 },
    { x: 18.6, y: 4.3 },
    { x: 13.0, y: 2.3 },
    { x: 16.2, y: 2.3 },
  ],
  design_studio: [
    { x: 23.0, y: 3.6 },
    { x: 26.2, y: 3.6 },
    { x: 24.6, y: 4.9 },
  ],
  qa_lab: [
    { x: 18.6, y: 9.2 },
    { x: 21.3, y: 9.2 },
    { x: 19.9, y: 10.9 },
  ],
  devops_ops: [
    { x: 25.5, y: 9.5 },
    { x: 27.3, y: 10.7 },
  ],
  lounge: [
    { x: 19.0, y: 15.1 },
    { x: 21.6, y: 15.1 },
    { x: 24.6, y: 15.1 },
    { x: 27.0, y: 15.1 },
  ],
  lobby: [{ x: 8.5, y: 16.0 }],
};

export function shortRoleLabel(role: string): string {
  const map: Record<string, string> = {
    "Product Manager": "Product Mgr",
    "Business Analyst": "Biz Analyst",
    "Scrum Master": "Scrum Master",
    "UI/UX Designer": "UI/UX Design",
    "Technical Writer": "Tech Writer",
    "Solutions Architect": "Architect",
    "Frontend Engineer": "Frontend",
    "Backend Engineer": "Backend",
    "Mobile Developer": "Mobile Dev",
    "Database Engineer": "Database",
    "AI/ML Engineer": "AI / ML",
    "Lead Code Reviewer": "Reviewer",
    "QA Automation": "QA Auto",
    "Security Engineer": "Security",
    "DevOps / SRE": "DevOps / SRE",
  };
  return map[role] ?? (role.length > 13 ? role.slice(0, 12) + "…" : role);
}
