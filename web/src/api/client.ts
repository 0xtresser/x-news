import type {
  BatchJobInfo,
  BatchOp,
  CookieActionResponse,
  CookieStatus,
  DashboardStats,
  DraftPublishResponse,
  EventDetailResponse,
  EventInfo,
  HealthProbesResponse,
  KolInfo,
  LarkPreviewResponse,
  ListResponse,
  LlmStatus,
  ProxyStatus,
  RuntimeSettings,
  RuntimeSettingsPayload,
  ScanRunFullInfo,
  SimpleStatusResponse,
  TopicInfo,
  TopicMatchesResponse,
  TrendingKolInfo,
  TweetDraftInfo,
  TweetRepliesResponse,
  TweetWithAnalysis,
  TimeRange,
  TwitterListsResponse,
} from "../types";

interface BaseListParams {
  time?: TimeRange;
  limit?: number;
  offset?: number;
}

export interface EventQueryParams extends BaseListParams {
  min_hotness?: number;
  min_invest?: number;
  domain?: string;
  active_only?: boolean;
  pushed_only?: boolean;
  topic?: number;
}

export interface TweetQueryParams extends BaseListParams {
  min_importance?: number;
  min_info_value?: number;
  min_invest_value?: number;
  category?: string;
  source?: string;
  topic?: number;
}

export interface KolQueryParams extends BaseListParams {
  min_score?: number;
  recommendation?: string;
  topic?: number;
}

export interface TrendingKolQueryParams extends BaseListParams {
  period?: "all" | "30d" | "7d";
}

const API_BASE = "/api";

function buildQuery(params: Record<string, string | number | boolean | undefined>): string {
  const searchParams = new URLSearchParams();

  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === "") {
      return;
    }

    if (key === "time" && value === "all") {
      return;
    }

    searchParams.set(key, String(value));
  });

  const query = searchParams.toString();
  return query ? `?${query}` : "";
}

