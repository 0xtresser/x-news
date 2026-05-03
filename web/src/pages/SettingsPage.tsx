import { useCallback, useEffect, useMemo, useState } from "react";
import { Bell, Megaphone, RefreshCw, Save, Send, ShieldCheck } from "lucide-react";
import {
  barkTest,
  extractCookies,
  fetchCookieStatus,
  fetchLarkPreview,
  fetchLlmStatus,
  fetchProxyStatus,
  fetchRuntimeSettings,
  larkSend,
  updateRuntimeSettings,
  verifyCookies,
} from "../api/client";
import { useLocale } from "../i18n/LocaleProvider";
import type {
  CookieStatus,
  LarkPreviewResponse,
  LlmStatus,
  ProxyStatus,
  RuntimeSettings,
  RuntimeSettingsPayload,
} from "../types";
import { formatUtc8DateTime } from "../utils/time";

type DraftRow =
  | { kind: "text"; key: keyof RuntimeSettings; value: string }
  | { kind: "number"; key: keyof RuntimeSettings; value: string }
  | { kind: "bool"; key: keyof RuntimeSettings; value: boolean }
  | { kind: "list"; key: keyof RuntimeSettings; value: string };

function listToString(arr: string[] | undefined): string {
  if (!arr) return "";
  return arr.join(", ");
}

function stringToList(s: string): string[] {
  return s
    .split(/[,\n]/)
    .map((x) => x.trim())
    .filter(Boolean);
}

function probeStatusColor(status: string | undefined | null): string {
  switch (status) {
    case "ok":
      return "var(--green)";
    case "degraded":
      return "var(--amber)";
    case "down":
      return "var(--red)";
    case "disabled":
      return "var(--muted)";
    default:
      return "var(--muted)";
  }
}

