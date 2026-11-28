"""build 2026-11-29.1 の反証2回目で見つかった不具合の再現（PDF見積の保存・画面側）

build .1 は「この画面で変えていなければ、保存済みのPDF状態を画面に取り込む」作りだったが、
入力欄は前の値を持ったままなので、
1. 何も変えていない画面を1回操作すると、別の画面で直した読み取り値（延床 105→120）が元に戻り、以後は操作した画面ごとに入れ替わる
2. クラウドとローカルファイルがずれていると（再起動でローカルが同梱版に戻る）、最初の操作でクラウドの読み取り結果が消える
3. 取り込みと同じ実行で直した部屋の表の値が消える
→ PDFの状態は案件データとは別の記録（{案件}_pdf.json / proj:{案件}:pdf）にし、その画面で変えたときだけ書く。
  取り込みはしない（開いたままの画面は開き直すと新しい読み取りが出る）。2つの画面で同時に直したときは、後から直した画面の内容になる
"""
import copy
import json
import os

import pytest
from streamlit.proto.WidgetStates_pb2 import WidgetState
from streamlit.testing.v1 import AppTest

from tests.regression.test_feedback_20260804_app import _boot, app_dir, _no_cloud  # noqa: F401
from tests.regression.test_merge_rules_1113_app import _find_id, _run_with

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


def _cleanup(app_dir):
    pdir = os.path.join(app_dir, "projects")
    for name in os.listdir(pdir):
        if name.startswith("sample_furui__plan") or name == "sample_furui_pdf.json":
            os.remove(os.path.join(pdir, name))
    for suffix in ("_data.json", "_changelog.json"):
        orig = _p(app_dir, f"sample_furui{suffix}.orig_r2")
        if os.path.exists(orig):
            with open(orig, encoding="utf-8") as f:
                raw = f.read()
            with open(_p(app_dir, f"sample_furui{suffix}"), "w", encoding="utf-8") as f:
                f.write(raw)
        elif suffix == "_changelog.json" and os.path.exists(_p(app_dir, f"sample_furui{suffix}")):
            os.remove(_p(app_dir, f"sample_furui{suffix}"))
    orig_idx = _p(app_dir, "index.json.orig_r2")
    if os.path.exists(orig_idx):
        with open(orig_idx, encoding="utf-8") as f:
            raw = f.read()
        with open(_p(app_dir, "index.json"), "w", encoding="utf-8") as f:
            f.write(raw)