async function request<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`);

  if (!response.ok) {
    throw new Error(`Request failed: ${response.status} ${response.statusText}`);
  }

  // The FastAPI app falls back to SPA index.html when no route matches, which
  // happens whenever the running backend is older than the deployed frontend.
  // Detect that case explicitly so the user sees a useful message instead of
  // a generic "Unexpected token '<'" JSON.parse error.
  const contentType = response.headers.get("content-type") || "";
  if (!contentType.includes("application/json")) {
    throw new Error(
      `${path}: backend returned ${contentType || "non-JSON"} — restart the backend to pick up new routes`,
    );
  }

  return (await response.json()) as T;
}

export function fetchStats(): Promise<DashboardStats> {
  return request<DashboardStats>("/stats");
}

export function fetchEvents(params: EventQueryParams = {}): Promise<ListResponse<EventInfo>> {
  return request<ListResponse<EventInfo>>(
    `/events${buildQuery({
      time: params.time,
      min_hotness: params.min_hotness,
      min_invest: params.min_invest,
      domain: params.domain,
      active_only: params.active_only ?? true,
      pushed_only: params.pushed_only,
      topic: params.topic,
      limit: params.limit ?? 50,
      offset: params.offset ?? 0,
    })}`,
  );
}

export function fetchTweets(
  params: TweetQueryParams = {},
): Promise<ListResponse<TweetWithAnalysis>> {
  return request<ListResponse<TweetWithAnalysis>>(
    `/tweets${buildQuery({
      time: params.time,
      min_importance: params.min_importance,
      min_info_value: params.min_info_value,
      min_invest_value: params.min_invest_value,
      category: params.category,
      source: params.source,
      topic: params.topic,
      limit: params.limit ?? 50,
      offset: params.offset ?? 0,
    })}`,
  );
}

export function fetchKols(params: KolQueryParams = {}): Promise<ListResponse<KolInfo>> {
  return request<ListResponse<KolInfo>>(
    `/kols${buildQuery({
      time: params.time,
      min_score: params.min_score,
      recommendation: params.recommendation,
      topic: params.topic,
      limit: params.limit ?? 50,
      offset: params.offset ?? 0,
    })}`,
  );
}

export function fetchTrendingKols(
  params: TrendingKolQueryParams = {},
): Promise<ListResponse<TrendingKolInfo>> {
  return request<ListResponse<TrendingKolInfo>>(
    `/kols/trending${buildQuery({
      period: params.period ?? "30d",
      limit: params.limit ?? 100,
      offset: params.offset ?? 0,
    })}`,
  );
}

export interface DraftQueryParams extends BaseListParams {
  topic?: number;
}

export function fetchDrafts(params: DraftQueryParams = {}): Promise<ListResponse<TweetDraftInfo>> {
  return request<ListResponse<TweetDraftInfo>>(
    `/drafts${buildQuery({
      time: params.time,
      topic: params.topic,
      limit: params.limit ?? 50,
      offset: params.offset ?? 0,
    })}`,
  );
}

export function fetchTweetReplies(tweetId: string): Promise<TweetRepliesResponse> {
  return request<TweetRepliesResponse>(`/tweets/${tweetId}/replies`);
}

export function fetchEventDetail(eventId: number): Promise<EventDetailResponse> {
  return request<EventDetailResponse>(`/events/${eventId}/detail`);
}

export function fetchTopics(): Promise<{ items: TopicInfo[] }> {
  return request<{ items: TopicInfo[] }>("/topics");
}

export function createTopic(name: string, keywords: string[]): Promise<TopicInfo> {
  return fetch(`${API_BASE}/topics`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, keywords }),
  }).then((res) => {
    if (!res.ok) throw new Error(`Failed to create topic: ${res.status}`);
    return res.json() as Promise<TopicInfo>;
  });
}

export function deleteTopic(id: number): Promise<void> {
  return fetch(`${API_BASE}/topics/${id}`, { method: "DELETE" }).then((res) => {
    if (!res.ok) throw new Error(`Failed to delete topic: ${res.status}`);
  });
}

export interface AppSettings {
  lang: "zh" | "en";
}

export function fetchSettings(): Promise<AppSettings> {
  return request<AppSettings>("/settings");
}

export function updateSettings(payload: AppSettings): Promise<AppSettings> {
  return fetch(`${API_BASE}/settings`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }).then((res) => {
    if (!res.ok) throw new Error(`Failed to update settings: ${res.status}`);
    return res.json() as Promise<AppSettings>;
  });
}

export interface ScanRunsResponse {
  items: ScanRunFullInfo[];
}

export function fetchScanRuns(limit: number = 20): Promise<ScanRunsResponse> {
  return request<ScanRunsResponse>(`/scan-runs?limit=${limit}`);
}

export function fetchTweetsByScanRun(
  runId: number,
  limit: number = 200,
): Promise<ListResponse<TweetWithAnalysis>> {
  return request<ListResponse<TweetWithAnalysis>>(
    `/scan-runs/${runId}/tweets?limit=${limit}`,
  );
}

export type ScanTriggerStatus =
  | "scheduled"
  | "already_running"
  | "no_client"
  | "scheduler_off"
  | "error";

export interface ScanTriggerResult {
  status: ScanTriggerStatus;
  job_id?: string | null;
  detail?: string;
}

export function fetchRuntimeSettings(): Promise<RuntimeSettings> {
  return request<RuntimeSettings>("/settings/runtime");
}

export async function updateRuntimeSettings(
  payload: RuntimeSettingsPayload,
): Promise<RuntimeSettings> {
  const res = await fetch(`${API_BASE}/settings/runtime`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    let detail = `${res.status}`;
    try {
      const body = await res.json();
      if (body.detail) detail = body.detail;
    } catch {
      /* ignore */
    }
    throw new Error(`Failed to update runtime settings: ${detail}`);
  }
  return (await res.json()) as RuntimeSettings;
}

export function fetchProxyStatus(): Promise<ProxyStatus> {
  return request<ProxyStatus>("/health/proxy");
}

export function fetchLlmStatus(): Promise<LlmStatus> {
  return request<LlmStatus>("/health/llm");
}

export function fetchHealthProbes(): Promise<HealthProbesResponse> {
  return request<HealthProbesResponse>("/health/probes");
}

export function fetchCookieStatus(): Promise<CookieStatus> {
  return request<CookieStatus>("/cookies/status");
}

async function postCookieAction(path: string): Promise<CookieActionResponse> {
  const res = await fetch(`${API_BASE}${path}`, { method: "POST" });
  let body: CookieActionResponse;
  try {
    body = (await res.json()) as CookieActionResponse;
  } catch {
    body = { status: res.ok ? "ok" : "error", detail: `HTTP ${res.status}`, cookie: null };
  }
  if (!res.ok && body.status !== "error") {
    return { ...body, status: "error" };
  }
  return body;
}

export function extractCookies(): Promise<CookieActionResponse> {
  return postCookieAction("/cookies/extract");
}

export function verifyCookies(): Promise<CookieActionResponse> {
  return postCookieAction("/cookies/verify");
}

export async function triggerScan(target?: string): Promise<ScanTriggerResult> {
  const qs = target ? `?target=${encodeURIComponent(target)}` : "";
  const res = await fetch(`${API_BASE}/scan-runs/trigger${qs}`, { method: "POST" });
  let body: { status?: string; job_id?: string | null; detail?: string } = {};
  try {
    body = await res.json();
  } catch {
    /* empty body or non-JSON */
  }

  if (res.ok) {
    return {
      status: (body.status as ScanTriggerStatus) ?? "scheduled",
      job_id: body.job_id,
    };
  }
  if (res.status === 409) return { status: "already_running", detail: body.detail };
  if (res.status === 503) {
    const detail = (body.detail ?? "").toLowerCase();
    if (detail.includes("client")) return { status: "no_client", detail: body.detail };
    return { status: "scheduler_off", detail: body.detail };
  }
  return { status: "error", detail: body.detail ?? `HTTP ${res.status}` };
}

// ---- Bucket C ----

export async function updateTopic(
  id: number,
  payload: { name?: string; keywords?: string[] },
): Promise<TopicInfo> {
  const res = await fetch(`${API_BASE}/topics/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(`Failed to update topic: ${res.status}`);
  return (await res.json()) as TopicInfo;
}

