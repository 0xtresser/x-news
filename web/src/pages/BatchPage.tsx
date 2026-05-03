import { useCallback, useEffect, useMemo, useState } from "react";
import { Play } from "lucide-react";
import { fetchBatchJob, listBatchJobs, startBatchJob } from "../api/client";
import { useLocale } from "../i18n/LocaleProvider";
import type { BatchJobInfo, BatchOp } from "../types";
import { formatUtc8DateTime } from "../utils/time";

const OP_LABELS: BatchOp[] = ["follow", "unfollow", "add_to_list"];

function statusColor(status: string): string {
  switch (status) {
    case "done":
      return "var(--green)";
    case "failed":
      return "var(--red)";
    case "skipped":
      return "var(--amber)";
    case "deferred":
      return "var(--cyan)";
    default:
      return "var(--muted)";
  }
}

export function BatchPage() {
  const { t } = useLocale();
  const [op, setOp] = useState<BatchOp>("follow");
  const [listId, setListId] = useState("");
  const [handlesText, setHandlesText] = useState("");
  const [activeJob, setActiveJob] = useState<BatchJobInfo | null>(null);
  const [recentJobs, setRecentJobs] = useState<BatchJobInfo[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handles = useMemo(
    () =>
      handlesText
        .split(/[\s,]+/)
        .map((h) => h.trim().replace(/^@/, ""))
        .filter(Boolean),
    [handlesText],
  );

  const reloadJobs = useCallback(async () => {
    try {
      const list = await listBatchJobs();
      setRecentJobs(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    void reloadJobs();
    const id = window.setInterval(() => void reloadJobs(), 4000);
    return () => window.clearInterval(id);
  }, [reloadJobs]);

  // Poll the active job for live progress
  useEffect(() => {
    if (!activeJob || activeJob.state !== "running") return;
    const id = window.setInterval(async () => {
      try {
        const next = await fetchBatchJob(activeJob.job_id);
        setActiveJob(next);
        if (next.state !== "running") {
          window.clearInterval(id);
          await reloadJobs();
        }
      } catch {
        /* keep polling */
      }
    }, 1500);
    return () => window.clearInterval(id);
  }, [activeJob, reloadJobs]);

  const start = async () => {
    if (handles.length === 0) return;
    if (op === "add_to_list" && !listId.trim()) {
      setError(t("batch.error.listIdRequired"));
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const job = await startBatchJob(op, handles, op === "add_to_list" ? listId.trim() : undefined);
      setActiveJob(job);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSubmitting(false);
    }
  };

  const completedRatio = activeJob
    ? `${activeJob.completed} / ${activeJob.total}`
    : "—";

  return (
    <div className="grid grid-cols-12" style={{ gap: "1px", background: "var(--line)" }}>
      <header className="col-span-12 term-panel border-l-0 border-r-0 border-t-0 px-4 lg:px-6 py-3 flex items-center justify-between flex-wrap gap-3">
        <div>
          <div className="text-[10px] term-muted uppercase tracking-wider">{t("batch.breadcrumb")}</div>
          <h1 className="text-lg font-semibold mt-0.5">
            <span className="term-panel-title">{t("batch.title")}</span>
            <span className="term-muted ml-2">— {t("batch.subtitle")}</span>
          </h1>
        </div>
      </header>

      {error ? (
        <div
          className="col-span-12 px-4 py-3 text-[12px] border-b term-line"
          style={{ background: "rgba(255,82,119,0.08)", color: "var(--red)" }}
        >
          {error}
        </div>
      ) : null}

      <section className="col-span-12 lg:col-span-7 term-panel">
        <div className="px-5 py-3 border-b term-line text-[11px] uppercase term-panel-title">
          {t("batch.section.input")}
        </div>
        <div className="px-5 py-4 space-y-3 text-[11px]">
          <div className="flex flex-wrap gap-1.5">
            {OP_LABELS.map((o) => (
              <button
                key={o}
                type="button"
                onClick={() => setOp(o)}
                className={["term-btn px-3 py-1.5", op === o ? "term-btn-active" : ""].join(" ")}
              >
                {t(`batch.op.${o}`)}
              </button>
            ))}
          </div>
          {op === "add_to_list" ? (
            <label className="flex flex-col gap-1">
              <span className="term-muted uppercase tracking-wider">{t("batch.field.listId")}</span>
              <input
                className="term-input px-2 py-1 text-[12px]"
                value={listId}
                onChange={(e) => setListId(e.target.value)}
                placeholder="e.g. 2030248176842903658"
              />
            </label>
          ) : null}
          <label className="flex flex-col gap-1">
            <span className="term-muted uppercase tracking-wider">
              {t("batch.field.handles", { count: handles.length })}
            </span>
            <textarea
              className="term-input px-2 py-1 text-[12px] font-mono"
              rows={8}
              value={handlesText}
              onChange={(e) => setHandlesText(e.target.value)}
              placeholder="@user1, @user2, …"
            />
          </label>
          <div className="flex justify-end">
            <button
              type="button"
              onClick={() => void start()}
              disabled={submitting || handles.length === 0}
              className="term-btn px-3 py-1.5 inline-flex items-center gap-1.5 disabled:opacity-50"
            >
              <Play className="h-3 w-3" />
              {t("batch.action.run")}
            </button>
          </div>
        </div>
      </section>

      <section className="col-span-12 lg:col-span-5 term-panel">
        <div className="px-5 py-3 border-b term-line text-[11px] uppercase term-panel-title flex justify-between">
          <span>{t("batch.section.activeJob")}</span>
          <span className="term-muted normal-case">{completedRatio}</span>
        </div>
        <div className="px-5 py-4 text-[11px] space-y-2">
          {!activeJob ? (
            <div className="term-muted">{t("batch.activeJob.empty")}</div>
          ) : (
            <>
              <div className="flex justify-between">
                <span className="term-muted">job</span>
                <span className="tabular-nums">{activeJob.job_id}</span>
              </div>
              <div className="flex justify-between">
                <span className="term-muted">state</span>
                <span style={{ color: activeJob.state === "done" ? "var(--green)" : activeJob.state === "failed" ? "var(--red)" : "var(--amber)" }}>
                  {activeJob.state}
                </span>
              </div>
              {activeJob.error ? <div className="term-red text-[10px]">{activeJob.error}</div> : null}
              <ul className="space-y-1 max-h-[240px] overflow-y-auto term-grid-bg p-2">
                {activeJob.progress.map((p) => (
                  <li key={p.handle} className="flex justify-between gap-3 font-mono">
                    <span>@{p.handle}</span>
                    <span style={{ color: statusColor(p.status) }}>{p.status}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      </section>

      <section className="col-span-12 term-panel">
        <div className="px-5 py-3 border-b term-line text-[11px] uppercase term-panel-title">
          {t("batch.section.recent")}
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-[11px]">
            <thead>
              <tr className="text-[10px] term-muted uppercase">
                <th className="text-left px-4 py-2">job</th>
                <th className="text-left px-4 py-2">op</th>
                <th className="text-right px-4 py-2">progress</th>
                <th className="text-left px-4 py-2">state</th>
                <th className="text-left px-4 py-2">started</th>
              </tr>
            </thead>
            <tbody>
              {recentJobs.map((j) => (
                <tr
                  key={j.job_id}
                  className="border-t term-line cursor-pointer hover:term-bg-hover"
                  onClick={() => setActiveJob(j)}
                >
                  <td className="px-4 py-2 tabular-nums">{j.job_id}</td>
                  <td className="px-4 py-2">{j.op}</td>
                  <td className="px-4 py-2 text-right tabular-nums">{j.completed} / {j.total}</td>
                  <td className="px-4 py-2" style={{ color: statusColor(j.state === "done" ? "done" : j.state === "failed" ? "failed" : "pending") }}>{j.state}</td>
                  <td className="px-4 py-2 tabular-nums term-muted">{formatUtc8DateTime(j.started_at)}</td>
                </tr>
              ))}
              {recentJobs.length === 0 ? (
                <tr><td colSpan={5} className="px-4 py-6 text-center term-muted">{t("batch.recent.empty")}</td></tr>
              ) : null}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
