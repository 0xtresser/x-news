import { ChevronLeft, ChevronRight } from "lucide-react";
import { useLocale } from "../i18n/LocaleProvider";

export default function Pagination({
  total,
  limit,
  offset,
  onChange,
}: {
  total: number;
  limit: number;
  offset: number;
  onChange: (offset: number) => void;
}) {
  const { t } = useLocale();
  const pages = Math.ceil(total / limit);
  const current = Math.floor(offset / limit) + 1;
  if (pages <= 1) return null;

  return (
    <div className="flex items-center justify-between mt-4 text-[11px] term-muted">
      <span>
        // {t("common.total")} {total} · page {current}/{pages}
      </span>
      <div className="flex">
        <button
          type="button"
          disabled={current <= 1}
          onClick={() => onChange(Math.max(0, offset - limit))}
          className="term-btn px-2.5 py-1.5 disabled:opacity-30"
        >
          <ChevronLeft className="h-3.5 w-3.5" />
        </button>
        <button
          type="button"
          disabled={current >= pages}
          onClick={() => onChange(offset + limit)}
          className="term-btn px-2.5 py-1.5 disabled:opacity-30 border-l-0"
        >
          <ChevronRight className="h-3.5 w-3.5" />
        </button>
      </div>
    </div>
  );
}
