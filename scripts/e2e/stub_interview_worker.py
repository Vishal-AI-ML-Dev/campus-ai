"""Deterministic AI-worker stand-in for the CA-09 mock-interview browser workflows.

LOCAL TESTING ONLY. Speaks the worker's interview contract (``/interview/plan``,
``/interview/turn``, ``/interview/report``) with fixed synthetic content and
WITHOUT any LLM, so no provider is contacted and nothing is paid. Replies have
the same shapes as the backend test fakes (``tests/test_mock_interview_sessions.py``
``FakeEngine`` and ``tests/test_mock_interview_reports.py`` ``FakeReporter``); the
backend still applies its full validation (evidence quotes, recomputed scores).

    python scripts/e2e/stub_interview_worker.py --port 8199 [--token <worker token>]

Point the backend at it with ``AI_WORKER_URL=http://127.0.0.1:8199``. Behaviour can be
switched at runtime (loopback only) for the outage scenario:

    POST /__mode {"mode": "ok" | "error"}   error = 502 on every interview call
    GET  /__stats                           call counts per path (no content) - lets the
                                            CA-09 M5 browser test prove that declining
                                            consent sends nothing to the worker

Binds to 127.0.0.1 only. Never logs request content.
"""

from __future__ import annotations

import argparse
import hmac
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STATE = {"mode": "ok"}
CALLS: dict[str, int] = {}
LOCK = threading.Lock()
TOKEN = ""
QUESTION_BUDGET = 3
USAGE = {"provider": "stub", "model": "stub-0", "llm_calls": 1, "input_tokens": 0,
         "output_tokens": 0, "tokens_reported": 1, "tokens_unreported": 0}

RUBRICS = {
    "hr-v1": [("relevance", "Relevance", 0.25), ("structure", "Structure", 0.20),
              ("specificity", "Specific examples", 0.20), ("communication", "Communication", 0.20),
              ("self_awareness", "Self-awareness", 0.15)],
    "technical-v1": [("technical_accuracy", "Technical accuracy", 0.35), ("depth", "Depth", 0.25),
                     ("problem_solving", "Problem solving", 0.15), ("communication", "Communication", 0.15),
                     ("relevance", "Relevance", 0.10)],
}
TOPICS = ["Introduction", "Teamwork", "Career goals"]


def plan(_payload: dict) -> dict:
    return {
        "plan": {"version": 1, "planner": "stub", "question_budget": QUESTION_BUDGET,
                 "topics": [{"name": t, "source": "intro" if i == 0 else "general"}
                            for i, t in enumerate(TOPICS)]},
        "provider": "stub", "usage": USAGE,
    }


def turn(payload: dict) -> dict:
    transcript = payload.get("transcript") or []
    seq = len(transcript) + 1
    if not transcript:
        return {"action": "opening", "level": "medium", "provider": "stub", "usage": USAGE,
                "question": {"seq": 1, "topic": TOPICS[0], "is_follow_up": False,
                             "text": "Hello, I am your practice interviewer.\n\nTell me about yourself."}}
    evaluation = {"coverage": "full", "depth": 3, "source": "llm"}
    answered = sum(1 for t in transcript if t.get("answer") is not None)
    if answered >= QUESTION_BUDGET:
        return {"action": "end", "evaluation": evaluation, "level": "medium", "provider": "stub",
                "usage": USAGE, "closing_message": "Thank you, that is the end of this practice interview.",
                "end_reason": "question_budget_reached"}
    topic = TOPICS[min(answered, len(TOPICS) - 1)]
    return {"action": "next_topic", "evaluation": evaluation, "level": "medium", "provider": "stub",
            "usage": USAGE, "question": {"seq": seq, "topic": topic, "is_follow_up": False,
                                         "text": f"Practice question {seq}: tell me about {topic.lower()}."}}


def report(payload: dict) -> dict:
    version = "technical-v1" if (payload.get("config") or {}).get("interview_type") == "technical" else "hr-v1"
    rubric = RUBRICS[version]
    questions = []
    for t in payload.get("transcript") or []:
        answer = t.get("answer")
        if answer is None:
            questions.append({"seq": t["seq"], "status": "no_answer", "feedback": "No answer given.",
                              "scores": {k: {"score": 0, "evidence": ""} for k, _, _ in rubric}})
        else:
            quote = answer[:20]
            questions.append({"seq": t["seq"], "status": "scored", "feedback": "Clear answer.",
                              "scores": {k: {"score": 3, "evidence": quote} for k, _, _ in rubric}})
    first = next((t for t in payload.get("transcript") or [] if t.get("answer")), None)
    strengths = ([{"text": "Gave a concrete example.", "seq": first["seq"], "evidence": first["answer"][:10]}]
                 if first else [])
    return {
        "rubric_version": version,
        "overall_score": 0,  # the backend recomputes every aggregate
        "categories": [{"key": k, "label": label, "weight": w, "description": "Synthetic category.",
                        "score": 0, "assessed": 0} for k, label, w in rubric],
        "questions": questions,
        "strengths": strengths,
        "weaknesses": [{"text": "Add measurable results to your examples.", "seq": None, "evidence": ""}],
        "recommendations": ["Use the STAR structure.", "Quantify your results."],
        "provider": "stub", "usage": USAGE,
    }


ROUTES = {"/interview/plan": plan, "/interview/turn": turn, "/interview/report": report}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_a):  # no request content in logs
        pass

    def _send(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802
        if self.path == "/health":
            return self._send(200, {"status": "healthy"})
        if self.path == "/__stats":
            with LOCK:
                return self._send(200, {"calls": dict(CALLS)})
        self._send(404, {"detail": "not stubbed"})

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        if self.path == "/__mode":
            with LOCK:
                STATE["mode"] = json.loads(raw or b"{}").get("mode", STATE["mode"])
                return self._send(200, dict(STATE))
        if TOKEN and not hmac.compare_digest(self.headers.get("X-Worker-Token", ""), TOKEN):
            return self._send(401, {"detail": "invalid worker token"})
        handler = ROUTES.get(self.path)
        if handler is None:
            return self._send(404, {"detail": "not stubbed"})
        with LOCK:
            mode = STATE["mode"]
            CALLS[self.path] = CALLS.get(self.path, 0) + 1
        if mode == "error":
            return self._send(502, {"detail": "LLM call failed"})
        self._send(200, handler(json.loads(raw or b"{}")))


def main() -> None:
    global TOKEN
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--port", type=int, default=8199)
    p.add_argument("--token", default="")
    a = p.parse_args()
    TOKEN = a.token
    server = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    server.daemon_threads = True
    print(f"stub interview worker on 127.0.0.1:{a.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
