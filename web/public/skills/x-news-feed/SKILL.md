---
name: x-news-feed
description: Read-only API skill for exploring X-News dashboard stats, tweet rankings, event clusters, and KOL evaluations.
version: 1.0.0
auth: none
base_url: /api
rate_limit:
  agent: 20/minute
  api: 60/minute
---

# X-News Feed API

Use this skill when the user wants to inspect the X-News site data, including current dashboard counters, ranked tweets, clustered events, or evaluated KOLs.

## Scope

- Read dashboard summary data
- Read analyzed tweets with filters
- Read aggregated event clusters with filters
- Read KOL evaluations with filters
- Build summaries or monitoring views from those API responses

Do not use this skill for login automation, settings changes, destructive writes, or scheduler control. The published API is read-only.

## Endpoints

### `GET /stats`

Returns dashboard-level summary metrics.

Example:

```http
GET /api/stats
```

Response shape:

```json
{
  "tweets": { "total": 120, "last_1h": 8, "last_24h": 53 },
  "events": { "active": 5, "total": 18 },
  "kols": { "total": 42 },
  "analyses": { "total": 120 },
  "latest_scan": {
    "started_at": "2026-03-08T11:20:00+00:00",
    "status": "completed",
    "scan_type": "full"
  },
  "next_scan_at": "2026-03-08T11:50:00+00:00"
}
```

### `GET /tweets`

Returns analyzed tweets with latest scoring results.

Supported query parameters:

- `time`: `1h`, `4h`, `12h`, `1d`, `7d`
- `min_importance`: float
- `min_info_value`: float
- `min_invest_value`: float
- `category`: string
- `source`: string
- `limit`: integer
- `offset`: integer

Example:

```http
GET /api/tweets?time=12h&min_importance=6&limit=20&offset=0
```

Important fields:

- `tweet.url`: open the original post
- `tweet.author`: X handle
- `analysis.importance`
- `analysis.info_value`
- `analysis.invest_value`
- `analysis.category`
- `analysis.summary`

### `GET /events`

Returns aggregated event clusters.

Supported query parameters:

- `time`: `1h`, `4h`, `12h`, `1d`, `7d`
- `min_hotness`: float
- `min_invest`: float
- `domain`: string
- `active_only`: `true` or `false`
- `limit`: integer
- `offset`: integer

Example:

```http
GET /api/events?time=1d&active_only=true&min_hotness=6&limit=20
```

Important fields:

- `event_name`
- `domain`
- `effective_hotness`
- `invest_relevance`
- `summary`
- `action_hint`
- `kol_authors`

### `GET /kols`

Returns KOL evaluation cards.

Supported query parameters:

- `time`: `1h`, `4h`, `12h`, `1d`, `7d`
- `min_score`: float
- `recommendation`: `worth_following`, `maybe`, `not_worth`
- `limit`: integer
- `offset`: integer

Example:

```http
GET /api/kols?time=7d&min_score=6&limit=20
```

Important fields:

- `screen_name`
- `overall_score`
- `consistency_score`
- `depth_score`
- `signal_noise_ratio`
- `primary_topics`
- `recommendation`
- `reasoning`

## Recommended Workflow

### Summarize the current site state

1. Call `GET /stats`
2. Call `GET /events?time=1d&active_only=true&limit=10`
3. Call `GET /tweets?time=12h&limit=10`
4. Call `GET /kols?time=7d&limit=10`

### Find high-value tweets

1. Call `GET /tweets` with `min_importance`, `min_info_value`, or `min_invest_value`
2. Sort results client-side if the user requests custom ordering
3. Use `tweet.url` for direct references back to the original post

### Find the hottest events

1. Call `GET /events?active_only=true`
2. Filter or sort client-side by `effective_hotness`, `invest_relevance`, or `tweet_count`
3. Use `kol_authors` to cross-reference relevant KOLs

### Find strong KOLs

1. Call `GET /kols`
2. Filter by `min_score` or `recommendation`
3. Use `screen_name` to link back to `https://x.com/{screen_name}` if a direct profile URL is needed

## Error Handling

- `200` with empty `items` means the query succeeded but no matching data exists
- `4xx` usually indicates invalid query parameters
- `5xx` means the local app or database is unavailable; retry after checking the site status

## Notes

- The site is backed by a local database and scheduled scans, so data freshness depends on the latest scan state in `/stats`
- The UI may sort items client-side, but the read API is the canonical source for agents
- Respect the rate limits above even on localhost to avoid noisy polling
