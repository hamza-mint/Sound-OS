"""Unit tests for intent_parser.llm_fallback validation and caching (no Ollama server needed)."""
from intent_parser import llm_fallback


def test_validate_normalizes_case_and_aliases():
    assert llm_fallback._validate({"intent": "open_app", "params": {"app": "Firefox"}}) == (
        "open_app", {"app": "firefox"}
    )
    assert llm_fallback._validate({"intent": "open_app", "params": {"app": "المتصفح"}}) == (
        "open_app", {"app": "firefox"}
    )
    assert llm_fallback._validate({"intent": "open_folder", "params": {"folder": "Downloads"}}) == (
        "open_folder", {"folder": "downloads"}
    )


def test_validate_allows_optional_empty_params_and_blocks_dangerous():
    assert llm_fallback._validate({"intent": "create_file", "params": {"name": ""}}) == ("create_file", {})
    assert llm_fallback._validate({"intent": "play_media", "params": {}}) == ("play_media", {})
    assert llm_fallback._validate({"intent": "shutdown", "params": {}}) is None
    assert llm_fallback._validate({"intent": "delete_file", "params": {"name": "a.txt"}}) is None
    assert llm_fallback._validate({"intent": "open_app", "params": {"app": "unknown_app"}}) is None


def test_ask_llm_ex_caches_responses(monkeypatch):
    llm_fallback._CACHE.clear()
    calls = 0

    def fake_ollama(prompt_text, timeout):
        nonlocal calls
        calls += 1
        return {"intent": "volume_up", "params": {}}

    monkeypatch.setattr(llm_fallback, "_call_ollama", fake_ollama)
    monkeypatch.setattr(llm_fallback, "_down_until", 0.0)

    r1 = llm_fallback.ask_llm_ex("ارفع الصوت شوية", quiet=True)
    r2 = llm_fallback.ask_llm_ex("ارفع الصوت شوية", quiet=True)
    assert r1 == ("ok", ("volume_up", {}))
    assert r2 == ("ok", ("volume_up", {}))
    assert calls == 1


def test_cloud_api_config_and_call(monkeypatch):
    import io
    import json
    import urllib.request

    monkeypatch.setenv("SOUNDOS_LLM_API_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("SOUNDOS_LLM_API_KEY", "test_key_123")
    monkeypatch.setenv("SOUNDOS_MODEL", "llama-3.1-8b-instant")

    ok, msg = llm_fallback.status()
    assert ok is True
    assert "Cloud API" in msg

    class FakeResp(io.BytesIO):
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=20):
        assert req.full_url == "https://api.groq.com/openai/v1/chat/completions"
        assert req.get_header("Authorization") == "Bearer test_key_123"
        payload = json.dumps({
            "choices": [{"message": {"content": '{"intent": "open_app", "params": {"app": "firefox"}}'}}]
        }).encode()
        return FakeResp(payload)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    out = llm_fallback._call_ollama("test prompt", timeout=5)
    assert out == {"intent": "open_app", "params": {"app": "firefox"}}


def test_cloud_api_key_autodetect_and_errors(monkeypatch):
    import io
    import json
    import urllib.error
    import urllib.request

    monkeypatch.delenv("SOUNDOS_LLM_API_URL", raising=False)
    monkeypatch.delenv("SOUNDOS_MODEL", raising=False)
    monkeypatch.setenv("SOUNDOS_LLM_API_KEY", "gsk_demo_key")
    cfg = llm_fallback._api_config()
    assert cfg[0] == "https://api.groq.com/openai/v1/chat/completions"

    monkeypatch.setenv("SOUNDOS_LLM_API_KEY", "AIzaSyDemoKey")
    cfg2 = llm_fallback._api_config()
    assert "generativelanguage.googleapis.com" in cfg2[0]

    monkeypatch.setenv("SOUNDOS_LLM_API_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("SOUNDOS_LLM_API_KEY", "")
    ok, msg = llm_fallback.status()
    assert ok is False and "missing" in msg.lower()

    # HTTP 400 with response_format -> retries cleanly without response_format
    monkeypatch.setenv("SOUNDOS_LLM_API_KEY", "gsk_demo_key")
    calls = []

    class FakeResp(io.BytesIO):
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=10):
        body = json.loads(req.data.decode())
        calls.append("response_format" in body)
        if "response_format" in body:
            raise urllib.error.HTTPError(req.full_url, 400, "Bad Request", {}, None)
        return FakeResp(json.dumps({
            "choices": [{"message": {"content": '{"intent": "unmute", "params": {}}'}}]
        }).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    out = llm_fallback._call_ollama("prompt", timeout=5)
    assert calls == [True, False]
    assert out == {"intent": "unmute", "params": {}}
