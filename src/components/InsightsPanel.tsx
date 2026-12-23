'use client';

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';

export type InsightSeverity = 'high' | 'medium' | 'info';

export interface Insight {
  type: string;
  severity: InsightSeverity;
  message: string;
  action?: string;
  subject?: string;
  amount?: number | string;
}

export interface InsightsResponse {
  student_id: string;
  insights: Insight[];
  priority_score: number;
  data_confidence: number;
}

interface InsightsPanelProps {
  studentId: string;
}

const severityRank: Record<InsightSeverity, number> = {
  high: 0,
  medium: 1,
  info: 2,
};

const severityDot: Record<InsightSeverity, string> = {
  high: 'bg-red-500',
  medium: 'bg-yellow-500',
  info: 'bg-blue-500',
};

async function loadInsights(
  studentId: string,
  refresh: boolean,
  signal: AbortSignal,
): Promise<InsightsResponse> {
  const query = refresh ? '?refresh=true' : '';
  const response = await fetch(
    `/api/students/${encodeURIComponent(studentId)}/insights${query}`,
    { headers: { Accept: 'application/json' }, signal },
  );

  if (!response.ok) {
    throw new Error(`Unable to load insights (${response.status}).`);
  }

  return (await response.json()) as InsightsResponse;
}

function bannerDetails(priority: number): {
  text: string;
  classes: string;
} {
  if (priority >= 70) {
    return {
      text: 'Urgent actions needed',
      classes: 'border-red-200 bg-red-50 text-red-800',
    };
  }
  if (priority >= 40) {
    return {
      text: 'Attention required',
      classes: 'border-yellow-200 bg-yellow-50 text-yellow-800',
    };
  }
  return {
    text: 'All good',
    classes: 'border-green-200 bg-green-50 text-green-800',
  };
}

function confidencePercent(value: number): number {
  if (!Number.isFinite(value)) {
    return 0;
  }
  return Math.round(Math.min(1, Math.max(0, value)) * 100);
}

function Skeleton(): JSX.Element {
  return (
    <div className="animate-pulse space-y-4" role="status" aria-label="Loading insights">
      <div className="h-16 rounded-xl bg-slate-200" />
      <div className="h-3 w-40 rounded bg-slate-200" />
      <div className="h-2 rounded-full bg-slate-200" />
      {[0, 1, 2].map((item) => (
        <div className="space-y-3 rounded-xl border border-slate-200 p-4" key={item}>
          <div className="h-4 w-3/4 rounded bg-slate-200" />
          <div className="h-3 w-full rounded bg-slate-200" />
          <div className="h-3 w-1/2 rounded bg-slate-200" />
        </div>
      ))}
      <span className="sr-only">Loading student insights</span>
    </div>
  );
}

function InsightCard({ insight }: { insight: Insight }): JSX.Element {
  const dotClass = severityDot[insight.severity] ?? 'bg-slate-400';

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex items-start gap-3">
        <span
          className={`mt-1.5 h-3 w-3 shrink-0 rounded-full ${dotClass}`}
          title={insight.severity}
          aria-label={`${insight.severity} severity`}
        />
        <div className="min-w-0 flex-1">
          <p className="font-semibold text-slate-900">{insight.message}</p>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            {insight.subject && (
              <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-700">
                {insight.subject}
              </span>
            )}
            {insight.amount !== undefined && (
              <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-700">
                Amount: {insight.amount}
              </span>
            )}
            {insight.action && (
              <button
                className="rounded-full bg-indigo-50 px-3 py-1 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
                type="button"
              >
                {insight.action}
              </button>
            )}
          </div>
        </div>
      </div>
    </article>
  );
}

export default function InsightsPanel({ studentId }: InsightsPanelProps): JSX.Element {
  const [data, setData] = useState<InsightsResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const controllerRef = useRef<AbortController | null>(null);

  const refreshInsights = useCallback(
    async (forceRefresh: boolean): Promise<void> => {
      controllerRef.current?.abort();
      const controller = new AbortController();
      controllerRef.current = controller;
      setLoading(true);
      setError(null);

      try {
        const result = await loadInsights(studentId, forceRefresh, controller.signal);
        if (!controller.signal.aborted) {
          setData(result);
        }
      } catch (loadError) {
        if (
          !controller.signal.aborted &&
          !(loadError instanceof DOMException && loadError.name === 'AbortError')
        ) {
          setError(
            loadError instanceof Error
              ? loadError.message
              : 'Unable to load insights.',
          );
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    },
    [studentId],
  );

  useEffect(() => {
    void refreshInsights(false);
    return () => controllerRef.current?.abort();
  }, [refreshInsights]);

  const sortedInsights = useMemo<Insight[]>(() => {
    return data
      ? [...data.insights].sort(
          (left, right) =>
            (severityRank[left.severity] ?? 3) -
            (severityRank[right.severity] ?? 3),
        )
      : [];
  }, [data]);

  if (loading && !data) {
    return <section className="w-full max-w-2xl"><Skeleton /></section>;
  }

  if (!data && error) {
    return (
      <section className="w-full max-w-2xl rounded-xl border border-red-200 bg-red-50 p-5" role="alert">
        <h2 className="font-semibold text-red-800">Could not load insights</h2>
        <p className="mt-1 text-sm text-red-700">{error}</p>
        <button
          className="mt-4 rounded-lg bg-red-600 px-3 py-2 text-sm font-semibold text-white hover:bg-red-700"
          onClick={() => void refreshInsights(true)}
          type="button"
        >
          Try again
        </button>
      </section>
    );
  }

  if (!data) {
    return <Skeleton />;
  }

  const banner = bannerDetails(data.priority_score);
  const percentage = confidencePercent(data.data_confidence);

  return (
    <section className="w-full max-w-2xl space-y-4" aria-label="Student insights">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-xl font-bold text-slate-900">Student insights</h2>
        <button
          className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          disabled={loading}
          onClick={() => void refreshInsights(true)}
          type="button"
        >
          {loading ? 'Refreshing…' : 'Refresh'}
        </button>
      </div>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800" role="alert">
          {error} Showing the last successful result.
        </div>
      )}

      <div className={`rounded-xl border px-4 py-4 font-semibold ${banner.classes}`} role="status">
        {banner.text}
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex items-center justify-between text-sm">
          <span className="font-medium text-slate-700">Data confidence</span>
          <span className="font-semibold text-slate-900">{percentage}%</span>
        </div>
        <div
          className="mt-2 h-2 overflow-hidden rounded-full bg-slate-200"
          role="progressbar"
          aria-label={`Data confidence ${percentage}%`}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={percentage}
        >
          <div
            className={`h-full rounded-full ${data.data_confidence < 0.6 ? 'bg-yellow-500' : 'bg-indigo-600'}`}
            style={{ width: `${percentage}%` }}
          />
        </div>
        {data.data_confidence < 0.6 && (
          <p className="mt-2 text-xs font-medium text-yellow-700">Data may be incomplete</p>
        )}
      </div>

      <div className="space-y-3">
        {sortedInsights.length ? (
          sortedInsights.map((insight, index) => (
            <InsightCard
              key={`${insight.type}-${insight.subject ?? 'general'}-${index}`}
              insight={insight}
            />
          ))
        ) : (
          <div className="rounded-xl border border-slate-200 bg-white p-6 text-center text-sm text-slate-600">
            No new insights right now.
          </div>
        )}
      </div>
    </section>
  );
}
