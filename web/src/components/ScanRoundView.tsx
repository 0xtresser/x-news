import { useCallback, useEffect, useState } from "react";
import { ArrowUpRight, ChevronDown, ChevronRight } from "lucide-react";
import { fetchScanRuns, fetchTweetsByScanRun } from "../api/client";
import { useLocale } from "../i18n/LocaleProvider";
import type {
  ScanRunFullInfo,
  ScanRunSubInfo,
  TweetWithAnalysis,
} from "../types";
import { formatUtc8DateTime, getApiTimestamp } from "../utils/time";

function truncate(text: string, max: number): string {
  if (text.length <= max) return text;
  return text.slice(0, max) + "…";
}

function originalTweetUrl(item: TweetWithAnalysis): string {
  return item.tweet.url || `https://x.com/${item.tweet.author}/status/${item.tweet.id}`;
}

function durationSeconds(
  startedAt: string | null,
  completedAt: string | null,
): number | null {
  const start = getApiTimestamp(startedAt);
  if (!start) return null;
  const end = completedAt ? getApiTimestamp(completedAt) : Date.now();
  if (!end) return null;
  return Math.max(0, Math.round((end - start) / 1000));
}

function effectiveMasterStatus(run: ScanRunFullInfo): string {
  if (run.status === "failed") return "failed";
  if (run.status === "running") return "running";
  const anyFailed = run.sub_runs.some((s) => s.status === "failed");
  if (anyFailed) return "partial";
  return run.status || "completed";
}

interface StatusIconProps {
  status: string;
}

function StatusIcon({ status }: StatusIconProps) {
  if (status === "completed") {
    return <span className="term-green font-bold w-4 inline-block text-center">✓</span>;
  }
  if (status === "failed") {
    return <span className="term-red font-bold w-4 inline-block text-center">✗</span>;
  }
  if (status === "partial") {
    return <span className="term-amber font-bold w-4 inline-block text-center">⚠</span>;
  }
  if (status === "skipped") {
    return <span className="term-muted font-bold w-4 inline-block text-center">–</span>;
  }
  return (
    <span className="term-cyan font-bold w-4 inline-block text-center term-blink">
      ●
    </span>
  );
}

interface SubScanRowProps {
  sub: ScanRunSubInfo;
  open: boolean;
  onToggle: () => void;
  tweets: TweetWithAnalysis[] | undefined;
  loading: boolean;
}

function visibleSubRuns(subRuns: ScanRunSubInfo[]): ScanRunSubInfo[] {
  return subRuns.filter((sub) => {
    if (sub.scan_type !== "trending") return true;
    const trends = sub.metadata?.trends ?? [];
    return (sub.tweets_found || 0) > 0 || trends.length > 0;
  });
}

