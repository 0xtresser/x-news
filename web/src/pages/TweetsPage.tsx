import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowUpRight, ChevronDown, ChevronRight, MessageSquare } from "lucide-react";
import { fetchTweetReplies, fetchTweets } from "../api/client";
import { ScanRoundView } from "../components/ScanRoundView";
import { ScoreFilter } from "../components/ScoreFilter";
import { TimeSelector } from "../components/TimeSelector";
import { TopicFilter } from "../components/TopicFilter";
import { useLocale } from "../i18n/LocaleProvider";
import type { ReplyInfo, TimeRange, TweetWithAnalysis } from "../types";
import { formatUtc8DateGroup, formatUtc8DateTime, formatUtc8Time, getApiTimestamp } from "../utils/time";

type ViewMode = "score" | "round";

type SortKey =
  | "importance"
  | "info_value"
  | "invest_value"
  | "likes"
  | "retweets"
  | "views"
  | "created_at";

const SORT_LABEL: Record<SortKey, string> = {
  importance: "IMPORTANCE",
  info_value: "INFO_VAL",
  invest_value: "INVEST_VAL",
  likes: "LIKES",
  retweets: "RETWEETS",
  views: "VIEWS",
  created_at: "LATEST",
};

function truncate(text: string, max: number): string {
  if (text.length <= max) return text;
  return text.slice(0, max) + "…";
}

