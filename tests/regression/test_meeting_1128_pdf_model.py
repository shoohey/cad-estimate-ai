"""2026-11-28 定例: PDF図面の読み取りを最上位モデルにし、モデルを切り替えられるようにする

中村さんのPDFで外周長・外壁/屋根/内装の面積・巾木・内周が拾えず、延床面積からの比率推定になった。
- 既定は最上位（Claude Fable 5.2）。画面で4段階から選べる（ai_client.PDF_MODELS）
- 断られた（refusal）・上限で切れた（max_tokens）ときは、分かる言葉でエラーにする（壊れたJSONを読まない）
- 使ったトークン数と料金の目安を返す（読み取りのたびに画面に出す）
- 部屋の内周を読み、巾木の長さ（内周×実績比率）に使う
実APIは呼ばない（requests.post を差し替え）。
"""
import io
import json
import os

import pytest

import ai_client
import pdf_estimate
from ai_client import AIClientError
from estimate_calculator import calculate_estimate, load_unit_prices

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

GOOD = {
    "property_name": "検証邸", "structure": "在来木造", "floors": 2, "total_floor_area_m2": 105.0,
    "floor_areas": {"1階": 55.0, "2階": 50.0}, "building_area_m2": 58.0, "perimeter_m": 32.0,
    "rooms": [{"name": "LDK", "floor": "1階", "area_m2": 30.0, "perimeter_m": "22.5"},
              {"name": "主寝室", "floor": "2階", "area_m2": 13.0, "perimeter_m": 14.56}],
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


class _Resp:
    def __init__(self, body: dict, status: int = 200):
        self.status_code = status
        self._body = body
        self.text = json.dumps(body, ensure_ascii=False)

    def json(self):
        return self._body


def _body(text="", stop="end_turn", usage=(1000, 500), model="claude-fable-5-2", **extra):
    b = {"model": model, "content": [{"type": "text", "text": text}] if text else [],
         "stop_reason": stop, "usage": {"input_tokens": usage[0], "output_tokens": usage[1]}}
    b.update(extra)
    return b


class _Post:
    def __init__(self, bodies):
        self.bodies = list(bodies)
        self.calls = []

    def __call__(self, url, json=None, headers=None, timeout=None, **kw):
        self.calls.append({"json": json, "headers": headers, "timeout": timeout})
        return _Resp(self.bodies.pop(0))


@pytest.fixture
def secrets(monkeypatch):
    values = {"ANTHROPIC_API_KEY": "sk-test"}
    monkeypatch.setattr(ai_client, "_get_secret", lambda key: values.get(key, ""))
    return values


def _install(monkeypatch, bodies) -> _Post:
    fake = _Post(bodies)
    monkeypatch.setattr(ai_client.requests, "post", fake)
    return fake


# ---------------------------------------------------------------- モデルの選び方
def test_resolve_pdf_model_order(secrets):
    assert ai_client.resolve_pdf_model() == "claude-fable-5-2"
    assert ai_client.resolve_pdf_model("claude-opus-5-5") == "claude-opus-5-5"
    assert ai_client.resolve_pdf_model("gpt-4o") == "claude-fable-5-2"      # 知らない値は既定
    assert ai_client.resolve_pdf_model("  ") == "claude-fable-5-2"
    secrets["AI_PDF_MODEL"] = "claude-sonnet-5-5"
    assert ai_client.resolve_pdf_model() == "claude-sonnet-5-5"            # 設定
    assert ai_client.resolve_pdf_model("claude-sonnet-4-6") == "claude-sonnet-4-6"   # 画面の選択が優先
    secrets["AI_PDF_MODEL"] = "unknown-model"
    assert ai_client.resolve_pdf_model() == "claude-fable-5-2"


def test_four_choices_and_labels():
    assert list(ai_client.PDF_MODELS) == ["claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5-5",
                                          "claude-sonnet-4-6"]
    assert "最上位" in ai_client.pdf_model_label("claude-fable-5-2") and "2.7倍" in ai_client.pdf_model_label("claude-fable-5-2")
    assert "これまで" in ai_client.pdf_model_label("claude-sonnet-4-6")
    assert ai_client.estimate_cost_jpy("claude-fable-5-2", 1_000_000, 0) == pytest.approx(8.0 * ai_client.USD_TO_JPY)
    assert ai_client.estimate_cost_jpy("claude-sonnet-4-6", 0, 1_000_000) == pytest.approx(15.0 * ai_client.USD_TO_JPY)
    assert ai_client.estimate_cost_jpy("unknown", 10**6, 10**6) == 0


def test_selected_model_shapes_request(monkeypatch, secrets):
    fake = _install(monkeypatch, [_body(json.dumps(GOOD), model="claude-sonnet-4-6")])
    ai_client.extract_quantities_from_pdf(_pdf(), "a.pdf", model="claude-sonnet-4-6")
    body, headers = fake.calls[0]["json"], fake.calls[0]["headers"]
    assert body["model"] == "claude-sonnet-4-6"
    # 従来モデルには推論の深さ・フォールバックを付けない（これまでどおりの呼び方）
    assert "output_config" not in body and "fallbacks" not in body and "anthropic-beta" not in headers
    assert body["max_tokens"] == ai_client.PDF_MAX_TOKENS
    assert fake.calls[0]["timeout"] == (ai_client.CONNECT_TIMEOUT_SEC, ai_client.PDF_STREAM_GAP_SEC)
    assert body["stream"] is True

    fake = _install(monkeypatch, [_body(json.dumps(GOOD), model="claude-opus-5-5")])
    ai_client.extract_quantities_from_pdf(_pdf(), "a.pdf", model="claude-opus-5-5")
    body = fake.calls[0]["json"]
    assert body["model"] == "claude-opus-5-5" and body["output_config"] == {"effort": "high"}
    assert body["fallbacks"] == "default"


def test_text_features_keep_their_model(monkeypatch, secrets):
    """打合せ変更・音声コマンドなどテキストの機能は今までのモデル（PDFの選択の影響を受けない）"""
    fake = _install(monkeypatch, [_body("[]", model=ai_client.DEFAULT_MODEL)])
    assert ai_client.parse_voice_command("エアコンを2台に", "{}") == []
    body = fake.calls[0]["json"]
    assert body["model"] == ai_client.DEFAULT_MODEL and body["max_tokens"] == ai_client.MAX_TOKENS
    assert "fallbacks" not in body and "output_config" not in body


# ---------------------------------------------------------------- 料金の記録
def test_usage_is_totaled_over_retry(monkeypatch, secrets):
    fake = _install(monkeypatch, [_body("JSONではない", usage=(20000, 3000)),
                                  _body(json.dumps(GOOD), usage=(21000, 4000))])
    usage = {}
    out = ai_client.extract_quantities_from_pdf(_pdf(), "a.pdf", usage_out=usage)
    assert out["floors"] == 2 and len(fake.calls) == 2
    assert usage["calls"] == 2 and usage["input_tokens"] == 41000 and usage["output_tokens"] == 7000
    assert usage["model"] == "claude-fable-5-2"
    assert usage["cost_jpy"] == pytest.approx(round((41000 * 8 + 7000 * 40) / 1e6 * ai_client.USD_TO_JPY, 1))


def test_fallback_model_is_reported(monkeypatch, secrets):
    """断られて別のモデルが引き受けたときは、そのモデル名を返す（料金の倍率も変わるため）"""
    _install(monkeypatch, [_body(json.dumps(GOOD), model="claude-opus-4-8")])
    usage = {}
    ai_client.extract_quantities_from_pdf(_pdf(), "a.pdf", usage_out=usage)
    assert usage["model"] == "claude-opus-4-8"


# ---------------------------------------------------------------- 断られた・切れた
def test_refusal_is_a_clear_error(monkeypatch, secrets):
    fake = _install(monkeypatch, [_body("", stop="refusal", stop_details={"type": "refusal", "category": "cyber"})])
    usage = {}
    with pytest.raises(AIClientError) as exc:
        ai_client.extract_quantities_from_pdf(_pdf(), "a.pdf", usage_out=usage)
    assert "断りました" in str(exc.value) and "cyber" in str(exc.value)
    assert len(fake.calls) == 1            # 壊れたJSONの再試行に進まない
    assert usage["calls"] == 1             # 料金はかかっているので記録する


def test_max_tokens_is_a_clear_error(monkeypatch, secrets):
    fake = _install(monkeypatch, [_body('{"floors": 2, "rooms": [', stop="max_tokens")])
    with pytest.raises(AIClientError) as exc:
        ai_client.extract_quantities_from_pdf(_pdf(), "a.pdf")
    assert "途中で切れました" in str(exc.value) and f"{ai_client.PDF_MAX_TOKENS:,}" in str(exc.value)
    assert len(fake.calls) == 1


def test_thinking_blocks_are_ignored(monkeypatch, secrets):
    body = _body(json.dumps(GOOD))
    body["content"] = [{"type": "thinking", "thinking": "", "signature": "x"},
                       {"type": "fallback", "from": {"model": "a"}, "to": {"model": "b"}}] + body["content"]
    _install(monkeypatch, [body])
    assert ai_client.extract_quantities_from_pdf(_pdf(), "a.pdf")["total_floor_area_m2"] == 105.0


# ---------------------------------------------------------------- 内周 → 巾木
def test_room_perimeter_is_normalized():
    out = ai_client.normalize_extraction({"rooms": [
        {"name": "LDK", "area_m2": 30, "perimeter_m": "22.5"},
        {"name": "納戸", "area_m2": 2, "perimeter_m": -3},
        {"name": "WIC", "area_m2": 3, "perimeter_m": "abc"}]})
    assert [r["perimeter_m"] for r in out["rooms"]] == [22.5, None, None]


def test_baseboard_ratio_matches_calibration():
    try:
        derived = pdf_estimate.derive_ratios_from_calibration()
    except FileNotFoundError:
        pytest.skip("calibration データが無い環境")
    assert pdf_estimate.BASEBOARD_PER_ROOM_PERIMETER == derived["baseboard_per_perimeter"]["mean"]


def test_all_room_perimeters_give_baseboard_length():
    cad = pdf_estimate.build_cad_from_extraction(ai_client.normalize_extraction(GOOD))
    ratio = pdf_estimate.BASEBOARD_PER_ROOM_PERIMETER
    by_name = {r.name: r.quantities for r in cad.rooms}
    assert by_name["LDK"]["N000010"] == 22.5
    assert by_name["LDK"]["N000130"] == pytest.approx(round(22.5 * ratio, 3))
    assert cad.sum_quantity("N000130") == pytest.approx(round(22.5 * ratio, 3) + round(14.56 * ratio, 3))
    assert any("巾木の長さは部屋の内周" in w for w in cad.parse_warnings)


def test_missing_perimeter_falls_back_to_tsubo_and_says_so():
    data = json.loads(json.dumps(GOOD))
    data["rooms"][1]["perimeter_m"] = None
    cad = pdf_estimate.build_cad_from_extraction(ai_client.normalize_extraction(data))
    assert cad.sum_quantity("N000130") == 0          # 一部だけの巾木は入れない（少なく出るため）
    assert any("1室は内周がPDFから読めない" in w for w in cad.parse_warnings)


def test_baseboard_reaches_the_estimate():
    """内周があると、化粧巾木の本数が内周から計算される（延床の坪数×1.2本ではない）"""
    prices = load_unit_prices(os.path.join(ROOT, "tankamaster_updated.csv"))
    big = json.loads(json.dumps(GOOD))
    big["rooms"] = [{"name": f"室{i}", "floor": "1階", "area_m2": 10.0, "perimeter_m": 40.0} for i in range(10)]
    small = json.loads(json.dumps(big))
    for r in small["rooms"]:
        r["perimeter_m"] = 5.0

    def _baseboard(extracted):
        est, _cad, _w = pdf_estimate.estimate_from_pdf_extraction(ai_client.normalize_extraction(extracted), prices)
        items = [i for c in est.categories for i in c.items if "巾木" in (i.name or "") and i.quantity > 0
                 and "基礎" not in (i.name or "") and "玄関" not in (i.name or "")]
        assert items, "化粧巾木の明細が見つからない"
        return sum(i.quantity for i in items)

    assert _baseboard(big) > _baseboard(small)
