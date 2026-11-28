"""build 2026-11-29.2 の反証3回目で見つかった不具合の再現（PDF見積の記録）

A. build .1 形式（案件データの中）の案件を2つの画面で開くと、何もしていない画面が新しい読み取りを上書きする
   （移し替えを「次の保存」まで待っていたため。開いた時点で1回だけ移す）
B. その案件を開いていない画面で「サンプルデータで試す」を押すと、PDFの記録が空で上書きされる
C1. 移し替えの途中でPDFの記録のクラウド書き込みが失敗すると、案件データの旧キーだけ先に消え、読み取りがクラウドから消える
    （PDFの記録を先に書く。失敗すると以降のクラウド書き込みは止まる）
C2. クラウドに書けずローカルにだけある記録は、後から開いた正常な画面でもクラウドへ書き直されず、再起動で消える
D. プランの複製で、元の案件にPDFが無いと、複製先に残っていた古い記録が消えない
"""
import base64
import copy
import json
import os
import shutil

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
def _snapshot(app_dir):
    """projects/ を丸ごと退避し、テストごとに元へ戻す"""
    pdir = os.path.join(app_dir, "projects")
    bak = pdir + ".bak_r3"
    if not os.path.exists(bak):
        shutil.copytree(pdir, bak)
    with open(_p(app_dir, "sample_furui_data.json"), encoding="utf-8") as f:
        d = json.load(f)
    d.pop("pdf_extracted", None)
    d.pop("pdf_estimate", None)
    with open(_p(app_dir, "sample_furui_data.json"), "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    yield
    shutil.rmtree(pdir)
    shutil.copytree(bak, pdir)


def _ss(at, key):
    return at.session_state[key] if key in at.session_state else None


def _ok(at):
    assert not at.exception, [str(e.value) for e in at.exception]


def _boot_plain(app_dir):
    at = AppTest.from_file(os.path.join(app_dir, "app.py"), default_timeout=180)
    at.secrets = {"_apptest_isolated": "1"}
    at.run()
    _ok(at)
    return at


def _reading(file="検証図面.pdf", total=105.0):
    raw = json.loads(json.dumps(RAW))
    raw["total_floor_area_m2"] = total
    return {"file": file, "raw": raw, "data": json.loads(json.dumps(raw)), "seq": 1, "usage": dict(USAGE)}


def _put_reading(at, pid="sample_furui", **kw):
    at.session_state[f"proj_{pid}_pdf_extracted"] = _reading(**kw)
    at.run()
    _ok(at)


def _saved_pdf(app_dir, pid="sample_furui"):
    path = _p(app_dir, f"{pid}_pdf.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _ni(at, suffix):
    found = [n for n in at.number_input if n.key and n.key.endswith(suffix)]
    assert found, [n.key for n in at.number_input]
    return found[0]


def _sample_btn(at):
    return [b for b in at.sidebar.button if b.label == "サンプルデータで試す"][0]


# ---------------------------------------------------------------- A. 旧形式の移し替え中、何もしていない画面が上書きする
def test_A_legacy_idle_session_overwrites_other_sessions_new_reading(app_dir):
    with open(_p(app_dir, "sample_furui_data.json"), encoding="utf-8") as f:
        d = json.load(f)
    d["pdf_extracted"] = _reading(file="旧図面.pdf")            # build 2026-11-29.1 の保存形式
    with open(_p(app_dir, "sample_furui_data.json"), "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    assert _saved_pdf(app_dir) is None

    s1 = _boot_plain(app_dir)       # 画面1: 開いただけ
    assert s1.session_state["proj_sample_furui_pdf_extracted"]["file"] == "旧図面.pdf"
    sig1 = s1.session_state["_pdf_sig_sample_furui"]
    s2 = _boot_plain(app_dir)       # 画面2: 開いて、新しい図面を読み取る（料金がかかる）
    _put_reading(s2, file="新図面.pdf", total=120.0)
    assert _saved_pdf(app_dir)["pdf_extracted"]["file"] == "新図面.pdf"

    s1.run()                        # 画面1 は何も変えずに1回操作しただけ
    _ok(s1)
    saved = _saved_pdf(app_dir)
    print("sig1 after boot:", sig1, " saved file after idle s1 run:", saved["pdf_extracted"]["file"])
    assert saved["pdf_extracted"]["file"] == "新図面.pdf", "何もしていない画面が旧形式の読み取りで新しい読み取りを上書きした"


# ---------------------------------------------------------------- B. 「サンプルデータで試す」でPDFの記録が消える
def test_B_sample_button_wipes_pdf_record_in_session_that_never_opened_it(app_dir):
    s1 = _boot(app_dir)
    _put_reading(s1)
    assert _saved_pdf(app_dir)["pdf_extracted"]["file"] == "検証図面.pdf"
    mods_before = json.load(open(_p(app_dir, "sample_furui_data.json"), encoding="utf-8")).get("mods")

    # 別の案件が先頭にある状態（＝起動時に sample_furui を復元しない画面）
    with open(_p(app_dir, "index.json"), encoding="utf-8") as f:
        idx = json.load(f)
    idx = {"other": {"name": "別案件", "file_name": "other.txt", "created": "2026-01-01 00:00"}, **idx}
    with open(_p(app_dir, "index.json"), "w", encoding="utf-8") as f:
        json.dump(idx, f, ensure_ascii=False)
    shutil.copy(_p(app_dir, "sample_furui.txt"), _p(app_dir, "other.txt"))

    s2 = _boot_plain(app_dir)
    assert s2.session_state["current_project"] == "other"
    assert "_pdf_sig_sample_furui" not in s2.session_state
    _sample_btn(s2).click().run()
    _ok(s2)
    saved = _saved_pdf(app_dir)
    mods_after = json.load(open(_p(app_dir, "sample_furui_data.json"), encoding="utf-8")).get("mods")
    print("pdf record after sample click:", saved, "| mods kept:", mods_before == mods_after)
    assert (saved or {}).get("pdf_extracted", {}).get("file") == "検証図面.pdf", "PDFの記録が {} で上書きされた"


# ---------------------------------------------------------------- C. クラウド（擬似）
class _FlakyCloud:
    def __init__(self):
        self.store = {}
        self.fail_keys = set()

    def get(self, k):
        return copy.deepcopy(self.store.get(k))

    def put(self, k, v):
        import cloud_store
        if k in self.fail_keys:
            self.fail_keys.discard(k)
            raise cloud_store.CloudStoreError("一時的な障害（擬似）")
        self.store[k] = json.loads(json.dumps(v))

    def delete(self, k):
        self.store.pop(k, None)


@pytest.fixture
def cloud(monkeypatch, app_dir):
    import cloud_store
    c = _FlakyCloud()
    monkeypatch.setattr(cloud_store, "enabled", lambda: True)
    monkeypatch.setattr(cloud_store, "get", c.get)
    monkeypatch.setattr(cloud_store, "put", c.put)
    monkeypatch.setattr(cloud_store, "delete", c.delete)
    yield c


def _restart_container(app_dir):
    """再起動: ローカルは同梱版に戻る（PDFの記録は無い）"""
    bak = os.path.join(app_dir, "projects.bak_r3")
    if os.path.exists(_p(app_dir, "sample_furui_pdf.json")):
        os.remove(_p(app_dir, "sample_furui_pdf.json"))
    shutil.copy(os.path.join(bak, "sample_furui_data.json"), _p(app_dir, "sample_furui_data.json"))


def test_C1_migration_strips_legacy_before_pdf_put_succeeds(app_dir, cloud):
    """移し替え: 案件データ（旧キー無し）を先にクラウドへ書き、PDFの記録のクラウド書き込みが失敗すると、クラウドから読み取りが消える"""
    with open(_p(app_dir, "index.json"), encoding="utf-8") as f:
        idx = json.load(f)
    with open(_p(app_dir, "sample_furui_data.json"), encoding="utf-8") as f:
        d = json.load(f)
    d["pdf_extracted"] = _reading(file="旧図面.pdf")
    with open(_p(app_dir, "sample_furui.txt"), "rb") as f:
        cad = base64.b64encode(f.read()).decode("ascii")
    cloud.store.update({"index": idx, "proj:sample_furui:data": d, "proj:sample_furui:cad": {"b64": cad}})

    s1 = _boot_plain(app_dir)
    assert s1.session_state["proj_sample_furui_pdf_extracted"]["file"] == "旧図面.pdf"
    cloud.fail_keys.add("proj:sample_furui:pdf")
    s1.run()
    _ok(s1)
    print("cloud data has legacy:", "pdf_extracted" in cloud.store["proj:sample_furui:data"],
          "| cloud pdf record:", "proj:sample_furui:pdf" in cloud.store)
    _restart_container(app_dir)
    s3 = _boot_plain(app_dir)
    got = _ss(s3, "proj_sample_furui_pdf_extracted")
    assert got and got.get("file") == "旧図面.pdf", "移し替え中の一時障害で、保存済みの読み取りが消えた"


def test_C2_local_only_record_is_never_pushed_by_healthy_sessions(app_dir, cloud):
    """PDFの記録のクラウド書き込みが1回失敗すると、後から開いた正常な画面はローカルから表示するが、クラウドへは二度と書かない"""
    s1 = _boot_plain(app_dir)
    cloud.fail_keys.add("proj:sample_furui:pdf")
    _put_reading(s1)
    assert _saved_pdf(app_dir)["pdf_extracted"]["file"] == "検証図面.pdf"
    assert "proj:sample_furui:pdf" not in cloud.store
    s2 = _boot_plain(app_dir)                     # 新しい画面（クラウド正常）
    assert s2.session_state["proj_sample_furui_pdf_extracted"]["file"] == "検証図面.pdf"   # 表示はされる
    for _ in range(3):
        s2.run()
        _ok(s2)
    print("cloud pdf record after healthy session:", "proj:sample_furui:pdf" in cloud.store)
    _restart_container(app_dir)
    s3 = _boot_plain(app_dir)
    got = _ss(s3, "proj_sample_furui_pdf_extracted")
    assert got and got.get("file") == "検証図面.pdf", "正常な画面で表示されていた読み取りが、再起動で消えた"


# ---------------------------------------------------------------- D. 複製先に残っていた記録
def test_D_duplicate_does_not_clear_destination_record(app_dir):
    """削除済みプランの記録が（開いたままの別の画面の操作で）残っていると、同じIDで複製したプランに出る"""
    s1 = _boot(app_dir)
    s1.button(key="projlist_dup_sample_furui").click().run()
    _ok(s1)
    plan = s1.session_state["current_project"]
    assert plan == "sample_furui__plan2"
    _put_reading(s1, pid=plan, file="削除するプランの図面.pdf")
    assert _saved_pdf(app_dir, plan)["pdf_extracted"]["file"] == "削除するプランの図面.pdf"

    s2 = _boot_plain(app_dir)
    s2.button(key=f"projlist_del_{plan}").click().run()
    _ok(s2)
    assert _saved_pdf(app_dir, plan) is None

    _ni(s1, "_pdf_total__pdf").set_value(111.0).run()    # 開いたままの画面1が、そのプランの読み取りを直す
    _ok(s1)
    assert _saved_pdf(app_dir, plan) is not None          # 削除したプランの記録が戻る

    s2.button(key="projlist_dup_sample_furui").click().run()   # 画面2で改めて複製（元の案件にPDFは無い）
    _ok(s2)
    new_pid = s2.session_state["current_project"]
    got = _ss(s2, f"proj_{new_pid}_pdf_extracted")
    print("new plan:", new_pid, "pdf shown:", (got or {}).get("file"))
    assert not got, "元の案件に無いPDFの読み取りが、新しく複製したプランに出た"
