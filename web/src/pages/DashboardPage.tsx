import { useCallback, useEffect, useMemo, useState } from "react";
import { Play } from "lucide-react";
import {
  fetchRuntimeSettings,
  fetchStats,
  triggerScan,
  type ScanTriggerStatus,
} from "../api/client";
import { useLocale } from "../i18n/LocaleProvider";
import type { DashboardStats, RuntimeSettings } from "../types";
import { formatUtc8DateTime } from "../utils/time";

interface Bar {
  key: string;
  value: number;
  color: string;
}

function asciiBar(pct: number): string {
  const total = 32;
  const filled = Math.max(0, Math.min(total, Math.round(pct * total)));
  return "▌".repeat(filled);
}

export function DashboardPage() {
  const { t } = useLocale();
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [scanFeedback, setScanFeedback] = useState<ScanTriggerStatus | null>(null);
  const [scanSubmitting, setScanSubmitting] = useState(false);
  const [scanTarget, setScanTarget] = useState<string>("");
  const [runtime, setRuntime] = useState<RuntimeSettings | null>(null);

  const reload = useCallback(async () => {
    try {
      const response = await fetchStats();
      setStats(response);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    const wrapped = async () => {
      if (cancelled) return;
      await reload();
    };

    void wrapped();
    const id = window.setInterval(() => void wrapped(), 10000);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, [reload]);

  useEffect(() => {
    fetchRuntimeSettings()
      .then(setRuntime)
      .catch(() => {/* keep null */});
  }, []);

  const isScanRunning = stats?.latest_scan?.status === "running";

  const handleScanNow = useCallback(async () => {
    if (scanSubmitting || isScanRunning) return;
    setScanSubmitting(true);
    setScanFeedback(null);
    try {
      const result = await triggerScan(scanTarget || undefined);
      setScanFeedback(result.status);
      if (result.status === "scheduled") {
        window.setTimeout(() => void reload(), 1200);
      }
    } catch (err) {
      setScanFeedback("error");
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setScanSubmitting(false);
      window.setTimeout(() => setScanFeedback(null), 5000);
    }
  }, [scanSubmitting, isScanRunning, reload, scanTarget]);

  const bars: Bar[] = useMemo(() => {
    if (!stats) return [];
    return [
      { key: "TWEETS    ", value: stats.tweets.total, color: "var(--accent)" },
      { key: "1H        ", value: stats.tweets.last_1h, color: "var(--red)" },
      { key: "24H       ", value: stats.tweets.last_24h, color: "var(--cyan)" },
      { key: "EVT_ACTIVE", value: stats.events.active, color: "var(--green)" },
      { key: "KOLS      ", value: stats.kols.total, color: "var(--amber)" },
      { key: "AI        ", value: stats.analyses.total, color: "var(--magenta)" },
    ];
  }, [stats]);

  const max = Math.max(1, ...bars.map((b) => b.value));

  return (
    <div className="grid grid-cols-12" style={{ gap: "1px", background: "var(--line)" }}>
      {/* Header strip */}
      <header className="col-span-12 term-panel border-l-0 border-r-0 border-t-0 px-4 lg:px-6 py-3 flex items-center justify-between flex-wrap gap-3">
        <div>
          <div className="text-[10px] term-muted uppercase tracking-wider">{t("dashboard.breadcrumb")}</div>
          <h1 className="text-lg font-semibold mt-0.5">
            <span className="term-panel-title">{t("dashboard.title")}</span>
            <span className="term-muted ml-2">— {t("dashboard.subtitle")}</span>
          </h1>
        </div>
        <div className="flex items-center gap-3 flex-wrap">
          {scanFeedback ? (
            <span
              className="text-[11px] px-2 py-1 border"
              style={{
                color:
                  scanFeedback === "scheduled"
                    ? "var(--green)"
                    : scanFeedback === "error"
                      ? "var(--red)"
                      : "var(--amber)",
                borderColor:
                  scanFeedback === "scheduled"
                    ? "var(--green)"
                    : scanFeedback === "error"
                      ? "var(--red)"
                      : "var(--amber)",
              }}
            >
              {t(`dashboard.scan.${scanFeedback}`)}
            </span>
          ) : null}
          <select
            value={scanTarget}
            onChange={(e) => setScanTarget(e.target.value)}
            disabled={scanSubmitting || isScanRunning}
            className="term-input px-2 py-1 text-[11px] tabular-nums"
            title={t("dashboard.scanTarget")}
          >
            <option value="">{t("dashboard.scanTargetFull")}</option>
            <option value="trending">trending</option>
            <option value="timeline">timeline</option>
            {(runtime?.scan_topics ?? []).map((topic) => (
              <option key={topic} value={`discover:${topic}`}>discover:{topic}</option>
            ))}
            {(runtime?.scan_list_ids ?? []).map((lid) => (
              <option key={lid} value={`list:${lid}`}>list:{lid}</option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => void handleScanNow()}
            disabled={scanSubmitting || isScanRunning}
            className="term-btn px-3 py-1.5 text-[11px] inline-flex items-center gap-1.5 disabled:opacity-50 disabled:cursor-not-allowed"
            style={isScanRunning ? { color: "var(--amber)", borderColor: "var(--amber)" } : undefined}
          >
            <Play className="h-3 w-3" />
            {scanSubmitting
              ? t("dashboard.scanStarting")
              : isScanRunning
                ? t("dashboard.scanRunning")
                : t("dashboard.scanNow")}
          </button>
          <div className="flex items-center gap-2 text-[10px] term-muted">
            <span className="term-led" style={{ color: "var(--green)" }} />
            <span>{t("dashboard.autoRefresh")}</span>
          </div>
        </div>
      </header>

      {error ? (
        <div
          className="col-span-12 px-4 py-3 text-[12px] border-b term-line"
          style={{ background: "rgba(255,82,119,0.08)", color: "var(--red)" }}
        >
          {t("dashboard.error", { error })}
        </div>
      ) : null}

      {/* KPI cells */}
      <section
        className="col-span-12 grid grid-cols-2 xl:grid-cols-4"
        style={{ gap: "1px", background: "var(--line)" }}
      >
        <article className="term-panel border-l-0 px-5 py-5">
          <div className="text-[10px] term-muted uppercase tracking-wider">{t("dashboard.kpi.tweetsTotal")}</div>
          <div className="text-4xl term-accent font-semibold tabular-nums mt-2">
            {loading && !stats ? "—" : stats?.tweets.total.toLocaleString("en-US")}
          </div>
          <div className="mt-2 text-[11px] term-green tabular-nums">
            ▲ {stats?.tweets.last_1h.toLocaleString("en-US") ?? "—"} / 1h ·{" "}
            <span className="term-muted">▲ {stats?.tweets.last_24h.toLocaleString("en-US") ?? "—"} / 24h</span>
          </div>
        </article>
        <article className="term-panel px-5 py-5">
          <div className="text-[10px] term-muted uppercase tracking-wider">{t("dashboard.kpi.eventsActive")}</div>
          <div className="text-4xl term-amber font-semibold tabular-nums mt-2">
            {loading && !stats ? "—" : stats?.events.active.toLocaleString("en-US")}
          </div>
          <div className="mt-2 text-[11px] term-muted tabular-nums">
            {t("common.total")} {stats?.events.total.toLocaleString("en-US") ?? "—"}
          </div>
        </article>
        <article className="term-panel px-5 py-5">
          <div className="text-[10px] term-muted uppercase tracking-wider">{t("dashboard.kpi.kolsTracked")}</div>
          <div className="text-4xl term-cyan font-semibold tabular-nums mt-2">
            {loading && !stats ? "—" : stats?.kols.total.toLocaleString("en-US")}
          </div>
          <div className="mt-2 text-[11px] term-muted">{t("dashboard.profileClustered")}</div>
        </article>
        <article className="term-panel border-r-0 px-5 py-5">
          <div className="text-[10px] term-muted uppercase tracking-wider">{t("dashboard.kpi.aiAnalyses")}</div>
          <div className="text-4xl term-magenta font-semibold tabular-nums mt-2">
            {loading && !stats ? "—" : stats?.analyses.total.toLocaleString("en-US")}
          </div>
          <div className="mt-2 text-[11px] term-muted">{t("dashboard.usedByEvent")}</div>
        </article>
      </section>

      {/* Volume snapshot — ASCII bars */}
      <section className="col-span-12 xl:col-span-8 term-panel border-l-0 border-r-0">
        <div className="px-5 py-3 border-b term-line flex items-center justify-between">
          <div className="text-[11px] uppercase term-panel-title">{t("dashboard.volumeSnapshot")}</div>
          <span className="text-[10px] term-muted">{t("dashboard.currentTotals")}</span>
        </div>
        <div className="px-5 py-4 term-grid-bg">
          {bars.length === 0 ? (
            <div className="py-12 text-center term-muted text-[11px]">
              {loading ? t("dashboard.loading") : t("dashboard.noData")}
              <span className="term-blink">_</span>
            </div>
          ) : (
            <div className="term-ascii text-[12px] leading-[1.55]">
              {bars.map((bar) => {
                const pct = bar.value / max;
                return (
                  <div key={bar.key} className="flex items-center gap-3">
                    <span className="term-muted">{bar.key}</span>
                    <span style={{ color: bar.color }}>{asciiBar(pct)}</span>
                    <span className="term-fg tabular-nums ml-auto">
                      {bar.value.toLocaleString("en-US")}
                    </span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </section>

      {/* Latest scan */}
      <section className="col-span-12 xl:col-span-4 term-panel border-r-0">
        <div className="px-5 py-3 border-b term-line flex items-center justify-between">
          <div className="text-[11px] uppercase term-panel-title">{t("dashboard.scannerStatus")}</div>
          <span className="text-[10px] term-green inline-flex items-center gap-1">
            <span className="term-led" style={{ color: "var(--green)" }} />
            {t("dashboard.online")}
          </span>
        </div>
        <div className="text-[12px]">
          <div className="px-5 py-2.5 border-b term-line flex justify-between">
            <span className="term-muted">{t("dashboard.startedAt")}</span>
            <span className="tabular-nums">{formatUtc8DateTime(stats?.latest_scan?.started_at)}</span>
          </div>
          <div className="px-5 py-2.5 border-b term-line flex justify-between">
            <span className="term-muted">{t("dashboard.nextScanAt")}</span>
            <span className="term-amber tabular-nums">{formatUtc8DateTime(stats?.next_scan_at)}</span>
          </div>
          <div className="px-5 py-2.5 border-b term-line flex justify-between">
            <span className="term-muted">{t("dashboard.status")}</span>
            <span className="term-green">● {stats?.latest_scan?.status ?? "—"}</span>
          </div>
          <div className="px-5 py-2.5 flex justify-between">
            <span className="term-muted">{t("dashboard.scanType")}</span>
            <span className="term-cyan">{stats?.latest_scan?.scan_type ?? "—"}</span>
          </div>
        </div>

        <div className="px-5 py-3 border-t term-line">
          <div className="text-[10px] term-muted uppercase tracking-wider mb-2">// {t("dashboard.shortcuts")}</div>
          <div className="grid grid-cols-2 gap-1.5 text-[11px]">
            <a href="/events" className="term-btn px-2.5 py-1.5 text-center">[F2] Events</a>
            <a href="/tweets" className="term-btn px-2.5 py-1.5 text-center">[F3] Tweets</a>
            <a href="/kols" className="term-btn px-2.5 py-1.5 text-center">[F4] KOLs</a>
            <a href="/drafts" className="term-btn px-2.5 py-1.5 text-center">[F5] Drafts</a>
          </div>
        </div>
      </section>

      {/* Pulse log */}
      <section className="col-span-12 term-panel border-l-0 border-r-0 border-b-0">
        <div className="px-5 py-3 border-b term-line flex items-center justify-between">
          <div className="text-[11px] uppercase term-panel-title">{t("dashboard.systemPulse")}</div>
          <span className="text-[10px] term-muted">{t("dashboard.last30s")}</span>
        </div>
        <div className="px-5 py-4 text-[11px] leading-relaxed space-y-1 term-ascii">
          <div>
            <span className="term-muted">{formatUtc8DateTime(stats?.latest_scan?.started_at) || "--:--:--"}</span>{" "}
            <span className="term-green">[OK]</span> latest scan ·{" "}
            <span className="term-cyan">{stats?.latest_scan?.scan_type ?? "—"}</span>
          </div>
          <div>
            <span className="term-muted">--:--:--</span>{" "}
            <span className="term-cyan">[INF]</span> tweets last 1h ·{" "}
            <span className="term-fg">{stats?.tweets.last_1h ?? "—"}</span>
          </div>
          <div>
            <span className="term-muted">--:--:--</span>{" "}
            <span className="term-cyan">[INF]</span> tweets last 24h ·{" "}
            <span className="term-fg">{stats?.tweets.last_24h ?? "—"}</span>
          </div>
          <div>
            <span className="term-muted">--:--:--</span>{" "}
            <span className="term-amber">[WRN]</span> next scan ·{" "}
            <span className="term-fg">{formatUtc8DateTime(stats?.next_scan_at) || "—"}</span>
          </div>
          <div className="term-muted">{t("dashboard.streaming")}<span className="term-blink">_</span></div>
        </div>
      </section>
    </div>
  );
}
