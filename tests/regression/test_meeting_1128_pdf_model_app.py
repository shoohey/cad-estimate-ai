"""2026-11-28 定例: PDF図面の読み取りモデルを画面で切り替えられる（全案件共通で保存）・料金の目安を出す（画面）"""
import json
import os

import pytest

from tests.regression.test_feedback_20260804_app import _boot, app_dir, _no_cloud  # noqa: F401


def _p(app_dir, name):
    return os.path.join(app_dir, "projects", name)


@pytest.fixture(autouse=True)
def _fresh(app_dir):
    if os.path.exists(_p(app_dir, "ai_settings.json")):
        os.remove(_p(app_dir, "ai_settings.json"))
    yield
    if os.path.exists(_p(app_dir, "ai_settings.json")):
        os.remove(_p(app_dir, "ai_settings.json"))


def _ok(at):
    assert not at.exception, [str(e.value) for e in at.exception]


def test_default_is_top_model_and_choice_is_kept(app_dir):
    at = _boot(app_dir)
    sb = at.selectbox(key="pdf_model_select")
    assert sb.value == "claude-fable-5-2"
    assert len(sb.options) == 4 and "最上位" in sb.options[sb.index]
    sb.set_value("claude-opus-5-5").run()
    _ok(at)
    with open(_p(app_dir, "ai_settings.json"), encoding="utf-8") as f:
        assert json.load(f)["pdf_model"] == "claude-opus-5-5"
    assert [s.value for s in at.success if "高精度（Claude Opus 5.5）" in s.value]
    # 別の画面（別の人・開き直し）でも同じ選択になる
    at2 = _boot(app_dir)
    assert at2.selectbox(key="pdf_model_select").value == "claude-opus-5-5"


def test_broken_setting_falls_back_to_top_model(app_dir):
    with open(_p(app_dir, "ai_settings.json"), "w", encoding="utf-8") as f:
        json.dump({"pdf_model": "no-such-model"}, f)
    at = _boot(app_dir)
    assert at.selectbox(key="pdf_model_select").value == "claude-fable-5-2"


def test_usage_caption_after_reading(app_dir):
    at = _boot(app_dir)
    raw = {"total_floor_area_m2": 100.0, "floors": 2, "rooms": [], "fittings": []}
    at.session_state["proj_sample_furui_pdf_extracted"] = {
        "file": "u.pdf", "raw": raw, "data": raw, "seq": 1, "read_at": "2026-11-29 10:00",
        "usage": {"model": "claude-fable-5-2", "input_tokens": 25000, "output_tokens": 8000, "calls": 1, "cost_jpy": 78.0}}
    at.run()
    _ok(at)
    caps = [c.value for c in at.caption if c.value.startswith("読み取り:")]
    assert caps and "最上位（Claude Fable 5.2）" in caps[0] and "約78.0円" in caps[0] and "25,000" in caps[0], caps
