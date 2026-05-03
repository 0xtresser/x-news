import { createContext, useCallback, useContext, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { fetchSettings, updateSettings } from "../api/client";
import { messages, type Lang } from "./messages";

interface LocaleContextValue {
  lang: Lang;
  setLang: (next: Lang) => void;
  t: (key: string, vars?: Record<string, string | number>) => string;
}

const STORAGE_KEY = "x-news-locale";

const LocaleContext = createContext<LocaleContextValue | undefined>(undefined);

function readInitialLang(): Lang {
  if (typeof window === "undefined") return "zh";
  const stored = window.localStorage.getItem(STORAGE_KEY);
  return stored === "en" ? "en" : "zh";
}

function format(template: string, vars?: Record<string, string | number>): string {
  if (!vars) return template;
  return template.replace(/\{(\w+)\}/g, (match, name) =>
    Object.prototype.hasOwnProperty.call(vars, name) ? String(vars[name]) : match,
  );
}

export function LocaleProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(readInitialLang);

  useEffect(() => {
    let cancelled = false;
    fetchSettings()
      .then((s) => {
        if (cancelled) return;
        if (s.lang === "en" || s.lang === "zh") {
          setLangState(s.lang);
          window.localStorage.setItem(STORAGE_KEY, s.lang);
        }
      })
      .catch(() => {
        /* offline: keep local default */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const setLang = useCallback((next: Lang) => {
    setLangState(next);
    if (typeof window !== "undefined") {
      window.localStorage.setItem(STORAGE_KEY, next);
    }
    void updateSettings({ lang: next }).catch(() => {
      /* fire-and-forget; UI already updated */
    });
  }, []);

  const t = useCallback(
    (key: string, vars?: Record<string, string | number>) => {
      const template = messages[lang][key];
      if (template === undefined) return key;
      return format(template, vars);
    },
    [lang],
  );

  return (
    <LocaleContext.Provider value={{ lang, setLang, t }}>{children}</LocaleContext.Provider>
  );
}

export function useLocale(): LocaleContextValue {
  const ctx = useContext(LocaleContext);
  if (ctx === undefined) {
    throw new Error("useLocale must be used inside <LocaleProvider>");
  }
  return ctx;
}
