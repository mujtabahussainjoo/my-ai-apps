# Observability (backend/observability/)

Spec §16 — operational and AI performance monitoring.

```
observability/
├── __init__.py    # façade re-exports (canonical import surface)
├── metrics.py     # metric snapshots for the admin UI + /api/metrics
├── tracing.py     # correlation-ID spans/breadcrumbs (OTel-ready)
└── health.py      # dependency health snapshot
```

## Counters (registry: `app/core/metrics.py`)

| Metric | Labels | What it tells you |
|---|---|---|
| `http_requests_total` | method, route, status | traffic + error rate |
| `http_request_latency_ms_total` | route | average latency per route |
| `chat_turns_total` | intent, agent | AI load by intent |
| `guardrail_blocks_total` | stage (input/output) | abuse attempts caught |
| `tool_executions_total` | tool, status | agent tool health |
| `llm_tokens_total` | direction (in/out) | token consumption / cost |
| `worker_tasks_total` | task, state | background job failures |
| `evaluation_runs_total` | category, status | evaluation activity |

## Scrape + dashboards + alerts

- Scrape config: `infrastructure/monitoring/prometheus.yml`
- Alert rules: `infrastructure/monitoring/prometheus-rules.yml`
- Grafana dashboard: `infrastructure/monitoring/grafana-dashboard.json`
- Admin UI: **Observability** page (live counter snapshot + dependency health)
- Raw exposition: `GET /api/metrics` (Prometheus text format)

## Tracing

Structured JSON logs carry `correlation_id` end-to-end (pure-ASGI middleware).
`observability.tracing.span` adds start/end/duration breadcrumbs; wiring the
OpenTelemetry exporter is a settings-level change
(`OTEL_EXPORTER_OTLP_ENDPOINT`) and does not touch call sites.
