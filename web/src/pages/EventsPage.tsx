import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowUpRight, BellRing, ChevronDown, ChevronRight, MessageSquare } from "lucide-react";
import { fetchEventDetail, fetchEvents, fetchTweetReplies } from "../api/client";
import { ScoreFilter } from "../components/ScoreFilter";
import { TimeSelector } from "../components/TimeSelector";
import { TopicFilter } from "../components/TopicFilter";
import { useLocale } from "../i18n/LocaleProvider";
import type { EventDetailResponse, EventInfo, ReplyInfo, TimeRange } from "../types";
import { formatUtc8DateGroup, formatUtc8DateTime, formatUtc8Time, getApiTimestamp } from "../utils/time";

type SortKey =
  | "first_seen_at"
  | "effective_hotness"
  | "invest_relevance"
  | "tweet_count"
  | "last_updated_at";

const SORT_LABEL: Record<SortKey, string> = {
  first_seen_at: "FIRST_SEEN",
  effective_hotness: "HOTNESS",
  invest_relevance: "INVEST",
  tweet_count: "TWEETS",
  last_updated_at: "UPDATED",
};

export function EventsPage() {
  const { t, lang } = useLocale();
  const [sortBy, setSortBy] = useState<SortKey>("first_seen_at");
  const [sortOrder, setSortOrder] = useState<"desc" | "asc">("desc");
  const [time, setTime] = useState<TimeRange>("1d");
  const [minHotness, setMinHotness] = useState<number | undefined>(undefined);
  const [minInvest, setMinInvest] = useState<number | undefined>(undefined);
  const [domain, setDomain] = useState("");
  const [activeOnly, setActiveOnly] = useState(true);
  const [pushedOnly, setPushedOnly] = useState(false);
  const [topicId, setTopicId] = useState<number | undefined>(undefined);
  const [events, setEvents] = useState<EventInfo[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [expandedEventIds, setExpandedEventIds] = useState<number[]>([]);
  const [detailMap, setDetailMap] = useState<Record<number, EventDetailResponse>>({});
  const [loadingDetailIds, setLoadingDetailIds] = useState<number[]>([]);
  const [expandedReplyId, setExpandedReplyId] = useState<string | null>(null);
  const [repliesMap, setRepliesMap] = useState<Record<string, ReplyInfo[]>>({});
  const [loadingReplyId, setLoadingReplyId] = useState<string | null>(null);
  const [pollTick, setPollTick] = useState(0);

  useEffect(() => {
    const id = window.setInterval(() => setPollTick((t) => t + 1), 10000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const response = await fetchEvents({
          time,
          min_hotness: minHotness,
          min_invest: minInvest,
          domain: domain || undefined,
          active_only: topicId ? false : activeOnly,
          pushed_only: pushedOnly,
          topic: topicId,
          limit: 60,
        });
        if (!cancelled) {
          setEvents(response.items);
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
  }, [activeOnly, domain, minHotness, minInvest, pollTick, pushedOnly, time, topicId]);

  const handleToggleDetail = useCallback(
    async (eventId: number) => {
      if (expandedEventIds.includes(eventId)) {
        setExpandedEventIds((prev) => prev.filter((id) => id !== eventId));
        return;
      }
      setExpandedEventIds((prev) => [...prev, eventId]);
      if (detailMap[eventId]) return;

      setLoadingDetailIds((prev) => [...prev, eventId]);
      try {
        const data = await fetchEventDetail(eventId);
        setDetailMap((prev) => ({ ...prev, [eventId]: data }));
      } catch {
        const fallback = events.find((e) => e.id === eventId);
        if (fallback) {
          setDetailMap((prev) => ({ ...prev, [eventId]: { event: fallback, tweets: [] } }));
        }
      } finally {
        setLoadingDetailIds((prev) => prev.filter((id) => id !== eventId));
      }
    },
    [expandedEventIds, detailMap, events],
  );

  const handleToggleReply = useCallback(
    async (tweetId: string) => {
      if (expandedReplyId === tweetId) {
        setExpandedReplyId(null);
        return;
      }
      setExpandedReplyId(tweetId);
      if (repliesMap[tweetId]) return;
      setLoadingReplyId(tweetId);
      try {
        const data = await fetchTweetReplies(tweetId);
        setRepliesMap((prev) => ({ ...prev, [tweetId]: data.replies }));
      } catch {
        setRepliesMap((prev) => ({ ...prev, [tweetId]: [] }));
      } finally {
        setLoadingReplyId(null);
      }
    },
    [expandedReplyId, repliesMap],
  );

  const sortedEvents = useMemo(() => {
    const direction = sortOrder === "desc" ? -1 : 1;
    const valueOf = (e: EventInfo): number => {
      switch (sortBy) {
        case "effective_hotness": return e.effective_hotness;
        case "invest_relevance": return e.invest_relevance;
        case "tweet_count": return e.tweet_count;
        case "first_seen_at": return getApiTimestamp(e.first_seen_at);
        case "last_updated_at": return getApiTimestamp(e.last_updated_at);
      }
    };
    return [...events].sort((a, b) => (valueOf(a) - valueOf(b)) * direction);
  }, [events, sortBy, sortOrder]);

  const groupedEvents = useMemo(() => {
    const groups: Array<{ date: string; items: EventInfo[] }> = [];
    for (const event of sortedEvents) {
      const key = formatUtc8DateGroup(event.first_seen_at);
      const current = groups[groups.length - 1];
      if (current?.date === key) {
        current.items.push(event);
      } else {
        groups.push({ date: key, items: [event] });
      }
    }
    return groups;
  }, [sortedEvents]);

  const isExpanded = (id: number) => expandedEventIds.includes(id);
  const isLoadingDetail = (id: number) => loadingDetailIds.includes(id);

  return (
    <div className="grid grid-cols-12" style={{ gap: "1px", background: "var(--line)" }}>
      {/* Header strip */}
      <header className="col-span-12 term-panel border-l-0 border-r-0 border-t-0 px-4 lg:px-6 py-3 flex items-center justify-between flex-wrap gap-3">
        <div>
          <div className="text-[10px] term-muted uppercase tracking-wider">{t("events.breadcrumb")}</div>
          <h1 className="text-lg font-semibold mt-0.5">
            <span className="term-panel-title">{t("events.title")}</span>
            <span className="term-muted ml-2">— {t("events.subtitle")}</span>
          </h1>
        </div>
        <div className="text-[11px] term-muted">
          // sorted by <span className="term-amber">{SORT_LABEL[sortBy]}</span>{" "}
          {sortOrder === "desc" ? "↓" : "↑"} · total{" "}
          <span className="term-fg">{total}</span>
        </div>
      </header>

      {/* Filter bar */}
      <section className="col-span-12 term-panel border-l-0 border-r-0 px-4 lg:px-6 py-3 flex flex-wrap items-end gap-3">
        <TimeSelector value={time} onChange={setTime} />
        <TopicFilter value={topicId} onChange={setTopicId} />
        <div className="flex flex-wrap gap-3 items-end">
          <ScoreFilter label="MIN_HOTNESS" value={minHotness} onChange={setMinHotness} />
          <ScoreFilter label="MIN_INVEST" value={minInvest} onChange={setMinInvest} />
          <label className="flex flex-col gap-1.5 text-[11px] min-w-32">
            <span className="term-muted uppercase tracking-wider">// DOMAIN</span>
            <input
              value={domain}
              onChange={(e) => setDomain(e.target.value)}
              placeholder="crypto / tech"
              className="term-input px-2.5 py-1.5 text-[12px]"
            />
          </label>
          <label className="flex items-center gap-2 text-[11px] term-muted px-2.5 py-1.5 border term-line">
            <input
              type="checkbox"
              checked={activeOnly}
              onChange={(e) => setActiveOnly(e.target.checked)}
              className="h-3.5 w-3.5"
            />
            active_only
          </label>
          <label className="flex items-center gap-2 text-[11px] term-muted px-2.5 py-1.5 border term-line">
            <input
              type="checkbox"
              checked={pushedOnly}
              onChange={(e) => setPushedOnly(e.target.checked)}
              className="h-3.5 w-3.5"
            />
            pushed_only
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
            // loading events<span className="term-blink">_</span>
          </div>
        ) : sortedEvents.length === 0 ? (
          <div className="px-4 py-12 text-center text-[12px] term-muted">// no events</div>
        ) : (
          <div className="space-y-8">
            {groupedEvents.map((group) => (
              <div key={group.date}>
                <div className="mb-3 flex items-center gap-3">
                  <h2 className="text-2xl font-semibold tabular-nums term-fg">{group.date}</h2>
                  <div className="h-px flex-1" style={{ background: "var(--line)" }} />
                  <span className="text-[10px] uppercase tracking-wider term-muted">
                    {t("events.timelineCount", { count: group.items.length })}
                  </span>
                </div>

                <div className="space-y-1">
                  {group.items.map((event) => {
                    const open = isExpanded(event.id);
                    const pushed = Boolean(event.pushed_to_bark);
                    return (
                      <article
                        key={event.id}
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
                              background: pushed ? "var(--accent)" : "var(--cyan)",
                              borderColor: "var(--bg-1)",
                              boxShadow: pushed ? "0 0 0 4px rgba(255,143,64,.16)" : "0 0 0 4px rgba(89,194,255,.13)",
                            }}
                          />
                          <time className="pr-7 text-[12px] font-semibold tabular-nums term-fg">
                            {formatUtc8Time(event.first_seen_at)}
                          </time>
                        </div>

                        <div
                          role="button"
                          tabIndex={0}
                          onClick={() => void handleToggleDetail(event.id)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") void handleToggleDetail(event.id);
                          }}
                          className={[
                            "min-w-0 cursor-pointer px-3 py-2.5 transition-colors term-bg-hover",
                            pushed ? "border-l-2" : "border-l",
                          ].join(" ")}
                          style={{
                            borderColor: pushed ? "var(--accent)" : "var(--line)",
                            background: pushed ? "color-mix(in srgb, var(--accent) 7%, transparent)" : "transparent",
                          }}
                        >
                          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                            <h3 className="text-[13.5px] font-semibold leading-snug term-fg">
                              {lang === "en" ? event.event_name_en ?? event.event_name : event.event_name}
                            </h3>
                            {open ? <ChevronDown className="h-3.5 w-3.5 term-muted" /> : <ChevronRight className="h-3.5 w-3.5 term-muted" />}
                            {event.domain ? (
                              <span className="text-[10px] term-muted">{event.domain}</span>
                            ) : null}
                            {pushed ? (
                              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 text-[10px] border term-line term-cyan">
                                <BellRing className="h-3 w-3" />
                                {t("events.stats.pushed", { score: event.bark_score_at_push?.toFixed(1) ?? "" })}
                              </span>
                            ) : null}
                          </div>

                          {(lang === "en" ? event.summary_en ?? event.summary : event.summary) ? (
                            <p className="mt-2 text-[12.5px] leading-6 term-fg-soft whitespace-pre-wrap">
                              {lang === "en" ? event.summary_en ?? event.summary : event.summary}
                            </p>
                          ) : null}
                          {(lang === "en" ? event.action_hint_en ?? event.action_hint : event.action_hint) ? (
                            <p className="mt-2 text-[12px] leading-5 term-muted">
                              {lang === "en" ? event.action_hint_en ?? event.action_hint : event.action_hint}
                            </p>
                          ) : null}

                          <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[10.5px] term-muted">
                            <span>{t("events.stats.heat")} <b className="term-amber">{event.effective_hotness.toFixed(1)}</b></span>
                            <span>{t("events.stats.invest")} <b className="term-fg">{event.invest_relevance.toFixed(1)}</b></span>
                            <span>{t("events.stats.tweetCount", { count: event.tweet_count })}</span>
                            <span>{t("events.stats.likes", { count: event.total_likes.toLocaleString("en-US") })}</span>
                            <span>{t("events.stats.retweets", { count: event.total_retweets.toLocaleString("en-US") })}</span>
                            <span>{t("events.stats.lastUpdated", { time: formatUtc8DateTime(event.last_updated_at) })}</span>
                            <a
                              href={`https://x.com/search?q=${encodeURIComponent(event.event_name)}`}
                              target="_blank"
                              rel="noreferrer"
                              onClick={(e) => e.stopPropagation()}
                              className="term-cyan inline-flex items-center gap-0.5"
                            >
                              {t("events.stats.searchOnX")} <ArrowUpRight className="h-3 w-3" />
                            </a>
                          </div>

                          {event.kol_authors.length > 0 ? (
                            <div className="mt-2 flex flex-wrap gap-1.5">
                              {event.kol_authors.slice(0, 8).map((author) => (
                                <a
                                  key={author}
                                  href={`https://x.com/${author}`}
                                  target="_blank"
                                  rel="noreferrer"
                                  onClick={(e) => e.stopPropagation()}
                                  className="px-2 py-0.5 text-[10.5px] term-cyan border term-line term-bg-hover"
                                >
                                  @{author}
                                </a>
                              ))}
                            </div>
                          ) : null}

                          {open ? (
                            <div
                              className="mt-4 px-4 py-4 border term-line"
                              onClick={(e) => e.stopPropagation()}
                            >
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-x-6 gap-y-1.5 text-[11px] mb-3">
                      <div className="flex justify-between"><span className="term-muted">action_hint</span><span className="term-fg truncate ml-2">{event.action_hint ?? "—"}</span></div>
                      <div className="flex justify-between"><span className="term-muted">last_updated</span><span className="term-fg tabular-nums">{formatUtc8DateTime(event.last_updated_at)}</span></div>
                      <div className="flex justify-between"><span className="term-muted">total_likes</span><span className="term-fg tabular-nums">{event.total_likes.toLocaleString("en-US")}</span></div>
                      <div className="flex justify-between"><span className="term-muted">total_retweets</span><span className="term-fg tabular-nums">{event.total_retweets.toLocaleString("en-US")}</span></div>
                    </div>

                    <div className="flex items-center gap-2 mb-3 flex-wrap">
                      <a
                        href={`https://x.com/search?q=${encodeURIComponent(event.event_name)}`}
                        target="_blank"
                        rel="noreferrer"
                        className="term-btn px-2.5 py-1 text-[11px] inline-flex items-center gap-1"
                      >
                        search on X <ArrowUpRight className="h-3 w-3" />
                      </a>
                      {event.kol_authors.slice(0, 6).map((author) => (
                        <a
                          key={author}
                          href={`https://x.com/${author}`}
                          target="_blank"
                          rel="noreferrer"
                          className="px-2 py-0.5 text-[11px] term-cyan border term-line term-bg-hover"
                        >
                          @{author}
                        </a>
                      ))}
                    </div>

                    {/* Detail tweets */}
                    {isLoadingDetail(event.id) ? (
                      <div className="text-[11px] term-muted py-3 text-center">
                        // loading tweets<span className="term-blink">_</span>
                      </div>
                    ) : !detailMap[event.id] || detailMap[event.id].tweets.length === 0 ? (
                      <div className="text-[11px] term-muted py-3 text-center">// no related tweets</div>
                    ) : (
                      <div className="border term-line">
                        {detailMap[event.id].tweets.map((td) => (
                          <div key={td.tweet.id} className="px-3 py-3 border-b term-line last:border-b-0">
                            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px]">
                              <a
                                href={`https://x.com/${td.tweet.author}`}
                                target="_blank"
                                rel="noreferrer"
                                className="term-cyan font-semibold hover:underline"
                              >
                                @{td.tweet.author}
                              </a>
                              {td.tweet.author_name ? (
                                <span className="term-muted">{td.tweet.author_name}</span>
                              ) : null}
                              <span className="term-muted">❤ {td.tweet.likes.toLocaleString("en-US")}</span>
                              <span className="term-muted">↻ {td.tweet.retweets.toLocaleString("en-US")}</span>
                              <span className="term-muted">QT {td.tweet.quote_count.toLocaleString("en-US")}</span>
                              <span className="term-muted">BM {td.tweet.bookmark_count.toLocaleString("en-US")}</span>
                              {td.tweet.url ? (
                                <a
                                  href={td.tweet.url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="term-cyan inline-flex items-center gap-0.5"
                                >
                                  source <ArrowUpRight className="h-3 w-3" />
                                </a>
                              ) : null}
                            </div>
                            <p className="term-fg mt-1.5 text-[12.5px] leading-6 whitespace-pre-wrap">
                              {td.tweet.text}
                            </p>
                            {td.tweet.text_zh && td.tweet.text_zh !== td.tweet.text ? (
                              <p className="term-muted mt-1 text-[11.5px] leading-6 italic">
                                {td.tweet.text_zh}
                              </p>
                            ) : null}

                            <button
                              type="button"
                              onClick={() => void handleToggleReply(td.tweet.id)}
                              className="mt-2 term-btn px-2 py-0.5 text-[10px] inline-flex items-center gap-1"
                            >
                              <MessageSquare className="h-3 w-3" />
                              {expandedReplyId === td.tweet.id ? "[hide replies]" : "[show replies]"}
                            </button>

                            {expandedReplyId === td.tweet.id ? (
                              <div className="ml-3 mt-2 border-l-2 term-line-strong pl-3">
                                {loadingReplyId === td.tweet.id ? (
                                  <div className="text-[11px] term-muted py-1">// loading…</div>
                                ) : (repliesMap[td.tweet.id] ?? []).length === 0 ? (
                                  <div className="text-[11px] term-muted py-1">// no visible replies</div>
                                ) : (
                                  <div className="space-y-1.5 py-1">
                                    {(repliesMap[td.tweet.id] ?? []).map((reply) => (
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
    </div>
  );
}
