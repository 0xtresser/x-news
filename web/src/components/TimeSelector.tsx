import { useLocale } from "../i18n/LocaleProvider";
import type { TimeRange } from "../types";

interface TimeSelectorProps {
  value: TimeRange;
  onChange: (value: TimeRange) => void;
}

const OPTIONS: Array<{ label: string; value: TimeRange }> = [
  { label: "1H", value: "1h" },
  { label: "4H", value: "4h" },
  { label: "12H", value: "12h" },
  { label: "1D", value: "1d" },
  { label: "7D", value: "7d" },
  { label: "ALL", value: "all" },
];

export function TimeSelector({ value, onChange }: TimeSelectorProps) {
  const { t } = useLocale();
  return (
    <div className="inline-flex term-line border">
      <span className="px-3 py-1.5 text-[10px] term-muted uppercase border-r term-line self-center">
        {t("common.time")}
      </span>
      {OPTIONS.map((option) => {
        const isActive = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            onClick={() => onChange(option.value)}
            className={[
              "term-btn px-3 py-1.5 text-[11px] border-0 border-l term-line first:border-l-0",
              isActive ? "term-btn-active" : "",
            ].join(" ")}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}