@pytest.fixture(autouse=True)
def _fresh(app_dir):
    for name in ("sample_furui_data.json", "index.json"):
        orig = _p(app_dir, f"{name}.orig_r2")
        if not os.path.exists(orig) and os.path.exists(_p(app_dir, name)):
            with open(_p(app_dir, name), encoding="utf-8") as f:
                raw = f.read()
            with open(orig, "w", encoding="utf-8") as f:
                f.write(raw)
    _cleanup(app_dir)
    with open(_p(app_dir, "sample_furui_data.json"), encoding="utf-8") as f:
        data = json.load(f)
    data.pop('pdf_extracted', None)
    data.pop('pdf_estimate', None)
    with open(_p(app_dir, "sample_furui_data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    yield
    _cleanup(app_dir)


def _ok(at):
    assert not at.exception, [str(e.value) for e in at.exception]


def _saved_pdf(app_dir, pid="sample_furui"):
    path = _p(app_dir, f"{pid}_pdf.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _saved_data(app_dir):
    with open(_p(app_dir, "sample_furui_data.json"), encoding="utf-8") as f:
        return json.load(f)


def _put_reading(at, file="検証図面.pdf"):
    at.session_state["proj_sample_furui_pdf_extracted"] = {
        "file": file, "raw": json.loads(json.dumps(RAW)), "data": json.loads(json.dumps(RAW)),
        "seq": 1, "usage": dict(USAGE)}
    at.run()
    _ok(at)


def _ni(at, suffix):
    found = [n for n in at.number_input if n.key and n.key.endswith(suffix)]
    assert found, [n.key for n in at.number_input]
    return found[0]


def _rooms_edit(at, edits):
    eid = _find_id(at, "_pdf_rooms__pdf")
    _run_with(at, {eid: WidgetState(id=eid, string_value=json.dumps(
        {"edited_rows": edits, "added_rows": [], "deleted_rows": []}))})


def _boot_plain(app_dir):
    at = AppTest.from_file(os.path.join(app_dir, "app.py"), default_timeout=180)
    at.secrets = {"_apptest_isolated": "1"}
    at.run()
    _ok(at)
    return at


# ---------------------------------------------------------------- 1. 何も変えていない画面
def test_idle_screen_does_not_revert_other_screens_edit(app_dir):
    b = _boot(app_dir)
    _put_reading(b)
    assert _saved_pdf(app_dir)['pdf_extracted']['data']['total_floor_area_m2'] == 105.0
    a = _boot(app_dir)
    assert a.session_state["proj_sample_furui_pdf_extracted"]["data"]["total_floor_area_m2"] == 105.0
    _ni(b, "_pdf_total__pdf").set_value(120.0).run()
    _ok(b)
    assert _saved_pdf(app_dir)['pdf_extracted']['data']['total_floor_area_m2'] == 120.0
    a.run()
    _ok(a)
    a.run()
    _ok(a)
    assert _saved_pdf(app_dir)['pdf_extracted']['data']['total_floor_area_m2'] == 120.0
    # 開き直すと、別の画面で直した値が出る
    c = _boot(app_dir)
    assert c.session_state["proj_sample_furui_pdf_extracted"]["data"]["total_floor_area_m2"] == 120.0
    assert _ni(c, "_pdf_total__pdf").value == 120.0


def test_no_ping_pong_and_estimate_not_marked_stale(app_dir):
    b = _boot(app_dir)
    _put_reading(b)
    a = _boot(app_dir)
    _ni(b, "_pdf_total__pdf").set_value(120.0).run()
    _ok(b)
    b.button(key="btn_pdf_estimate").click().run()
    _ok(b)
    hist = []
    for at in (a, b, a):
        at.run()
        _ok(at)
        hist.append(_saved_pdf(app_dir)['pdf_extracted']['data']['total_floor_area_m2'])
    assert hist == [120.0, 120.0, 120.0]
    assert _saved_pdf(app_dir)['pdf_estimate']['est']['categories']
    c = _boot_plain(app_dir)
    assert not [w.value for w in c.warning if "修正前の値" in w.value]


# ---------------------------------------------------------------- 3. 同じ実行の表の修正
def test_table_edit_is_not_dropped_when_other_screen_saved(app_dir):
    b = _boot(app_dir)
    _put_reading(b)
    a = _boot(app_dir)
    _rooms_edit(a, {"0": {"area_m2": 31.0}})
    assert [r['area_m2'] for r in _saved_pdf(app_dir)['pdf_extracted']['data']['rooms']] == [31.0, 13.0]
    b.run()
    _ok(b)
    b.button(key="btn_pdf_estimate").click().run()      # 別の画面で概算を作る（後から操作した画面の内容になる）
    _ok(b)
    _rooms_edit(a, {"0": {"area_m2": 31.0}, "1": {"area_m2": 14.0}})
    assert [r['area_m2'] for r in _saved_pdf(app_dir)['pdf_extracted']['data']['rooms']] == [31.0, 14.0]
    assert [r['area_m2'] for r in a.session_state["proj_sample_furui_pdf_extracted"]['data']['rooms']] == [31.0, 14.0]


# ---------------------------------------------------------------- 2. クラウドとローカルのずれ
@pytest.fixture
def cloud(monkeypatch, app_dir):
    import cloud_store
    store = {}
    monkeypatch.setattr(cloud_store, "enabled", lambda: True)
    monkeypatch.setattr(cloud_store, "get", lambda k: copy.deepcopy(store.get(k)))
    monkeypatch.setattr(cloud_store, "put", lambda k, v: store.__setitem__(k, json.loads(json.dumps(v))))
    monkeypatch.setattr(cloud_store, "delete", lambda k: store.pop(k, None))
    yield store


def test_restart_with_bundled_local_file_keeps_cloud_reading(app_dir, cloud):
    bundled = _saved_data(app_dir)
    s1 = _boot_plain(app_dir)
    _put_reading(s1)
    assert cloud["proj:sample_furui:pdf"]["pdf_extracted"]["file"] == "検証図面.pdf"
    # コンテナの再起動: ローカルはリポジトリ同梱の版に戻り（PDFの記録も無い）、クラウドは残る
    os.remove(_p(app_dir, "sample_furui_pdf.json"))
    with open(_p(app_dir, "sample_furui_data.json"), "w", encoding="utf-8") as f:
        json.dump(bundled, f, ensure_ascii=False)
    s2 = _boot_plain(app_dir)
    assert (s2.session_state["proj_sample_furui_pdf_extracted"] or {}).get("file") == "検証図面.pdf"
    s2.run()
    _ok(s2)
    assert cloud["proj:sample_furui:pdf"]["pdf_extracted"]["file"] == "検証図面.pdf"
    assert (s2.session_state["proj_sample_furui_pdf_extracted"] or {}).get("file") == "検証図面.pdf"


# ---------------------------------------------------------------- 保存場所の移し替え・削除・複製
def test_reading_saved_by_build_1_moves_to_its_own_record(app_dir):
    """build 2026-11-29.1 で案件データの中に保存した読み取り・概算も読み、別の記録に移す"""
    at = _boot(app_dir)
    _put_reading(at)
    at.button(key="btn_pdf_estimate").click().run()
    _ok(at)
    old_style = _saved_pdf(app_dir)
    os.remove(_p(app_dir, "sample_furui_pdf.json"))
    data = _saved_data(app_dir)
    data.update(old_style)
    with open(_p(app_dir, "sample_furui_data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    at2 = _boot(app_dir)
    assert at2.session_state["proj_sample_furui_pdf_extracted"]["file"] == "検証図面.pdf"
    assert at2.session_state["proj_sample_furui_pdf_estimate"]["est"].categories
    at2.run()
    _ok(at2)
    moved = _saved_pdf(app_dir)
    assert moved['pdf_extracted']['file'] == "検証図面.pdf" and moved['pdf_estimate']['est']['categories']
    assert 'pdf_extracted' not in _saved_data(app_dir) and 'pdf_estimate' not in _saved_data(app_dir)
    at3 = _boot(app_dir)
    assert at3.session_state["proj_sample_furui_pdf_extracted"]["file"] == "検証図面.pdf"


def test_idle_open_does_not_write_an_empty_record(app_dir):
    at = _boot(app_dir)
    at.run()
    _ok(at)
    assert not os.path.exists(_p(app_dir, "sample_furui_pdf.json"))


def test_plan_copy_and_delete_handle_the_record(app_dir):
    at = _boot(app_dir)
    _put_reading(at)
    at.button(key="projlist_dup_sample_furui").click().run()
    _ok(at)
    new_pid = at.session_state["current_project"]
    assert new_pid.startswith("sample_furui__plan")
    assert _saved_pdf(app_dir, new_pid)['pdf_extracted']['file'] == "検証図面.pdf"
    assert at.session_state[f"proj_{new_pid}_pdf_extracted"]["file"] == "検証図面.pdf"
    at.button(key=f"projlist_del_{new_pid}").click().run()
    _ok(at)
    assert not os.path.exists(_p(app_dir, f"{new_pid}_pdf.json"))
    assert _saved_pdf(app_dir)['pdf_extracted']['file'] == "検証図面.pdf"    # 元の案件の記録は残る
