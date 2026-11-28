"""build 2026-11-29.1 の反証2回目で見つかった不具合の再現（PDF読み取りの stream・ai_client 側）

4. 応答の本文に U+2028 / U+2029 / U+0085 が入ると、行の区切りと誤って本文が捨てられる
   （requests の iter_lines は str.splitlines で割る。SSE の行の区切りは改行だけ）
5. message_delta の usage に null が来ると、message_start の入力トークン数が0で上書きされる
実APIは呼ばない（requests.post を差し替え）。
"""
import io
import json

import pytest

import ai_client

GOOD = {
    "property_name": "検証邸 （別棟）", "structure": "在来木造", "floors": 2, "total_floor_area_m2": 105.0,
    "floor_areas": {"1階": 55.0, "2階": 50.0}, "building_area_m2": 58.0, "perimeter_m": 32.0,
    "rooms": [{"name": "LDK\u0085洋室", "floor": "1階", "area_m2": 30.0, "perimeter_m": 22.5}],
    "fittings": [], "roof": {"type": "切妻 ", "pitch": "4寸", "area_m2": 70.0},
    "exterior_wall_area_m2": 180.0, "notes": ["寸法線から計算 しました"], "confidence": "high",
    "source_pages": [1], "built_ins": [],
}


def _pdf() -> bytes:
    from pypdf import PdfWriter
    w = PdfWriter()
    w.add_blank_page(width=595, height=842)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


@pytest.fixture
def secrets(monkeypatch):
    values = {"ANTHROPIC_API_KEY": "sk-test"}
    monkeypatch.setattr(ai_client, "_get_secret", lambda key: values.get(key, ""))
    return values


class _SseBytes:
    """本物と同じく、バイト列を任意の位置で区切って返す（日本語の途中・行の途中でも切れる）"""
    def __init__(self, events, chunk=7):
        self.status_code = 200
        self.headers = {"content-type": "text/event-stream; charset=utf-8"}
        self.encoding = None
        raw = "".join(f"event: {e['type']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n" for e in events)
        self._bytes = raw.encode("utf-8")
        self._chunk = chunk
        self.text = raw

    def iter_content(self, chunk_size=None, decode_unicode=False):
        for i in range(0, len(self._bytes), self._chunk):
            yield self._bytes[i:i + self._chunk]

    def iter_lines(self, decode_unicode=False, **kw):   # 使わない（使うと U+2028 で行が割れる）
        yield from self._bytes.decode("utf-8").splitlines()

    def close(self):
        pass


def _events(text, delta_usage):
    return [
        {"type": "message_start", "message": {"model": "claude-fable-5-2", "content": [], "stop_reason": None,
                                              "usage": {"input_tokens": 4321, "output_tokens": 1}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text[:50]}},
        {"type": "ping"},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text[50:]}},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": delta_usage},
        {"type": "message_stop"},
    ]


def _install(monkeypatch, resp):
    calls = []

    def fake(url, json=None, headers=None, timeout=None, stream=False, **kw):
        calls.append(stream)
        return resp
    monkeypatch.setattr(ai_client.requests, "post", fake)
    return calls


@pytest.mark.parametrize("chunk", [1, 7, 4096])
def test_line_separators_in_text_are_kept(monkeypatch, secrets, chunk):
    text = json.dumps(GOOD, ensure_ascii=False)
    calls = _install(monkeypatch, _SseBytes(_events(text, {"output_tokens": 800}), chunk=chunk))
    out = ai_client.extract_quantities_from_pdf(_pdf(), "a.pdf")
    assert len(calls) == 1 and calls[0] is True          # 再試行（料金2回分）にならない
    assert out["property_name"] == "検証邸 （別棟）" and out["rooms"][0]["name"] == "LDK\u0085洋室"
    assert out["notes"] == ["寸法線から計算 しました"]


def test_null_usage_in_message_delta_keeps_input_tokens(monkeypatch, secrets):
    text = json.dumps({**GOOD, "property_name": "検証邸"}, ensure_ascii=False)
    _install(monkeypatch, _SseBytes(_events(text, {"input_tokens": None, "output_tokens": 800,
                                                   "cache_read_input_tokens": None})))
    usage: dict = {}
    ai_client.extract_quantities_from_pdf(_pdf(), "a.pdf", usage_out=usage)
    assert usage["input_tokens"] == 4321 and usage["output_tokens"] == 800
    assert usage["cost_jpy"] == pytest.approx(round(ai_client.estimate_cost_jpy("claude-fable-5-2", 4321, 800), 1))
