import json
import math
from collections import deque
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from statistics import stdev
from typing import Any, Dict, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode
from urllib.request import Request, urlopen

YAHOO_HEADERS = {
    'User-Agent': (
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
        '(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36'
    ),
    'Accept': 'application/json, text/plain, */*',
    'Accept-Language': 'en-US,en;q=0.9',
}


class DataUnavailableError(RuntimeError):
    """Raised when Yahoo Finance returns an empty or invalid payload."""


ALLOWED_INTERVALS = {
    '15m': {
        'default_days': 14,
        'max_days': 60,
        'fast_window': 10,
        'slow_window': 40,
        'bar_minutes': 15,
    },
    '1d': {
        'default_days': 180,
        'max_days': 2000,
        'fast_window': 20,
        'slow_window': 80,
        'bar_minutes': 390,
    },
}


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _ensure_bounds(interval: str, start: datetime, end: datetime) -> tuple[datetime, datetime]:
    config = ALLOWED_INTERVALS[interval]
    if end <= start:
        start = end - timedelta(days=config['default_days'])
    max_range = timedelta(days=config['max_days'])
    if end - start > max_range:
        start = end - max_range
    return start, end


def _format_number(value: float, digits: int = 6) -> float:
    return float(f'{value:.{digits}f}')


def _fetch_price_series(symbol: str, interval: str, start: datetime, end: datetime) -> list[dict[str, Any]]:
    url = f'https://query1.finance.yahoo.com/v8/finance/chart/{symbol}'
    params = {
        'interval': interval,
        'period1': str(int(start.timestamp())),
        'period2': str(int(end.timestamp())),
        'includePrePost': 'false',
        'events': 'div,splits',
    }
    query = urlencode(params)
    request = Request(f'{url}?{query}', headers=YAHOO_HEADERS)
    try:
        with urlopen(request, timeout=10) as response:
            status_code = response.getcode()
            body_bytes = response.read()
    except HTTPError as exc:  # pragma: no cover - HTTP failure
        status_code = exc.code
        body_bytes = exc.read() if hasattr(exc, 'read') else b''
    except URLError as exc:  # pragma: no cover - network failure
        raise RuntimeError(f'Yahoo Finance request failed: {exc.reason}') from exc

    if status_code == 404:
        raise DataUnavailableError('Symbol not found on Yahoo Finance.')
    if status_code == 429:
        raise RuntimeError('Yahoo Finance rate limit exceeded. Please retry shortly.')
    if status_code != 200:
        raise RuntimeError(f'Yahoo Finance HTTP {status_code}')

    try:
        payload = json.loads(body_bytes.decode('utf-8'))
    except json.JSONDecodeError as exc:  # pragma: no cover - malformed payload
        raise RuntimeError('Yahoo Finance returned malformed JSON.') from exc

    chart = payload.get('chart') or {}
    if chart.get('error'):
        message = chart['error'].get('description') if isinstance(chart['error'], dict) else str(chart['error'])
        raise RuntimeError(message or 'Yahoo Finance responded with an error.')

    results = chart.get('result') or []
    if not results:
        raise DataUnavailableError('Empty chart result returned by Yahoo Finance.')

    result = results[0]
    timestamps = result.get('timestamp') or []
    quote_stream = (result.get('indicators') or {}).get('quote') or []
    if not timestamps or not quote_stream:
        raise DataUnavailableError('Missing quote stream in Yahoo Finance payload.')

    quote = quote_stream[0]
    opens = quote.get('open') or []
    closes = quote.get('close') or []
    highs = quote.get('high') or []
    lows = quote.get('low') or []
    volumes = quote.get('volume') or []

    gmtoffset = (result.get('meta') or {}).get('gmtoffset', 0)
    base_tz = timezone(timedelta(seconds=gmtoffset))

    datapoints: list[dict[str, Any]] = []
    for idx, stamp in enumerate(timestamps):
        try:
            close = closes[idx]
            open_ = opens[idx]
            high = highs[idx]
            low = lows[idx]
        except IndexError:
            continue
        if close is None or open_ is None or high is None or low is None:
            continue
        volume_val = 0
        if idx < len(volumes) and volumes[idx] is not None:
            try:
                volume_val = int(volumes[idx])
            except (TypeError, ValueError):
                volume_val = 0
        dt = datetime.fromtimestamp(stamp, tz=base_tz).astimezone(timezone.utc)
        datapoints.append(
            {
                'timestamp': dt,
                'open': float(open_),
                'high': float(high),
                'low': float(low),
                'close': float(close),
                'volume': volume_val,
            }
        )

    if not datapoints:
        raise DataUnavailableError('No usable datapoints assembled from Yahoo Finance response.')

    datapoints.sort(key=lambda item: item['timestamp'])
    return datapoints


def _assign_sma(points: list[dict[str, Any]], window: int, key: str) -> None:
    values = deque()
    running_sum = 0.0
    for point in points:
        close_price = point['close']
        running_sum += close_price
        values.append(close_price)
        if len(values) > window:
            running_sum -= values.popleft()
        point[key] = running_sum / len(values) if len(values) >= window else None


def _status_line(code: int) -> str:
    try:
        phrase = HTTPStatus(code).phrase
    except ValueError:  # pragma: no cover - non-standard codes
        phrase = 'OK'
    return f'{code} {phrase}'


