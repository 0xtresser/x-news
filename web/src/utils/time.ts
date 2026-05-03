const UTC8_TIME_ZONE = "Asia/Shanghai";

function parseApiDate(value: string | null | undefined): Date | null {
  if (!value) {
    return null;
  }

  const hasTimezone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(value);
  const normalized = hasTimezone ? value : `${value}Z`;
  const date = new Date(normalized);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function getApiTimestamp(value: string | null | undefined): number {
  return parseApiDate(value)?.getTime() ?? 0;
}

export function formatUtc8DateTime(value: string | null | undefined): string {
  const date = parseApiDate(value);
  if (!date) return "--";

  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: UTC8_TIME_ZONE,
  }).format(date);
}

export function formatUtc8Time(value: string | null | undefined): string {
  const date = parseApiDate(value);
  if (!date) return "--:--";

  return new Intl.DateTimeFormat("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: UTC8_TIME_ZONE,
  }).format(date);
}

export function formatUtc8DateGroup(value: string | null | undefined): string {
  const date = parseApiDate(value);
  if (!date) return "未知日期";

  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    timeZone: UTC8_TIME_ZONE,
  })
    .format(date)
    .replace(/\//g, "-");
}

export function formatUtc8Relative(value: string | null | undefined): string {
  const timestamp = getApiTimestamp(value);
  if (!timestamp) return "--";

  const diff = Date.now() - timestamp;
  const minutes = Math.floor(diff / 60000);
  if (minutes < 1) return "刚刚";
  if (minutes < 60) return `${minutes} 分钟前`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} 小时前`;
  const days = Math.floor(hours / 24);
  return `${days} 天前`;
}
