"""AI coach client: request building, answer parsing, errors. No network."""
import pytest

import ai_coach
import coach_api
from coach_api import ApiCoachProvider, CoachError

CONTEXT = {"stats": {"total": 3}, "recent_jumps": [], "training_log": [],
           "recommendations": [], "safety": []}


class Fake:
    """Records the request and returns a canned answer."""
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def __call__(self, url, headers, body):
        self.calls.append((url, headers, body))
        return self.answer


ANTHROPIC = {"content": [{"type": "text", "text": "Rest 48 h."}]}
OPENAI = {"choices": [{"message": {"content": "Rest 48 h."}}]}


def test_key_prefix_decides_format():
    assert coach_api.detect_format("sk-ant-abc") == "anthropic"
    assert coach_api.detect_format("sk-proj-abc") == "openai"
    assert coach_api.detect_format("sk-ant-abc", "openai") == "openai"


@pytest.mark.parametrize("fmt,url,expected", [
    ("anthropic", None, "https://api.anthropic.com/v1/messages"),
    ("anthropic", "https://x.io", "https://x.io/v1/messages"),
    ("anthropic", "https://x.io/v1/", "https://x.io/v1/messages"),
    ("openai", None, "https://api.openai.com/v1/chat/completions"),
    ("openai", "http://localhost:11434/v1", "http://localhost:11434/v1/chat/completions"),
    ("openai", "https://x.io/v1/chat/completions", "https://x.io/v1/chat/completions"),
])
def test_endpoint(fmt, url, expected):
    assert coach_api.endpoint(fmt, url) == expected


def test_anthropic_request_and_answer():
    fake = Fake(ANTHROPIC)
    p = ApiCoachProvider("sk-ant-secret", transport=fake)
    assert p.ask("SYS", [{"role": "user", "content": "hi"}]) == "Rest 48 h."
    url, headers, body = fake.calls[0]
    assert headers["x-api-key"] == "sk-ant-secret" and body["system"] == "SYS"
    assert body["messages"] == [{"role": "user", "content": "hi"}]


def test_openai_request_and_answer():
    fake = Fake(OPENAI)
    p = ApiCoachProvider("sk-abc", "https://my.host/v1", "my-model", transport=fake)
    assert p.ask("SYS", [{"role": "user", "content": "hi"}]) == "Rest 48 h."
    url, headers, body = fake.calls[0]
    assert url == "https://my.host/v1/chat/completions"
    assert headers["authorization"] == "Bearer sk-abc" and body["model"] == "my-model"
    assert body["messages"][0] == {"role": "system", "content": "SYS"}


@pytest.mark.parametrize("bad", [{}, {"choices": []}, {"choices": [{"message": {"content": ""}}]}])
def test_bad_answers_raise_friendly_error(bad):
    p = ApiCoachProvider("sk-abc", transport=Fake(bad))
    with pytest.raises(CoachError):
        p.ask("s", [{"role": "user", "content": "q"}])


def test_provider_sends_data_and_history_in_valid_order():
    fake = Fake(ANTHROPIC)
    llm = ai_coach.LlmProvider(ApiCoachProvider("sk-ant-k", transport=fake))
    history = [{"role": "assistant", "text": "stray"}, {"role": "user", "text": "q1"},
               {"role": "assistant", "text": "a1"}]
    assert llm.reply("q2", CONTEXT, history) == "Rest 48 h."
    _, _, body = fake.calls[0]
    assert "<DATA>" in body["system"] and '"total": 3' in body["system"]
    roles = [m["role"] for m in body["messages"]]
    assert roles == ["user", "assistant", "user"]           # stray leading turn dropped
    assert body["messages"][-1]["content"] == "q2"


def test_no_key_means_summary_provider(monkeypatch=None):
    import os
    os.environ.pop("COACH_API_KEY", None)
    assert isinstance(ai_coach.get_provider(), ai_coach.DataSummaryProvider)
    os.environ["COACH_API_KEY"] = "sk-ant-x"
    try:
        p = ai_coach.get_provider()
        assert p.is_ai and "claude" in p.name
    finally:
        os.environ.pop("COACH_API_KEY")


def test_rate_limit():
    rl = ai_coach.RateLimit(2)
    assert rl.allow(1) and rl.allow(1) and not rl.allow(1)
    assert rl.allow(2)                                       # other users unaffected
