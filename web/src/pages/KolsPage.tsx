import { useEffect, useMemo, useState } from "react";
import { ArrowUpRight } from "lucide-react";
import { fetchKols, fetchTrendingKols } from "../api/client";
import { ScoreFilter } from "../components/ScoreFilter";
import { TimeSelector } from "../components/TimeSelector";
import { TopicFilter } from "../components/TopicFilter";
import { useLocale } from "../i18n/LocaleProvider";
import type { KolInfo, TimeRange, TrendingKolInfo } from "../types";
import { formatUtc8DateTime, getApiTimestamp } from "../utils/time";

type SortKey =
  | "overall_score"
  | "consistency_score"
  | "depth_score"
  | "tweet_count_analyzed"
  | "evaluated_at";

type KolMode = "profile" | "trending";
type TrendingPeriod = "all" | "30d" | "7d";

export function KolsPage() {
  const { lang, t } = useLocale();
  const SORT_LABEL: Record<SortKey, string> = {
    overall_score: t("kols.sort.overall"),
    consistency_score: t("kols.sort.consistency"),
    depth_score: t("kols.sort.depth"),
    tweet_count_analyzed: t("kols.sort.tweets"),
    evaluated_at: t("kols.sort.latest"),
  };

  function recommendationTag(value: string | null) {
    switch (value) {
      case "worth_following":
        return (
          <span
            className="px-1.5 py-0.5 text-[10px] border"
            style={{ color: "var(--green)", borderColor: "var(--green)" }}
          >
            {t("kols.recommend.worth")}
          </span>
        );
      case "maybe":
        return (
          <span
            className="px-1.5 py-0.5 text-[10px] border"
            style={{ color: "var(--amber)", borderColor: "var(--amber)" }}
          >
            {t("kols.recommend.maybe")}
          </span>
        );
      case "not_worth":
        return (
          <span className="px-1.5 py-0.5 text-[10px] border term-line term-muted">
            {t("kols.recommend.skip")}
          </span>
        );
      default:
        return (
          <span className="px-1.5 py-0.5 text-[10px] border term-line term-muted">
            {t("kols.recommend.uncat")}
          </span>
        );
    }
  }
  const [mode, setMode] = useState<KolMode>("profile");
  const [sortBy, setSortBy] = useState<SortKey>("overall_score");
  const [sortOrder, setSortOrder] = useState<"desc" | "asc">("desc");
  const [time, setTime] = useState<TimeRange>("7d");
  const [minScore, setMinScore] = useState<number | undefined>(undefined);
  const [recommendation, setRecommendation] = useState("");
  const [topicId, setTopicId] = useState<number | undefined>(undefined);
  const [kols, setKols] = useState<KolInfo[]>([]);
  const [trendingKols, setTrendingKols] = useState<TrendingKolInfo[]>([]);
  const [trendingPeriod, setTrendingPeriod] = useState<TrendingPeriod>("30d");
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pollTick, setPollTick] = useState(0);

  useEffect(() => {
    const id = window.setInterval(() => setPollTick((t) => t + 1), 10000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    if (mode !== "profile") return;
    let cancelled = false;
    const load = async () => {
      try {
        const response = await fetchKols({
          time,
          min_score: minScore,
          recommendation: recommendation || undefined,
          topic: topicId,
          limit: 60,
        });
        if (!cancelled) {
          setKols(response.items);
          setTotal(response.total);
          setError(null);
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, [minScore, mode, pollTick, recommendation, time, topicId]);

  useEffect(() => {
    if (mode !== "trending") return;
    let cancelled = false;
    const load = async () => {
      try {
        const response = await fetchTrendingKols({
          period: trendingPeriod,
          limit: 100,
        });
        if (!cancelled) {
          setTrendingKols(response.items);
          setTotal(response.total);
          setError(null);
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, [mode, pollTick, trendingPeriod]);

  const sortedKols = useMemo(() => {
    const direction = sortOrder === "desc" ? -1 : 1;
    const valueOf = (k: KolInfo): number => {
      switch (sortBy) {
        case "overall_score": return k.overall_score;
        case "consistency_score": return k.consistency_score;
        case "depth_score": return k.depth_score;
        case "tweet_count_analyzed": return k.tweet_count_analyzed;
        case "evaluated_at": return getApiTimestamp(k.evaluated_at);
      }
    };
    return [...kols].sort((a, b) => (valueOf(a) - valueOf(b)) * direction);
  }, [kols, sortBy, sortOrder]);

  return (
    <div className="grid grid-cols-12" style={{ gap: "1px", background: "var(--line)" }}>
      {/* Header */}
      <header className="col-span-12 term-panel border-l-0 border-r-0 border-t-0 px-4 lg:px-6 py-3 flex items-center justify-between flex-wrap gap-3">
        <div>
          <div className="text-[10px] term-muted uppercase tracking-wider">{t("kols.breadcrumb")}</div>
          <h1 className="text-lg font-semibold mt-0.5">
            <span className="term-panel-title">{t("kols.title")}</span>
            <span className="term-muted ml-2">— {t("kols.subtitle")}</span>
          </h1>
        </div>
        <div className="text-[11px] term-muted">
          {mode === "profile" ? (
            <>
              // {t("common.sortedBy")} <span className="term-amber">{SORT_LABEL[sortBy]}</span>{" "}
              {sortOrder === "desc" ? "↓" : "↑"} · {t("common.total")} <span className="term-fg">{total}</span>
            </>
          ) : (
            <>
              // {t("kols.trending.byCount")} · {t("common.total")} <span className="term-fg">{total}</span>
            </>
          )}
        </div>
      </header>

      <section className="col-span-12 term-panel border-l-0 border-r-0 px-4 lg:px-6 py-3">
        <div className="inline-grid grid-cols-2 term-line border w-[260px] max-w-full">
          <button
            type="button"
            onClick={() => {
              setMode("profile");
              setLoading(true);
            }}
            className={[
              "term-btn px-3 py-1.5 text-[11px] border-0 w-full text-center",
              mode === "profile" ? "term-btn-active" : "",
            ].join(" ")}
          >
            {t("kols.tab.profile")}
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("trending");
              setLoading(true);
            }}
            className={[
              "term-btn px-3 py-1.5 text-[11px] border-0 border-l term-line w-full text-center",
              mode === "trending" ? "term-btn-active" : "",
            ].join(" ")}
          >
            {t("kols.tab.trending")}
          </button>
        </div>
      </section>

      {/* Filter bar */}
      <section className="col-span-12 term-panel border-l-0 border-r-0 px-4 lg:px-6 py-3 flex flex-wrap items-end gap-3">
        {mode === "profile" ? (
          <>
            <TimeSelector value={time} onChange={setTime} />
            <TopicFilter value={topicId} onChange={setTopicId} />
          </>
        ) : (
          <div className="flex flex-col gap-1.5 text-[11px]">
            <span className="term-muted uppercase tracking-wider">// {t("kols.trending.period")}</span>
            <div className="inline-grid grid-cols-3 term-line border w-[180px]">
              {(["all", "30d", "7d"] as TrendingPeriod[]).map((p) => (
                <button
                  key={p}
                  type="button"
                  onClick={() => {
                    setTrendingPeriod(p);
                    setLoading(true);
                  }}
                  className={[
                    "term-btn px-2 py-1.5 text-[11px] border-0 border-l term-line first:border-l-0",
                    trendingPeriod === p ? "term-btn-active" : "",
                  ].join(" ")}
                >
                  {p.toUpperCase()}
                </button>
              ))}
            </div>
          </div>
        )}
        {mode === "profile" ? (
        <div className="flex flex-wrap gap-3 items-end">
          <ScoreFilter label={t("kols.filter.minScore")} value={minScore} onChange={setMinScore} />
          <label className="flex flex-col gap-1.5 text-[11px] min-w-36">
            <span className="term-muted uppercase tracking-wider">// {t("kols.filter.recommend")}</span>
            <select
              value={recommendation}
              onChange={(e) => setRecommendation(e.target.value)}
              className="term-input px-2.5 py-1.5 text-[12px]"
            >
              <option value="">{t("topic.all")}</option>
              <option value="worth_following">{t("kols.recommend.worth")}</option>
              <option value="maybe">{t("kols.recommend.maybe")}</option>
              <option value="not_worth">{t("kols.recommend.skip")}</option>
            </select>
          </label>
          <label className="flex flex-col gap-1.5 text-[11px] min-w-32">
            <span className="term-muted uppercase tracking-wider">// {t("common.sort")}</span>
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as SortKey)}
              className="term-input px-2.5 py-1.5 text-[12px]"
            >
              {Object.entries(SORT_LABEL).map(([k, l]) => (
                <option key={k} value={k}>{l}</option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1.5 text-[11px] min-w-24">
            <span className="term-muted uppercase tracking-wider">// {t("common.order")}</span>
            <select
              value={sortOrder}
              onChange={(e) => setSortOrder(e.target.value as "desc" | "asc")}
              className="term-input px-2.5 py-1.5 text-[12px]"
            >
              <option value="desc">{t("common.desc")}</option>
              <option value="asc">{t("common.asc")}</option>
            </select>
          </label>
        </div>
        ) : null}
      </section>

      {error ? (
        <div
          className="col-span-12 px-4 py-3 text-[12px] border-b term-line"
          style={{ background: "rgba(255,82,119,0.08)", color: "var(--red)" }}
        >
          {t("dashboard.error", { error })}
        </div>
      ) : null}

      {mode === "profile" ? (
      <>
      <div
        className="col-span-12 term-panel-strong border-l-0 border-r-0 border-b grid grid-cols-[40px_180px_60px_70px_60px_60px_1fr_140px] text-[10px] term-muted uppercase tracking-wider"
        style={{ borderColor: "var(--line)" }}
      >
        <div className="px-3 py-2">#</div>
        <div className="px-3 py-2">{t("kols.col.handle")}</div>
        <div className="px-3 py-2 text-right">{t("kols.col.score")}</div>
        <div className="px-3 py-2 text-right">{t("kols.col.consist")}</div>
        <div className="px-3 py-2 text-right">{t("kols.col.depth")}</div>
        <div className="px-3 py-2 text-right">{t("kols.col.cnt")}</div>
        <div className="px-3 py-2">{t("kols.col.topics")}</div>
        <div className="px-3 py-2 text-right">{t("kols.col.evaluated")}</div>
      </div>

      <section className="col-span-12 term-panel border-l-0 border-r-0">
        {loading ? (
          <div className="px-4 py-12 text-center text-[12px] term-muted">
            {t("kols.loading")}<span className="term-blink">_</span>
          </div>
        ) : sortedKols.length === 0 ? (
          <div className="px-4 py-12 text-center text-[12px] term-muted">{t("kols.empty")}</div>
        ) : (
          sortedKols.map((kol, idx) => (
            <article
              key={kol.id}
              className="grid grid-cols-[40px_180px_60px_70px_60px_60px_1fr_140px] border-b term-line term-bg-hover items-start"
            >
              <div className="px-3 py-3 text-[11px] term-muted tabular-nums">
                {String(idx + 1).padStart(2, "0")}
              </div>
              <div className="px-3 py-3">
                <a
                  href={`https://x.com/${kol.screen_name}`}
                  target="_blank"
                  rel="noreferrer"
                  className="term-cyan font-semibold text-[12px] hover:underline inline-flex items-center gap-1"
                >
                  @{kol.screen_name}
                  <ArrowUpRight className="h-3 w-3" />
                </a>
                <div className="mt-1">{recommendationTag(kol.recommendation)}</div>
                {kol.signal_noise_ratio ? (
                  <div className="text-[10.5px] term-muted mt-1.5">
                    s/n {kol.signal_noise_ratio}
                  </div>
                ) : null}
              </div>
              <div className="px-3 py-3 text-[14px] tabular-nums text-right term-amber font-semibold">
                {kol.overall_score.toFixed(1)}
              </div>
              <div className="px-3 py-3 text-[12px] tabular-nums text-right term-fg">
                {kol.consistency_score.toFixed(1)}
              </div>
              <div className="px-3 py-3 text-[12px] tabular-nums text-right term-fg">
                {kol.depth_score.toFixed(1)}
              </div>
              <div className="px-3 py-3 text-[12px] tabular-nums text-right term-muted">
                {kol.tweet_count_analyzed}
              </div>
              <div className="px-3 py-3 min-w-0">
                {kol.primary_topics.length > 0 ? (
                  <div className="flex flex-wrap gap-1 mb-1.5">
                    {kol.primary_topics.map((t) => (
                      <span
                        key={t}
                        className="px-1.5 py-0.5 text-[10.5px] border term-line term-cyan"
                      >
                        {t}
                      </span>
                    ))}
                  </div>
                ) : null}
                {kol.reasoning || kol.reasoning_en ? (
                  <p className="term-muted text-[11.5px] leading-relaxed line-clamp-2">
                    {lang === "en" ? kol.reasoning_en ?? kol.reasoning : kol.reasoning}
                  </p>
                ) : null}
                {kol.event_name ? (
                  <div className="mt-1 text-[10.5px] term-muted">
                    // {t("kols.event")}: <span className="term-fg">{kol.event_name}</span>
                  </div>
                ) : null}
              </div>
              <div className="px-3 py-3 text-[10.5px] tabular-nums text-right term-muted">
                {formatUtc8DateTime(kol.evaluated_at)}
              </div>
            </article>
          ))
        )}
      </section>
      </>
      ) : (
      <>
      <div
        className="col-span-12 term-panel-strong border-l-0 border-r-0 border-b grid grid-cols-[40px_220px_110px_90px_90px_100px_160px] text-[10px] term-muted uppercase tracking-wider"
        style={{ borderColor: "var(--line)" }}
      >
        <div className="px-3 py-2">#</div>
        <div className="px-3 py-2">{t("kols.col.handle")}</div>
        <div className="px-3 py-2 text-right">{t("kols.trending.count")}</div>
        <div className="px-3 py-2 text-right">{t("kols.trending.scans")}</div>
        <div className="px-3 py-2 text-right">{t("kols.trending.tweets")}</div>
        <div className="px-3 py-2 text-right">{t("tweets.sort.views")}</div>
        <div className="px-3 py-2 text-right">{t("kols.trending.lastSeen")}</div>
      </div>
      <section className="col-span-12 term-panel border-l-0 border-r-0">
        {loading ? (
          <div className="px-4 py-12 text-center text-[12px] term-muted">
            {t("kols.loading")}<span className="term-blink">_</span>
          </div>
        ) : trendingKols.length === 0 ? (
          <div className="px-4 py-12 text-center text-[12px] term-muted">{t("kols.empty")}</div>
        ) : (
          trendingKols.map((kol, idx) => (
            <article
              key={kol.screen_name}
              className="grid grid-cols-[40px_220px_110px_90px_90px_100px_160px] border-b term-line term-bg-hover items-start"
            >
              <div className="px-3 py-3 text-[11px] term-muted tabular-nums">
                {String(idx + 1).padStart(2, "0")}
              </div>
              <div className="px-3 py-3">
                <a
                  href={`https://x.com/${kol.screen_name}`}
                  target="_blank"
                  rel="noreferrer"
                  className="term-cyan font-semibold text-[12px] hover:underline inline-flex items-center gap-1"
                >
                  @{kol.screen_name}
                  <ArrowUpRight className="h-3 w-3" />
                </a>
                {kol.author_name ? (
                  <div className="text-[10.5px] term-muted mt-1">{kol.author_name}</div>
                ) : null}
              </div>
              <div className="px-3 py-3 text-[14px] tabular-nums text-right term-amber font-semibold">
                {kol.trending_count.toLocaleString("en-US")}
              </div>
              <div className="px-3 py-3 text-[12px] tabular-nums text-right term-fg">
                {kol.scan_count.toLocaleString("en-US")}
              </div>
              <div className="px-3 py-3 text-[12px] tabular-nums text-right term-fg">
                {kol.tweet_count.toLocaleString("en-US")}
              </div>
              <div className="px-3 py-3 text-[12px] tabular-nums text-right term-muted">
                {kol.max_views.toLocaleString("en-US")}
              </div>
              <div className="px-3 py-3 text-[10.5px] tabular-nums text-right term-muted">
                {formatUtc8DateTime(kol.last_seen_at)}
              </div>
            </article>
          ))
        )}
      </section>
      </>
      )}
    </div>
  );
}
