import { useCallback, useEffect, useState } from "react";
import { ApiError, fetchCost, type CostReport } from "../lib/api";

function formatCurrency(n: number): string {
  return n.toLocaleString(undefined, {
    style: "currency",
    currency: "USD",
  });
}

export default function CostMeter() {
  const [cost, setCost] = useState<CostReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setCost(await fetchCost());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return (
    <section aria-label="Cost meter" className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold text-slate-100">Cost Meter</h2>
        <button
          type="button"
          onClick={() => void refresh()}
          disabled={loading}
          className="rounded-md border border-slate-600 bg-slate-700 px-3 py-1.5 text-sm font-medium text-slate-100 transition hover:bg-slate-600 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {loading ? "Refreshing…" : "Refresh"}
        </button>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-md border border-rose-700 bg-rose-900/40 px-4 py-3 text-sm text-rose-200"
        >
          Failed to load cost data: {error}
        </div>
      )}

      {cost && !error ? (
        <>
          <dl className="grid grid-cols-2 gap-4">
            <div className="rounded-lg border border-slate-700 bg-slate-800/60 p-4">
              <dt className="text-xs uppercase tracking-wide text-slate-400">
                Total Spent
              </dt>
              <dd className="mt-1 text-2xl font-bold text-slate-100">
                {formatCurrency(cost.total_spent)}
              </dd>
            </div>
            <div className="rounded-lg border border-slate-700 bg-slate-800/60 p-4">
              <dt className="text-xs uppercase tracking-wide text-slate-400">
                Remaining Budget
              </dt>
              <dd className="mt-1 text-2xl font-bold text-emerald-400">
                {formatCurrency(cost.remaining_budget)}
              </dd>
            </div>
          </dl>

          {(() => {
            const total = cost.total_spent + cost.remaining_budget;
            const pct =
              total > 0 ? Math.min(100, Math.max(0, (cost.total_spent / total) * 100)) : 0;
            return (
              <div>
                <div
                  role="progressbar"
                  aria-valuenow={Math.round(pct)}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-label="Budget consumed"
                  className="h-3 w-full overflow-hidden rounded-full bg-slate-700"
                >
                  <div
                    className="h-full rounded-full bg-emerald-500 transition-all"
                    style={{ width: `${pct}%` }}
                  />
                </div>
                <p className="mt-1 text-xs text-slate-400">
                  {Math.round(pct)}% of total budget consumed
                </p>
              </div>
            );
          })()}
        </>
      ) : loading ? (
        <p className="text-sm text-slate-400">Loading cost data…</p>
      ) : null}
    </section>
  );
}