function TweetList({
  tweets,
  lang,
}: {
  tweets: TweetWithAnalysis[];
  lang: string;
}) {
  const { t } = useLocale();
  return (
    <div className="space-y-2">
      {tweets.map((item) => {
        const summary =
          lang === "en"
            ? item.analysis.summary_en ?? item.analysis.summary
            : item.analysis.summary;
        const analyzed = Boolean(item.analysis.analyzed_at);
        return (
          <article key={item.tweet.id} className="border term-line px-3 py-2">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <a
                href={`https://x.com/${item.tweet.author}`}
                target="_blank"
                rel="noreferrer"
                className="term-cyan font-semibold text-[12px] hover:underline"
                onClick={(e) => e.stopPropagation()}
              >
                @{item.tweet.author}
              </a>
              {item.tweet.author_name ? (
                <span className="term-muted text-[10.5px]">
                  {item.tweet.author_name}
                </span>
              ) : null}
              {item.tweet.source ? (
                <span className="px-1.5 py-0.5 border term-line term-cyan text-[10px]">
                  {item.tweet.source}
                </span>
              ) : null}
              <a
                href={originalTweetUrl(item)}
                target="_blank"
                rel="noreferrer"
                className="term-amber hover:underline inline-flex items-center gap-1 text-[10.5px]"
                onClick={(e) => e.stopPropagation()}
              >
                {t("tweets.stats.sourceLink")} <ArrowUpRight className="h-3 w-3" />
              </a>
            </div>
            <p className="mt-1.5 text-[12px] leading-5 term-fg whitespace-pre-wrap">
              {truncate(item.tweet.text, 200)}
            </p>
            {summary ? (
              <p className="mt-1 text-[11px] term-muted leading-5 italic">
                {summary}
              </p>
            ) : !analyzed ? (
              <p className="mt-1 text-[11px] term-muted leading-5 italic">
                {t("tweets.round.notAnalyzed")}
              </p>
            ) : null}
            <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[10.5px] term-muted">
              {analyzed ? (
                <>
                  <span>
                    {t("tweets.stats.importance")}{" "}
                    <b className="term-amber">
                      {item.analysis.importance.toFixed(1)}
                    </b>
                  </span>
                  <span>
                    {t("tweets.stats.info")}{" "}
                    <b className="term-fg">
                      {item.analysis.info_value.toFixed(1)}
                    </b>
                  </span>
                  <span>
                    {t("tweets.stats.invest")}{" "}
                    <b className="term-fg">
                      {item.analysis.invest_value.toFixed(1)}
                    </b>
                  </span>
                </>
              ) : null}
              <span>❤ {item.tweet.likes.toLocaleString("en-US")}</span>
              <span>↻ {item.tweet.retweets.toLocaleString("en-US")}</span>
              <span>👁 {item.tweet.views.toLocaleString("en-US")}</span>
              <span>💬 {item.tweet.replies.toLocaleString("en-US")}</span>
              <span>QT {item.tweet.quote_count.toLocaleString("en-US")}</span>
              <span>BM {item.tweet.bookmark_count.toLocaleString("en-US")}</span>
              <span>
                {t("tweets.stats.created", {
                  time: formatUtc8DateTime(item.tweet.created_at),
                })}
              </span>
            </div>
          </article>
        );
      })}
    </div>
  );
}

