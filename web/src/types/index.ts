export interface ListResponse<T> {
  total: number;
  limit: number;
  offset: number;
  items: T[];
}

export interface TweetInfo {
  id: string;
  author: string;
  author_name: string | null;
  text: string;
  text_zh: string;
  created_at: string | null;
  likes: number;
  retweets: number;
  replies: number;
  views: number;
  quote_count: number;
  bookmark_count: number;
  url: string | null;
  source: string;
  is_retweet: boolean;
  is_quote: boolean;
}

export interface AnalysisInfo {
  category: string | null;
  importance: number;
  info_value: number;
  invest_value: number;
  summary: string | null;
  summary_en: string | null;
  reasoning: string | null;
  reasoning_en: string | null;
  analyzed_at: string | null;
}

export interface TweetWithAnalysis {
  tweet: TweetInfo;
  analysis: AnalysisInfo;
}

export interface EventInfo {
  id: number;
  event_name: string;
  event_name_en: string | null;
  domain: string | null;
  base_hotness: number;
  effective_hotness: number;
  invest_relevance: number;
  summary: string | null;
  summary_en: string | null;
  action_hint: string | null;
  action_hint_en: string | null;
  first_seen_at: string | null;
  last_updated_at: string | null;
  tweet_count: number;
  kol_authors: string[];
  total_likes: number;
  total_retweets: number;
  tweet_urls: string[];
  pushed_to_bark: boolean;
  bark_push_level: number | null;
  bark_pushed_at: string | null;
  bark_score_at_push: number | null;
}

export interface KolInfo {
  id: number;
  screen_name: string;
  overall_score: number;
  consistency_score: number;
  depth_score: number;
  signal_noise_ratio: string | null;
  primary_topics: string[];
  recommendation: string | null;
  reasoning: string | null;
  reasoning_en: string | null;
  tweet_count_analyzed: number;
  evaluated_at: string | null;
  event_name: string | null;
}

export interface TrendingKolInfo {
  id: number;
  screen_name: string;
  author_name: string | null;
  trending_count: number;
  scan_count: number;
  tweet_count: number;
  max_views: number;
  last_seen_at: string | null;
}

export interface ScanInfo {
  started_at: string | null;
  status: string | null;
  scan_type: string | null;
}

export interface DashboardStats {
  tweets: {
    total: number;
    last_1h: number;
    last_24h: number;
  };
  events: {
    active: number;
    total: number;
  };
  kols: {
    total: number;
  };
  analyses: {
    total: number;
  };
  latest_scan: ScanInfo | null;
  next_scan_at: string | null;
}

export interface TweetDraftInfo {
  id: number;
  event_id: number | null;
  event_name: string;
  title: string;
  title_en: string | null;
  content: string;
  content_en: string | null;
  source_summary: string | null;
  source_summary_en: string | null;
  source_tweets: string[];
  generated_at: string | null;
  llm_model: string | null;
  edited_at?: string | null;
  published_at?: string | null;
  published_tweet_id?: string | null;
  published_url?: string | null;
}

export interface TopicInfo {
  id: number;
  name: string;
  keywords: string[];
  created_at: string | null;
}

export interface ReplyInfo {
  id: string;
  author: string;
  author_name: string | null;
  text: string;
  text_zh: string;
  likes: number;
  retweets: number;
  created_at: string | null;
}

export interface TweetRepliesResponse {
  tweet_id: string;
  replies: ReplyInfo[];
}

export interface TweetDetailForEvent {
  tweet: TweetInfo;
  replies: ReplyInfo[];
}

export interface EventDetailResponse {
  event: EventInfo;
  tweets: TweetDetailForEvent[];
}

export type TimeRange = "1h" | "4h" | "12h" | "1d" | "7d" | "all";

