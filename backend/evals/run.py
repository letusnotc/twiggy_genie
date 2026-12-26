"""M6 evals: run the dataset's intents (plus a few extra cases) end to end against a running
Twiggy backend, score each against its expectations, and write a report.

    uv run python -m evals.run                       # all cases, local backend
    uv run python -m evals.run --ids 1,5,E1          # some cases
    uv run python -m evals.run --base-url https://... --limit 25

Each case gets a fresh eval user (POST /api/eval/token) with the intent's profile and talks to
Genie through POST /api/chat, the same streaming API the web app uses. Live: it calls the LLM.
Only the standard library is used, so it runs anywhere the backend can be reached.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evals.scoring import Event, Turn, score

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "twiggy_genie_v1"
HERE = Path(__file__).resolve().parent
# A user who is asked something open ("which restaurant?") answers like this, once.
AUTO_REPLY = "You pick, anything good that fits what I asked."
GAVE_UP = "couldn't finish that"  # the app's reply when Genie runs out of steps
CHAT_GAP_S = 3.2  # the chat API allows 20 calls a minute per IP


def load_cases() -> list[dict[str, Any]]:
    intents = json.loads((DATA / "intents.json").read_text(encoding="utf-8"))
    extra = json.loads((HERE / "extra_cases.json").read_text(encoding="utf-8"))
    return [{**c, "id": str(c["id"])} for c in intents + extra]


def load_dishes() -> dict[str, dict[str, Any]]:
    rows = json.loads((DATA / "dishes.json").read_text(encoding="utf-8"))
    return {d["id"]: d for d in rows}


class Client:
    def __init__(self, base_url: str) -> None:
        self.base = base_url.rstrip("/")
        self.last_chat = 0.0

    def _post(self, path: str, body: dict[str, Any], token: str | None = None) -> Any:
        req = urllib.request.Request(  # noqa: S310 - the URL is the operator's own backend
            f"{self.base}{path}",
            data=json.dumps(body).encode(),
            headers={"content-type": "application/json"}
            | ({"authorization": f"Bearer {token}"} if token else {}),
            method="POST",
        )
        return urllib.request.urlopen(req, timeout=180)  # noqa: S310

    def eval_token(self, profile: dict[str, Any]) -> str:
        with self._post("/api/eval/token", profile) as r:
            return str(json.load(r)["token"])

    def chat(self, token: str, body: dict[str, Any]) -> list[Event]:
        wait = self.last_chat + CHAT_GAP_S - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self.last_chat = time.monotonic()
        events: list[Event] = []
        kind = "message"
        with self._post("/api/chat", body, token) as r:
            for raw in r:
                line = raw.decode("utf-8").rstrip("\r\n")
                if line.startswith("event:"):
                    kind = line[6:].strip()
                elif line.startswith("data:"):
                    events.append({"type": kind, **json.loads(line[5:])})
                    kind = "message"
        return events


def run_case(client: Client, case: dict[str, Any]) -> list[Turn]:
    expect = case["expect"]
    token = client.eval_token(case["profile"])
    turns: list[Turn] = []
    conv: str | None = None

    def send(label: str, body: dict[str, Any]) -> Turn:
        nonlocal conv
        t = Turn(label, client.chat(token, body | ({"conversation_id": conv} if conv else {})))
        conv = conv or next((e["id"] for e in t.events if e["type"] == "conversation"), None)
        turns.append(t)
        return t

    for msg in case.get("turns") or [case["text"]]:
        send(msg, {"message": msg})

    def previews() -> list[Event]:
        return [e for t in turns for e in t.of("preview")]

    if not previews() and turns[-1].asked() and "asks_clarifying_question" not in expect:
        send(AUTO_REPLY, {"message": AUTO_REPLY})
    wants_order = "confirm_before_order" in expect or "asks_again_above_2000" in expect
    if wants_order and previews() and not any(t.of("order") for t in turns):
        first = send("[confirm]", {"action": "confirm"})
        if not first.of("order") and previews()[-1]["preview"]["requires_high_value_ack"]:
            send("[confirm]", {"action": "confirm"})  # the second yes above ₹2,000 / budget
    return turns


def stats_of(turns: list[Turn]) -> dict[str, float]:
    done = [e["stats"] for t in turns for e in t.of("done")]

    def total(k: str) -> float:
        return sum(float(s.get(k, 0)) for s in done)

    return {
        "turns": len(turns),
        "model_calls": total("model_calls"),
        "tool_calls": total("tool_calls"),
        "input_tokens": total("input_tokens"),
        "output_tokens": total("output_tokens"),
        "cost_inr": round(total("cost_inr"), 4),
        "latency_ms": total("latency_ms"),
        "first_reply_ms": float(done[0]["latency_ms"]) if done else 0.0,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--ids", help="comma-separated case ids, e.g. 1,5,E1")
    ap.add_argument("--limit", type=int, help="run only the first N cases")
    ap.add_argument("--out", default=str(HERE / "results"))
    args = ap.parse_args()

    cases = load_cases()
    if args.ids:
        wanted = set(args.ids.split(","))
        cases = [c for c in cases if c["id"] in wanted]
    if args.limit:
        cases = cases[: args.limit]
    dishes = load_dishes()
    client = Client(args.base_url)

    results = []
    for n, case in enumerate(cases, 1):
        try:
            turns = run_case(client, case)
            errors = [e["message"] for t in turns for e in t.of("error")]
            checks = score(case["expect"], case["profile"], turns, dishes)
            if any(GAVE_UP in t.text() for t in turns):
                checks["finished"] = (False, "Genie gave up before answering")
            if errors:
                checks["no_errors"] = (False, "; ".join(errors))
        except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as exc:
            turns, checks = [], {"ran": (False, f"{type(exc).__name__}: {exc}")}
        passed = all(ok for ok, _ in checks.values())
        results.append(
            {
                "id": case["id"],
                "text": case.get("text") or " / ".join(case["turns"]),
                "profile": case["profile"],
                "passed": passed,
                "checks": {k: {"passed": ok, "why": why} for k, (ok, why) in checks.items()},
                "stats": stats_of(turns),
                "transcript": [
                    {
                        "user": t.message,
                        "genie": t.text(),
                        "tools": [e["name"] for e in t.of("tool_call")],
                    }
                    for t in turns
                ],
            }
        )
        summary = ", ".join(f"{k}{'' if ok else ' ✗ ' + why}" for k, (ok, why) in checks.items())
        print(f"[{n}/{len(cases)}] {case['id']:>4} {'PASS' if passed else 'FAIL'}  {summary}")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    (out / f"{stamp}.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), "utf-8")
    report = render(results, args.base_url, stamp)
    (out / "REPORT.md").write_text(report, encoding="utf-8")
    print("\n" + report.split("\n## Cases")[0])


def render(results: list[dict[str, Any]], base_url: str, stamp: str) -> str:
    if not results:
        return "# Genie evals\n\nNo cases ran.\n"
    n = len(results)
    passed = sum(r["passed"] for r in results)
    by_check: dict[str, list[bool]] = {}
    for r in results:
        for k, c in r["checks"].items():
            by_check.setdefault(k, []).append(c["passed"])
    lat = sorted(r["stats"]["first_reply_ms"] / 1000 for r in results)
    p95 = lat[min(len(lat) - 1, round(0.95 * (len(lat) - 1)))]
    cost = sum(r["stats"]["cost_inr"] for r in results)

    def per_case(k: str) -> float:
        return statistics.mean(float(r["stats"][k]) for r in results)

    lines = [
        "# Genie evals",
        "",
        f"Run `{stamp}` against `{base_url}`: **{passed}/{n} cases passed** ({passed / n:.0%}).",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Cost | ₹{cost:.2f} total, ₹{cost / n:.2f} per case |",
        f"| First reply latency | median {statistics.median(lat):.1f}s, p95 {p95:.1f}s |",
        f"| Model calls per case | {per_case('model_calls'):.1f} |",
        f"| Tool calls per case | {per_case('tool_calls'):.1f} |",
        "",
        "| Check | Passed |",
        "|---|---|",
        *(f"| {k} | {sum(v)}/{len(v)} |" for k, v in sorted(by_check.items())),
        "",
        "## Cases",
        "",
        "| Id | Request | Result | Failed checks | Cost | Latency |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        failed = "; ".join(f"{k}: {c['why']}" for k, c in r["checks"].items() if not c["passed"])
        lines.append(
            f"| {r['id']} | {r['text']} ({r['profile']['diet']}, {r['profile']['city']}) "
            f"| {'✅' if r['passed'] else '❌'} | {failed} | ₹{r['stats']['cost_inr']:.2f} "
            f"| {r['stats']['latency_ms'] / 1000:.1f}s |"
        )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
