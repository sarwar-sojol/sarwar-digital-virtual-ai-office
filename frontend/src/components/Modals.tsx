import { useEffect, useId, useState } from "react";
import {
  officeApi,
  type DriverStatus,
  type OfficeSettings,
  type Project,
} from "../lib/officeApi";

function ModalShell({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: React.ReactNode;
}) {
  const titleId = useId();

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
    >
      <div className="w-full max-w-lg rounded-xl border border-gather-line bg-gather-panel shadow-2xl">
        <div className="flex items-center justify-between border-b border-gather-raised px-5 py-3.5">
          <h2 id={titleId} className="text-sm font-bold text-white">
            {title}
          </h2>
          <button
            type="button"
            aria-label="Close modal"
            onClick={onClose}
            className="rounded px-2 py-0.5 text-gather-muted hover:bg-gather-raised hover:text-white"
          >
            ✕
          </button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  );
}

const ERP_SPRINT_PRESETS: { label: string; brief: string }[] = [
  {
    label: "1. Products Module",
    brief:
      "Implement the branch-scoped ERP Products CRUD module in this Laravel 10 app following the exact patterns used by BranchController, StaffController, and InventoryController: create App\\Http\\Controllers\\Erp\\ProductController (index with search/filter/pagination, create, store, show, edit, update, destroy), register named routes erp.products.* inside the auth+staff ERP domain group in routes/web.php, build Blade views under resources/views/erp/products/{index,create,edit,show,_form}.blade.php extending layouts.erp, wire up the sidebar 'Products' link in resources/views/layouts/erp.blade.php and the 'Add Product' button in resources/views/erp/dashboard.blade.php, and add PHPUnit Feature tests verifying branch scoping and CRUD validation.",
  },
  {
    label: "2. POS & Billing",
    brief:
      "Implement the ERP POS & Billing module in this Laravel 10 app: create App\\Http\\Controllers\\Erp\\PosController with routes erp.pos.* inside the auth+staff ERP domain group in routes/web.php, build a clean Blade POS checkout screen and printable invoice view under resources/views/erp/pos/, deduct inventory atomically with DB transactions and write StockMovement ledger records on sale, update ErpController@dashboard Today's Sales KPI, wire the sidebar 'POS & Billing' link and dashboard 'New POS Sale' button, and add PHPUnit Feature tests covering stock deduction and validation.",
  },
  {
    label: "3. Orders Management",
    brief:
      "Implement the ERP Orders Management module in this Laravel 10 app: create App\\Http\\Controllers\\Erp\\OrderController with routes erp.orders.* inside the auth+staff ERP domain group in routes/web.php, build Blade views under resources/views/erp/orders/{index,show}.blade.php with status filtering and status transitions, populate Recent Orders & Invoices on resources/views/erp/dashboard.blade.php from real branch orders, wire the sidebar 'Orders' link, and add PHPUnit Feature tests verifying branch scoping and status updates.",
  },
];