function SubScanRow({ sub, open, onToggle, tweets, loading }: SubScanRowProps) {
  const { t, lang } = useLocale();
  const detail = sub.source_detail || "";
  const labelKey = `tweets.round.task.${sub.scan_type}`;
  const label = t(labelKey, { topic: detail, id: detail });
  const dur = durationSeconds(sub.started_at, sub.completed_at);
  const trends = sub.metadata?.trends ?? [];
  const isTrending = sub.scan_type === "trending";
  const canOpen =
    (isTrending && ((sub.tweets_found || 0) > 0 || trends.length > 0)) ||
    (!isTrending && (sub.tweets_found || 0) > 0);

  return (
    <div className="border-t term-line">
      <div
        role={canOpen ? "button" : undefined}
        tabIndex={canOpen ? 0 : -1}
        onClick={canOpen ? onToggle : undefined}
        onKeyDown={(e) => {
          if (canOpen && e.key === "Enter") onToggle();
        }}
        className={[
          "flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2 text-[12px]",
          canOpen ? "cursor-pointer term-bg-hover" : "",
        ].join(" ")}
      >
        <StatusIcon status={sub.status || "running"} />
        {canOpen ? (
          open ? (
            <ChevronDown className="h-3.5 w-3.5 term-muted" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5 term-muted" />
          )
        ) : (
          <span className="w-3.5" />
        )}
        <span className="term-cyan font-mono">{label}</span>
        <span className="term-muted">·</span>
        <span className="term-fg tabular-nums">
          {t("tweets.round.tweetsTotal", { count: sub.tweets_found || 0 })}
        </span>
        {isTrending && trends.length > 0 ? (
          <>
            <span className="term-muted">·</span>
            <span className="term-muted tabular-nums">
              {t("tweets.round.trendsTotal", { count: trends.length })}
            </span>
          </>
        ) : null}
        {dur !== null ? (
          <>
            <span className="term-muted">·</span>
            <span className="term-muted tabular-nums">
              {t("tweets.round.duration", { seconds: dur })}
            </span>
          </>
        ) : null}
        {sub.error_message ? (
          <span
            className={[
              "text-[11px] truncate max-w-[60%]",
              sub.status === "failed" ? "term-red" : "term-muted",
            ].join(" ")}
          >
            {sub.status === "failed" ? `${t("tweets.round.errorPrefix")} ` : ""}
            {sub.error_message}
          </span>
        ) : null}
        {canOpen && !open ? (
          <span className="term-muted text-[10.5px] ml-auto">
            {isTrending
              ? t("tweets.round.openTrending")
              : t("tweets.round.openSubscanTweets")}
          </span>
        ) : null}
      </div>

      {open ? (
        <div className="px-4 py-3 border-t term-line" style={{ background: "var(--bg-1)" }}>
          {isTrending ? (
            <div className="space-y-3">
              {trends.length === 0 ? (
                <div className="text-[11px] term-muted py-2">
                  {t("tweets.round.emptyTrends")}
                </div>
              ) : (
                <div className="grid gap-1">
                  {trends.map((trend, idx) => (
                    <div
                      key={`${trend.rank ?? idx}-${trend.name ?? "trend"}`}
                      className="flex flex-wrap items-center gap-x-3 gap-y-1 border term-line px-3 py-2 text-[12px]"
                    >
                      <span className="term-muted tabular-nums w-8">
                        #{trend.rank ?? idx + 1}
                      </span>
                      <span className="term-cyan font-semibold">
                        {trend.name || "?"}
                      </span>
                      {trend.domain ? (
                        <span className="term-muted text-[10.5px]">
                          {trend.domain}
                        </span>
                      ) : null}
                      {trend.tweets_count ? (
                        <span className="term-fg tabular-nums ml-auto">
                          {String(trend.tweets_count)}
                        </span>
                      ) : null}
                    </div>
                  ))}
                </div>
              )}
              {loading ? (
                <div className="text-[11px] term-muted py-2">
                  {t("tweets.round.loadingTweets")}
                  <span className="term-blink">_</span>
                </div>
              ) : !tweets || tweets.length === 0 ? (
                <div className="text-[11px] term-muted py-2">
                  {t("tweets.round.emptyTweets")}
                </div>
              ) : (
                <TweetList tweets={tweets} lang={lang} />
              )}
            </div>
          ) : loading ? (
            <div className="text-[11px] term-muted py-2">
              {t("tweets.round.loadingTweets")}
              <span className="term-blink">_</span>
            </div>
          ) : !tweets || tweets.length === 0 ? (
            <div className="text-[11px] term-muted py-2">
              {t("tweets.round.emptyTweets")}
            </div>
          ) : (
            <TweetList tweets={tweets} lang={lang} />
          )}
        </div>
      ) : null}
    </div>
  );
}

