import { useCallback, useEffect, useState } from "react";
import { Eye, Save, Trash2 } from "lucide-react";
import {
  createTopic,
  deleteTopic,
  fetchTopicMatches,
  fetchTopics,
  updateTopic,
} from "../api/client";
import { useLocale } from "../i18n/LocaleProvider";
import type { EventInfo, TopicInfo } from "../types";
import { formatUtc8DateTime } from "../utils/time";

interface DraftRow {
  name: string;
  keywords: string;
}

function keywordsToString(arr: string[]): string {
  return arr.join(", ");
}

function stringToKeywords(s: string): string[] {
  return s.split(/[,\n]/).map((x) => x.trim()).filter(Boolean);
}

export function TopicsPage() {
  const { t } = useLocale();
  const [topics, setTopics] = useState<TopicInfo[]>([]);
  const [drafts, setDrafts] = useState<Record<number, DraftRow>>({});
  const [matches, setMatches] = useState<Record<number, EventInfo[]>>({});
  const [matchesLoading, setMatchesLoading] = useState<Record<number, boolean>>({});
  const [newDraft, setNewDraft] = useState<DraftRow>({ name: "", keywords: "" });
  const [error, setError] = useState<string | null>(null);
  const [savedFlash, setSavedFlash] = useState<number | null>(null);

  const reload = useCallback(async () => {
    try {
      const res = await fetchTopics();
      setTopics(res.items);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    void reload();
    const id = window.setInterval(() => void reload(), 30_000);
    return () => window.clearInterval(id);
  }, [reload]);

  const draftFor = (topic: TopicInfo): DraftRow =>
    drafts[topic.id] ?? { name: topic.name, keywords: keywordsToString(topic.keywords) };

  const setDraft = (id: number, patch: Partial<DraftRow>) => {
    setDrafts((prev) => ({
      ...prev,
      [id]: { ...(prev[id] ?? { name: "", keywords: "" }), ...patch },
    }));
  };

  const saveTopic = async (topic: TopicInfo) => {
    const d = draftFor(topic);
    try {
      await updateTopic(topic.id, {
        name: d.name,
        keywords: stringToKeywords(d.keywords),
      });
      setDrafts((prev) => {
        const next = { ...prev };
        delete next[topic.id];
        return next;
      });
      setSavedFlash(topic.id);
      window.setTimeout(() => setSavedFlash(null), 1500);
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const removeTopic = async (topic: TopicInfo) => {
    if (!window.confirm(`Delete topic "${topic.name}"?`)) return;
    try {
      await deleteTopic(topic.id);
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const previewMatches = async (topic: TopicInfo) => {
    setMatchesLoading((prev) => ({ ...prev, [topic.id]: true }));
    try {
      const res = await fetchTopicMatches(topic.id, 168, 10);
      setMatches((prev) => ({ ...prev, [topic.id]: res.items }));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setMatchesLoading((prev) => ({ ...prev, [topic.id]: false }));
    }
  };

  const createNew = async () => {
    if (!newDraft.name.trim()) return;
    try {
      await createTopic(newDraft.name.trim(), stringToKeywords(newDraft.keywords));
      setNewDraft({ name: "", keywords: "" });
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <div className="grid grid-cols-12" style={{ gap: "1px", background: "var(--line)" }}>
      <header className="col-span-12 term-panel border-l-0 border-r-0 border-t-0 px-4 lg:px-6 py-3 flex items-center justify-between flex-wrap gap-3">
        <div>
          <div className="text-[10px] term-muted uppercase tracking-wider">{t("topics.breadcrumb")}</div>
          <h1 className="text-lg font-semibold mt-0.5">
            <span className="term-panel-title">{t("topics.title")}</span>
            <span className="term-muted ml-2">— {t("topics.subtitle")}</span>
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

      {/* Existing topics */}
      <section className="col-span-12 term-panel">
        <div className="px-5 py-3 border-b term-line text-[11px] uppercase term-panel-title">
          {t("topics.section.existing")}
        </div>
        <div className="divide-y divide-[var(--line)]">
          {topics.map((topic) => {
            const d = draftFor(topic);
            const dirty = d.name !== topic.name || d.keywords !== keywordsToString(topic.keywords);
            const matchedEvents = matches[topic.id];
            return (
              <div key={topic.id} className="px-5 py-4 grid grid-cols-12 gap-3">
                <div className="col-span-12 md:col-span-3">
                  <input
                    className="term-input px-2 py-1 text-[12px] w-full"
                    value={d.name}
                    onChange={(e) => setDraft(topic.id, { name: e.target.value })}
                  />
                </div>
                <div className="col-span-12 md:col-span-6">
                  <input
                    className="term-input px-2 py-1 text-[12px] w-full font-mono"
                    value={d.keywords}
                    onChange={(e) => setDraft(topic.id, { keywords: e.target.value })}
                    placeholder="comma-separated"
                  />
                </div>
                <div className="col-span-12 md:col-span-3 flex items-center gap-1.5 justify-end">
                  <button
                    type="button"
                    onClick={() => void previewMatches(topic)}
                    className="term-btn px-2 py-1 text-[10px] inline-flex items-center gap-1"
                  >
                    <Eye className="h-3 w-3" />
                    {matchesLoading[topic.id] ? t("topics.matches.loading") : t("topics.matches.preview")}
                  </button>
                  <button
                    type="button"
                    onClick={() => void saveTopic(topic)}
                    disabled={!dirty}
                    className="term-btn px-2 py-1 text-[10px] inline-flex items-center gap-1 disabled:opacity-50"
                  >
                    <Save className="h-3 w-3" />
                    {savedFlash === topic.id ? t("settings.action.saved") : t("topics.action.save")}
                  </button>
                  <button
                    type="button"
                    onClick={() => void removeTopic(topic)}
                    className="term-btn px-2 py-1 text-[10px] inline-flex items-center gap-1"
                    style={{ color: "var(--red)", borderColor: "var(--red)" }}
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </div>
                {matchedEvents ? (
                  <div className="col-span-12 mt-2 border-t term-line pt-2">
                    <div className="text-[10px] term-muted uppercase mb-1">
                      {t("topics.matches.header", { count: matchedEvents.length })}
                    </div>
                    {matchedEvents.length === 0 ? (
                      <div className="text-[11px] term-muted">{t("topics.matches.empty")}</div>
                    ) : (
                      <ul className="space-y-1 text-[11px]">
                        {matchedEvents.map((ev) => (
                          <li key={ev.id} className="flex justify-between gap-3">
                            <span className="truncate">
                              <span className="term-cyan">[{ev.domain || "?"}]</span> {ev.event_name}
                            </span>
                            <span className="term-muted tabular-nums shrink-0">
                              {ev.effective_hotness?.toFixed(1)} ·{" "}
                              {formatUtc8DateTime(ev.last_updated_at)}
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      </section>

      {/* New topic */}
      <section className="col-span-12 term-panel">
        <div className="px-5 py-3 border-b term-line text-[11px] uppercase term-panel-title">
          {t("topics.section.new")}
        </div>
        <div className="px-5 py-4 grid grid-cols-12 gap-3">
          <div className="col-span-12 md:col-span-3">
            <input
              className="term-input px-2 py-1 text-[12px] w-full"
              placeholder={t("topics.field.namePlaceholder")}
              value={newDraft.name}
              onChange={(e) => setNewDraft((p) => ({ ...p, name: e.target.value }))}
            />
          </div>
          <div className="col-span-12 md:col-span-6">
            <input
              className="term-input px-2 py-1 text-[12px] w-full font-mono"
              placeholder={t("topics.field.keywordsPlaceholder")}
              value={newDraft.keywords}
              onChange={(e) => setNewDraft((p) => ({ ...p, keywords: e.target.value }))}
            />
          </div>
          <div className="col-span-12 md:col-span-3 flex items-center justify-end">
            <button
              type="button"
              onClick={() => void createNew()}
              disabled={!newDraft.name.trim()}
              className="term-btn px-3 py-1.5 text-[11px] disabled:opacity-50"
            >
              {t("topics.action.create")}
            </button>
          </div>
        </div>
      </section>
    </div>
  );
}
