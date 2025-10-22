'use client';

import { useMemo, useState } from 'react';

type IntervalOption = '15m' | '1d';

type MarketDatum = {
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  fast_sma?: number;
  slow_sma?: number;
};

type MarketAnalytics = {
  decision: 'BUY' | 'SELL' | 'HOLD';
  rationale: string;
  latestClose: number;
  fastSma: number;
  slowSma: number;
  periodReturn: number;
  volatility: number;
  sampleCount: number;
};

type MarketResponse = {
  symbol: string;
  interval: IntervalOption;
  start: string;
  end: string;
  analytics: MarketAnalytics;
  window: {
    lookbackDays: number;
    sampledTradingHours: number;
  };
  data: MarketDatum[];
};

const intervalOptions: { value: IntervalOption; label: string; description: string }[] =
  [
    {
      value: '15m',
      label: '15 Minute',
      description: 'Intraday microstructure for short-term entries.',
    },
    {
      value: '1d',
      label: 'Daily',
      description: 'Closing trend structure for swing confirmation.',
    },
  ];

const currency = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  maximumFractionDigits: 2,
});

const percent = new Intl.NumberFormat('en-US', {
  style: 'percent',
  maximumFractionDigits: 2,
});

const number = new Intl.NumberFormat('en-US', {
  maximumFractionDigits: 2,
});

function isoDate(date: Date) {
  return date.toISOString().split('T')[0];
}

function defaultStart(interval: IntervalOption) {
  const now = new Date();
  const days = interval === '15m' ? 14 : 120;
  now.setDate(now.getDate() - days);
  return isoDate(now);
}

export default function Page() {
  const [symbol, setSymbol] = useState('AAPL');
  const [interval, setInterval] = useState<IntervalOption>('15m');
  const [start, setStart] = useState(defaultStart('15m'));
  const [end, setEnd] = useState(isoDate(new Date()));
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [payload, setPayload] = useState<MarketResponse | null>(null);

  const tableRows = useMemo(() => {
    if (!payload) return [];
    return payload.data.slice(-200).slice(-15).reverse();
  }, [payload]);

  const activeInterval = intervalOptions.find((item) => item.value === interval);

  async function handleRun() {
    setLoading(true);
    setError(null);
    setPayload(null);
    try {
      const params = new URLSearchParams({
        symbol: symbol.trim().toUpperCase(),
        interval,
        start,
        end,
      });
      const response = await fetch(`/api/market-data?${params.toString()}`, {
        cache: 'no-store',
      });
      if (!response.ok) {
        const message = await response.text();
        throw new Error(message || 'Failed to retrieve data');
      }
      const body = (await response.json()) as MarketResponse;
      setPayload(body);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unexpected error');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="page-wrapper">
      <div className="card">
        <span className="pill">Agentic Trading Lab</span>
        <h1 className="heading-accent" style={{ marginTop: '0.75rem', marginBottom: '1.5rem' }}>
          Tactical Data Testing for Yahoo Finance Feeds
        </h1>
        <p className="muted" style={{ maxWidth: 660, marginBottom: '2rem' }}>
          Stress-test symbols across multi-timeframe windows with SMA overlays and probabilistic
          guidance. Configure the sampling window, execute the Python analytics stack server-side,
          and interpret the decision engine output for disciplined trading moves.
        </p>
        <div className="grid">
          <section className="panel">
            <div className="form-grid">
              <label>
                Symbol
                <input value={symbol} onChange={(event) => setSymbol(event.target.value)} />
              </label>
              <label>
                Timeframe
                <select
                  value={interval}
                  onChange={(event) => {
                    const selected = event.target.value as IntervalOption;
                    setInterval(selected);
                    setStart(defaultStart(selected));
                  }}
                >
                  {intervalOptions.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Start Date
                <input
                  type="date"
                  value={start}
                  max={end}
                  onChange={(event) => setStart(event.target.value)}
                />
              </label>
              <label>
                End Date
                <input
                  type="date"
                  value={end}
                  min={start}
                  max={isoDate(new Date())}
                  onChange={(event) => setEnd(event.target.value)}
                />
              </label>
            </div>
            {activeInterval ? (
              <p className="muted" style={{ marginTop: '1rem' }}>
                {activeInterval.description}
              </p>
            ) : null}
            <div style={{ marginTop: '1.75rem', display: 'flex', gap: '1rem' }}>
              <button
                className="primary-button"
                onClick={handleRun}
                disabled={loading || !symbol.trim()}
              >
                {loading ? 'Running Backtest…' : 'Run Backtest'}
              </button>
              {payload ? (
                <div
                  className={`status-badge ${
                    payload.analytics.decision === 'BUY'
                      ? 'status-buy'
                      : payload.analytics.decision === 'SELL'
                        ? 'status-sell'
                        : 'status-hold'
                  }`}
                >
                  Decision: {payload.analytics.decision}
                </div>
              ) : null}
            </div>
            {error ? <div className="error-message" style={{ marginTop: '1rem' }}>{error}</div> : null}
          </section>
        </div>
      </div>

      {payload ? (
        <>
          <section className="card">
            <h2 style={{ marginTop: 0 }}>Trade Decision Intelligence</h2>
            <div className="metrics-grid" style={{ marginTop: '1.5rem' }}>
              <div className="metric">
                <span>Latest Close</span>
                <span>{currency.format(payload.analytics.latestClose)}</span>
              </div>
              <div className="metric">
                <span>Fast SMA</span>
                <span>{number.format(payload.analytics.fastSma)}</span>
              </div>
              <div className="metric">
                <span>Slow SMA</span>
                <span>{number.format(payload.analytics.slowSma)}</span>
              </div>
              <div className="metric">
                <span>Lookback Bars</span>
                <span>{payload.analytics.sampleCount}</span>
              </div>
              <div className="metric">
                <span>Return vs Start</span>
                <span>{percent.format(payload.analytics.periodReturn)}</span>
              </div>
              <div className="metric">
                <span>Volatility (σ)</span>
                <span>{percent.format(payload.analytics.volatility)}</span>
              </div>
              <div className="metric">
                <span>Window Stats</span>
                <span>
                  {payload.window.lookbackDays} days · {payload.window.sampledTradingHours} hours
                </span>
              </div>
            </div>
            <p style={{ marginTop: '1.75rem', lineHeight: 1.5 }}>{payload.analytics.rationale}</p>
          </section>

          <section className="card">
            <h2 style={{ marginTop: 0 }}>Latest Samples</h2>
            <table className="data-grid">
              <thead>
                <tr>
                  <th>Timestamp</th>
                  <th>Close</th>
                  <th>Fast SMA</th>
                  <th>Slow SMA</th>
                  <th>Volume</th>
                </tr>
              </thead>
              <tbody>
                {tableRows.map((row) => (
                  <tr key={row.timestamp}>
                    <td>{new Date(row.timestamp).toLocaleString()}</td>
                    <td>{currency.format(row.close)}</td>
                    <td>{row.fast_sma ? number.format(row.fast_sma) : '—'}</td>
                    <td>{row.slow_sma ? number.format(row.slow_sma) : '—'}</td>
                    <td>{number.format(row.volume)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </>
      ) : null}
    </div>
  );
}
