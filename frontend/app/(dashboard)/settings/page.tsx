"use client";

import { API_BASE_URL, api, ApiError } from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import type { HealthCheck, McpTool } from "@/lib/types";
import { Badge, Card, EmptyState, ErrorState, KeyValue, PageHeader, SkeletonRows } from "@/components/ui";

function ModeBadge({ value }: { value: string }) {
  const mock = value === "mock";
  return <Badge tone={mock ? "warning" : "success"}>{mock ? "Mock adapter" : value}</Badge>;
}

// /health/ready returns `detail` as a string for most checks but as an object for "llm".
// Rendering an object directly crashes React (minified error #31), so always reduce it to text.
function formatDetail(detail: HealthCheck["detail"]): string {
  if (detail == null) return "";
  if (typeof detail === "string") return detail;
  if (typeof detail.llm_provider === "string") {
    return [detail.llm_provider, detail.llm_model].filter((v) => typeof v === "string" && v).join(" / ");
  }
  return JSON.stringify(detail);
}

export default function SettingsPage() {
  const settings = useAsync(() => api.settings.get());
  const mcp = useAsync<{ tools: McpTool[] } | null>(() =>
    api.settings.mcpTools().catch((err) => {
      if (err instanceof ApiError && err.status === 404) return null; // MCP endpoint is optional
      throw err;
    }),
  );
  const health = useAsync(() => api.health.ready());
  const s = settings.data;

  // Flatten nested checks such as integrations.{crm,email,calendar}.
  const checks: { name: string; check: HealthCheck }[] = [];
  Object.entries(health.data?.checks ?? {}).forEach(([name, value]) => {
    if (value && typeof value === "object" && "status" in value) checks.push({ name, check: value as HealthCheck });
    else Object.entries(value as Record<string, HealthCheck>).forEach(([sub, c]) => checks.push({ name: `${name} · ${sub}`, check: c }));
  });

  return (
    <>
      <PageHeader title="Settings" description="Read-only view of the backend configuration. Values come from environment variables; secrets are never exposed." />
      {settings.error && !s && <ErrorState message={settings.error} onRetry={settings.refresh} />}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Runtime" description="Where the app is running and in which mode.">
          {s ? (
            <KeyValue
              items={[
                { label: "Environment", value: s.environment },
                { label: "Demo mode", value: <Badge tone={s.demo_mode ? "warning" : "success"}>{s.demo_mode ? "Enabled" : "Disabled"}</Badge> },
                { label: "Backend URL", value: <code className="text-xs">{API_BASE_URL}</code> },
                { label: "Database", value: s.database === "postgres" ? "PostgreSQL (Supabase)" : "SQLite (local demo)" },
                { label: "Redis", value: s.redis === "real" ? "Redis server" : "In-process fake (fakeredis)" },
                { label: "Vector store", value: s.vector_store },
              ]}
            />
          ) : (
            <SkeletonRows rows={3} />
          )}
        </Card>

        <Card title="LLM provider" description="Configured through LLM_PROVIDER / LLM_MODEL / LLM_API_KEY.">
          {s ? (
            <KeyValue
              items={[
                { label: "Chat provider", value: s.llm.llm_provider },
                { label: "Chat model", value: s.llm.llm_model },
                { label: "Embedding provider", value: s.llm.embedding_provider },
                { label: "Embedding model", value: s.llm.embedding_model },
                { label: "API key", value: <Badge tone={s.llm.api_key_configured ? "success" : "warning"}>{s.llm.api_key_configured ? "Configured" : "Not set (offline fake provider)"}</Badge> },
                { label: "LangSmith tracing", value: <Badge tone={s.llm.tracing ? "success" : "neutral"}>{s.llm.tracing ? "On" : "Off"}</Badge> },
              ]}
            />
          ) : (
            <SkeletonRows rows={3} />
          )}
        </Card>

        <Card title="Integrations" description="Each external system sits behind a Protocol; the mock adapter is swapped for a real one by configuration.">
          {s ? (
            <KeyValue
              items={[
                { label: "CRM", value: <ModeBadge value={s.integrations.crm} /> },
                { label: "Email", value: <ModeBadge value={s.integrations.email} /> },
                { label: "Calendar", value: <ModeBadge value={s.integrations.calendar} /> },
                { label: "Company research", value: <ModeBadge value={s.integrations.research} /> },
              ]}
            />
          ) : (
            <SkeletonRows rows={3} />
          )}
        </Card>

        <Card title="Approval policy" description="Which agent actions must be approved by a human before execution.">
          {s ? (
            <KeyValue
              items={[
                { label: "Sending external email", value: s.approval_policy.send_email ? "Requires approval" : "Automatic" },
                { label: "CRM mutations", value: s.approval_policy.crm_update ? "Requires approval" : "Automatic" },
                { label: "Creating meetings", value: s.approval_policy.create_meeting ? "Requires approval" : "Automatic" },
                { label: "High-value lead threshold", value: `$${s.approval_policy.high_value_threshold.toLocaleString()}` },
              ]}
            />
          ) : (
            <SkeletonRows rows={3} />
          )}
        </Card>

        <Card title="Dependency health" description="GET /health/ready — used by load balancers and the deployment agent." className="lg:col-span-2">
          {health.data ? (
            <ul className="grid gap-x-8 sm:grid-cols-2">
              {checks.map(({ name, check }) => (
                <li key={name} className="flex items-center justify-between border-b border-slate-100 py-2 text-sm">
                  <span className="capitalize text-slate-700">{name.replace(/_/g, " ")}</span>
                  <span className="flex items-center gap-2">
                    {check.detail && (
                      <span className="max-w-[240px] truncate text-xs text-slate-400">{formatDetail(check.detail)}</span>
                    )}
                    <Badge tone={check.status === "ok" ? "success" : "danger"}>{check.status}</Badge>
                  </span>
                </li>
              ))}
            </ul>
          ) : health.error ? (
            <ErrorState message={health.error} onRetry={health.refresh} />
          ) : (
            <SkeletonRows rows={3} />
          )}
        </Card>
      </div>

      <Card className="mt-4" title="MCP tools" description="Tools exposed by the Model Context Protocol server in integrations/mcp. Agent → MCP client → MCP server → business tool.">
        {mcp.loading && !mcp.data ? (
          <SkeletonRows rows={3} />
        ) : mcp.error ? (
          <ErrorState message={mcp.error} onRetry={mcp.refresh} />
        ) : !mcp.data ? (
          <EmptyState title="MCP endpoint not enabled" description="The backend does not expose /mcp/tools in this configuration. MCP is optional." className="py-8" />
        ) : mcp.data.tools.length === 0 ? (
          <EmptyState title="No MCP tools registered" className="py-8" />
        ) : (
          <ul className="divide-y divide-slate-100">
            {mcp.data.tools.map((t) => (
              <li key={t.name} className="flex items-start justify-between gap-4 py-3">
                <div>
                  <code className="font-mono text-sm text-slate-900">{t.name}</code>
                  <p className="text-sm text-slate-600">{t.description}</p>
                </div>
                <Badge tone={t.requires_approval ? "warning" : "success"} size="xs">
                  {t.requires_approval ? "Requires approval" : "Read-only"}
                </Badge>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}
