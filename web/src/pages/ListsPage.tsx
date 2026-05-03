import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { fetchTwitterLists, setListInScan } from "../api/client";
import { useLocale } from "../i18n/LocaleProvider";
import type { TwitterListsResponse } from "../types";

export function ListsPage() {
  const { t } = useLocale();
  const [data, setData] = useState<TwitterListsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const reload = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await fetchTwitterLists());
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  const toggle = async (id: string, include: boolean) => {
    setBusyId(id);
    try {
      const next = await setListInScan(id, include);
      setData(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="grid grid-cols-12" style={{ gap: "1px", background: "var(--line)" }}>
      <header className="col-span-12 term-panel border-l-0 border-r-0 border-t-0 px-4 lg:px-6 py-3 flex items-center justify-between flex-wrap gap-3">
        <div>
          <div className="text-[10px] term-muted uppercase tracking-wider">{t("lists.breadcrumb")}</div>
          <h1 className="text-lg font-semibold mt-0.5">
            <span className="term-panel-title">{t("lists.title")}</span>
            <span className="term-muted ml-2">— {t("lists.subtitle")}</span>
          </h1>
        </div>
        <button
          type="button"
          onClick={() => void reload()}
          className="term-btn px-3 py-1.5 text-[11px] inline-flex items-center gap-1.5"
          disabled={loading}
        >
          <RefreshCw className="h-3 w-3" />
          {loading ? t("settings.health.checking") : t("lists.action.refresh")}
        </button>
      </header>

      {error ? (
        <div
          className="col-span-12 px-4 py-3 text-[12px] border-b term-line"
          style={{ background: "rgba(255,82,119,0.08)", color: "var(--red)" }}
        >
          {error}
        </div>
      ) : null}

      <section className="col-span-12 term-panel">
        <div className="px-5 py-3 border-b term-line text-[11px] uppercase term-panel-title flex justify-between">
          <span>{t("lists.section.owned")}</span>
          <span className="term-muted normal-case tracking-normal">
            scan_list_ids: {(data?.scan_list_ids ?? []).join(", ") || "—"}
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-[11px]">
            <thead>
              <tr className="text-[10px] term-muted uppercase">
                <th className="text-left px-4 py-2">{t("lists.col.name")}</th>
                <th className="text-left px-4 py-2">{t("lists.col.id")}</th>
                <th className="text-right px-4 py-2">{t("lists.col.members")}</th>
                <th className="text-right px-4 py-2">{t("lists.col.recent24h")}</th>
                <th className="text-left px-4 py-2">{t("lists.col.mode")}</th>
                <th className="text-center px-4 py-2">{t("lists.col.inScan")}</th>
              </tr>
            </thead>
            <tbody>
              {data?.items.map((li) => (
                <tr key={li.id} className="border-t term-line">
                  <td className="px-4 py-2">
                    <div className="font-medium">{li.name}</div>
                    {li.description ? (
                      <div className="term-muted text-[10px] truncate max-w-[26ch]">{li.description}</div>
                    ) : null}
                  </td>
                  <td className="px-4 py-2 tabular-nums term-muted">{li.id}</td>
                  <td className="px-4 py-2 text-right tabular-nums">{li.member_count}</td>
                  <td className="px-4 py-2 text-right tabular-nums term-cyan">{li.recent_tweet_count_24h}</td>
                  <td className="px-4 py-2">{li.mode}</td>
                  <td className="px-4 py-2 text-center">
                    <input
                      type="checkbox"
                      checked={li.in_scan}
                      disabled={busyId === li.id}
                      onChange={(e) => void toggle(li.id, e.target.checked)}
                    />
                  </td>
                </tr>
              ))}
              {data && data.items.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-6 text-center term-muted">
                    {t("lists.empty")}
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