export function TweetsPage() {
  const { t, lang } = useLocale();
  const [mode, setMode] = useState<ViewMode>("score");
  const [sortBy, setSortBy] = useState<SortKey>("created_at");
  const [sortOrder, setSortOrder] = useState<"desc" | "asc">("desc");
  const [time, setTime] = useState<TimeRange>("12h");
  const [minImportance, setMinImportance] = useState<number | undefined>(undefined);
  const [minInfoValue, setMinInfoValue] = useState<number | undefined>(undefined);
  const [minInvestValue, setMinInvestValue] = useState<number | undefined>(undefined);
  const [category, setCategory] = useState("");
  const [source, setSource] = useState("");
  const [topicId, setTopicId] = useState<number | undefined>(undefined);
  const [tweets, setTweets] = useState<TweetWithAnalysis[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [expandedTweetId, setExpandedTweetId] = useState<string | null>(null);
  const [repliesMap, setRepliesMap] = useState<Record<string, ReplyInfo[]>>({});
  const [loadingReplies, setLoadingReplies] = useState<string | null>(null);
  const [pollTick, setPollTick] = useState(0);

  useEffect(() => {
    if (mode !== "score") return;
    const id = window.setInterval(() => setPollTick((t) => t + 1), 10000);
    return () => window.clearInterval(id);
  }, [mode]);

  useEffect(() => {
    if (mode !== "score") return;
    let cancelled = false;
    const load = async () => {
      try {
        const response = await fetchTweets({
          time,
          min_importance: minImportance,
          min_info_value: minInfoValue,
          min_invest_value: minInvestValue,
          category: category || undefined,
          source: source || undefined,
          topic: topicId,
          limit: 80,
        });
        if (!cancelled) {
          setTweets(response.items);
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
  }, [category, minImportance, minInfoValue, minInvestValue, mode, pollTick, source, time, topicId]);

  const handleToggleReplies = useCallback(
    async (tweetId: string) => {
      if (expandedTweetId === tweetId) {
        setExpandedTweetId(null);
        return;
      }
      setExpandedTweetId(tweetId);
      if (repliesMap[tweetId]) return;
      setLoadingReplies(tweetId);
      try {
        const data = await fetchTweetReplies(tweetId);
        setRepliesMap((prev) => ({ ...prev, [tweetId]: data.replies }));
      } catch {
        setRepliesMap((prev) => ({ ...prev, [tweetId]: [] }));
      } finally {
        setLoadingReplies(null);
      }
    },
    [expandedTweetId, repliesMap],
  );

  const sortedTweets = useMemo(() => {
    const direction = sortOrder === "desc" ? -1 : 1;
    const valueOf = (t: TweetWithAnalysis): number => {
      switch (sortBy) {
        case "importance": return t.analysis.importance;
        case "info_value": return t.analysis.info_value;
        case "invest_value": return t.analysis.invest_value;
        case "likes": return t.tweet.likes;
        case "retweets": return t.tweet.retweets;
        case "views": return t.tweet.views;
        case "created_at": return getApiTimestamp(t.tweet.created_at);
      }
    };
    return [...tweets].sort((a, b) => (valueOf(a) - valueOf(b)) * direction);
  }, [sortBy, sortOrder, tweets]);

  const groupedTweets = useMemo(() => {
    const groups: Array<{ date: string; items: TweetWithAnalysis[] }> = [];
    for (const item of sortedTweets) {
      const key = formatUtc8DateGroup(item.tweet.created_at);
      const current = groups[groups.length - 1];
      if (current?.date === key) {
        current.items.push(item);
      } else {
        groups.push({ date: key, items: [item] });
      }
    }
    return groups;
  }, [sortedTweets]);

  return (
    <div className="grid grid-cols-12" style={{ gap: "1px", background: "var(--line)" }}>
      {/* Header */}
      <header className="col-span-12 term-panel border-l-0 border-r-0 border-t-0 px-4 lg:px-6 py-3 flex items-center justify-between flex-wrap gap-3">
        <div>
          <div className="text-[10px] term-muted uppercase tracking-wider">{t("tweets.breadcrumb")}</div>
          <h1 className="text-lg font-semibold mt-0.5">
            <span className="term-panel-title">{t("tweets.title")}</span>
            <span className="term-muted ml-2">— {t("tweets.subtitle")}</span>
          </h1>
        </div>
        <div className="flex items-center gap-3 flex-wrap justify-end w-[420px] max-w-full">
          <div className="inline-grid grid-cols-2 term-line border w-[208px] shrink-0">
            <button
              type="button"
              onClick={() => setMode("score")}
              className={[
                "term-btn px-3 py-1.5 text-[11px] border-0 w-full text-center",
                mode === "score" ? "term-btn-active" : "",
              ].join(" ")}
            >
              {t("tweets.mode.byScore")}
            </button>
            <button
              type="button"
              onClick={() => setMode("round")}
              className={[
                "term-btn px-3 py-1.5 text-[11px] border-0 border-l term-line w-full text-center",
                mode === "round" ? "term-btn-active" : "",
              ].join(" ")}
            >
              {t("tweets.mode.byRound")}
            </button>
          </div>
          <div className="text-[11px] term-muted w-[190px] shrink-0 text-left">
            {mode === "score" ? (
              <>
                // sorted by <span className="term-amber">{SORT_LABEL[sortBy]}</span>{" "}
                {sortOrder === "desc" ? "↓" : "↑"} · total <span className="term-fg">{total}</span>
              </>
            ) : (
              <span className="invisible">// sorted by IMPORTANCE ↓ · total 0</span>
            )}
          </div>
        </div>
      </header>

      {mode === "round" ? (
        <section className="col-span-12 term-panel border-l-0 border-r-0 px-4 lg:px-6 py-5">
          <ScanRoundView />
        </section>
      ) : null}

      {mode === "score" ? (
      <>
      {/* Filter bar */}
      <section className="col-span-12 term-panel border-l-0 border-r-0 px-4 lg:px-6 py-3 flex flex-wrap items-end gap-3">
        <TimeSelector value={time} onChange={setTime} />
        <TopicFilter value={topicId} onChange={setTopicId} />
        <div className="flex flex-wrap gap-3 items-end">
          <ScoreFilter label="MIN_IMPORTANCE" value={minImportance} onChange={setMinImportance} />
          <ScoreFilter label="MIN_INFO" value={minInfoValue} onChange={setMinInfoValue} />
          <ScoreFilter label="MIN_INVEST" value={minInvestValue} onChange={setMinInvestValue} />
          <label className="flex flex-col gap-1.5 text-[11px] min-w-32">
            <span className="term-muted uppercase tracking-wider">// CATEGORY</span>
            <input
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              placeholder="industry_news"
              className="term-input px-2.5 py-1.5 text-[12px]"
            />
          </label>
          <label className="flex flex-col gap-1.5 text-[11px] min-w-28">
            <span className="term-muted uppercase tracking-wider">// SOURCE</span>
            <input
              value={source}
              onChange={(e) => setSource(e.target.value)}
              placeholder="timeline"
              className="term-input px-2.5 py-1.5 text-[12px]"
            />
          </label>
          <label className="flex flex-col gap-1.5 text-[11px] min-w-32">
            <span className="term-muted uppercase tracking-wider">// SORT</span>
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
            <span className="term-muted uppercase tracking-wider">// ORDER</span>
            <select
              value={sortOrder}
              onChange={(e) => setSortOrder(e.target.value as "desc" | "asc")}
              className="term-input px-2.5 py-1.5 text-[12px]"
            >
              <option value="desc">DESC ↓</option>
              <option value="asc">ASC ↑</option>
            </select>
          </label>
        </div>
      </section>

      {error ? (
        <div
          className="col-span-12 px-4 py-3 text-[12px] border-b term-line"
          style={{ background: "rgba(255,82,119,0.08)", color: "var(--red)" }}
        >
          [ERR] {t("common.error")}: {error}
        </div>
      ) : null}

      {/* Timeline */}
      <section className="col-span-12 term-panel border-l-0 border-r-0 px-4 lg:px-6 py-5">
        {loading ? (
          <div className="px-4 py-12 text-center text-[12px] term-muted">
            // loading tweets<span className="term-blink">_</span>
          </div>
        ) : sortedTweets.length === 0 ? (
          <div className="px-4 py-12 text-center text-[12px] term-muted">// no tweets</div>
        ) : (
          <div className="space-y-8">
            {groupedTweets.map((group) => (
              <div key={group.date}>
                <div className="mb-3 flex items-center gap-3">
                  <h2 className="text-2xl font-semibold tabular-nums term-fg">{group.date}</h2>
                  <div className="h-px flex-1" style={{ background: "var(--line)" }} />
                  <span className="text-[10px] uppercase tracking-wider term-muted">
                    {t("tweets.timelineCount", { count: group.items.length })}
                  </span>
                </div>

                <div className="space-y-1">
                  {group.items.map((item) => {
                    const open = expandedTweetId === item.tweet.id;
                    return (
                      <article
                        key={item.tweet.id}
                        className="grid grid-cols-[56px_1fr] md:grid-cols-[72px_1fr] gap-3"
                      >
                        <div className="relative pt-2 text-right">
                          <div
                            className="absolute right-[9px] top-7 bottom-0 w-px"
                            style={{ background: "var(--line)" }}
                          />
                          <div
                            className="absolute right-[4px] top-4 h-3 w-3 rounded-full border"
                            style={{
                              background: "var(--cyan)",
                              borderColor: "var(--bg-1)",
                              boxShadow: "0 0 0 4px rgba(89,194,255,.13)",
                            }}
                          />
                          <time className="pr-7 text-[12px] font-semibold tabular-nums term-fg">
                            {formatUtc8Time(item.tweet.created_at)}
                          </time>
                        </div>

                        <div
                          role="button"
                          tabIndex={0}
                          onClick={() => void handleToggleReplies(item.tweet.id)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") void handleToggleReplies(item.tweet.id);
                          }}
                          className="min-w-0 cursor-pointer border-l px-3 py-2.5 transition-colors term-bg-hover"
                          style={{ borderColor: "var(--line)" }}
                        >
                          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                            <a
                              href={`https://x.com/${item.tweet.author}`}
                              target="_blank"
                              rel="noreferrer"
                              onClick={(e) => e.stopPropagation()}
                              className="term-cyan font-semibold text-[13px] hover:underline"
                            >
                              @{item.tweet.author}
                            </a>
                            {item.tweet.author_name ? (
                              <span className="term-muted text-[10.5px]">{item.tweet.author_name}</span>
                            ) : null}
                            {open ? <ChevronDown className="h-3.5 w-3.5 term-muted" /> : <ChevronRight className="h-3.5 w-3.5 term-muted" />}
                            {item.analysis.category ? (
                              <span className="px-1.5 py-0.5 border term-line term-cyan text-[10px]">
                                {item.analysis.category}
                              </span>
                            ) : null}
                          </div>

                          <p className="mt-2 text-[12.5px] leading-6 term-fg whitespace-pre-wrap">
                            {truncate(item.tweet.text, 420)}
                          </p>
                          {(lang === "en" ? item.analysis.summary_en ?? item.analysis.summary : item.analysis.summary) ? (
                            <p className="mt-2 text-[12px] term-muted leading-5 italic">
                              {lang === "en" ? item.analysis.summary_en ?? item.analysis.summary : item.analysis.summary}
                            </p>
                          ) : null}

                          <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[10.5px] term-muted">
                            <span>{t("tweets.stats.importance")} <b className="term-amber">{item.analysis.importance.toFixed(1)}</b></span>
                            <span>{t("tweets.stats.info")} <b className="term-fg">{item.analysis.info_value.toFixed(1)}</b></span>
                            <span>{t("tweets.stats.invest")} <b className="term-fg">{item.analysis.invest_value.toFixed(1)}</b></span>
                            {item.tweet.source ? (
                              <span className="px-1.5 py-0.5 border term-line">{item.tweet.source}</span>
                            ) : null}
                            <span>❤ {item.tweet.likes.toLocaleString("en-US")}</span>
                            <span>↻ {item.tweet.retweets.toLocaleString("en-US")}</span>
                            <span>👁 {item.tweet.views.toLocaleString("en-US")}</span>
                            <span>💬 {item.tweet.replies.toLocaleString("en-US")}</span>
                            <span>QT {item.tweet.quote_count.toLocaleString("en-US")}</span>
                            <span>BM {item.tweet.bookmark_count.toLocaleString("en-US")}</span>
                            <span>{t("tweets.stats.created", { time: formatUtc8DateTime(item.tweet.created_at) })}</span>
                            {item.tweet.url ? (
                              <a
                                href={item.tweet.url}
                                target="_blank"
                                rel="noreferrer"
                                onClick={(e) => e.stopPropagation()}
                                className="term-cyan inline-flex items-center gap-0.5"
                              >
                                {t("tweets.stats.sourceLink")} <ArrowUpRight className="h-3 w-3" />
                              </a>
                            ) : null}
                          </div>

                          {open ? (
                            <div
                              className="mt-4 px-4 py-3 border term-line"
                              onClick={(e) => e.stopPropagation()}
                            >
                    <div className="flex items-center gap-2 mb-2">
                      <MessageSquare className="h-3 w-3 term-muted" />
                      <span className="text-[11px] term-muted">// replies</span>
                    </div>
                    {loadingReplies === item.tweet.id ? (
                      <div className="text-[11px] term-muted py-2">
                        // loading replies<span className="term-blink">_</span>
                      </div>
                    ) : (repliesMap[item.tweet.id] ?? []).length === 0 ? (
                      <div className="text-[11px] term-muted py-2">// no visible replies</div>
                    ) : (
                      <div className="space-y-2 ml-3 border-l-2 term-line-strong pl-3">
                        {(repliesMap[item.tweet.id] ?? []).map((reply) => (
                          <div key={reply.id} className="text-[11.5px]">
                            <div className="flex items-center gap-2">
                              <a
                                href={`https://x.com/${reply.author}`}
                                target="_blank"
                                rel="noreferrer"
                                className="term-cyan font-semibold text-[11px] hover:underline"
                              >
                                @{reply.author}
                              </a>
                              {reply.author_name ? (
                                <span className="term-muted text-[10.5px]">{reply.author_name}</span>
                              ) : null}
                              <span className="term-muted text-[10.5px]">❤ {reply.likes}</span>
                            </div>
                            <p className="term-fg mt-0.5 leading-5">{reply.text}</p>
                            {reply.text_zh && reply.text_zh !== reply.text ? (
                              <p className="term-muted mt-0.5 text-[11px] leading-5 italic">
                                {reply.text_zh}
                              </p>
                            ) : null}
                          </div>
                        ))}
                      </div>
                    )}
                            </div>
                          ) : null}
                        </div>
                      </article>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
      </>
      ) : null}
    </div>
  );
}
