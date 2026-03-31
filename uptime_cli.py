from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

import requests
import typer
from bs4 import BeautifulSoup

app = typer.Typer(no_args_is_help=True)
httpbin_app = typer.Typer(help="Uptime monitor for httpbin.org")
app.add_typer(httpbin_app, name="httpbin")


DEFAULT_URL = "https://httpbin.org/"
DEFAULT_LOG_PATH = os.getenv("UPTIME_LOG_PATH", "/data/httpbin.ndjson")
DEFAULT_INTERVAL = int(os.getenv("UPTIME_INTERVAL_SECONDS", "60"))
DEFAULT_TIMEOUT = int(os.getenv("UPTIME_TIMEOUT_SECONDS", "10"))


@dataclass
class Record:
    ts: datetime
    target: str
    url: str
    ok: bool
    reason: str
    status_code: Optional[int]
    content_type: Optional[str]
    elapsed_ms: Optional[float]

    def to_json(self) -> Dict[str, Any]:
        return {
            "ts": self.ts.isoformat(),
            "target": self.target,
            "url": self.url,
            "ok": self.ok,
            "reason": self.reason,
            "status_code": self.status_code,
            "content_type": self.content_type,
            "elapsed_ms": self.elapsed_ms,
        }

    @staticmethod
    def from_json(obj: Dict[str, Any]) -> "Record":
        ts = datetime.fromisoformat(obj["ts"])
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        return Record(
            ts=ts,
            target=obj.get("target", "httpbin"),
            url=obj.get("url", DEFAULT_URL),
            ok=bool(obj.get("ok", False)),
            reason=obj.get("reason", ""),
            status_code=obj.get("status_code"),
            content_type=obj.get("content_type"),
            elapsed_ms=obj.get("elapsed_ms"),
        )


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def check_httpbin(
    url: str = DEFAULT_URL,
    timeout: int = DEFAULT_TIMEOUT,
) -> Record:
    start = time.perf_counter()
    status_code = None
    content_type = None
    ok = False
    reason = "unknown"

    try:
        r = requests.get(
            url,
            timeout=timeout,
            headers={"User-Agent": "uptime-checker/0.1"},
        )
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        status_code = r.status_code
        content_type = r.headers.get("Content-Type")

        if r.status_code != 200:
            ok = False
            reason = f"status_{r.status_code}"
            return Record(
                ts=_now_utc(),
                target="httpbin",
                url=url,
                ok=ok,
                reason=reason,
                status_code=status_code,
                content_type=content_type,
                elapsed_ms=round(elapsed_ms, 2),
            )

        # Checagem simples de header
        if not content_type or "text/html" not in content_type.lower():
            ok = False
            reason = "content_type_unexpected"
            return Record(
                ts=_now_utc(),
                target="httpbin",
                url=url,
                ok=ok,
                reason=reason,
                status_code=status_code,
                content_type=content_type,
                elapsed_ms=round(elapsed_ms, 2),
            )

        # Checagem de HTML com BeautifulSoup
        soup = BeautifulSoup(r.text, "html.parser")
        title = (soup.title.string or "").strip() if soup.title else ""

        if "httpbin" in title.lower():
            ok = True
            reason = "title_match"
        elif soup.select_one("#swagger-ui"):
            ok = True
            reason = "swagger_ui_present"
        else:
            ok = False
            reason = "html_unexpected"

        return Record(
            ts=_now_utc(),
            target="httpbin",
            url=url,
            ok=ok,
            reason=reason,
            status_code=status_code,
            content_type=content_type,
            elapsed_ms=round(elapsed_ms, 2),
        )

    except requests.RequestException as e:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        ok = False
        reason = f"exception:{type(e).__name__}"
        return Record(
            ts=_now_utc(),
            target="httpbin",
            url=url,
            ok=ok,
            reason=reason,
            status_code=status_code,
            content_type=content_type,
            elapsed_ms=round(elapsed_ms, 2),
        )


def append_record(path: str, record: Record) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record.to_json(), ensure_ascii=False) + "\n")


def read_records(path: str) -> List[Record]:
    if not os.path.exists(path):
        return []
    out: List[Record] = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                out.append(Record.from_json(obj))
            except json.JSONDecodeError:
                # ignora linha quebrada
                continue
    out.sort(key=lambda r: r.ts)
    return out


def compute_uptime(records: List[Record]) -> Tuple[int, int, float]:
    total = len(records)
    up = sum(1 for r in records if r.ok)
    pct = (up / total * 100.0) if total else 0.0
    return up, total, pct


def filter_since(records: List[Record], since: datetime) -> List[Record]:
    return [r for r in records if r.ts >= since]