export function SettingsPage() {
  const { t } = useLocale();
  const [data, setData] = useState<RuntimeSettings | null>(null);
  const [draft, setDraft] = useState<RuntimeSettingsPayload>({});
  const [saving, setSaving] = useState(false);
  const [savedFlash, setSavedFlash] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [proxy, setProxy] = useState<ProxyStatus | null>(null);
  const [proxyLoading, setProxyLoading] = useState(false);
  const [llm, setLlm] = useState<LlmStatus | null>(null);
  const [llmLoading, setLlmLoading] = useState(false);
  const [cookie, setCookie] = useState<CookieStatus | null>(null);
  const [cookieMsg, setCookieMsg] = useState<string | null>(null);
  const [cookieBusy, setCookieBusy] = useState<"extract" | "verify" | null>(null);

  const [barkMsg, setBarkMsg] = useState<string | null>(null);
  const [barkBusy, setBarkBusy] = useState(false);
  const [larkPreview, setLarkPreview] = useState<LarkPreviewResponse | null>(null);
  const [larkBusy, setLarkBusy] = useState<"preview" | "send" | null>(null);
  const [larkMsg, setLarkMsg] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      const [s, p, l, c] = await Promise.all([
        fetchRuntimeSettings(),
        fetchProxyStatus().catch(() => null),
        fetchLlmStatus().catch(() => null),
        fetchCookieStatus().catch(() => null),
      ]);
      setData(s);
      setProxy(p);
      setLlm(l);
      setCookie(c);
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

  const dirty = useMemo(() => Object.keys(draft).length > 0, [draft]);

  const setDraftField = <K extends keyof RuntimeSettings>(key: K, value: RuntimeSettings[K]) => {
    setDraft((prev) => ({ ...prev, [key]: value }));
  };

  const handleSave = async () => {
    if (!dirty || saving) return;
    setSaving(true);
    setError(null);
    try {
      const next = await updateRuntimeSettings(draft);
      setData(next);
      setDraft({});
      setSavedFlash(true);
      window.setTimeout(() => setSavedFlash(false), 2500);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  const checkProxy = async () => {
    setProxyLoading(true);
    try {
      setProxy(await fetchProxyStatus());
    } finally {
      setProxyLoading(false);
    }
  };

  const checkLlm = async () => {
    setLlmLoading(true);
    try {
      setLlm(await fetchLlmStatus());
    } finally {
      setLlmLoading(false);
    }
  };

  const handleCookieExtract = async () => {
    setCookieBusy("extract");
    setCookieMsg(null);
    try {
      const res = await extractCookies();
      setCookieMsg(res.detail ?? res.status);
      if (res.cookie) setCookie(res.cookie);
    } finally {
      setCookieBusy(null);
    }
  };

  const handleBarkTest = async () => {
    setBarkBusy(true);
    setBarkMsg(null);
    try {
      const res = await barkTest();
      setBarkMsg(res.ok ? "✓ test push delivered" : `✗ ${res.detail ?? "failed"}`);
    } catch (err) {
      setBarkMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBarkBusy(false);
    }
  };

  const handleLarkPreview = async () => {
    setLarkBusy("preview");
    setLarkMsg(null);
    try {
      setLarkPreview(await fetchLarkPreview());
    } catch (err) {
      setLarkMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setLarkBusy(null);
    }
  };

  const handleLarkSend = async () => {
    if (!window.confirm("Send the current 12h summary to Lark webhook?")) return;
    setLarkBusy("send");
    setLarkMsg(null);
    try {
      const res = await larkSend();
      setLarkMsg(res.ok ? "✓ sent" : `✗ ${res.detail ?? "send failed"}`);
    } catch (err) {
      setLarkMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setLarkBusy(null);
    }
  };

  const handleCookieVerify = async () => {
    setCookieBusy("verify");
    setCookieMsg(null);
    try {
      const res = await verifyCookies();
      setCookieMsg(res.detail ?? res.status);
      if (res.cookie) setCookie(res.cookie);
    } finally {
      setCookieBusy(null);
    }
  };

  const v = (key: keyof RuntimeSettings): RuntimeSettings[keyof RuntimeSettings] | undefined => {
    if (key in draft) return (draft as Record<string, unknown>)[key as string] as
      | RuntimeSettings[keyof RuntimeSettings]
      | undefined;
    return data ? (data[key] as RuntimeSettings[keyof RuntimeSettings]) : undefined;
  };

  const cookieStateLabel = !cookie
    ? "—"
    : !cookie.exists
      ? t("cookie.status.missing")
      : cookie.has_required
        ? t("cookie.status.ok")
        : t("cookie.status.partial");

  const rows: DraftRow[] = [];
  void rows; // placeholder to satisfy no-unused-vars when sections are inlined

  if (error) {
    // surfaced inline below
  }

  return (
    <div className="grid grid-cols-12" style={{ gap: "1px", background: "var(--line)" }}>
      <header className="col-span-12 term-panel border-l-0 border-r-0 border-t-0 px-4 lg:px-6 py-3 flex items-center justify-between flex-wrap gap-3">
        <div>
          <div className="text-[10px] term-muted uppercase tracking-wider">{t("settings.breadcrumb")}</div>
          <h1 className="text-lg font-semibold mt-0.5">
            <span className="term-panel-title">{t("settings.title")}</span>
            <span className="term-muted ml-2">— {t("settings.subtitle")}</span>
          </h1>
        </div>
        <div className="flex items-center gap-3 flex-wrap">
          {dirty ? <span className="term-amber text-[11px]">{t("settings.action.dirty")}</span> : null}
          {savedFlash ? <span className="term-green text-[11px]">{t("settings.action.saved")}</span> : null}
          <button
            type="button"
            onClick={() => void handleSave()}
            disabled={!dirty || saving}
            className="term-btn px-3 py-1.5 text-[11px] inline-flex items-center gap-1.5 disabled:opacity-50"
          >
            <Save className="h-3 w-3" />
            {saving ? t("settings.action.saving") : t("settings.action.save")}
          </button>
        </div>
      </header>

      {error ? (
        <div
          className="col-span-12 px-4 py-3 text-[12px] border-b term-line"
          style={{ background: "rgba(255,82,119,0.08)", color: "var(--red)" }}
        >
          {t("settings.action.error", { error })}
        </div>
      ) : null}

      {data?.restart_required ? (
        <div className="col-span-12 px-4 py-2 text-[11px] term-amber border-b term-line">
          {t("settings.restartHint")}
        </div>
      ) : null}

      {/* Health row */}
      <section className="col-span-12 grid grid-cols-1 md:grid-cols-3" style={{ gap: "1px", background: "var(--line)" }}>
        {/* Twitter proxy */}
        <article className="term-panel px-5 py-4 border-l-0">
          <div className="flex items-center justify-between mb-2">
            <div className="text-[11px] uppercase term-panel-title">{t("settings.health.proxy")}</div>
            <button
              type="button"
              onClick={() => void checkProxy()}
              disabled={proxyLoading}
              className="term-btn px-2 py-1 text-[10px] inline-flex items-center gap-1 disabled:opacity-50"
            >
              <RefreshCw className="h-3 w-3" />
              {proxyLoading ? t("settings.health.checking") : t("settings.health.refresh")}
            </button>
          </div>
          <div className="text-[11px] space-y-1">
            <div className="flex justify-between"><span className="term-muted">url</span><span className="tabular-nums">{proxy?.masked_url || t("settings.health.notConfigured")}</span></div>
            <div className="flex justify-between"><span className="term-muted">{t("settings.health.egressIp")}</span><span className="term-cyan tabular-nums">{proxy?.egress_ip ?? "—"}</span></div>
            <div className="flex justify-between"><span className="term-muted">{t("settings.health.latency")}</span><span className="tabular-nums">{proxy?.latency_ms != null ? `${proxy.latency_ms} ms` : "—"}</span></div>
            {proxy?.error ? <div className="term-red text-[10px] truncate">{proxy.error}</div> : null}
          </div>
        </article>

        {/* LLM */}
        <article className="term-panel px-5 py-4">
          <div className="flex items-center justify-between mb-2">
            <div className="text-[11px] uppercase term-panel-title">{t("settings.health.llm")}</div>
            <button
              type="button"
              onClick={() => void checkLlm()}
              disabled={llmLoading}
              className="term-btn px-2 py-1 text-[10px] inline-flex items-center gap-1 disabled:opacity-50"
            >
              <RefreshCw className="h-3 w-3" />
              {llmLoading ? t("settings.health.checking") : t("settings.health.refresh")}
            </button>
          </div>
          <div className="text-[11px] space-y-1">
            <div className="flex justify-between"><span className="term-muted">provider</span><span className="tabular-nums">{llm?.provider || "—"}</span></div>
            <div className="flex justify-between"><span className="term-muted">model</span><span className="term-cyan tabular-nums truncate ml-2">{llm?.model || "—"}</span></div>
            <div className="flex justify-between"><span className="term-muted">api_key</span><span className="tabular-nums">{llm?.api_key_masked || "—"}</span></div>
            <div className="flex justify-between">
              <span className="term-muted">{t("settings.health.lastCall")}</span>
              <span style={{ color: probeStatusColor(llm?.last_call_status) }} className="tabular-nums">
                {llm?.last_call_status ?? t("settings.health.never")}
              </span>
            </div>
            {llm?.last_error ? <div className="term-red text-[10px] truncate">{llm.last_error}</div> : null}
          </div>
        </article>

        {/* Cookies */}
        <article className="term-panel px-5 py-4 border-r-0">
          <div className="flex items-center justify-between mb-2">
            <div className="text-[11px] uppercase term-panel-title">{t("settings.health.cookie")}</div>
            <span className="term-cyan text-[10px] tabular-nums">{cookieStateLabel}</span>
          </div>
          <div className="text-[11px] space-y-1">
            <div className="flex justify-between"><span className="term-muted">{t("cookie.path")}</span><span className="truncate ml-2 tabular-nums">{cookie?.cookie_path ?? "—"}</span></div>
            <div className="flex justify-between"><span className="term-muted">{t("cookie.count")}</span><span className="tabular-nums">{cookie?.cookie_count ?? 0}</span></div>
            <div className="flex justify-between"><span className="term-muted">{t("cookie.required")}</span>
              <span style={{ color: cookie?.has_required ? "var(--green)" : "var(--red)" }}>
                {cookie?.has_required ? "OK" : "MISSING"}
              </span>
            </div>
            <div className="flex justify-between"><span className="term-muted">{t("cookie.lastVerified")}</span><span className="tabular-nums">{formatUtc8DateTime(cookie?.last_verified_at) || "—"}</span></div>
            <div className="flex justify-between"><span className="term-muted">{t("cookie.lastExtracted")}</span><span className="tabular-nums">{formatUtc8DateTime(cookie?.last_extracted_at) || "—"}</span></div>
          </div>
          <div className="mt-3 flex flex-wrap gap-1.5">
            <button
              type="button"
              onClick={() => void handleCookieExtract()}
              disabled={cookieBusy !== null || !cookie?.extract_supported || (cookie?.extract_running ?? false)}
              className="term-btn px-2.5 py-1 text-[10px] inline-flex items-center gap-1 disabled:opacity-50"
              title={!cookie?.extract_supported ? t("cookie.action.unsupported") : undefined}
            >
              <RefreshCw className="h-3 w-3" />
              {cookieBusy === "extract" || cookie?.extract_running
                ? t("cookie.action.extracting")
                : t("cookie.action.extract")}
            </button>
            <button
              type="button"
              onClick={() => void handleCookieVerify()}
              disabled={cookieBusy !== null}
              className="term-btn px-2.5 py-1 text-[10px] inline-flex items-center gap-1 disabled:opacity-50"
            >
              <ShieldCheck className="h-3 w-3" />
              {cookieBusy === "verify" ? t("cookie.action.verifying") : t("cookie.action.verify")}
            </button>
          </div>
          {cookieMsg ? <div className="mt-2 term-amber text-[10px] truncate">{cookieMsg}</div> : null}
          {cookie?.extract_error ? <div className="term-red text-[10px] truncate mt-1">{cookie.extract_error}</div> : null}
        </article>
      </section>

      {/* Form sections */}
      <SettingsSection title={t("settings.section.scanner")}>
        <NumberField label={t("settings.field.scanInterval")} value={v("scan_interval_minutes") as number} onChange={(x) => setDraftField("scan_interval_minutes", x)} min={5} />
        <ListField label={t("settings.field.scanTopics")} value={listToString(v("scan_topics") as string[])} onChange={(s) => setDraftField("scan_topics", stringToList(s))} />
        <ListField label={t("settings.field.scanListIds")} value={listToString(v("scan_list_ids") as string[])} onChange={(s) => setDraftField("scan_list_ids", stringToList(s))} />
        <BoolField label={t("settings.field.scanTimeline")} value={v("scan_include_timeline") as boolean} onChange={(b) => setDraftField("scan_include_timeline", b)} />
        <NumberField label={t("settings.field.dataRetention")} value={v("data_retention_days") as number} onChange={(x) => setDraftField("data_retention_days", x)} min={1} />
      </SettingsSection>

      <SettingsSection title={t("settings.section.bark")}>
        <BoolField label={t("settings.field.barkEnabled")} value={v("bark_push_enabled") as boolean} onChange={(b) => setDraftField("bark_push_enabled", b)} />
        <TextField label={t("settings.field.barkKey")} value={(v("bark_key") as string) ?? ""} onChange={(s) => setDraftField("bark_key", s)} />
        <TextField label={t("settings.field.barkServer")} value={(v("bark_server") as string) ?? ""} onChange={(s) => setDraftField("bark_server", s)} />
        <NumberField label={t("settings.field.barkPassive")} value={v("bark_push_threshold_passive") as number} onChange={(x) => setDraftField("bark_push_threshold_passive", x)} step={0.1} />
        <NumberField label={t("settings.field.barkActive")} value={v("bark_push_threshold_active") as number} onChange={(x) => setDraftField("bark_push_threshold_active", x)} step={0.1} />
        <div className="flex items-center gap-2 pt-1">
          <button
            type="button"
            onClick={() => void handleBarkTest()}
            disabled={barkBusy}
            className="term-btn px-2.5 py-1 text-[10px] inline-flex items-center gap-1 disabled:opacity-50"
          >
            <Bell className="h-3 w-3" />
            {barkBusy ? t("settings.bark.testing") : t("settings.bark.test")}
          </button>
          {barkMsg ? <span className="term-amber text-[10px] truncate">{barkMsg}</span> : null}
        </div>
      </SettingsSection>

      <SettingsSection title={t("settings.section.lark")}>
        <TextField label={t("settings.field.larkUrl")} value={(v("lark_webhook_url") as string) ?? ""} onChange={(s) => setDraftField("lark_webhook_url", s)} />
        <TextField label={t("settings.field.larkSecret")} value={(v("lark_webhook_secret") as string) ?? ""} onChange={(s) => setDraftField("lark_webhook_secret", s)} />
        <div className="flex items-center gap-2 pt-1">
          <button
            type="button"
            onClick={() => void handleLarkPreview()}
            disabled={larkBusy === "preview"}
            className="term-btn px-2.5 py-1 text-[10px] inline-flex items-center gap-1 disabled:opacity-50"
          >
            <Megaphone className="h-3 w-3" />
            {larkBusy === "preview" ? t("settings.lark.previewing") : t("settings.lark.preview")}
          </button>
          <button
            type="button"
            onClick={() => void handleLarkSend()}
            disabled={larkBusy === "send"}
            className="term-btn px-2.5 py-1 text-[10px] inline-flex items-center gap-1 disabled:opacity-50"
          >
            <Send className="h-3 w-3" />
            {larkBusy === "send" ? t("settings.lark.sending") : t("settings.lark.sendNow")}
          </button>
          {larkMsg ? <span className="term-amber text-[10px] truncate">{larkMsg}</span> : null}
        </div>
        {larkPreview ? (
          <div className="mt-2 p-2 term-grid-bg text-[10px] max-h-[260px] overflow-y-auto">
            <div className="term-cyan mb-1">{larkPreview.title}</div>
            {larkPreview.lines.map((line, i) => (
              <div key={i} className="whitespace-pre-wrap">
                {line.text}
                {line.href ? (
                  <a href={line.href} className="term-amber ml-1" target="_blank" rel="noreferrer">↗</a>
                ) : null}
              </div>
            ))}
          </div>
        ) : null}
      </SettingsSection>

      <SettingsSection title={t("settings.section.llm")}>
        <TextField label={t("settings.field.llmProvider")} value={(v("llm_provider") as string) ?? ""} onChange={(s) => setDraftField("llm_provider", s)} />
        <TextField label={t("settings.field.llmModel")} value={(v("llm_model") as string) ?? ""} onChange={(s) => setDraftField("llm_model", s)} />
        <TextField label={t("settings.field.llmBaseUrl")} value={(v("llm_base_url") as string) ?? ""} onChange={(s) => setDraftField("llm_base_url", s)} />
        <TextField label={t("settings.field.llmApiKey")} value={(v("llm_api_key") as string) ?? ""} onChange={(s) => setDraftField("llm_api_key", s)} />
      </SettingsSection>

      <SettingsSection title={t("settings.section.delays")}>
        <NumberField label={t("settings.field.delayFollow")} value={v("delay_follow") as number} onChange={(x) => setDraftField("delay_follow", x)} step={1} />
        <NumberField label={t("settings.field.delayList")} value={v("delay_list") as number} onChange={(x) => setDraftField("delay_list", x)} step={1} />
        <NumberField label={t("settings.field.delayBrowse")} value={v("delay_browse") as number} onChange={(x) => setDraftField("delay_browse", x)} step={0.5} />
        <NumberField label={t("settings.field.delayDefault")} value={v("delay_default") as number} onChange={(x) => setDraftField("delay_default", x)} step={0.5} />
      </SettingsSection>

      <SettingsSection title={t("settings.section.proxy")}>
        <TextField label={t("settings.field.twitterProxyUrl")} value={(v("twitter_proxy_url") as string) ?? ""} onChange={(s) => setDraftField("twitter_proxy_url", s)} />
        <TextField label={t("settings.field.proxyUrl")} value={(v("proxy_url") as string) ?? ""} onChange={(s) => setDraftField("proxy_url", s)} />
      </SettingsSection>
    </div>
  );
}

function SettingsSection({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="col-span-12 lg:col-span-6 term-panel">
      <div className="px-5 py-3 border-b term-line text-[11px] uppercase term-panel-title">{title}</div>
      <div className="px-5 py-4 space-y-3">{children}</div>
    </section>
  );
}

function FieldRow({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1 text-[11px]">
      <span className="term-muted uppercase tracking-wider">{label}</span>
      {children}
    </label>
  );
}

function TextField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
}) {
  return (
    <FieldRow label={label}>
      <input
        type="text"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="term-input px-2 py-1 text-[12px] font-mono"
      />
    </FieldRow>
  );
}

function NumberField({
  label,
  value,
  onChange,
  min,
  step,
}: {
  label: string;
  value: number | undefined;
  onChange: (v: number) => void;
  min?: number;
  step?: number;
}) {
  return (
    <FieldRow label={label}>
      <input
        type="number"
        value={value ?? ""}
        min={min}
        step={step ?? 1}
        onChange={(e) => {
          const n = Number(e.target.value);
          if (Number.isFinite(n)) onChange(n);
        }}
        className="term-input px-2 py-1 text-[12px] tabular-nums"
      />
    </FieldRow>
  );
}

function BoolField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: boolean | undefined;
  onChange: (v: boolean) => void;
}) {
  return (
    <label className="flex items-center gap-2 text-[12px]">
      <input
        type="checkbox"
        checked={!!value}
        onChange={(e) => onChange(e.target.checked)}
      />
      <span>{label}</span>
    </label>
  );
}

function ListField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
}) {
  return (
    <FieldRow label={label}>
      <textarea
        value={value}
        onChange={(e) => onChange(e.target.value)}
        rows={2}
        className="term-input px-2 py-1 text-[12px] font-mono"
      />
    </FieldRow>
  );
}
