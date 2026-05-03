import {
  BellRing,
  Globe,
  Hash,
  LayoutDashboard,
  ListTree,
  Moon,
  PenTool,
  RadioTower,
  Settings,
  Sun,
  UserPlus,
  Users,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { fetchHealthProbes, triggerScan } from "../api/client";
import { useLocale } from "../i18n/LocaleProvider";
import type { ServiceProbeInfo } from "../types";

function pad2(n: number): string {
  return n.toString().padStart(2, "0");
}

function formatClock(date: Date): string {
  return `${pad2(date.getHours())}:${pad2(date.getMinutes())}:${pad2(date.getSeconds())}`;
}

function shouldIgnoreShortcut(event: KeyboardEvent): boolean {
  const target = event.target;
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName.toLowerCase();
  return (
    tag === "input" ||
    tag === "textarea" ||
    tag === "select" ||
    target.isContentEditable
  );
}

export function Layout() {
  const { lang, setLang, t } = useLocale();
  const navigate = useNavigate();
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [now, setNow] = useState(() => new Date());
  const [shortcutMessage, setShortcutMessage] = useState<string | null>(null);
  const [showShortcutHelp, setShowShortcutHelp] = useState(false);

  const navigation = useMemo(
    () => [
      { to: "/", labelKey: "nav.dashboard", icon: LayoutDashboard, fn: "F1" },
      { to: "/events", labelKey: "nav.events", icon: BellRing, fn: "F2" },
      { to: "/tweets", labelKey: "nav.tweets", icon: RadioTower, fn: "F3" },
      { to: "/kols", labelKey: "nav.kols", icon: Users, fn: "F4" },
      { to: "/drafts", labelKey: "nav.drafts", icon: PenTool, fn: "F5" },
      { to: "/topics", labelKey: "nav.topics", icon: Hash, fn: "F6" },
      { to: "/lists", labelKey: "nav.lists", icon: ListTree, fn: "F7" },
      { to: "/batch", labelKey: "nav.batch", icon: UserPlus, fn: "F8" },
      { to: "/settings", labelKey: "nav.settings", icon: Settings, fn: "F9" },
    ],
    [],
  );

  const [probes, setProbes] = useState<ServiceProbeInfo[]>([]);

  useEffect(() => {
    let cancelled = false;
    const load = () => {
      fetchHealthProbes()
        .then((res) => {
          if (!cancelled) setProbes(res.items);
        })
        .catch(() => {
          /* keep last good state */
        });
    };
    load();
    const id = window.setInterval(load, 30_000);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, []);

  const routeByFn = useMemo(
    () => new Map(navigation.map((item) => [item.fn.toLowerCase(), item.to])),
    [navigation],
  );

  const flashShortcutMessage = useCallback((message: string) => {
    setShortcutMessage(message);
    window.setTimeout(() => setShortcutMessage(null), 2500);
  }, []);

  const cycleLang = useCallback(() => {
    setLang(lang === "zh" ? "en" : "zh");
  }, [lang, setLang]);

  const toggleTheme = useCallback(() => {
    setTheme((c) => (c === "dark" ? "light" : "dark"));
  }, []);

  useEffect(() => {
    const stored = window.localStorage.getItem("x-news-theme");
    if (stored === "dark" || stored === "light") {
      setTheme(stored);
      return;
    }
    const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
    setTheme(prefersDark ? "dark" : "light");
  }, []);

  useEffect(() => {
    window.localStorage.setItem("x-news-theme", theme);
  }, [theme]);

  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const key = event.key.toLowerCase();

      if ((event.metaKey || event.ctrlKey) && key === "l") {
        event.preventDefault();
        toggleTheme();
        flashShortcutMessage(t("shortcut.theme"));
        return;
      }

      if (shouldIgnoreShortcut(event)) return;

      const route = routeByFn.get(key);
      if (route) {
        event.preventDefault();
        navigate(route);
        return;
      }

      if (key === "/") {
        event.preventDefault();
        const filter = document.querySelector<HTMLElement>(
          "main input:not([type='hidden']):not(:disabled), main select:not(:disabled), main button[data-filter-trigger]:not(:disabled)",
        );
        if (filter) {
          filter.focus();
          flashShortcutMessage(t("shortcut.filter"));
        } else {
          flashShortcutMessage(t("shortcut.noFilter"));
        }
        return;
      }

      if (key === "r") {
        event.preventDefault();
        window.location.reload();
        return;
      }

      if (key === "s") {
        event.preventDefault();
        flashShortcutMessage(t("shortcut.scanStarting"));
        void triggerScan()
          .then((result) => {
            flashShortcutMessage(t(`dashboard.scan.${result.status}`));
          })
          .catch(() => {
            flashShortcutMessage(t("dashboard.scan.error"));
          });
        return;
      }

      if (key === "?") {
        event.preventDefault();
        setShowShortcutHelp((current) => !current);
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [flashShortcutMessage, navigate, routeByFn, t, toggleTheme]);

  const tickerItems = useMemo(
    () => [
      { k: "TWEETS", v: "128,492", trend: "▲ +287" },
      { k: "EVT_ACTIVE", v: "37", trend: "▲ +5" },
      { k: "KOL", v: "412", trend: "" },
      { k: "AI_ANALYSIS", v: "9,824", trend: "▲ +124" },
      { k: "HOT_TOPIC", v: "#AI", trend: " 9.42" },
      { k: "SCAN_NEXT", v: "04:42:00", trend: "" },
      { k: "RATE_LIMIT", v: "OK", trend: "" },
      { k: "DRAFT_QUEUE", v: "8", trend: "" },
    ],
    [],
  );

  const langToggleLabel = lang === "zh" ? "ZH→EN" : "EN→ZH";
  const langPill = lang === "zh" ? "ZH" : "EN";

  return (
    <div data-theme={theme} className="term-shell min-h-screen">
      <div className="term-crt" />

      {/* Top OS bar */}
      <div className="term-panel border-l-0 border-r-0 border-t-0 text-[11px]">
        <div className="flex items-center justify-between px-4 py-1.5">
          <div className="flex items-center gap-4 flex-wrap">
            <span className="term-accent font-semibold">X-NEWS//TERMINAL</span>
            <span className="term-muted">v3.2.1</span>
            <span className="term-green">{t("osbar.live")}</span>
            <span className="term-muted hidden md:inline">conn=wss://api.x-news.local</span>
          </div>
          <div className="flex items-center gap-4 term-muted">
            <span className="hidden sm:inline">cpu 14% mem 412MB</span>
            <span className="term-amber">
              UTC+8 {formatClock(now)}
              <span className="term-blink">_</span>
            </span>
          </div>
        </div>
        <div className="overflow-hidden term-panel-strong border-l-0 border-r-0 border-b-0">
          <div className="term-marquee whitespace-nowrap py-1.5 text-[11px]">
            {[...tickerItems, ...tickerItems].map((item, i) => (
              <span key={i} className="px-5">
                <span className="term-muted">{item.k}</span>
                <span className="px-1 term-fg">{item.v}</span>
                {item.trend ? <span className="term-green">{item.trend}</span> : null}
              </span>
            ))}
          </div>
        </div>
      </div>

      <div className="flex">
        {/* Left rail */}
        <aside className="hidden xl:block w-56 shrink-0 term-panel border-l-0 border-t-0 border-b-0 min-h-[calc(100vh-56px)]">
          <div className="px-4 py-4 border-b term-line">
            <div className="flex items-center gap-2.5">
              <div className="h-8 w-8 term-bg-accent flex items-center justify-center font-bold">X</div>
              <div>
                <div className="font-semibold text-sm">X-News</div>
                <div className="text-[10px] term-muted">{t("layout.monitor")}</div>
              </div>
            </div>
          </div>

          <div className="py-2">
            <div className="px-4 py-1.5 text-[10px] term-muted uppercase">// {t("layout.modules")}</div>
            {navigation.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/"}
                className={({ isActive }) =>
                  [
                    "flex items-center justify-between px-4 py-2 text-[12px] border-l-2 transition",
                    isActive
                      ? "term-accent term-bg-2"
                      : "term-muted hover:term-fg term-bg-hover",
                  ].join(" ")
                }
                style={({ isActive }) => ({
                  borderLeftColor: isActive ? "var(--accent)" : "transparent",
                })}
              >
                {({ isActive }) => (
                  <>
                    <span className="flex items-center gap-2">
                      <span className="w-3 inline-block">{isActive ? "▸" : " "}</span>
                      <span>{t(item.labelKey)}</span>
                    </span>
                    <span className="term-keycap">{item.fn}</span>
                  </>
                )}
              </NavLink>
            ))}
          </div>

          <div className="px-4 py-3 border-t term-line">
            <div className="text-[10px] term-muted uppercase mb-2">// {t("layout.display")}</div>
            <button
              type="button"
              onClick={toggleTheme}
              className="term-btn w-full inline-flex items-center justify-between px-3 py-2 text-[11px]"
            >
              <span className="inline-flex items-center gap-2">
                {theme === "dark" ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
                {theme === "dark" ? t("display.light") : t("display.dark")}
              </span>
              <span className="term-keycap">⌘L</span>
            </button>
            <button
              type="button"
              onClick={cycleLang}
              className="term-btn w-full inline-flex items-center justify-between px-3 py-2 text-[11px] mt-1.5"
            >
              <span className="inline-flex items-center gap-2">
                <Globe className="h-3.5 w-3.5" />
                {t("display.lang")} · {langToggleLabel}
              </span>
              <span className="term-keycap">{langPill}</span>
            </button>
          </div>

          <div className="px-4 py-3 border-t term-line">
            <div className="text-[10px] term-muted uppercase mb-2">// {t("layout.scanner")}</div>
            <div className="text-[11px] space-y-1">
              <div className="flex justify-between">
                <span className="term-muted">{t("scanner.state")}</span>
                <span className="term-green">{t("scanner.running")}</span>
              </div>
              <div className="flex justify-between">
                <span className="term-muted">{t("scanner.next")}</span>
                <span className="term-amber">04:42:00</span>
              </div>
            </div>
          </div>

          <div className="px-4 py-3 border-t term-line">
            <div className="text-[10px] term-muted uppercase mb-2">// {t("layout.keys")}</div>
            <div className="space-y-1 text-[11px] term-muted">
              <div><span className="term-keycap">/</span>  {t("keys.filter")}</div>
              <div><span className="term-keycap">r</span>  {t("keys.refresh")}</div>
              <div><span className="term-keycap">s</span>  {t("keys.scan")}</div>
              <div><span className="term-keycap">?</span>  {t("keys.help")}</div>
            </div>
          </div>
        </aside>

        {/* Main column */}
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="xl:hidden term-panel border-l-0 border-r-0 border-t-0 sticky top-0 z-20 px-4 py-3">
            <div className="flex items-center justify-between gap-3 mb-3">
              <div className="flex items-center gap-2">
                <div className="h-7 w-7 term-bg-accent flex items-center justify-center font-bold text-sm">X</div>
                <div className="font-semibold text-sm">X-News</div>
              </div>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={cycleLang}
                  className="term-btn px-2.5 py-1.5 text-[11px] inline-flex items-center gap-1.5"
                >
                  <Globe className="h-3.5 w-3.5" />
                  {langPill}
                </button>
                <button
                  type="button"
                  onClick={toggleTheme}
                  className="term-btn px-2.5 py-1.5 text-[11px] inline-flex items-center gap-1.5"
                >
                  {theme === "dark" ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
                  {theme === "dark" ? "LIGHT" : "DARK"}
                </button>
              </div>
            </div>
            <div className="flex items-center gap-1 overflow-x-auto pb-1">
              {navigation.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === "/"}
                  className={({ isActive }) =>
                    [
                      "term-btn shrink-0 px-3 py-1.5 text-[11px] whitespace-nowrap",
                      isActive ? "term-btn-active" : "",
                    ].join(" ")
                  }
                >
                  {t(item.labelKey)}
                </NavLink>
              ))}
            </div>
          </header>

          <main className="flex-1 min-w-0">
            <Outlet />
          </main>

          {shortcutMessage ? (
            <div className="fixed bottom-12 right-4 z-50 term-panel px-3 py-2 text-[11px] term-amber shadow-lg">
              {shortcutMessage}
            </div>
          ) : null}

          {showShortcutHelp ? (
            <div className="fixed bottom-24 right-4 z-50 w-[260px] term-panel p-4 text-[11px] shadow-lg">
              <div className="term-accent font-semibold mb-2">
                {t("shortcut.helpTitle")}
              </div>
              <div className="space-y-1 term-muted">
                <div><span className="term-keycap">F1-F5</span> {t("shortcut.helpNav")}</div>
                <div><span className="term-keycap">/</span> {t("shortcut.helpFilter")}</div>
                <div><span className="term-keycap">r</span> {t("shortcut.helpRefresh")}</div>
                <div><span className="term-keycap">s</span> {t("shortcut.helpScan")}</div>
                <div><span className="term-keycap">⌘L</span> {t("shortcut.helpTheme")}</div>
                <div><span className="term-keycap">?</span> {t("shortcut.helpClose")}</div>
              </div>
            </div>
          ) : null}

          <footer className="border-t term-line px-4 lg:px-6 py-2 text-[10px] term-muted flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-3 flex-wrap">
              {(probes.length === 0
                ? ["twikit", "openai", "bark", "lark"].map((s) => ({
                    service: s,
                    status: "unknown",
                    latency_ms: null,
                    error: null,
                    checked_at: null,
                  }))
                : probes
              ).map((probe) => {
                const color =
                  probe.status === "ok"
                    ? "var(--green)"
                    : probe.status === "degraded"
                      ? "var(--amber)"
                      : probe.status === "down"
                        ? "var(--red)"
                        : "var(--muted)";
                const labelKey = `footer.probe.${probe.status}`;
                const tip = probe.error
                  ? `${probe.service}: ${probe.error}`
                  : probe.latency_ms != null
                    ? `${probe.service}: ${probe.status} (${probe.latency_ms} ms)`
                    : `${probe.service}: ${probe.status}`;
                return (
                  <span key={probe.service} title={tip}>
                    <span className="term-led" style={{ color }} />
                    {"  "}
                    {probe.service} · {t(labelKey) === labelKey ? probe.status.toUpperCase() : t(labelKey)}
                  </span>
                );
              })}
            </div>
            <div className="flex items-center gap-3">
              <span>{t("footer.build")}</span>
              <span className="term-accent">
                x-news@console:~$<span className="term-blink">_</span>
              </span>
            </div>
          </footer>
        </div>
      </div>
    </div>
  );
}
