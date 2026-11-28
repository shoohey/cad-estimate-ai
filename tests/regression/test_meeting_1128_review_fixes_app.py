"""2026-11-28 定例対応（build 2026-11-29.1）の反証レビューで見つかった不具合の再現（画面側）

1. 同じ案件を開いたままの別の画面を1回操作すると、保存したPDFの読み取り結果と概算が消える
   （自動保存がその画面の中の状態だけで保存データを作り直していた）
2. 保存データの形が崩れていると、起動するたびにアプリが落ちる
3. 代わりのモデルが読み取ったときは、画面にそのことを出す
"""
import json
import os

import pytest
from streamlit.testing.v1 import AppTest

from tests.regression.test_feedback_20260804_app import _boot, app_dir, _no_cloud  # noqa: F401

RAW = {
    "property_name": "検証邸", "structure": "在来木造", "floors": 2, "total_floor_area_m2": 105.0,
    "floor_areas": {"1階": 55.0, "2階": 50.0}, "building_area_m2": 58.0, "perimeter_m": 32.0,
    "rooms": [{"name": "LDK", "floor": "1階", "area_m2": 30.0, "perimeter_m": 22.5},
              {"name": "主寝室", "floor": "2階", "area_m2": 13.0, "perimeter_m": 14.56}],
    "fittings": [{"kind": "窓", "name": "引違い窓", "width_mm": 1650, "height_mm": 2000, "count": 2, "location": "LDK"}],
    "roof": {"type": "切妻 ガルバリウム鋼板", "pitch": "4寸", "area_m2": None},
    "exterior_wall_area_m2": None, "notes": [], "confidence": "medium", "source_pages": [1], "built_ins": [],
}
USAGE = {"model": "claude-fable-5-2", "requested_model": "claude-fable-5-2", "input_tokens": 30000,
         "output_tokens": 9000, "calls": 1, "cost_jpy": 90.0}


def _p(app_dir, name):
    return os.path.join(app_dir, "projects", name)


@pytest.fixture(autouse=True)
def _fresh(app_dir):
    orig_path = _p(app_dir, "sample_furui_data.json.orig_rf")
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
    with open(orig_path, encoding="utf-8") as f:
        raw = f.read()
    with open(_p(app_dir, "sample_furui_data.json"), "w", encoding="utf-8") as f:
        f.write(raw)


def _ok(at):
    assert not at.exception, [str(e.value) for e in at.exception]


