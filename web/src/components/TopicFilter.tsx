import { useEffect, useState } from "react";
import { Plus, X } from "lucide-react";
import { createTopic, deleteTopic, fetchTopics } from "../api/client";
import { useLocale } from "../i18n/LocaleProvider";
import type { TopicInfo } from "../types";

interface TopicFilterProps {
  value: number | undefined;
  onChange: (topicId: number | undefined) => void;
}

export function TopicFilter({ value, onChange }: TopicFilterProps) {
  const { t } = useLocale();
  const [topics, setTopics] = useState<TopicInfo[]>([]);
  const [showAdd, setShowAdd] = useState(false);
  const [newName, setNewName] = useState("");
  const [newKeywords, setNewKeywords] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const loadTopics = () => {
    fetchTopics()
      .then((res) => setTopics(res.items))
      .catch(() => {});
  };

  useEffect(() => {
    loadTopics();
  }, []);

  const handleAdd = async () => {
    if (!newName.trim()) return;
    setSubmitting(true);
    try {
      const keywords = newKeywords
        .split(",")
        .map((k) => k.trim())
        .filter(Boolean);
      await createTopic(
        newName.trim(),
        keywords.length > 0 ? keywords : [newName.trim().toLowerCase()],
      );
      setNewName("");
      setNewKeywords("");
      setShowAdd(false);
      loadTopics();
    } catch {
      /* ignore */
    } finally {
      setSubmitting(false);
    }
  };

  const handleDelete = async (id: number, e: React.MouseEvent) => {
    e.stopPropagation();
    await deleteTopic(id).catch(() => {});
    if (value === id) onChange(undefined);
    loadTopics();
  };

  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <span className="term-muted text-[10px] uppercase tracking-wider mr-1">// {t("topic.label")}</span>

      <button
        type="button"
        onClick={() => onChange(undefined)}
        className={[
          "term-btn px-2.5 py-1 text-[11px]",
          value === undefined ? "term-btn-active" : "",
        ].join(" ")}
      >
        {t("topic.all")}
      </button>

      {topics.map((topic) => {
        const isActive = value === topic.id;
        return (
          <span
            key={topic.id}
            className={[
              "group inline-flex items-stretch text-[11px] border",
              isActive ? "term-btn-active" : "term-line",
            ].join(" ")}
          >
            <button
              type="button"
              onClick={() => onChange(isActive ? undefined : topic.id)}
              className={[
                "px-2.5 py-1",
                isActive ? "" : "term-fg term-bg-hover",
              ].join(" ")}
            >
              {topic.name}
            </button>
            <button
              type="button"
              onClick={(e) => handleDelete(topic.id, e)}
              className={[
                "px-1.5 border-l opacity-0 group-hover:opacity-100 transition",
                isActive ? "border-[var(--bg)]" : "term-line",
              ].join(" ")}
              title="delete"
            >
              <X className="h-3 w-3" />
            </button>
          </span>
        );
      })}

      {showAdd ? (
        <span className="inline-flex items-center gap-1">
          <input
            autoFocus
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="name"
            onKeyDown={(e) => {
              if (e.key === "Enter") handleAdd();
              if (e.key === "Escape") setShowAdd(false);
            }}
            className="term-input w-24 px-2 py-1 text-[11px]"
          />
          <input
            value={newKeywords}
            onChange={(e) => setNewKeywords(e.target.value)}
            placeholder="kw1,kw2"
            onKeyDown={(e) => {
              if (e.key === "Enter") handleAdd();
              if (e.key === "Escape") setShowAdd(false);
            }}
            className="term-input w-32 px-2 py-1 text-[11px]"
          />
          <button
            type="button"
            onClick={handleAdd}
            disabled={submitting || !newName.trim()}
            className="term-btn px-2 py-1 text-[11px] disabled:opacity-40"
          >
            {submitting ? "..." : "[+]"}
          </button>
          <button
            type="button"
            onClick={() => setShowAdd(false)}
            className="term-btn px-2 py-1 text-[11px]"
          >
            ESC
          </button>
        </span>
      ) : (
        <button
          type="button"
          onClick={() => setShowAdd(true)}
          className="term-btn px-2 py-1 text-[11px] inline-flex items-center gap-1"
          title="add topic"
        >
          <Plus className="h-3 w-3" />
        </button>
      )}
    </div>
  );
}