def _handle(args: Dict[str, str]) -> Tuple[int, str, bytes]:
    symbol = (args.get('symbol') or 'AAPL').upper().strip()
    interval = (args.get('interval') or '15m').strip()

    if interval not in ALLOWED_INTERVALS:
        raise ValueError('Unsupported interval. Use 15m or 1d.')
    if not symbol:
        raise ValueError('Symbol is required.')

    config = ALLOWED_INTERVALS[interval]
    now = datetime.utcnow()
    end = _parse_date(args.get('end')) or now
    if interval == '1d':
        end = end.replace(hour=23, minute=59, second=59, microsecond=0)
    start = _parse_date(args.get('start')) or (end - timedelta(days=config['default_days']))
    start, end = _ensure_bounds(interval, start, end)
    fetch_end = end + timedelta(minutes=config['bar_minutes'])

    series = _fetch_price_series(symbol, interval, start, fetch_end)
    if len(series) < config['slow_window']:
        raise DataUnavailableError('Insufficient datapoints for analytics. Expand the window.')

    _assign_sma(series, config['fast_window'], 'fast_sma')
    _assign_sma(series, config['slow_window'], 'slow_sma')

    returns: list[float] = []
    for idx in range(1, len(series)):
        prev_close = series[idx - 1]['close']
        curr_close = series[idx]['close']
        if prev_close:
            returns.append(curr_close / prev_close - 1)

    latest = series[-1]
    prior = series[-2] if len(series) > 1 else latest
    period_return = latest['close'] / series[0]['close'] - 1
    volatility = stdev(returns) * math.sqrt(len(returns)) if len(returns) >= 2 else 0.0

    latest_fast = latest.get('fast_sma')
    latest_slow = latest.get('slow_sma')
    fast_label = f'{latest_fast:.2f}' if latest_fast is not None else 'n/a'
    slow_label = f'{latest_slow:.2f}' if latest_slow is not None else 'n/a'

    if (
        latest_fast is not None
        and latest_slow is not None
        and latest['close'] > latest_fast > latest_slow
    ):
        decision = 'BUY'
        rationale = (
            f'Price ({latest["close"]:.2f}) is sustaining above the {config["fast_window"]}-bar '
            f'SMA ({latest_fast:.2f}) which is trending higher than the {config["slow_window"]}-bar '
            f'SMA ({latest_slow:.2f}). Momentum bias favors continuation.'
        )
    elif (
        latest_fast is not None
        and latest_slow is not None
        and latest['close'] < latest_fast < latest_slow
    ):
        decision = 'SELL'
        rationale = (
            f'Price ({latest["close"]:.2f}) is compressed beneath declining fast ({latest_fast:.2f}) '
            f'and slow ({latest_slow:.2f}) averages. Trend pressure remains negative.'
        )
    else:
        decision = 'HOLD'
        rationale = (
            f'Price ({latest["close"]:.2f}) and moving averages are converging '
            f'(fast {fast_label}, slow {slow_label}). Waiting for structure to resolve.'
        )

    lookback_seconds = (series[-1]['timestamp'] - series[0]['timestamp']).total_seconds()
    lookback_days = max(1, int(lookback_seconds // 86400) or 1)
    sampled_hours = round(len(series) * (config['bar_minutes'] / 60), 1)

    payload: Dict[str, Any] = {
        'symbol': symbol,
        'interval': interval,
        'start': series[0]['timestamp'].date().isoformat(),
        'end': series[-1]['timestamp'].date().isoformat(),
        'window': {
            'lookbackDays': lookback_days,
            'sampledTradingHours': sampled_hours,
        },
        'analytics': {
            'decision': decision,
            'rationale': rationale,
            'latestClose': _format_number(latest['close'], 4),
            'fastSma': _format_number(latest_fast, 4) if latest_fast is not None else None,
            'slowSma': _format_number(latest_slow, 4) if latest_slow is not None else None,
            'periodReturn': _format_number(period_return, 6),
            'volatility': _format_number(volatility, 6),
            'sampleCount': len(series),
            'recentDrift': _format_number(latest['close'] - prior['close'], 6),
        },
        'data': [
            {
                'timestamp': point['timestamp'].isoformat(),
                'open': _format_number(point['open'], 6),
                'high': _format_number(point['high'], 6),
                'low': _format_number(point['low'], 6),
                'close': _format_number(point['close'], 6),
                'volume': point['volume'],
                'fast_sma': _format_number(point['fast_sma'], 6) if point['fast_sma'] is not None else None,
                'slow_sma': _format_number(point['slow_sma'], 6) if point['slow_sma'] is not None else None,
            }
            for point in series[-400:]
        ],
    }

    body = json.dumps(payload).encode('utf-8')
    return 200, 'application/json', body


def app(environ, start_response):
    query_string = environ.get('QUERY_STRING', '')
    args = {key: values[-1] for key, values in parse_qs(query_string, keep_blank_values=True).items() if values}
    try:
        status, content_type, body = _handle(args)
    except ValueError as exc:
        status, content_type, body = 400, 'text/plain; charset=utf-8', str(exc).encode('utf-8')
    except DataUnavailableError as exc:
        status, content_type, body = 404, 'text/plain; charset=utf-8', str(exc).encode('utf-8')
    except RuntimeError as exc:
        status, content_type, body = 502, 'text/plain; charset=utf-8', str(exc).encode('utf-8')
    except Exception as exc:  # pragma: no cover - final safeguard
        status, content_type, body = 500, 'text/plain; charset=utf-8', f'Unhandled error: {exc}'.encode('utf-8')

    headers = [('Content-Type', content_type), ('Cache-Control', 'no-store')]
    start_response(_status_line(status), headers)
    return [body]
