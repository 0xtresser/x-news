import { useEffect, useState } from "react";
import { Check, Copy, ExternalLink, Pencil, Save, Send, X } from "lucide-react";
import { editDraft, fetchDrafts, publishDraft } from "../api/client";
import { TimeSelector } from "../components/TimeSelector";
import { TopicFilter } from "../components/TopicFilter";
import { useLocale } from "../i18n/LocaleProvider";
import type { TimeRange, TweetDraftInfo } from "../types";
import { formatUtc8DateTime, formatUtc8Relative } from "../utils/time";

export function DraftsPage() {
  const { lang, t } = useLocale();
  const [time, setTime] = useState<TimeRange>("7d");
  const [topicId, setTopicId] = useState<number | undefined>(undefined);
  const [drafts, setDrafts] = useState<TweetDraftInfo[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [copiedId, setCopiedId] = useState<number | null>(null);
  const [pollTick, setPollTick] = useState(0);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editText, setEditText] = useState("");
  const [publishingId, setPublishingId] = useState<number | null>(null);
  const [draftErrors, setDraftErrors] = useState<Record<number, string>>({});

  useEffect(() => {
    const id = window.setInterval(() => setPollTick((t) => t + 1), 10000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    let cancelled = false;
    fetchDrafts({ time: time === "all" ? undefined : time, topic: topicId, limit: 50 })
      .then((res) => {
        if (!cancelled) {
          setDrafts(res.items);
          setTotal(res.total);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [pollTick, time, topicId]);

  const handleCopy = async (draft: TweetDraftInfo) => {
    try {
      const text = lang === "en" ? draft.content_en ?? draft.content : draft.content;
      await navigator.clipboard.writeText(text);
      setCopiedId(draft.id);
      setTimeout(() => setCopiedId(null), 2000);
    } catch {
      /* ignore */
    }
  };

  const setDraftError = (id: number, msg: string | null) => {
    setDraftErrors((prev) => {
      const next = { ...prev };
      if (msg === null) delete next[id];
      else next[id] = msg;
      return next;
    });
  };

  const startEdit = (draft: TweetDraftInfo) => {
    setEditingId(draft.id);
    setEditText(draft.content);
    setDraftError(draft.id, null);
  };

  const cancelEdit = () => {
    setEditingId(null);
    setEditText("");
  };

  const saveEdit = async (draft: TweetDraftInfo) => {
    try {
      const updated = await editDraft(draft.id, { content: editText });
      setDrafts((list) => list.map((d) => (d.id === draft.id ? updated : d)));
      cancelEdit();
    } catch (err) {
      setDraftError(draft.id, err instanceof Error ? err.message : String(err));
    }
  };

  const handlePublish = async (draft: TweetDraftInfo) => {
    const len = draft.content.length;
    const note = len > 280;
    const ok = window.confirm(
      note
        ? `This draft is ${len} chars — will be posted as an X Premium long-form note tweet. Continue?`
        : `Publish this ${len}-char draft to X?`,
    );
    if (!ok) return;
    setPublishingId(draft.id);
    setDraftError(draft.id, null);
    try {
      const res = await publishDraft(draft.id);
      if (res.ok) {
        setDrafts((list) => list.map((d) => (d.id === draft.id ? res.draft : d)));
      } else {
        setDraftError(draft.id, res.error || "publish failed");
      }
    } catch (err) {
      setDraftError(draft.id, err instanceof Error ? err.message : String(err));
    } finally {
      setPublishingId(null);
    }
  };

  return (
    <div className="grid grid-cols-12" style={{ gap: "1px", background: "var(--line)" }}>
      <header className="col-span-12 term-panel border-l-0 border-r-0 border-t-0 px-4 lg:px-6 py-3 flex items-center justify-between flex-wrap gap-3">
        <div>
          <div className="text-[10px] term-muted uppercase tracking-wider">{t("drafts.breadcrumb")}</div>
          <h1 className="text-lg font-semibold mt-0.5">
            <span className="term-panel-title">{t("drafts.title")}</span>
            <span className="term-muted ml-2">— {t("drafts.subtitle")}</span>
          </h1>
        </div>
        <div className="text-[11px] term-muted">
          // {t("common.total")} <span className="term-fg">{total}</span>
        </div>
      </header>

      <section className="col-span-12 term-panel border-l-0 border-r-0 px-4 lg:px-6 py-3 flex flex-wrap items-center gap-3">
        <TimeSelector value={time} onChange={setTime} />
        <TopicFilter value={topicId} onChange={setTopicId} />
      </section>

      <section className="col-span-12 px-4 lg:px-6 py-4 term-panel border-l-0 border-r-0 border-b-0">
        {loading ? (
          <div className="py-12 text-center text-[12px] term-muted">
            {t("drafts.loading")}<span className="term-blink">_</span>
          </div>
        ) : drafts.length === 0 ? (
          <div className="py-12 text-center text-[12px] term-muted">{t("drafts.empty")}</div>
        ) : (
          <div className="grid lg:grid-cols-2 gap-3">
            {drafts.map((draft) => {
              const copied = copiedId === draft.id;
              const isEditing = editingId === draft.id;
              const isPublished = !!draft.published_at;
              const isPublishing = publishingId === draft.id;
              return (
                <article key={draft.id} className="term-panel-strong">
                  <div className="px-4 py-2.5 border-b term-line flex items-center justify-between gap-3 flex-wrap">
                    <div className="text-[10px] term-muted uppercase tracking-wider">
                      // {t("drafts.draftLabel")} <span className="term-amber">#{String(draft.id).padStart(4, "0")}</span>
                      <span className="term-muted">  ·  </span>
                      <span className="term-cyan">{draft.event_name}</span>
                      {isPublished ? (
                        <a
                          href={draft.published_url ?? "#"}
                          target="_blank"
                          rel="noreferrer"
                          className="ml-2 term-green inline-flex items-center gap-1"
                        >
                          [PUBLISHED]
                          <ExternalLink className="h-3 w-3" />
                        </a>
                      ) : null}
                    </div>
                    <div className="flex items-center gap-1.5">
                      {!isEditing && !isPublished ? (
                        <button
                          type="button"
                          onClick={() => startEdit(draft)}
                          className="term-btn px-2.5 py-1 text-[11px] inline-flex items-center gap-1.5"
                        >
                          <Pencil className="h-3 w-3" />
                          EDIT
                        </button>
                      ) : null}
                      {!isPublished ? (
                        <button
                          type="button"
                          onClick={() => void handlePublish(draft)}
                          disabled={isPublishing || isEditing}
                          className="term-btn px-2.5 py-1 text-[11px] inline-flex items-center gap-1.5 disabled:opacity-50"
                          style={{ color: "var(--green)", borderColor: "var(--green)" }}
                        >
                          <Send className="h-3 w-3" />
                          {isPublishing ? "PUBLISHING…" : "PUBLISH"}
                        </button>
                      ) : null}
                      <button
                        type="button"
                        onClick={() => handleCopy(draft)}
                        className={[
                          "term-btn px-2.5 py-1 text-[11px] inline-flex items-center gap-1.5",
                          copied ? "term-btn-active" : "",
                        ].join(" ")}
                      >
                        {copied ? (
                          <>
                            <Check className="h-3 w-3" />
                            {t("drafts.copied")}
                          </>
                        ) : (
                          <>
                            <Copy className="h-3 w-3" />
                            {t("drafts.copy")}
                          </>
                        )}
                      </button>
                    </div>
                  </div>

                  <div className="px-4 py-3">
                    <h3 className="term-fg text-[13px] font-semibold leading-snug mb-2">
                      {lang === "en" ? draft.title_en ?? draft.title : draft.title}
                    </h3>
                    {isEditing ? (
                      <div>
                        <textarea
                          rows={6}
                          value={editText}
                          onChange={(e) => setEditText(e.target.value)}
                          className="term-input w-full text-[13px] px-2 py-1 font-mono"
                        />
                        <div className="flex items-center justify-between mt-2 text-[10px] term-muted">
                          <span className="tabular-nums">{editText.length} ch</span>
                          <div className="flex gap-1.5">
                            <button
                              type="button"
                              onClick={cancelEdit}
                              className="term-btn px-2 py-1 text-[10px] inline-flex items-center gap-1"
                            >
                              <X className="h-3 w-3" />
                              CANCEL
                            </button>
                            <button
                              type="button"
                              onClick={() => void saveEdit(draft)}
                              disabled={!editText.trim()}
                              className="term-btn px-2 py-1 text-[10px] inline-flex items-center gap-1 disabled:opacity-50"
                            >
                              <Save className="h-3 w-3" />
                              SAVE
                            </button>
                          </div>
                        </div>
                      </div>
                    ) : (
                      <p className="term-fg text-[13px] leading-7 whitespace-pre-wrap">
                        {lang === "en" ? draft.content_en ?? draft.content : draft.content}
                      </p>
                    )}
                    {draftErrors[draft.id] ? (
                      <div
                        className="mt-2 text-[11px] px-2 py-1 border"
                        style={{ background: "rgba(255,82,119,0.08)", color: "var(--red)", borderColor: "var(--red)" }}
                      >
                        ✗ {draftErrors[draft.id]}
                      </div>
                    ) : null}
                  </div>

                  <div className="px-4 py-2 border-t term-line flex flex-wrap items-center gap-3 text-[10.5px] term-muted">
                    <span>
                      {t("drafts.generated")}{" "}
                      <span className="term-fg tabular-nums">{formatUtc8DateTime(draft.generated_at)}</span>
                    </span>
                    <span>·</span>
                    <span>{formatUtc8Relative(draft.generated_at)}</span>
                    {draft.llm_model ? (
                      <>
                        <span>·</span>
                        <span className="term-magenta">{t("drafts.model")}={draft.llm_model}</span>
                      </>
                    ) : null}
                    <span className="ml-auto tabular-nums">
                      {(lang === "en" ? draft.content_en ?? draft.content : draft.content).length} {t("drafts.chars")}
                    </span>
                  </div>

                  {(draft.source_summary || draft.source_summary_en || draft.source_tweets.length > 0) && (
                    <div className="border-t term-line text-[11px]">
                      {draft.source_summary || draft.source_summary_en ? (
                        <details className="px-4 py-2 border-b term-line">
                          <summary className="term-muted hover:term-fg select-none">
                            {t("drafts.eventSummary")}
                          </summary>
                          <p className="term-muted mt-2 leading-relaxed">
                            {lang === "en"
                              ? draft.source_summary_en ?? draft.source_summary
                              : draft.source_summary}
                          </p>
                        </details>
                      ) : null}
                      {draft.source_tweets.length > 0 ? (
                        <details className="px-4 py-2">
                          <summary className="term-muted hover:term-fg select-none">
                            {t("drafts.sourceTweets")} ({draft.source_tweets.length})
                          </summary>
                          <ul className="term-muted mt-2 space-y-1">
                            {draft.source_tweets.map((s, i) => (
                              <li key={i} className="truncate leading-relaxed">
                                <span className="term-muted-2">{String(i + 1).padStart(2, "0")}.</span>{" "}
                                {s}
                              </li>
                            ))}
                          </ul>
                        </details>
                      ) : null}
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
