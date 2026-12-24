"""CA-08 live Groq smoke test (opt-in, skipped by default; makes ONE paid call).

    CA08_LIVE_GROQ_TEST=1 LLM_PROVIDER=groq GROQ_MODEL=<model> GROQ_API_KEY=<from a local secret source>
    LLM_TIMEOUT_SECONDS=30 LLM_MAX_RETRIES=0 pytest tests/test_career_live_groq.py -s

Uses the worker's own provider factory (llm.get_chat_model) and usage helper
(career._usage). Synthetic prompt only - no student data, no documents. The
key is never printed; only provider, model, latency and token counts are.
Never run in ordinary CI and never against production.
"""

from __future__ import annotations

import os
import time

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("CA08_LIVE_GROQ_TEST") != "1",
                                reason="CA08_LIVE_GROQ_TEST=1 not set (real, paid Groq call)")

EXPECTED = "CAMPUSAI_GROQ_LIVE_OK"


def test_one_minimal_groq_completion():
    from langchain_core.messages import HumanMessage

    import career
    from config import settings
    from llm import get_chat_model

    assert settings.LLM_PROVIDER.strip().lower() == "groq"
    assert settings.GROQ_API_KEY, "GROQ_API_KEY not available to the process"
    assert settings.LLM_MAX_RETRIES == 0, "use LLM_MAX_RETRIES=0 so a failure is never re-sent"
    model = get_chat_model().bind(max_tokens=300, reasoning_effort="low")
    started = time.perf_counter()
    reply = model.invoke([HumanMessage(content=f"Reply with exactly: {EXPECTED}")])
    usage = career._usage([reply], started)
    text = str(reply.content or "").strip()
    served = (reply.response_metadata or {}).get("model_name")
    print(f"\nLIVE GROQ: provider={usage['provider']} configured_model={usage['model']} served_model={served} "
          f"latency_ms={usage['llm_latency_ms']} input_tokens={usage['input_tokens']} "
          f"output_tokens={usage['output_tokens']} exact_match={text == EXPECTED} reply={text[:60]!r}")
    assert EXPECTED in text
    assert served == settings.GROQ_MODEL
    assert usage["input_tokens"] and usage["output_tokens"]
