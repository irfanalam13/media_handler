"use client";

import { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useWorkspace } from "@/features/workspace/WorkspaceProvider";
import PageHeader from "@/features/workspace/PageHeader";

const periods = [
  { days: 1, label: "Day" },
  { days: 7, label: "Week" },
  { days: 30, label: "Month" },
  { days: 365, label: "Year" },
];

export default function AnalyticsPage() {
  const {
    analyticsReport,
    analyticsAdvice,
    analyticsBusy,
    audienceChart,
    generateAnalyticsRecommendations,
    loadAnalyticsReport,
    requestAnalyticsSync,
  } = useWorkspace();
  const [selectedDays, setSelectedDays] = useState(analyticsReport?.period_days || 30);
  const [selectedViewAccountId, setSelectedViewAccountId] = useState<number | null>(null);
  const metricAccounts = analyticsReport?.accounts.filter((account) => account.sample_count > 0) || [];
  const viewAccounts = analyticsReport?.view_analytics.accounts || [];
  const chartAccounts = viewAccounts.filter((account) => account.history.length > 0);
  const selectedViewAccount =
    chartAccounts.find((account) => account.account_id === selectedViewAccountId) || chartAccounts[0];
  const evidenceCount = Object.keys(analyticsReport?.evidence || {}).length;
  const selectedPeriod =
    periods.find((period) => period.days === selectedDays)?.label.toLowerCase() || `${selectedDays} days`;

  function changePeriod(days: number) {
    setSelectedDays(days);
    void loadAnalyticsReport(days);
  }

  return (
    <section className="page-panel analytics-panel">
      <PageHeader
        eyebrow="PERFORMANCE"
        title="Analytics intelligence"
        description={`Provider-backed account views · last ${selectedPeriod}`}
        actions={
          <button
            disabled={analyticsBusy || !evidenceCount}
            onClick={() => void generateAnalyticsRecommendations()}
            className="analytics-action"
          >
            {analyticsBusy ? "Working…" : "Generate recommendations"}
          </button>
        }
      />

      <div className="analytics-controls">
        <label>
          <span>Reporting period</span>
          <select
            value={selectedDays}
            onChange={(event) => changePeriod(Number(event.target.value))}
            disabled={analyticsBusy}
          >
            {periods.map((period) => (
              <option key={period.days} value={period.days}>
                {period.label}
              </option>
            ))}
          </select>
        </label>
        <button disabled={analyticsBusy} onClick={() => void requestAnalyticsSync()}>
          {analyticsBusy ? "Working…" : "Collect latest views"}
        </button>
        <button disabled={analyticsBusy} onClick={() => void loadAnalyticsReport(selectedDays)}>
          Reload report
        </button>
      </div>

      <div className="analytics-stats" aria-label="Analytics summary">
        <article>
          <span>Accounts reporting</span>
          <strong>{analyticsReport ? metricAccounts.length : "—"}</strong>
          <small>With available account snapshots</small>
        </article>
        <article>
          <span>Accounts with views</span>
          <strong>{viewAccounts.filter((account) => account.total_views !== null).length}</strong>
          <small>Provider-reported in this period</small>
        </article>
        <article>
          <span>Post view totals</span>
          <strong>{analyticsReport?.view_analytics.posts.length ?? "—"}</strong>
          <small>Lifetime views where supported</small>
        </article>
        <article>
          <span>Evidence points</span>
          <strong>{analyticsReport ? evidenceCount : "—"}</strong>
          <small>Available for recommendations</small>
        </article>
      </div>

      {viewAccounts.length > 0 && (
        <section className="analytics-chart" aria-labelledby="account-views-heading">
          <div className="section-heading">
            <div>
              <p className="eyebrow">ACCOUNT VIEWS</p>
              <h2 id="account-views-heading">Daily view history</h2>
            </div>
            {chartAccounts.length > 0 && (
              <label>
                <span className="sr-only">Account for daily view history</span>
                <select
                  value={selectedViewAccount?.account_id ?? ""}
                  onChange={(event) => setSelectedViewAccountId(Number(event.target.value))}
                >
                  {chartAccounts.map((account) => (
                    <option key={account.account_id} value={account.account_id}>
                      {account.account_name} · {account.platform}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>
          {selectedViewAccount && (
            <div className="analytics-chart-canvas">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={selectedViewAccount.history}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="date" tickFormatter={(value) => String(value).slice(5)} />
                  <YAxis />
                  <Tooltip />
                  <Line
                    type="monotone"
                    dataKey="views"
                    name="Views"
                    stroke="#5146e5"
                    strokeWidth={2}
                    dot={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
          {chartAccounts.length === 0 && (
            <p className="mt-4 text-sm text-slate-500">
              No daily series is provided for these accounts. Their period totals remain available below.
            </p>
          )}
        </section>
      )}

      {viewAccounts.length > 0 && (
        <section className="metric-account-list" aria-label="Account view totals">
          <h2 className="text-base font-semibold">Views by account</h2>
          {viewAccounts.map((account) => (
            <article key={account.account_id} className="metric-account-card rounded-lg border p-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="text-sm font-medium">
                    {account.account_name} · {account.platform}
                  </p>
                  <p className="mt-1 text-xs text-slate-600">
                    {account.total_views === null
                      ? account.detail || "No account view metric is available."
                      : `${account.total_views.toLocaleString()} views · ${selectedPeriod}${
                          account.freshness_lag_days ? " (provider data may lag)" : ""
                        }`}
                  </p>
                  {account.source && <p className="mt-1 text-xs text-slate-500">Source: {account.source}</p>}
                  {!account.history.length && account.history_detail && (
                    <p className="mt-1 text-xs text-slate-500">{account.history_detail}</p>
                  )}
                  {account.freshness_lag_days > 0 && (
                    <p className="mt-1 text-xs text-slate-500">
                      Provider data may lag by up to {account.freshness_lag_days} days.
                    </p>
                  )}
                </div>
                <span className="text-xs text-slate-500">
                  {account.status.replaceAll("_", " ")}
                  {account.collected_at
                    ? ` · collected ${new Date(account.collected_at).toLocaleString()}`
                    : ""}
                </span>
              </div>
              {account.post_status !== "available" && account.post_detail && (
                <p className="mt-2 text-xs text-slate-500">{account.post_detail}</p>
              )}
            </article>
          ))}
        </section>
      )}

      {analyticsReport?.view_analytics.posts.length ? (
        <section className="analytics-chart" aria-labelledby="post-views-heading">
          <div className="section-heading">
            <div>
              <p className="eyebrow">CONTENT PERFORMANCE</p>
              <h2 id="post-views-heading">Lifetime views per post</h2>
            </div>
          </div>
          <div className="analytics-chart-canvas">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={analyticsReport.view_analytics.posts}>
                <XAxis
                  dataKey="title"
                  height={64}
                  interval={0}
                  angle={-20}
                  textAnchor="end"
                  tick={{ fontSize: 11 }}
                  tickFormatter={(value) => (String(value).length > 18 ? `${String(value).slice(0, 15)}…` : String(value))}
                />
                <YAxis />
                <Tooltip />
                <Bar dataKey="views" name="Lifetime views" fill="#5146e5" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-sm">
              <thead>
                <tr>
                  <th className="py-2">Post</th>
                  <th className="py-2">Account</th>
                  <th className="py-2">Published</th>
                  <th className="py-2 text-right">Lifetime views</th>
                </tr>
              </thead>
              <tbody>
                {analyticsReport.view_analytics.posts.map((post) => (
                  <tr key={`${post.account_id}-${post.post_id}`} className="border-t">
                    <td className="py-2">
                      {post.permalink ? (
                        <a href={post.permalink} target="_blank" rel="noreferrer" className="underline">
                          {post.title || post.post_id}
                        </a>
                      ) : (
                        post.title || post.post_id
                      )}
                    </td>
                    <td className="py-2">
                      {post.account_name} · {post.platform}
                    </td>
                    <td className="py-2">
                      {post.published_at ? new Date(post.published_at).toLocaleDateString() : "—"}
                    </td>
                    <td className="py-2 text-right">{post.views.toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-2 text-xs text-slate-500">
            {analyticsReport.content_performance.detail} Each sync covers up to 25 recent Instagram posts and 50
            discovered YouTube videos or TikTok videos.
          </p>
        </section>
      ) : (
        <p className="mt-3 rounded bg-amber-50 p-3 text-xs text-amber-900">
          {analyticsReport?.content_performance.detail || "Post-level view totals have not been collected yet."}
        </p>
      )}

      {audienceChart.length > 0 && (
        <section className="analytics-chart" aria-labelledby="audience-chart-heading">
          <div className="section-heading">
            <div>
              <p className="eyebrow">AUDIENCE</p>
              <h2 id="audience-chart-heading">Audience by account</h2>
            </div>
            <span className="chart-period">Latest available</span>
          </div>
          <div className="analytics-chart-canvas">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={audienceChart}>
                <XAxis
                  dataKey="name"
                  height={64}
                  interval={0}
                  angle={-20}
                  textAnchor="end"
                  tick={{ fontSize: 11 }}
                  tickFormatter={(value) =>
                    String(value).length > 18 ? `${String(value).slice(0, 15)}…` : String(value)
                  }
                />
                <YAxis />
                <Tooltip />
                <Bar dataKey="value" fill="#5146e5" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>
      )}

      {metricAccounts.length > 0 && (
        <section className="metric-account-list" aria-label="Account snapshots">
          <h2 className="text-base font-semibold">Other account metrics</h2>
          {metricAccounts.map((account) => (
            <article key={account.account_id} className="metric-account-card rounded-lg border p-3">
              <p className="text-sm font-medium">
                {account.account_name} · {account.platform}
              </p>
              <p className="mt-1 text-xs text-slate-600">
                {Object.entries(account.metrics)
                  .map(([key, value]) => `${key.replaceAll("_", " ")}: ${value.toLocaleString()}`)
                  .join(" · ")}
                {Object.entries(account.changes)
                  .map(([key, value]) => ` · ${key.replaceAll("_", " ")} change: ${value >= 0 ? "+" : ""}${value}`)
                  .join("")}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {account.sample_count} snapshot{account.sample_count === 1 ? "" : "s"}
                {account.latest_collected_at
                  ? ` · latest ${new Date(account.latest_collected_at).toLocaleString()}`
                  : ""}
              </p>
            </article>
          ))}
        </section>
      )}

      {analyticsAdvice && (
        <div className="recommendations-panel">
          <p className="text-sm font-medium">AI recommendations</p>
          <p className="mt-1 text-sm">{analyticsAdvice.summary}</p>
          {analyticsAdvice.recommendations.map((item, index) => (
            <article key={`${item.title}-${index}`} className="mt-3 rounded bg-white p-3">
              <p className="text-sm font-medium">
                {item.title} <span className="text-xs font-normal text-slate-500">· {item.confidence} confidence</span>
              </p>
              <p className="mt-1 text-sm">{item.detail}</p>
              <p className="mt-2 text-xs text-slate-500">
                Evidence:{" "}
                {item.evidence_keys
                  .map((key) => {
                    const evidence = analyticsReport?.evidence[key];
                    return evidence ? `${evidence.account} ${evidence.metric.replaceAll("_", " ")}: ${evidence.value}` : key;
                  })
                  .join(" · ")}
              </p>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
