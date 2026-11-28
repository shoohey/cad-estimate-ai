"""2026-11-28 定例対応（build 2026-11-29.1）の反証レビューで見つかった不具合の再現（ai_client 側）

1. 断られて別のモデルが引き受けたとき、料金の目安が実際とずれる
   （usage の一番外側は最後の試行の分だけ。試行ごとの内訳は usage.iterations。代わりのモデルの単価で計算する）
2. テキストの機能（提案書・音声）が出力の上限で止まると、図面向けの案内が出て、以前は読めた応答も読めなくなった
3. 図面の読み取りは出力が長く（上限 32,000）、最上位モデルは考える時間も長い。応答をまとめて待つと
   途中の機器が無通信の接続を切ることがあるため、少しずつ受け取る（stream）。途中で切れた・時間切れも分かる言葉に
実APIは呼ばない（requests.post を差し替え）。
"""
import io
import json

import pytest

import ai_client
from ai_client import AIClientError

GOOD = {
    "property_name": "検証邸", "structure": "在来木造", "floors": 2, "total_floor_area_m2": 105.0,
    "floor_areas": {"1階": 55.0, "2階": 50.0}, "building_area_m2": 58.0, "perimeter_m": 32.0,
    "rooms": [{"name": "LDK", "floor": "1階", "area_m2": 30.0, "perimeter_m": 22.5}],
    "fittings": [], "roof": {"type": "切妻", "pitch": "4寸", "area_m2": 70.0},
    "exterior_wall_area_m2": 180.0, "notes": [], "confidence": "high", "source_pages": [1], "built_ins": [],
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


class _JsonResp:
    """まとめて返す応答（stream を使わない経路・プロキシ等で JSON が返った場合）"""
    def __init__(self, body: dict, status: int = 200):
        self.status_code = status
        self._body = body
        self.text = json.dumps(body, ensure_ascii=False)
        self.headers = {"content-type": "application/json"}

    def json(self):
        return self._body

    def close(self):
        pass


class _SseResp:
    """少しずつ返す応答（text/event-stream）"""
    def __init__(self, events: list, status: int = 200):
        self.status_code = status
        self.headers = {"content-type": "text/event-stream; charset=utf-8"}
        self.encoding = None
        self.closed = False
        lines = []
        for ev in events:
            if ev == "<<cut>>":
                break
            lines += [f"event: {ev['type']}", "data: " + json.dumps(ev, ensure_ascii=False), ""]
        self._lines = lines
        self.text = "\n".join(lines)

    def iter_content(self, chunk_size=None, decode_unicode=False):
        data = ("\n".join(self._lines) + ("\n" if self._lines else "")).encode("utf-8")
        for i in range(0, len(data), 64):
            yield data[i:i + 64]

    def json(self):
        raise ValueError("stream")

    def close(self):
        self.closed = True


class _Post:
    def __init__(self, resps):
        self.resps = list(resps)
        self.calls = []

    def __call__(self, url, json=None, headers=None, timeout=None, stream=False, **kw):
        self.calls.append({"json": json, "headers": headers, "timeout": timeout, "stream": stream})
        return self.resps.pop(0)


def _install(monkeypatch, resps) -> _Post:
    fake = _Post(resps)
    monkeypatch.setattr(ai_client.requests, "post", fake)
    return fake


def _body(text="", stop="end_turn", usage=(1000, 500), model="claude-fable-5-2", **extra):
    b = {"model": model, "content": [{"type": "text", "text": text}] if text else [],
         "stop_reason": stop, "usage": {"input_tokens": usage[0], "output_tokens": usage[1]}}
    b.update(extra)
    return b


def _sse(text_parts, *, model="claude-fable-5-2", stop="end_turn", usage_in=3000, usage_out=900,
         iterations=None, extra_blocks_before=(), cut=False, stop_details=None):
    """SSE のイベント列を作る。text_parts は [テキストブロックごとの [差分, ...]]。None はフォールバックの区切り"""
    ev = [{"type": "message_start", "message": {"id": "m1", "type": "message", "role": "assistant", "model": model,
                                                "content": [], "stop_reason": None,
                                                "usage": {"input_tokens": usage_in, "output_tokens": 1}}},
          {"type": "ping"}]
    idx = 0
    for blk in extra_blocks_before:
        ev += [{"type": "content_block_start", "index": idx, "content_block": blk},
               {"type": "content_block_stop", "index": idx}]
        idx += 1
    for part in text_parts:
        if part is None:
            ev += [{"type": "content_block_start", "index": idx,
                    "content_block": {"type": "fallback", "from": {"model": model}, "to": {"model": "claude-opus-4-8"}}},
                   {"type": "content_block_stop", "index": idx}]
            idx += 1
            continue
        ev.append({"type": "content_block_start", "index": idx, "content_block": {"type": "text", "text": ""}})
        for d in part:
            ev.append({"type": "content_block_delta", "index": idx, "delta": {"type": "text_delta", "text": d}})
            ev.append({"type": "ping"})
        ev.append({"type": "content_block_stop", "index": idx})
        idx += 1
    if cut:
        ev.append("<<cut>>")
    usage = {"output_tokens": usage_out}
    if iterations is not None:
        usage["iterations"] = iterations
    delta = {"stop_reason": stop, "stop_sequence": None}
    if stop_details:
        delta["stop_details"] = stop_details
    ev += [{"type": "message_delta", "delta": delta, "usage": usage}, {"type": "message_stop"}]
    return ev


def _halves(obj):
    s = json.dumps(obj, ensure_ascii=False)
    mid = len(s) // 2
    return [s[:mid], s[mid:]]


# ---------------------------------------------------------------- 1. フォールバック時の料金
def test_cost_after_server_side_fallback(monkeypatch, secrets):
    """代わりのモデルが答えたとき: 料金は答えたモデルの単価で、断った試行の分（iterations）も含める"""
    body = _body(json.dumps(GOOD), model="claude-opus-4-8", usage=(40000, 6000))
    body["content"].insert(0, {"type": "fallback", "from": {"model": "claude-fable-5-2"},
                               "to": {"model": "claude-opus-4-8"}})
    body["usage"]["iterations"] = [
        {"type": "message", "model": "claude-fable-5-2", "input_tokens": 40000, "output_tokens": 3000},
        {"type": "fallback_message", "model": "claude-opus-4-8", "input_tokens": 40000, "output_tokens": 6000},
    ]
    _install(monkeypatch, [_JsonResp(body)])
    usage: dict = {}
    ai_client.extract_quantities_from_pdf(_pdf(), "a.pdf", usage_out=usage)
    fable_part = (40000 * 8 + 3000 * 40) / 1e6 * ai_client.USD_TO_JPY
    opus48_part = (40000 * 5 + 6000 * 25) / 1e6 * ai_client.USD_TO_JPY
    assert usage["model"] == "claude-opus-4-8" and usage["requested_model"] == "claude-fable-5-2"
    assert usage["input_tokens"] == 80000 and usage["output_tokens"] == 9000
    assert usage["cost_jpy"] == pytest.approx(round(fable_part + opus48_part, 1))


def test_unknown_fallback_model_is_priced_like_the_chosen_model(monkeypatch, secrets):
    """単価を知らないモデルが答えても、料金を0円と出さない（選んだモデルの単価で目安を出す）"""
    body = _body(json.dumps(GOOD), model="claude-opus-9", usage=(10000, 1000))
    body["usage"]["iterations"] = [{"type": "fallback_message", "model": "claude-opus-9",
                                    "input_tokens": 10000, "output_tokens": 1000}]
    _install(monkeypatch, [_JsonResp(body)])
    usage: dict = {}
    ai_client.extract_quantities_from_pdf(_pdf(), "a.pdf", usage_out=usage)
    assert usage["cost_jpy"] == pytest.approx(round(ai_client.estimate_cost_jpy("claude-fable-5-2", 10000, 1000), 1))
    assert usage["cost_jpy"] > 0


def test_fallback_label_names_both_models():
    label = ai_client.served_model_note({"model": "claude-opus-4-8", "requested_model": "claude-fable-5-2"})
    assert "Claude Opus 4.8" in label and "最上位（Claude Fable 5.2）" in label and "断った" in label
    assert ai_client.served_model_note({"model": "claude-fable-5-2", "requested_model": "claude-fable-5-2"}) == \
        ai_client.pdf_model_label("claude-fable-5-2")
    assert ai_client.served_model_note({"model": "claude-opus-5-5"}) == ai_client.pdf_model_label("claude-opus-5-5")


# ---------------------------------------------------------------- 2. テキストの機能はこれまでどおり
def test_text_feature_truncation_keeps_old_behavior(monkeypatch, secrets):
    """提案書・音声が上限で止まっても、図面向けの案内は出さず、読めるところは読む（変更前と同じ）"""
    _install(monkeypatch, [_JsonResp(_body("[]", stop="max_tokens", model=ai_client.DEFAULT_MODEL))])
    assert ai_client.analyze_document_changes("提案書の本文", "{}") == []


def test_text_feature_fenced_complete_json_cut_at_fence(monkeypatch, secrets):
    """閉じのコードフェンスだけが切れた応答（中身のJSONは完結）は、以前どおり読める"""
    text = "```json\n" + json.dumps([{"category": "住宅設備機器工事", "item_name": "キッチン",
                                       "change_type": "price", "proposed": "40万円", "confidence": "high"}],
                                      ensure_ascii=False) + "\n"
    fake = _install(monkeypatch, [_JsonResp(_body(text, stop="max_tokens", model=ai_client.DEFAULT_MODEL))])
    out = ai_client.analyze_document_changes("提案書の本文", "{}")
    assert out and out[0]["item_name"] == "キッチン"
    assert len(fake.calls) == 1 and fake.calls[0]["stream"] is False and "stream" not in fake.calls[0]["json"]


def test_text_feature_refusal_does_not_suggest_switching_models(monkeypatch, secrets):
    _install(monkeypatch, [_JsonResp(_body("", stop="refusal", model=ai_client.DEFAULT_MODEL))])
    with pytest.raises(AIClientError) as exc:
        ai_client.analyze_document_changes("提案書の本文", "{}")
    assert "断りました" in str(exc.value) and "モデル" not in str(exc.value)


# ---------------------------------------------------------------- 3. 図面は少しずつ受け取る
def test_pdf_request_is_streamed(monkeypatch, secrets):
    fake = _install(monkeypatch, [_SseResp(_sse([_halves(GOOD)]))])
    usage: dict = {}
    out = ai_client.extract_quantities_from_pdf(_pdf(), "a.pdf", usage_out=usage)
    assert out["total_floor_area_m2"] == 105.0 and out["rooms"][0]["perimeter_m"] == 22.5
    call = fake.calls[0]
    assert call["stream"] is True and call["json"]["stream"] is True
    connect, read_gap = call["timeout"]
    assert read_gap <= 300                       # 無通信がこれ以上続いたら諦める（ping が来ている間は待つ）
    assert usage == {"model": "claude-fable-5-2", "requested_model": "claude-fable-5-2", "input_tokens": 3000,
                     "output_tokens": 900, "calls": 1,
                     "cost_jpy": round(ai_client.estimate_cost_jpy("claude-fable-5-2", 3000, 900), 1)}


def test_stream_ignores_thinking_and_joins_fallback_continuation(monkeypatch, secrets):
    """考える分は読まない。途中で断られて代わりのモデルが続きを書いたときは、続けてつないで読む"""
    s = json.dumps(GOOD, ensure_ascii=False)
    iters = [{"type": "message", "model": "claude-fable-5-2", "input_tokens": 3000, "output_tokens": 400},
             {"type": "fallback_message", "model": "claude-opus-4-8", "input_tokens": 3100, "output_tokens": 700}]
    ev = _sse([[s[:40]], None, [s[40:]]], iterations=iters, usage_out=700,
              extra_blocks_before=[{"type": "thinking", "thinking": "", "signature": ""}])
    _install(monkeypatch, [_SseResp(ev)])
    usage: dict = {}
    out = ai_client.extract_quantities_from_pdf(_pdf(), "a.pdf", usage_out=usage)
    assert out["floors"] == 2 and out["perimeter_m"] == 32.0
    assert usage["model"] == "claude-opus-4-8" and usage["input_tokens"] == 6100 and usage["output_tokens"] == 1100
    assert usage["cost_jpy"] == pytest.approx(round(
        ai_client.estimate_cost_jpy("claude-fable-5-2", 3000, 400)
        + (3100 * 5 + 700 * 25) / 1e6 * ai_client.USD_TO_JPY, 1))


def test_stream_error_event_is_a_clear_error_and_keeps_usage(monkeypatch, secrets):
    ev = _sse([["{\"floors\": 2,"]])[:5] + [{"type": "error", "error": {"type": "overloaded_error",
                                                                       "message": "Overloaded"}}]
    _install(monkeypatch, [_SseResp(ev)])
    usage: dict = {}
    with pytest.raises(AIClientError) as exc:
        ai_client.extract_quantities_from_pdf(_pdf(), "a.pdf", usage_out=usage)
    assert "overloaded_error" in str(exc.value) or "混み合" in str(exc.value)
    assert usage["calls"] == 1 and usage["input_tokens"] == 3000     # 途中までの料金も残す


def test_stream_cut_without_end_is_a_clear_error(monkeypatch, secrets):
    _install(monkeypatch, [_SseResp(_sse([_halves(GOOD)], cut=True))])
    with pytest.raises(AIClientError) as exc:
        ai_client.extract_quantities_from_pdf(_pdf(), "a.pdf")
    assert "途切れ" in str(exc.value)


def test_stream_refusal_and_max_tokens(monkeypatch, secrets):
    fake = _install(monkeypatch, [_SseResp(_sse([], stop="refusal", stop_details={"type": "refusal",
                                                                                  "category": "cyber"}))])
    with pytest.raises(AIClientError) as exc:
        ai_client.extract_quantities_from_pdf(_pdf(), "a.pdf")
    assert "断りました" in str(exc.value) and "cyber" in str(exc.value) and len(fake.calls) == 1

    fake = _install(monkeypatch, [_SseResp(_sse([['{"floors": 2, "rooms": [']], stop="max_tokens"))])
    with pytest.raises(AIClientError) as exc:
        ai_client.extract_quantities_from_pdf(_pdf(), "a.pdf")
    assert "途中で切れました" in str(exc.value) and len(fake.calls) == 1


def test_stream_total_time_limit(monkeypatch, secrets):
    """ping が来続けても、合計の待ち時間（PDF_TIMEOUT_SEC）を超えたら打ち切る"""
    clock = iter([0.0, 0.0] + [ai_client.PDF_TIMEOUT_SEC + 1.0] * 1000)
    monkeypatch.setattr(ai_client.time, "monotonic", lambda: next(clock))
    resp = _SseResp(_sse([_halves(GOOD)]))
    _install(monkeypatch, [resp])
    with pytest.raises(AIClientError) as exc:
        ai_client.extract_quantities_from_pdf(_pdf(), "a.pdf")
    assert "タイムアウト" in str(exc.value) and resp.closed