export function GiveWorkModal({
  projects,
  activeProjectId,
  drivers,
  onClose,
  onSubmitted,
}: {
  projects: Project[];
  activeProjectId: string;
  drivers: DriverStatus | null;
  onClose: () => void;
  onSubmitted: (projectId: string) => void;
}) {
  const [mode, setMode] = useState<"existing" | "new">(
    projects.length > 0 ? "existing" : "new"
  );
  const [projectId, setProjectId] = useState(
    activeProjectId || projects[0]?.id || ""
  );
  const [name, setName] = useState("");
  const [repoPath, setRepoPath] = useState("");
  const [testCmd, setTestCmd] = useState("");
  const [driverMode, setDriverMode] = useState(
    drivers?.api_available ? "api" : "auto"
  );
  const [inlineApiKey, setInlineApiKey] = useState("");
  const [requirement, setRequirement] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const selectedProject = projects.find((p) => p.id === projectId);
  const effectiveDriver =
    mode === "existing" && selectedProject
      ? selectedProject.driver_mode
      : driverMode;
  const needsApiKey =
    !drivers?.api_available &&
    (effectiveDriver === "api" ||
      (effectiveDriver === "auto" && !drivers?.cli_available));
  const isErpProject =
    mode === "existing" && selectedProject
      ? `${selectedProject.name} ${selectedProject.repo_path}`
          .toLowerCase()
          .includes("erp")
      : `${name} ${repoPath}`.toLowerCase().includes("erp");

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!requirement.trim()) {
      setErr("Please describe what you want the team to build.");
      return;
    }
    if (effectiveDriver === "api" && !drivers?.api_available && !inlineApiKey.trim()) {
      setErr(
        "Paste your FreeLLMAPI key below so the team can write real code (or switch to Demo Mode)."
      );
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      if (inlineApiKey.trim()) {
        await officeApi.updateSettings({
          api_key: inlineApiKey.trim(),
          default_driver: "api",
          api_base_url: "http://127.0.0.1:31415/v1",
        });
      }
      let targetId = projectId;
      if (mode === "new" || !targetId) {
        const proj = await officeApi.createProject({
          name: name.trim() || "New Project",
          repo_path: repoPath.trim(),
          test_command: testCmd.trim(),
          driver_mode: driverMode,
        });
        targetId = proj.id;
      }
      await officeApi.submitBrief(targetId, requirement.trim());
      onSubmitted(targetId);
      onClose();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : String(e2));
    } finally {
      setBusy(false);
    }
  };

  return (
    <ModalShell title="🚀 Give Work to Your AI Office" onClose={onClose}>
      <form onSubmit={(e) => void submit(e)} className="space-y-3 text-xs">
        {err && (
          <div
            role="alert"
            className="rounded border border-rose-500/60 bg-rose-950/50 px-3 py-2 text-rose-200"
          >
            {err}
          </div>
        )}

        {projects.length > 0 && (
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => setMode("existing")}
              className={`flex-1 rounded border py-1.5 font-semibold ${
                mode === "existing"
                  ? "border-gather-accentHover bg-violet-950/60 text-white"
                  : "border-gather-line bg-gather-raised text-gather-muted"
              }`}
            >
              Existing Project
            </button>
            <button
              type="button"
              onClick={() => setMode("new")}
              className={`flex-1 rounded border py-1.5 font-semibold ${
                mode === "new"
                  ? "border-gather-accentHover bg-violet-950/60 text-white"
                  : "border-gather-line bg-gather-raised text-gather-muted"
              }`}
            >
              + New Project
            </button>
          </div>
        )}

        {mode === "existing" && projects.length > 0 ? (
          <div>
            <label className="mb-1 block text-slate-300">Project</label>
            <select
              value={projectId}
              onChange={(e) => setProjectId(e.target.value)}
              className="w-full rounded border border-gather-line bg-gather-raised px-3 py-2 text-white"
            >
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.driver_mode})
                </option>
              ))}
            </select>
          </div>
        ) : (
          <div className="space-y-2.5 rounded-lg border border-gather-raised bg-gather-bg/60 p-3">
            <div>
              <label className="mb-1 block text-slate-300">Project Name</label>
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Client Web App or Internal Tool"
                className="w-full rounded border border-gather-line bg-gather-raised px-2.5 py-1.5 text-white"
              />
            </div>
            <div>
              <label className="mb-1 block text-slate-300">Local Git Repo Path (optional)</label>
              <input
                value={repoPath}
                onChange={(e) => setRepoPath(e.target.value)}
                placeholder="e.g. D:\Projects\my-app (or leave blank for sandbox)"
                className="w-full rounded border border-gather-line bg-gather-raised px-2.5 py-1.5 text-white"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1 block text-slate-300">Test Command</label>
                <input
                  value={testCmd}
                  onChange={(e) => setTestCmd(e.target.value)}
                  placeholder="e.g. pytest or php artisan test"
                  className="w-full rounded border border-gather-line bg-gather-raised px-2.5 py-1.5 text-white"
                />
              </div>
              <div>
                <label className="mb-1 block text-slate-300">Execution Mode</label>
                <select
                  value={driverMode}
                  onChange={(e) => setDriverMode(e.target.value)}
                  className="w-full rounded border border-gather-line bg-gather-raised px-2.5 py-1.5 text-white"
                >
                  <option value="demo">Demo Mode (safe simulation)</option>
                  <option value="auto">Auto (CLI → API → Demo)</option>
                  <option value="cli">Local Coding CLI</option>
                  <option value="api">OpenAI-Compatible API</option>
                </select>
              </div>
            </div>
          </div>
        )}

        {needsApiKey && (
          <div className="space-y-1.5 rounded-lg border border-amber-500/50 bg-amber-950/30 p-3">
            <p className="font-bold text-amber-200">
              ⚡ FreeLLMAPI Key Required for Real Coding
            </p>
            <input
              type="password"
              value={inlineApiKey}
              onChange={(e) => setInlineApiKey(e.target.value)}
              placeholder="Paste your FreeLLMAPI key (saves to Office Settings)…"
              className="w-full rounded border border-amber-500/40 bg-gather-panel px-2.5 py-1.5 text-white focus:border-amber-400 focus:outline-none"
            />
          </div>
        )}

        {isErpProject && (
          <div className="space-y-1.5">
            <p className="text-[11px] font-semibold text-gather-muted">
              Quick ERP Sprint Presets
            </p>
            <div className="flex flex-wrap gap-1.5">
              {ERP_SPRINT_PRESETS.map((preset) => (
                <button
                  key={preset.label}
                  type="button"
                  onClick={() => setRequirement(preset.brief)}
                  className="rounded-lg border border-gather-line bg-gather-raised px-2.5 py-1 text-[11px] font-semibold text-slate-200 transition hover:border-gather-accent hover:bg-gather-accent/20 hover:text-white"
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </div>
        )}

        <div>
          <label className="mb-1 block text-slate-300">
            Requirement / What should the team build?
          </label>
          <textarea
            rows={4}
            value={requirement}
            onChange={(e) => setRequirement(e.target.value)}
            placeholder="e.g. Build user authentication with login page, API endpoints, and unit tests."
            className="w-full rounded border border-gather-line bg-gather-raised px-3 py-2 text-white focus:border-gather-accentHover focus:outline-none"
          />
          <p className="mt-1 text-[11px] text-gather-muted">
            Tip: Mention &ldquo;secret&rdquo; or &ldquo;credentials&rdquo; in Demo Mode to watch an agent escalate to your Executive Suite!
          </p>
        </div>

        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded border border-gather-line px-3 py-1.5 text-slate-300 hover:bg-gather-raised"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={busy}
            className="rounded bg-gather-accent px-4 py-1.5 font-semibold text-white hover:bg-gather-accentHover disabled:opacity-50"
          >
            {busy ? "Starting Team…" : "Assign to Office"}
          </button>
        </div>
      </form>
    </ModalShell>
  );
}

export function HireAgentModal({
  onClose,
  onHired,
}: {
  onClose: () => void;
  onHired: () => void;
}) {
  const [name, setName] = useState("");
  const [role, setRole] = useState("DevOps");
  const [prompt, setPrompt] = useState("");
  const [driver, setDriver] = useState("auto");
  const [model, setModel] = useState("");
  const [cliCommand, setCliCommand] = useState("");
  const [color, setColor] = useState("#14b8a6");
  const [room, setRoom] = useState("engineering");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !role.trim()) {
      setErr("Both employee name and role are required.");
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      await officeApi.hireAgent({
        name: name.trim(),
        role: role.trim(),
        system_prompt: prompt.trim(),
        driver,
        model: model.trim(),
        cli_command: cliCommand.trim(),
        color,
        room,
      });
      onHired();
      onClose();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : String(e2));
    } finally {
      setBusy(false);
    }
  };

  return (
    <ModalShell title="🧑‍💻 Hire a New AI Employee" onClose={onClose}>
      <form onSubmit={(e) => void submit(e)} className="space-y-3 text-xs">
        {err && (
          <div
            role="alert"
            className="rounded border border-rose-500/60 bg-rose-950/50 px-3 py-2 text-rose-200"
          >
            {err}
          </div>
        )}
        <div className="grid grid-cols-2 gap-2.5">
          <div>
            <label className="mb-1 block text-slate-300">Employee Name</label>
            <input
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Platform SRE"
              className="w-full rounded border border-gather-line bg-gather-raised px-2.5 py-1.5 text-white"
            />
          </div>
          <div>
            <label className="mb-1 block text-slate-300">Role</label>
            <input
              required
              value={role}
              onChange={(e) => setRole(e.target.value)}
              placeholder="DevOps / Security / UI"
              className="w-full rounded border border-gather-line bg-gather-raised px-2.5 py-1.5 text-white"
            />
          </div>
        </div>
        <div>
          <label className="mb-1 block text-slate-300">Responsibilities / System Prompt</label>
          <textarea
            rows={3}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="You are an expert in Docker, CI/CD, and cPanel deployment…"
            className="w-full rounded border border-gather-line bg-gather-raised px-2.5 py-1.5 text-white"
          />
        </div>
        <div className="grid grid-cols-3 gap-2">
          <div>
            <label className="mb-1 block text-slate-300">Driver</label>
            <select
              value={driver}
              onChange={(e) => setDriver(e.target.value)}
              className="w-full rounded border border-gather-line bg-gather-raised px-2 py-1.5 text-white"
            >
              <option value="auto">Auto</option>
              <option value="cli">Local CLI</option>
              <option value="api">API</option>
              <option value="demo">Demo</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block text-slate-300">Model (optional)</label>
            <input
              value={model}
              onChange={(e) => setModel(e.target.value)}
              placeholder="gpt-4o-mini"
              className="w-full rounded border border-gather-line bg-gather-raised px-2 py-1.5 text-white"
            />
          </div>
          <div>
            <label className="mb-1 block text-slate-300">Shirt Color</label>
            <input
              type="color"
              value={color}
              onChange={(e) => setColor(e.target.value)}
              className="h-8 w-full cursor-pointer rounded border border-gather-line bg-gather-raised"
            />
          </div>
        </div>
        <div className="grid grid-cols-2 gap-2">
          <div>
            <label className="mb-1 block text-slate-300">Department / Room</label>
            <select
              value={room}
              onChange={(e) => setRoom(e.target.value)}
              className="w-full rounded border border-gather-line bg-gather-raised px-2.5 py-1.5 text-white"
            >
              <option value="engineering">💻 Engineering Floor</option>
              <option value="design_studio">🎨 Design &amp; Docs Studio</option>
              <option value="meeting_room">🗣️ War &amp; Meeting Room</option>
              <option value="qa_lab">🧪 QA &amp; Security Lab</option>
              <option value="devops_ops">🚀 DevOps &amp; Server Ops</option>
              <option value="lounge">☕ Café &amp; Game Lounge</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block text-slate-300">Custom CLI Override (optional)</label>
            <input
              value={cliCommand}
              onChange={(e) => setCliCommand(e.target.value)}
              placeholder='e.g. "claude" -p {prompt}'
              className="w-full rounded border border-gather-line bg-gather-raised px-2.5 py-1.5 text-white"
            />
          </div>
        </div>
        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded border border-gather-line px-3 py-1.5 text-slate-300 hover:bg-gather-raised"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={busy}
            className="rounded bg-emerald-600 px-4 py-1.5 font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            {busy ? "Hiring…" : "Hire Employee"}
          </button>
        </div>
      </form>
    </ModalShell>
  );
}