export interface ScanRunSubInfo {
  id: number;
  scan_type: string;
  source_detail: string | null;
  started_at: string | null;
  completed_at: string | null;
  status: string | null;
  tweets_found: number;
  error_message: string | null;
  metadata: {
    trends?: Array<{
      rank?: number;
      name?: string;
      tweets_count?: string | number;
      domain?: string;
      grouped_trends?: unknown[];
    }>;
  } | null;
}

export interface ScanRunFullInfo {
  id: number;
  started_at: string | null;
  completed_at: string | null;
  status: string | null;
  tweets_found: number;
  events_identified: number;
  error_message: string | null;
  sub_runs: ScanRunSubInfo[];
}

// ---- Runtime settings / health / cookies ----

export interface RuntimeSettings {
  scan_interval_minutes: number;
  scan_topics: string[];
  scan_list_ids: string[];
  scan_include_timeline: boolean;
  data_retention_days: number;
  bark_push_enabled: boolean;
  bark_key: string;
  bark_server: string;
  bark_push_threshold_passive: number;
  bark_push_threshold_active: number;
  lark_webhook_url: string;
  lark_webhook_secret: string;
  llm_provider: string;
  llm_model: string;
  llm_base_url: string;
  llm_api_key: string;
  delay_follow: number;
  delay_list: number;
  delay_browse: number;
  delay_default: number;
  proxy_url: string;
  twitter_proxy_url: string;
  restart_required: boolean;
}

export type RuntimeSettingsPayload = Partial<RuntimeSettings>;

export interface ServiceProbeInfo {
  service: string;
  status: string;
  latency_ms: number | null;
  error: string | null;
  checked_at: string | null;
}

export interface HealthProbesResponse {
  items: ServiceProbeInfo[];
}

export interface ProxyStatus {
  configured: boolean;
  masked_url: string;
  egress_ip: string | null;
  latency_ms: number | null;
  error: string | null;
}

export interface LlmStatus {
  provider: string;
  model: string;
  base_url: string;
  api_key_masked: string;
  last_call_status: string | null;
  last_call_at: string | null;
  last_error: string | null;
}

export interface CookieStatus {
  cookie_path: string;
  exists: boolean;
  has_required: boolean;
  cookie_count: number;
  auth_token_preview: string | null;
  last_verified_at: string | null;
  last_verified_status: string | null;
  last_extracted_at: string | null;
  extract_running: boolean;
  extract_supported: boolean;
  extract_error: string | null;
}

export interface CookieActionResponse {
  status: string;
  detail: string | null;
  cookie: CookieStatus | null;
}

// ---- Bucket C ops ----

export interface TopicMatchesResponse {
  topic_id: number;
  keywords: string[];
  items: EventInfo[];
  total: number;
}

export interface TwitterListInfo {
  id: string;
  name: string;
  description: string;
  mode: string;
  member_count: number;
  recent_tweet_count_24h: number;
  in_scan: boolean;
}

export interface TwitterListsResponse {
  items: TwitterListInfo[];
  scan_list_ids: string[];
}

export type BatchOp = "follow" | "unfollow" | "add_to_list";

export interface BatchProgressItem {
  handle: string;
  status: string;
}

export interface BatchJobInfo {
  job_id: string;
  op: BatchOp;
  list_id: string | null;
  started_at: string;
  finished_at: string | null;
  state: string;
  total: number;
  completed: number;
  progress: BatchProgressItem[];
  error: string | null;
}

export interface LarkPreviewLine {
  section: string;
  text: string;
  href: string | null;
}

export interface LarkPreviewResponse {
  title: string;
  lines: LarkPreviewLine[];
  period_label: string;
  has_content: boolean;
}

export interface SimpleStatusResponse {
  ok: boolean;
  detail?: string | null;
  sent_at?: string | null;
}

export interface DraftPublishResponse {
  ok: boolean;
  draft: TweetDraftInfo;
  error: string | null;
}

export interface TweetDraftInfoExtended extends TweetDraftInfo {
  edited_at?: string | null;
  published_at?: string | null;
  published_tweet_id?: string | null;
  published_url?: string | null;
}