def _saved(app_dir):
    """PDF見積（検証）の保存先（2026-11-29: 案件データとは別の記録 {案件}_pdf.json）"""
    path = _p(app_dir, "sample_furui_pdf.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _saved_data(app_dir):
    with open(_p(app_dir, "sample_furui_data.json"), encoding="utf-8") as f:
        return json.load(f)


def _make_pdf_estimate(at, file="検証図面.pdf"):
    at.session_state["proj_sample_furui_pdf_extracted"] = {
        "file": file, "raw": json.loads(json.dumps(RAW)), "data": json.loads(json.dumps(RAW)), "seq": 1,
        "usage": dict(USAGE)}
    at.run()
    _ok(at)
    at.button(key="btn_pdf_estimate").click().run()
    _ok(at)


# ---------------------------------------------------------------- 1. 開いたままの別の画面
def test_other_open_screen_keeps_saved_pdf_reading(app_dir):
    stale = _boot(app_dir)          # 朝から開いたままの画面（PDFはまだ無い）
    reader = _boot(app_dir)         # 別の画面で図面を読み取る（料金がかかる）
    _make_pdf_estimate(reader)
    assert 'pdf_extracted' in _saved(app_dir) and 'pdf_estimate' in _saved(app_dir)
    stale.run()                     # 開いたままの画面で何か操作（＝再実行）
    _ok(stale)
    saved = _saved(app_dir)
    assert saved['pdf_extracted']['file'] == "検証図面.pdf" and saved['pdf_estimate']['est']['categories']
    reopened = _boot(app_dir)
    assert reopened.session_state["proj_sample_furui_pdf_extracted"]["file"] == "検証図面.pdf"
    assert reopened.session_state["proj_sample_furui_pdf_estimate"]["est"].categories
    # 開いたままの画面は、何度操作しても保存を上書きしない。
    # 2026-11-29 仕様変更（反証2回目）: 保存分を開いたままの画面に取り込むと、入力欄の古い値で書き戻していたため、
    # 取り込みはやめた。開いたままの画面には、開き直すと新しい読み取りが出る（上の reopened）
    stale.run()
    _ok(stale)
    assert _saved(app_dir)['pdf_extracted']['file'] == "検証図面.pdf"
    assert not stale.session_state["proj_sample_furui_pdf_extracted"]


def test_own_change_still_overwrites(app_dir):
    """自分の画面で読み直した・作り直したものは、これまでどおり保存される（古いものを残し続けない）"""
    other = _boot(app_dir)
    at = _boot(app_dir)
    _make_pdf_estimate(at, file="1回目.pdf")
    other.run()
    _ok(other)
    _make_pdf_estimate(other, file="2回目.pdf")      # 別の画面で読み直し
    assert _saved(app_dir)['pdf_extracted']['file'] == "2回目.pdf"
    at.run()                                           # 1回目の画面はその後に何も変えていない
    _ok(at)
    assert _saved(app_dir)['pdf_extracted']['file'] == "2回目.pdf"
    # 読み直すと（新しい読み取り・概算はまだ）、保存済みの概算は消える
    at.session_state["proj_sample_furui_pdf_extracted"] = {
        "file": "3回目.pdf", "raw": RAW, "data": RAW, "seq": 2, "usage": dict(USAGE)}
    at.session_state["proj_sample_furui_pdf_estimate"] = None
    at.run()
    _ok(at)
    saved = _saved(app_dir)
    assert saved['pdf_extracted']['file'] == "3回目.pdf" and 'pdf_estimate' not in saved


# ---------------------------------------------------------------- 2. 形の崩れた保存データ
def _write_saved(app_dir, extra, where):
    """崩れたPDFの状態を書く。where="data": build .1 の保存先（案件データの中）／"pdf": 今の保存先"""
    if where == "data":
        data = _saved_data(app_dir)
        data.update(extra)
        with open(_p(app_dir, "sample_furui_data.json"), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    else:
        with open(_p(app_dir, "sample_furui_pdf.json"), "w", encoding="utf-8") as f:
            json.dump(extra, f, ensure_ascii=False)


@pytest.mark.parametrize("bad", [
    {"pdf_estimate": {"file": "x.pdf", "est": {"categories": [{"no": 1, "name": "仮設", "items": ["壊れ"]}]}}},
    {"pdf_estimate": {"file": "x.pdf", "est": {"categories": ["壊れ"]}}},
    {"pdf_extracted": {"raw": RAW, "data": RAW, "seq": 1}},   # file が無い
    {"pdf_extracted": {"file": "x.pdf", "raw": "壊れ", "data": None}},
    {"pdf_estimate": {"file": "x.pdf", "est": {"categories": [{"no": 1, "name": "仮設", "items": [
        {"parent_no": 1, "child_no": 1, "name": "足場", "quantity": "2", "estimate_price": "1000",
         "estimate_amount": "2000", "order_amount": None}]}]}}},
], ids=["item_str", "category_str", "no_file", "raw_str", "numbers_as_text"])
@pytest.mark.parametrize("where", ["data", "pdf"])
def test_corrupt_saved_pdf_state_does_not_break_app(app_dir, bad, where):
    _write_saved(app_dir, bad, where)
    at = AppTest.from_file(os.path.join(app_dir, "app.py"), default_timeout=180)
    at.secrets = {"_apptest_isolated": "1"}
    at.run()
    _ok(at)
    at.run()
    _ok(at)
    assert at.session_state["projects_loaded"]


def test_numbers_saved_as_text_are_read_as_numbers():
    from estimate_calculator import estimate_from_dict
    est = estimate_from_dict({"categories": [{"no": "1", "name": "仮設", "items": [
        {"parent_no": "1", "child_no": 2, "name": "足場", "quantity": "2.5", "estimate_price": "1000",
         "estimate_amount": "2500", "order_amount": None, "unknown_key": 1}]}], "total_floor_area_tsubo": "30.2"})
    it = est.categories[0].items[0]
    assert (it.parent_no, it.quantity, it.estimate_price, it.estimate_amount, it.order_amount) == (1, 2.5, 1000, 2500, 0)
    assert est.categories[0].no == 1 and est.total_floor_area_tsubo == 30.2
    with pytest.raises(ValueError):
        estimate_from_dict({"categories": [{"no": 1, "items": ["壊れ"]}]})
    with pytest.raises(ValueError):
        estimate_from_dict({"categories": [{"no": 1, "items": [{"quantity": "たくさん"}]}]})


# ---------------------------------------------------------------- 3. 代わりのモデルが読んだとき
def test_caption_says_when_fallback_model_read_it(app_dir):
    at = _boot(app_dir)
    at.session_state["proj_sample_furui_pdf_extracted"] = {
        "file": "u.pdf", "raw": RAW, "data": RAW, "seq": 1, "read_at": "2026-11-29 10:00",
        "usage": {**USAGE, "model": "claude-opus-4-8"}}
    at.run()
    _ok(at)
    caps = [c.value for c in at.caption if c.value.startswith("読み取り:")]
    assert caps and "Claude Opus 4.8" in caps[0] and "断った" in caps[0], caps