export function SettingsModal({
  settings,
  drivers,
  onClose,
  onSaved,
}: {
  settings: OfficeSettings;
  drivers: DriverStatus | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [form, setForm] = useState<OfficeSettings>({ ...settings });
  const [newApiKey, setNewApiKey] = useState("");
  const [clearSavedKey, setClearSavedKey] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [models, setModels] = useState<string[]>([]);
  const [modelStatus, setModelStatus] = useState<string | null>(null);
  const [fetchingModels, setFetchingModels] = useState(false);
  const [testingModels, setTestingModels] = useState(false);
  const [probeResults, setProbeResults] = useState<
    Array<{
      model: string;
      ok: boolean;
      status: number;
      latency_ms: number;
      error: string | null;
    }>
  >([]);

  const hasSavedMaskedKey =
    !clearSavedKey && settings.api_key.startsWith("••••") && settings.api_key.length > 0;

  const runTestModels = async () => {
    setTestingModels(true);
    setModelStatus(null);
    setErr(null);
    try {
      const res = await officeApi.testModels({
        api_base_url: form.api_base_url,
        api_key: newApiKey.trim() || undefined,
      });
      setProbeResults(res.results ?? []);
      if (res.ok && res.recommended && Object.keys(res.recommended).length > 0) {
        setForm((prev) => ({ ...prev, ...res.recommended }));
        setModelStatus(
          `Auto-picked best live models! Powerful: ${res.recommended.api_model_powerful ?? "-"}, Balanced: ${res.recommended.api_model_balanced ?? "-"}, Fast: ${res.recommended.api_model_fast ?? "-"}. Click Save.`
        );
      } else {
        setModelStatus(res.error ?? "No working models found.");
      }
    } catch (error) {
      setModelStatus(error instanceof Error ? error.message : String(error));
    } finally {
      setTestingModels(false);
    }
  };

  const loadModels = async () => {
    setFetchingModels(true);
    setModelStatus(null);
    setErr(null);
    try {
      const res = await officeApi.fetchModels({
        api_base_url: form.api_base_url,
        api_key: newApiKey.trim() || undefined,
      });
      if (res.ok) {
        setModels(res.models);
        setModelStatus(`Found ${res.models.length} model(s) on your FreeLLMAPI router.`);
        if (!form.api_model && res.models[0]) {
          setForm((prev) => ({ ...prev, api_model: res.models[0] }));
        }
      } else {
        setModelStatus(res.error ?? "Could not fetch models.");
      }
    } catch (error) {
      setModelStatus(error instanceof Error ? error.message : String(error));
    } finally {
      setFetchingModels(false);
    }
  };

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const payload: Partial<OfficeSettings> = {
        default_driver: form.default_driver,
        cli_command: form.cli_command,
        api_base_url: form.api_base_url,
        api_model: form.api_model,
        api_model_fast: form.api_model_fast,
        api_model_balanced: form.api_model_balanced,
        api_model_powerful: form.api_model_powerful,
        budget_cap: form.budget_cap,
        max_retries: form.max_retries,
      };
      if (newApiKey.trim().length > 0) {
        payload.api_key = newApiKey.trim();
      } else if (clearSavedKey) {
        payload.api_key = "";
      }
      await officeApi.updateSettings(payload);
      onSaved();
      onClose();
    } catch (error) {
      setErr(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  };

  return (
    <ModalShell title="⚡ FreeLLMAPI & Office Settings" onClose={onClose}>
      <form onSubmit={(e) => void save(e)} className="space-y-3 text-xs">
        {err && (
          <div
            role="alert"
            className="rounded border border-rose-500/60 bg-rose-950/50 px-3 py-2 text-rose-200"
          >
            {err}
          </div>
        )}
        <div className="space-y-2 rounded-lg border border-gather-accentHover/40 bg-violet-950/30 p-3">
          <div className="flex items-center justify-between">
            <p className="font-bold text-violet-200">FreeLLMAPI Multi-Model Router</p>
            <button
              type="button"
              onClick={() =>
                setForm((prev) => ({
                  ...prev,
                  default_driver: "api",
                  api_base_url: "http://127.0.0.1:31415/v1",
                }))
              }
              className="rounded border border-violet-400/50 bg-violet-900/50 px-2 py-0.5 text-[11px] font-semibold text-violet-100 hover:bg-violet-800/70"
            >
              Use Local FreeLLMAPI (:31415)
            </button>
          </div>
          <div>
            <label className="mb-1 block text-slate-300">Base URL (OpenAI-Compatible)</label>
            <input
              value={form.api_base_url}
              onChange={(e) => setForm({ ...form, api_base_url: e.target.value })}
              placeholder="http://127.0.0.1:31415/v1"
              className="w-full rounded border border-gather-line bg-gather-panel px-2.5 py-1.5 text-white"
            />
          </div>
          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <label className="block text-slate-300">API Key</label>
              {hasSavedMaskedKey && (
                <div className="flex items-center gap-2">
                  <span className="rounded border border-emerald-500/40 bg-emerald-950/50 px-2 py-0.5 text-[11px] text-emerald-300">
                    Saved: {settings.api_key}
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setClearSavedKey(true);
                      setNewApiKey("");
                    }}
                    className="text-[11px] text-rose-300 hover:text-rose-200"
                  >
                    Clear Key
                  </button>
                </div>
              )}
              {clearSavedKey && (
                <span className="text-[11px] text-amber-300">
                  Key will be cleared on save
                </span>
              )}
            </div>
            <div className="flex gap-2">
              <input
                type="password"
                value={newApiKey}
                onChange={(e) => {
                  setNewApiKey(e.target.value);
                  if (e.target.value) setClearSavedKey(false);
                }}
                placeholder={
                  hasSavedMaskedKey
                    ? "Enter a new key to replace saved key…"
                    : "Paste your FreeLLMAPI key…"
                }
                className="flex-1 rounded border border-gather-line bg-gather-panel px-2.5 py-1.5 text-white"
              />
              <button
                type="button"
                onClick={() => void loadModels()}
                disabled={fetchingModels || testingModels}
                className="shrink-0 rounded bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
              >
                {fetchingModels ? "Loading…" : "Fetch Models"}
              </button>
              <button
                type="button"
                onClick={() => void runTestModels()}
                disabled={testingModels || fetchingModels}
                className="shrink-0 rounded bg-sky-600 px-3 py-1.5 font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
              >
                {testingModels ? "Testing…" : "Test & Auto-Pick"}
              </button>
            </div>
          </div>
          {probeResults.length > 0 && (
            <div className="flex flex-wrap gap-1 pt-1">
              {probeResults.map((r) => (
                <span
                  key={r.model}
                  title={r.error ?? `HTTP ${r.status}`}
                  className={`rounded border px-1.5 py-0.5 font-mono text-[10px] ${
                    r.ok
                      ? "border-emerald-500/40 bg-emerald-950/60 text-emerald-200"
                      : "border-rose-500/40 bg-rose-950/50 text-rose-300"
                  }`}
                >
                  {r.ok ? "✓" : "✗"} {r.model} ({r.latency_ms}ms)
                </span>
              ))}
            </div>
          )}
          {modelStatus && (
            <p className={`text-[11px] ${models.length > 0 ? "text-emerald-300" : "text-amber-300"}`}>
              {modelStatus}
            </p>
          )}
          <datalist id="freellmapi-models">
            {models.map((m) => (
              <option key={m} value={m} />
            ))}
          </datalist>
          <div className="grid grid-cols-2 gap-2 pt-1">
            <div>
              <label className="mb-0.5 block text-[11px] text-gather-muted">Default / Fallback Model</label>
              <input
                list="freellmapi-models"
                value={form.api_model}
                onChange={(e) => setForm({ ...form, api_model: e.target.value })}
                placeholder="auto"
                className="w-full rounded border border-gather-line bg-gather-panel px-2 py-1 text-white"
              />
            </div>
            <div>
              <label className="mb-0.5 block text-[11px] text-gather-muted">Fast Model (QA / Chat)</label>
              <input
                list="freellmapi-models"
                value={form.api_model_fast}
                onChange={(e) => setForm({ ...form, api_model_fast: e.target.value })}
                placeholder="optional"
                className="w-full rounded border border-gather-line bg-gather-panel px-2 py-1 text-white"
              />
            </div>
            <div>
              <label className="mb-0.5 block text-[11px] text-gather-muted">Balanced Model (PM / Review)</label>
              <input
                list="freellmapi-models"
                value={form.api_model_balanced}
                onChange={(e) => setForm({ ...form, api_model_balanced: e.target.value })}
                placeholder="optional"
                className="w-full rounded border border-gather-line bg-gather-panel px-2 py-1 text-white"
              />
            </div>
            <div>
              <label className="mb-0.5 block text-[11px] text-gather-muted">Powerful Model (Coding)</label>
              <input
                list="freellmapi-models"
                value={form.api_model_powerful}
                onChange={(e) => setForm({ ...form, api_model_powerful: e.target.value })}
                placeholder="optional"
                className="w-full rounded border border-gather-line bg-gather-panel px-2 py-1 text-white"
              />
            </div>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <div>
            <label className="mb-1 block text-slate-300">Default Driver</label>
            <select
              value={form.default_driver}
              onChange={(e) => setForm({ ...form, default_driver: e.target.value })}
              className="w-full rounded border border-gather-line bg-gather-raised px-2 py-1.5 text-white"
            >
              <option value="auto">Auto (CLI → FreeLLMAPI → Demo)</option>
              <option value="api">FreeLLMAPI / OpenAI API</option>
              <option value="cli">Local CLI</option>
              <option value="demo">Demo Mode</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block text-slate-300">Max QA Retries</label>
            <input
              type="number"
              min={1}
              max={10}
              value={form.max_retries}
              onChange={(e) => setForm({ ...form, max_retries: e.target.value })}
              className="w-full rounded border border-gather-line bg-gather-raised px-2 py-1.5 text-white"
            />
          </div>
        </div>

        <div className="flex flex-wrap gap-3 rounded-lg border border-gather-raised bg-gather-bg/70 p-2 text-[11px]">
          <span className={drivers?.claude ? "text-emerald-400" : "text-gather-muted"}>
            claude: {drivers?.claude ? "found" : "not in PATH"}
          </span>
          <span className={drivers?.gemini ? "text-emerald-400" : "text-gather-muted"}>
            gemini: {drivers?.gemini ? "found" : "not in PATH"}
          </span>
          <span className={drivers?.git ? "text-emerald-400" : "text-gather-muted"}>
            git: {drivers?.git ? "found" : "missing"}
          </span>
        </div>

        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded border border-gather-line px-3 py-1.5 text-slate-300 hover:bg-gather-raised"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={busy}
            className="rounded bg-gather-accent px-4 py-1.5 font-semibold text-white hover:bg-gather-accentHover disabled:opacity-50"
          >
            Save Settings
          </button>
        </div>
      </form>
    </ModalShell>
  );
}