def downtime_intervals(records: List[Record]) -> List[Tuple[datetime, Optional[datetime]]]:
    """
    Retorna lista de (start, end). end None = ainda em downtime.
    end é o timestamp do primeiro "up" após a queda (aproximação por amostragem).
    """
    intervals: List[Tuple[datetime, Optional[datetime]]] = []
    in_down = False
    start: Optional[datetime] = None

    for r in records:
        if not r.ok and not in_down:
            in_down = True
            start = r.ts
        elif r.ok and in_down:
            in_down = False
            if start:
                intervals.append((start, r.ts))
            start = None

    if in_down and start:
        intervals.append((start, None))

    return intervals


def fmt_dt(dt: Optional[datetime]) -> str:
    if dt is None:
        return "ongoing"
    return dt.astimezone(timezone.utc).isoformat()


def fmt_duration(start: datetime, end: Optional[datetime]) -> str:
    if end is None:
        delta = _now_utc() - start
    else:
        delta = end - start
    seconds = int(delta.total_seconds())
    if seconds < 60:
        return f"{seconds}s"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m"
    hours = minutes // 60
    if hours < 48:
        return f"{hours}h"
    days = hours // 24
    return f"{days}d"


def print_report(log_path: str) -> None:
    records = read_records(log_path)
    now = _now_utc()
    week_cutoff = now - timedelta(days=7)

    last_week = filter_since(records, week_cutoff)

    up_w, total_w, pct_w = compute_uptime(last_week)
    up_all, total_all, pct_all = compute_uptime(records)

    first_ts = records[0].ts.isoformat() if records else "n/a"
    last_ts = records[-1].ts.isoformat() if records else "n/a"

    typer.echo("=== httpbin uptime report ===")
    typer.echo(f"Log: {log_path}")
    typer.echo(f"Samples (overall): {total_all}")
    typer.echo(f"First sample: {first_ts}")
    typer.echo(f"Last sample:  {last_ts}")
    typer.echo("")
    typer.echo("--- Last 7 days ---")
    typer.echo(f"Up: {up_w}/{total_w}  ->  {pct_w:.2f}%")
    typer.echo("")
    typer.echo("--- Since start ---")
    typer.echo(f"Up: {up_all}/{total_all}  ->  {pct_all:.2f}%")


def print_downtime_log(log_path: str) -> None:
    records = read_records(log_path)
    intervals = downtime_intervals(records)

    typer.echo("=== httpbin downtime intervals ===")
    typer.echo(f"Log: {log_path}")
    if not intervals:
        typer.echo("No downtime detected in the current dataset.")
        return

    for start, end in intervals:
        typer.echo(
            f"- start={fmt_dt(start)}  end={fmt_dt(end)}  duration~{fmt_duration(start, end)}"
        )


def sleep_until_next_tick(interval: int) -> None:
    """
    Alinha o loop ao 'clock' do sistema para evitar drift.
    """
    now = time.time()
    remainder = now % interval
    to_sleep = interval - remainder
    if to_sleep < 0:
        to_sleep = interval
    time.sleep(to_sleep)


@httpbin_app.callback(invoke_without_command=True)
def httpbin_callback(
    ctx: typer.Context,
    log_path: str = typer.Option(DEFAULT_LOG_PATH, "--log-path", help="Path to NDJSON log"),
):
    """
    Sem subcomando, imprime o relatório.
    """
    if ctx.invoked_subcommand is None:
        print_report(log_path)


@httpbin_app.command("run")
def httpbin_run(
    url: str = typer.Option(DEFAULT_URL, "--url", help="Target URL"),
    log_path: str = typer.Option(DEFAULT_LOG_PATH, "--log-path", help="Path to NDJSON log"),
    interval: int = typer.Option(DEFAULT_INTERVAL, "--interval", help="Check interval in seconds"),
    timeout: int = typer.Option(DEFAULT_TIMEOUT, "--timeout", help="HTTP timeout in seconds"),
):
    """
    Loop de monitoramento.
    """
    typer.echo(f"Starting monitor: {url}")
    typer.echo(f"Interval: {interval}s | Timeout: {timeout}s")
    typer.echo(f"Log: {log_path}")

    # primeira amostra imediatamente
    rec = check_httpbin(url=url, timeout=timeout)
    append_record(log_path, rec)

    while True:
        sleep_until_next_tick(interval)
        rec = check_httpbin(url=url, timeout=timeout)
        append_record(log_path, rec)


@httpbin_app.command("log")
def httpbin_log(
    log_path: str = typer.Option(DEFAULT_LOG_PATH, "--log-path", help="Path to NDJSON log"),
):
    """
    Mostra intervalos de downtime.
    """
    print_downtime_log(log_path)


@app.command("version")
def version():
    typer.echo("uptime-checker 0.1.0")


if __name__ == "__main__":
    app()