"""2026-11-28 定例のご指摘: 作成した見積書（PDF見積・検証）が画面を閉じると消える

原因: PDFの読み取り結果（pdf_extracted）とPDF由来の概算（pdf_estimate）を画面の中（session_state）にしか
持っておらず、案件データに保存していなかった。読み取りは1回ごとにAIの料金がかかる。
"""
import json
import math
import os

import pytest

from tests.regression.test_feedback_20260804_app import _boot, app_dir, _no_cloud  # noqa: F401

RAW = {
    "property_name": "検証邸", "structure": "在来木造", "floors": 2, "total_floor_area_m2": 105.0,
    "floor_areas": {"1階": 55.0, "2階": 50.0}, "building_area_m2": 58.0, "perimeter_m": 32.0,
    "rooms": [{"name": "LDK", "floor": "1階", "area_m2": 30.0}, {"name": "主寝室", "floor": "2階", "area_m2": 13.0}],
    "fittings": [{"kind": "窓", "name": "引違い窓", "width_mm": 1650, "height_mm": 2000, "count": 2, "location": "LDK"}],
    "roof": {"type": "切妻 ガルバリウム鋼板", "pitch": "4寸", "area_m2": None},
    "exterior_wall_area_m2": None, "notes": [], "confidence": "medium", "source_pages": [1], "built_ins": [],
}


def _p(app_dir, name):
    return os.path.join(app_dir, "projects", name)


@pytest.fixture(autouse=True)
def _fresh(app_dir):
    orig_path = _p(app_dir, "sample_furui_data.json.orig_pdf")
    if not os.path.exists(orig_path):
        with open(_p(app_dir, "sample_furui_data.json"), encoding="utf-8") as f:
            raw = f.read()
        with open(orig_path, "w", encoding="utf-8") as f:
            f.write(raw)
    with open(orig_path, encoding="utf-8") as f:
        data = json.load(f)
    data.pop('pdf_extracted', None)
    data.pop('pdf_estimate', None)
    with open(_p(app_dir, "sample_furui_data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    if os.path.exists(_p(app_dir, "sample_furui_pdf.json")):
        os.remove(_p(app_dir, "sample_furui_pdf.json"))
    yield


def _ok(at):
    assert not at.exception, [str(e.value) for e in at.exception]


def _metric(at, label):
    found = [m for m in at.metric if m.label == label]
    assert found, (label, [m.label for m in at.metric])
    return found[0].value


def _saved(app_dir):
    """PDF見積（検証）の保存先（2026-11-29: 案件データとは別の記録 {案件}_pdf.json）"""
    with open(_p(app_dir, "sample_furui_pdf.json"), encoding="utf-8") as f:
        return f.read()


def _make_pdf_estimate(at):
    at.session_state["proj_sample_furui_pdf_extracted"] = {
        "file": "検証図面.pdf", "raw": json.loads(json.dumps(RAW)), "data": json.loads(json.dumps(RAW)), "seq": 1}
    at.run()
    _ok(at)
    at.button(key="btn_pdf_estimate").click().run()
    _ok(at)
    return _metric(at, "PDF由来の概算（税抜）")


def test_pdf_estimate_survives_reopen(app_dir):
    """PDFの読み取り結果と概算は、画面を閉じて開き直しても残る"""
    at = _boot(app_dir)
    total = _make_pdf_estimate(at)
    saved = json.loads(_saved(app_dir))
    assert saved['pdf_extracted']['file'] == "検証図面.pdf"
    assert saved['pdf_estimate']['file'] == "検証図面.pdf"
    assert 'editor_base' not in saved['pdf_extracted']

    at2 = _boot(app_dir)   # 新しい画面（session_state は空から）
    _ok(at2)
    pe = at2.session_state["proj_sample_furui_pdf_estimate"]
    assert pe and pe['file'] == "検証図面.pdf"
    assert _metric(at2, "PDF由来の概算（税抜）") == total
    # 読み取り結果の入力欄も戻っている（延床面積）
    totals = [n for n in at2.number_input if n.label == "延床面積（㎡）"]
    assert totals and totals[0].value == pytest.approx(105.0)
    # 作り直した概算の中身は元と同じ（工事種別ごとの比較表が出る）
    assert not [w.value for w in at2.warning if "修正前の値で作ったもの" in w.value]


def test_edited_reading_is_kept_after_reopen(app_dir):
    """読み取り結果を直した値も残る（直したあと概算を作り直していなければ、その旨の注意も出る）"""
    at = _boot(app_dir)
    _make_pdf_estimate(at)
    [n for n in at.number_input if n.label == "延床面積（㎡）"][0].set_value(120.0).run()
    _ok(at)
    at2 = _boot(app_dir)
    totals = [n for n in at2.number_input if n.label == "延床面積（㎡）"]
    assert totals[0].value == pytest.approx(120.0)
    assert [w.value for w in at2.warning if "修正前の値で作ったもの" in w.value]


def test_rereading_clears_saved_estimate(app_dir):
    """読み直したら、前の図面の概算は保存からも消える（別の図面の概算が残らない）"""
    at = _boot(app_dir)
    _make_pdf_estimate(at)
    at.session_state["proj_sample_furui_pdf_estimate"] = None
    at.session_state["proj_sample_furui_pdf_extracted"] = {"file": "別の図面.pdf", "raw": RAW, "data": RAW, "seq": 2}
    at.run()
    _ok(at)
    saved = json.loads(_saved(app_dir))
    assert saved['pdf_extracted']['file'] == "別の図面.pdf"
    assert 'pdf_estimate' not in saved


def test_nan_in_reading_is_saved_as_null(app_dir):
    """読み取り結果に NaN（表の空欄など）が混じっても保存できる（NaN はクラウドの jsonb に入らない）"""
    bad = json.loads(json.dumps(RAW))
    bad['notes'] = [float('nan')]
    bad['source_pages'] = [1, float('inf')]
    at = _boot(app_dir)
    at.session_state["proj_sample_furui_pdf_extracted"] = {"file": "nan.pdf", "raw": bad, "data": bad, "seq": 3}
    at.run()
    _ok(at)
    text = _saved(app_dir)
    assert "NaN" not in text and "Infinity" not in text
    saved = json.loads(text)
    assert saved['pdf_extracted']['raw']['notes'] == [None]
    assert not any(isinstance(v, float) and not math.isfinite(v) for v in saved['pdf_extracted']['raw']['source_pages'])