export function ScanRoundView() {
  const { t } = useLocale();
  const [runs, setRuns] = useState<ScanRunFullInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [openMaster, setOpenMaster] = useState<Set<number>>(new Set());
  const [openSub, setOpenSub] = useState<number | null>(null);
  const [tweetsBySub, setTweetsBySub] = useState<
    Record<number, TweetWithAnalysis[]>
  >({});
  const [loadingSub, setLoadingSub] = useState<number | null>(null);
  const [pollTick, setPollTick] = useState(0);

  useEffect(() => {
    const id = window.setInterval(() => setPollTick((t) => t + 1), 10000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    let cancelled = false;
    fetchScanRuns(20)
      .then((r) => {
        if (cancelled) return;
        setRuns(r.items);
        setError(null);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [pollTick]);

  const toggleMaster = useCallback((id: number) => {
    setOpenMaster((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }, []);

  const toggleSub = useCallback(
    async (subId: number) => {
      if (openSub === subId) {
        setOpenSub(null);
        return;
      }
      setOpenSub(subId);
      if (tweetsBySub[subId]) return;
      setLoadingSub(subId);
      try {
        const data = await fetchTweetsByScanRun(subId, 200);
        setTweetsBySub((prev) => ({ ...prev, [subId]: data.items }));
      } catch {
        setTweetsBySub((prev) => ({ ...prev, [subId]: [] }));
      } finally {
        setLoadingSub((cur) => (cur === subId ? null : cur));
      }
    },
    [openSub, tweetsBySub],
  );

  if (loading) {
    return (
      <div className="px-4 py-12 text-center text-[12px] term-muted">
        {t("tweets.round.loadingRuns")}
        <span className="term-blink">_</span>
      </div>
    );
  }

  if (error) {
    return (
      <div
        className="px-4 py-3 text-[12px] border term-line"
        style={{ background: "rgba(255,82,119,0.08)", color: "var(--red)" }}
      >
        {t("tweets.round.errorPrefix")} {error}
      </div>
    );
  }

  if (runs.length === 0) {
    return (
      <div className="px-4 py-12 text-center text-[12px] term-muted">
        {t("tweets.round.empty")}
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="text-[10px] term-muted uppercase tracking-wider">
        {t("tweets.round.expandHint")}
      </div>
      {runs.map((run) => {
        const open = openMaster.has(run.id);
        const status = effectiveMasterStatus(run);
        const dur = durationSeconds(run.started_at, run.completed_at);
        const subRuns = visibleSubRuns(run.sub_runs);
        return (
          <div key={run.id} className="border term-line term-panel">
            <div
              role="button"
              tabIndex={0}
              onClick={() => toggleMaster(run.id)}
              onKeyDown={(e) => {
                if (e.key === "Enter") toggleMaster(run.id);
              }}
              className="cursor-pointer term-bg-hover px-4 py-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px]"
            >
              <StatusIcon status={status} />
              {open ? (
                <ChevronDown className="h-3.5 w-3.5 term-muted" />
              ) : (
                <ChevronRight className="h-3.5 w-3.5 term-muted" />
              )}
              <span className="term-fg font-semibold tabular-nums">
                #{run.id}
              </span>
              <span className="term-muted">·</span>
              <span className="term-fg tabular-nums">
                {formatUtc8DateTime(run.started_at)}
              </span>
              <span className="term-muted">·</span>
              <span className="term-amber tabular-nums">
                {t(`tweets.round.${status}`)}
              </span>
              {dur !== null ? (
                <>
                  <span className="term-muted">·</span>
                  <span className="term-muted tabular-nums">
                    {t("tweets.round.duration", { seconds: dur })}
                  </span>
                </>
              ) : null}
              <span className="term-muted">·</span>
              <span className="term-fg tabular-nums">
                {t("tweets.round.tweetsTotal", { count: run.tweets_found || 0 })}
              </span>
            </div>

            {open ? (
              <div>
                {run.error_message ? (
                  <div className="px-4 py-2 text-[11px] term-muted border-t term-line">
                    {run.error_message}
                  </div>
                ) : null}
                <div className="px-4 py-2 text-[10px] term-muted uppercase tracking-wider border-t term-line">
                  {t("tweets.round.subscanHeader")}
                </div>
                {subRuns.length === 0 ? (
                  <div className="px-4 py-3 text-[11px] term-muted border-t term-line">
                    {t("tweets.round.empty")}
                  </div>
                ) : (
                  subRuns.map((sub) => (
                    <SubScanRow
                      key={sub.id}
                      sub={sub}
                      open={openSub === sub.id}
                      onToggle={() => void toggleSub(sub.id)}
                      tweets={tweetsBySub[sub.id]}
                      loading={loadingSub === sub.id}
                    />
                  ))
                )}
              </div>
            ) : null}
          </div>
        );
      })}
    </div>
  );
}