export function fetchTopicMatches(id: number, hours = 48, limit = 20): Promise<TopicMatchesResponse> {
  return request<TopicMatchesResponse>(
    `/topics/${id}/matches?hours=${hours}&limit=${limit}`,
  );
}

export function fetchTwitterLists(): Promise<TwitterListsResponse> {
  return request<TwitterListsResponse>("/twitter-lists");
}

export async function setListInScan(id: string, include: boolean): Promise<TwitterListsResponse> {
  const res = await fetch(`${API_BASE}/twitter-lists/${id}/scan`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ include }),
  });
  if (!res.ok) throw new Error(`Failed to toggle list scan: ${res.status}`);
  return (await res.json()) as TwitterListsResponse;
}

export async function editDraft(
  id: number,
  payload: { content: string; title?: string },
): Promise<TweetDraftInfo> {
  const res = await fetch(`${API_BASE}/drafts/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    let detail = `${res.status}`;
    try {
      const body = await res.json();
      if (body.detail) detail = body.detail;
    } catch {/* */}
    throw new Error(`Failed to edit draft: ${detail}`);
  }
  return (await res.json()) as TweetDraftInfo;
}

export async function publishDraft(id: number): Promise<DraftPublishResponse> {
  const res = await fetch(`${API_BASE}/drafts/${id}/publish`, { method: "POST" });
  let body: DraftPublishResponse | { detail?: string } = {};
  try {
    body = await res.json();
  } catch {/* */}
  if (!res.ok) {
    const detail = (body as { detail?: string }).detail ?? `HTTP ${res.status}`;
    throw new Error(`Publish failed: ${detail}`);
  }
  return body as DraftPublishResponse;
}

export async function barkTest(): Promise<SimpleStatusResponse> {
  const res = await fetch(`${API_BASE}/bark/test`, { method: "POST" });
  try {
    return (await res.json()) as SimpleStatusResponse;
  } catch {
    return { ok: res.ok, detail: `HTTP ${res.status}` };
  }
}

export function fetchLarkPreview(): Promise<LarkPreviewResponse> {
  return request<LarkPreviewResponse>("/lark/preview");
}

export async function larkSend(): Promise<SimpleStatusResponse> {
  const res = await fetch(`${API_BASE}/lark/send`, { method: "POST" });
  try {
    return (await res.json()) as SimpleStatusResponse;
  } catch {
    return { ok: res.ok, detail: `HTTP ${res.status}` };
  }
}

export async function startBatchJob(
  op: BatchOp,
  handles: string[],
  list_id?: string,
): Promise<BatchJobInfo> {
  const res = await fetch(`${API_BASE}/batch/jobs`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ op, handles, list_id }),
  });
  if (!res.ok) {
    let detail = `${res.status}`;
    try {
      const body = await res.json();
      if (body.detail) detail = body.detail;
    } catch {/* */}
    throw new Error(`Failed to start job: ${detail}`);
  }
  return (await res.json()) as BatchJobInfo;
}

export function fetchBatchJob(id: string): Promise<BatchJobInfo> {
  return request<BatchJobInfo>(`/batch/jobs/${id}`);
}

export function listBatchJobs(): Promise<BatchJobInfo[]> {
  return request<BatchJobInfo[]>("/batch/jobs");
}
