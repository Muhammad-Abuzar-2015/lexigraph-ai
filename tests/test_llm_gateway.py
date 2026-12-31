"""The gateway against a local stand-in for a hosted provider: same routes, status codes and error texts, no network."""
import json
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from core import llm
from core.settings import Settings

OLD, NEW = "llama-3.1-8b-instant", "openai/gpt-oss-20b"


@contextmanager
def provider(answer):
    seen = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            seen.append(body)
            status, out = answer(body, len(seen))
            data = json.dumps(out).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{srv.server_port}/openai/v1", seen
    finally:
        srv.shutdown()


def ok(body, text='[{"ok": true}]'):
    return 200, {"id": "x", "object": "chat.completion", "created": 1, "model": body["model"],
                 "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
                 "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18}}


def error(status, message, code):
    return status, {"error": {"message": message, "type": "invalid_request_error", "code": code}}


def gateway(url, model=NEW):
    return llm.LLMGateway(Settings(llm_provider="openai_compatible", llm_api_key="test-key", llm_base_url=url, llm_model=model))


def gone(body, n):
    return error(404, f"The model `{body['model']}` does not exist or you do not have access to it.", "model_not_found") if body["model"] == OLD else ok(body)


def test_withdrawn_model_is_replaced_and_disclosed(monkeypatch):
    with provider(gone) as (url, seen):
        monkeypatch.setitem(llm.REPLACED_BY, url.split("//")[1].split("/")[0], {OLD: NEW})
        gw = gateway(url, OLD)
        assert gw.invoke_json("classify", "sys", "user", list[dict]) == [{"ok": True}]
        gw.invoke_json("classify", "sys", "user", list[dict])
        assert [b["model"] for b in seen] == [OLD, NEW, NEW]
        assert seen[1]["reasoning_effort"] == "low" and "reasoning_effort" not in seen[0]
        assert gw.info()["model"] == NEW and OLD in gw.notice and NEW in gw.notice


def test_unknown_model_is_a_clear_configuration_error():
    with provider(gone) as (url, seen):
        with pytest.raises(llm.LLMConfigError, match="LLM_MODEL"):
            gateway(url, OLD).invoke_text("classify", "sys", "user")
        assert len(seen) == 1


def test_short_rate_limit_is_waited_out():
    def answer(body, n):
        return error(429, "Rate limit reached for model `x` on tokens per minute (TPM): Limit 8000, Used 7900, Requested 900. Please try again in 300ms.",
                     "rate_limit_exceeded") if n == 1 else ok(body)

    with provider(answer) as (url, seen):
        started = time.monotonic()
        text, usage = gateway(url).invoke_text("classify", "sys", "user")
        assert time.monotonic() - started >= 0.75 and len(seen) == 2
        assert usage["token_source"] == "provider" and usage["prompt_tokens"] == 11


def test_used_up_daily_allowance_stops_at_once_and_sends_nothing_more():
    with provider(lambda b, n: error(429, "Rate limit reached on requests per day (RPD). Please try again in 14m24s.", "rate_limit_exceeded")) as (url, seen):
        gw = gateway(url)
        for _ in range(3):
            with pytest.raises(llm.LLMQuotaError, match="15 minutes"):
                gw.invoke_text("classify", "sys", "user")
        assert len(seen) == 1


def test_oversized_request_asks_for_a_shorter_reply():
    def answer(body, n):
        room = body.get("max_completion_tokens") or body.get("max_tokens")
        return error(413, f"Request too large on tokens per minute (TPM): Limit 8000, Requested {5000 + room}, please reduce your message size.",
                     "rate_limit_exceeded") if 5000 + room > 8000 else ok(body)

    with provider(answer) as (url, seen):
        gateway(url).invoke_text("classify", "sys", "user")
        assert len(seen) == 2


@pytest.mark.parametrize("text,seconds", [("try again in 7.66s", 7.66), ("try again in 2m59.5s", 179.5), ("try again in 1h2m3s", 3723),
                                          ("try again in 14m", 840), ("try again in 250ms", 0.25), ("slow down", 10)])
def test_wait_is_read_from_the_provider(text, seconds):
    assert llm._retry_after(Exception(), text) == pytest.approx(seconds)


def test_waiting_for_the_provider_does_not_time_a_step_out(monkeypatch):
    from core.runtime import current_node, current_workflow
    from graph import nodes
    from graph.nodes import NodeTimeout, instrumented

    monkeypatch.setattr(nodes, "emit", lambda *a, **k: None)

    def slow(counted):
        def fn(state):
            for _ in range(8):
                time.sleep(0.2)
                if counted:
                    key = (current_workflow.get(), current_node.get())
                    llm._waited[key] = llm._waited.get(key, 0) + 0.2
            return {}
        return fn

    instrumented("a", None, slow(True), timeout=1)({"workflow_id": "w-wait"})
    llm.forget_waits("w-wait")
    with pytest.raises(NodeTimeout):
        instrumented("a", None, slow(False), timeout=1)({"workflow_id": "w-wait"})


def test_signing_date_and_effective_date_are_not_a_contradiction(monkeypatch):
    """Seen with a real model: gpt-oss-20b reported this pair as a high-severity conflict."""
    from agents import conflict_agent

    def clause(cid, types, quote):
        return {"id": cid, "clause_types": types, "clause_type": types[0], "evidence": {"quote": quote, "page": 1}}

    reply = '[{"clause_ids": ["c-1", "c-2"], "severity": "high", "explanation": "dates differ", "suggested_resolution": "", "confidence": 0.9}]'
    with provider(lambda b, n: ok(b, reply)) as (url, seen):
        monkeypatch.setattr(conflict_agent, "get_gateway", lambda: gateway(url))
        monkeypatch.setattr(llm, "emit", lambda *a, **k: None)
        signed, start = clause("c-1", ["Agreement Date", "Effective Date"], "made as of January 15, 2025"), clause("c-2", ["Effective Date"], "The Effective Date is February 1, 2025.")
        other = clause("c-1", ["Effective Date"], "effective as of March 1, 2025")
        assert conflict_agent.detect_conflicts({"clauses": [signed, start]})["conflicts"] == []
        assert len(conflict_agent.detect_conflicts({"clauses": [other, start]})["conflicts"]) == 1


def test_termination_only_for_breach_is_not_for_convenience():
    from agents.classification_agent import _FOR_CAUSE_ONLY, _NO_CAUSE

    def for_convenience(q):
        return not (_FOR_CAUSE_ONLY.search(q) and not _NO_CAUSE.search(q))

    assert not for_convenience("The Client may terminate this Agreement only for material breach that remains uncured for ninety (90) days.")
    assert for_convenience("The Provider may terminate this Agreement for convenience at any time upon ten (10) days' prior written notice.")
    assert for_convenience("Either party may terminate this Agreement without cause; the Client may otherwise terminate only for breach.")
