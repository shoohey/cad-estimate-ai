"""2026-11-28 菰田様（差し戻し）: どのページからでも修正や AI への指示・学習ができるように、同じ機能をつけてください。

- すべてのタブの先頭に「修正・AIへの指示・学習」（開くと同じ機能）
- 明細を直す／行を追加する: 見積修正と同じ修正データに入り、どのページにも反映・変更履歴に記録
- AIに指示する: 打合せ変更と同じ変更案の確認・反映（既定ではこの見積を直す）
- AIに教える: 実績比較の「AIの金額が違う」「不要」と同じ学習データ（全案件共通は弊社への修正依頼になる）
- 2つのページで同時に開いても部品が衝突しない
"""
import json
import os

import pytest

import ai_client
from tests.regression.test_feedback_20260804_app import _boot, app_dir, _no_cloud  # noqa: F401

TABS = ["proj", "summary", "mod", "detail", "andpad", "cad", "actual", "meeting", "equip", "master",
        "pdf", "history", "fb"]


def _p(app_dir, name):
    return os.path.join(app_dir, "projects", name)


@pytest.fixture(autouse=True)
def _fresh_project(app_dir):
    """各テストの前に、サンプル案件の修正・学習データを元に戻す（テスト同士で影響しない）"""
    orig_path = _p(app_dir, "sample_furui_data.json.orig")
    if not os.path.exists(orig_path):
        with open(_p(app_dir, "sample_furui_data.json"), encoding="utf-8") as f:
            orig = f.read()
        with open(orig_path, "w", encoding="utf-8") as f:
            f.write(orig)
    with open(orig_path, encoding="utf-8") as f:
        orig = f.read()
    with open(_p(app_dir, "sample_furui_data.json"), "w", encoding="utf-8") as f:
        f.write(orig)
    for name in ("sample_furui_diff_notes.json", "diff_reason_library.json"):
        if os.path.exists(_p(app_dir, name)):
            os.remove(_p(app_dir, name))
    yield


def _data(app_dir):
    with open(_p(app_dir, "sample_furui_data.json"), encoding="utf-8") as f:
        return json.load(f)


def _log(app_dir):
    path = _p(app_dir, "sample_furui_changelog.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _ok(at):
    assert not at.exception, [str(e.value) for e in at.exception]


def _open(at, tab, mode=None):
    at.toggle(key=f"assist_open_{tab}").set_value(True).run()
    _ok(at)
    if mode:
        r = at.radio(key=f"assist_{tab}_mode")
        r.set_value([o for o in r.options if o.startswith(mode)][0]).run()
        _ok(at)


KITCHEN = "14_0"   # サンプル案件の「ｷｯﾁﾝｾｯﾄ 壁付型 I-255」（住宅設備機器工事の1行目）


def _widget(at, kind, prefix):
    """キーが prefix で始まる部品（入力欄のキーには明細の今の内容の印が付く）"""
    found = [w for w in getattr(at, kind) if str(w.key or '').startswith(prefix)]
    assert len(found) == 1, (prefix, [w.key for w in getattr(at, kind)])
    return found[0]


def _select(at, key, value, text):
    """選択肢を元の値で選ぶ（AppTest の select_index は format_func 付きだと表示文字列を値として渡してしまうため）"""
    at.selectbox(key=key).set_value(value).run()
    _ok(at)
    sb = at.selectbox(key=key)
    assert sb.value == value and text in sb.options[sb.index], (value, sb.options[sb.index])
    return sb.value


def test_every_tab_has_the_same_panel(app_dir):
    at = _boot(app_dir)
    keys = {t.key for t in at.toggle}
    for tab in TABS:
        assert f"assist_open_{tab}" in keys, tab
    # 閉じている間は中身を出さない（重くしない）
    assert not [r for r in at.radio if str(r.key).startswith("assist_")]


def test_fix_item_from_andpad_tab_updates_estimate_and_teaches(app_dir):
    at = _boot(app_dir)
    _open(at, "andpad", "明細を直す")
    k = _select(at, "assist_andpad_fix_item", KITCHEN, "ｷｯﾁﾝｾｯﾄ")
    before = [m for m in at.metric if m.label == "発注総額"][0].value
    _widget(at, "number_input", f"assist_andpad_fix_est_{k}_").set_value(600000).run()
    _widget(at, "checkbox", f"assist_andpad_fix_teach_{k}_").check().run()
    at.button(key="assist_andpad_fix_apply").click().run()
    _ok(at)
    ov = _data(app_dir)["mods"]["overrides"][k]
    assert ov["estimate_price"] == 600000
    assert ov["order_price"] == round(600000 * 360000 / 514300)   # 原価も粗利率を保って連動（2026-08-07 MTG）
    # 同じ見積を見ているので、ANDPAD（発注総額）にも反映される
    assert [m for m in at.metric if m.label == "発注総額"][0].value != before
    # 変更履歴: 手動修正（見積の変更）と AIに教える（学習）
    log = json.dumps(_log(app_dir)[-4:], ensure_ascii=False)
    assert "手動修正" in log and "AIに教える" in log and "ｷｯﾁﾝｾｯﾄ" in log
    # 学習データ: 実績比較の「AIの金額が違う」と同じ辞書（fix・全案件共通）とライブラリ
    with open(_p(app_dir, "sample_furui_diff_notes.json"), encoding="utf-8") as f:
        notes = json.load(f)
    fix = [v for kk, v in notes.items() if "ｷｯﾁﾝｾｯﾄ" in kk]
    assert fix and fix[0]["fix"] is True and fix[0]["scope"] == "global" and fix[0]["category"] == "単価差"
    assert fix[0]["actual_amount"] == int(ov["quantity"] * 600000) and fix[0]["ai_amount"] == 514300
    with open(_p(app_dir, "diff_reason_library.json"), encoding="utf-8") as f:
        lib = json.load(f)
    entries = [e for kk, r in lib.items() if "ｷｯﾁﾝｾｯﾄ" in kk for e in r.get("entries", [])]
    assert any(e.get("fix") for e in entries), lib


def test_add_and_delete_row_from_cad_tab(app_dir):
    at = _boot(app_dir)
    _open(at, "cad", "明細を直す")
    at.radio(key="assist_cad_fix_sub").set_value("行を追加する").run()
    # 名称が空ならエラー（追加しない）
    at.button(key="assist_cad_add_apply").click().run()
    _ok(at)
    assert any("名称" in e.value for e in at.error)
    assert not _data(app_dir)["mods"].get("new_items")
    at.text_input(key="assist_cad_add_name").set_value("カーポート").run()
    at.number_input(key="assist_cad_add_est").set_value(300000).run()
    at.button(key="assist_cad_add_apply").click().run()
    _ok(at)
    new = _data(app_dir)["mods"]["new_items"]
    assert len(new) == 1 and new[0]["name"] == "カーポート" and new[0]["estimate_price"] == 300000
    assert new[0]["order_price"] == round(300000 * 0.67)
    # 追加した行を、別のページ（変更履歴）から削除できる
    _open(at, "history", "明細を直す")
    _select(at, "assist_history_fix_item", "new_0", "カーポート")
    at.button(key="assist_history_fix_delete").click().run()
    _ok(at)
    assert not _data(app_dir)["mods"].get("new_items")


def test_ai_instruction_from_detail_tab_applies_to_this_estimate(app_dir, monkeypatch):
    calls = []

    def fake_parse(text, summary):
        calls.append((text, summary))
        return [{'category': '住宅設備機器工事', 'item_name': 'キッチン', 'change_type': 'price',
                 'proposed': '600,000円', 'amount': 600000, 'confidence': 'high', 'reason': '指示'}]
    monkeypatch.setattr(ai_client, "parse_voice_command", fake_parse)
    at = _boot(app_dir)
    _open(at, "detail", "AIに指示")
    # 空のまま押すとエラー（AIを呼ばない）
    at.button(key="assist_detail_ai_parse").click().run()
    _ok(at)
    assert not calls and any("指示を入れて" in e.value for e in at.error)
    at.text_area(key="assist_detail_ai_text").set_value("キッチンを60万円に").run()
    at.button(key="assist_detail_ai_parse").click().run()
    _ok(at)
    assert calls and calls[0][0] == "キッチンを60万円に" and "ｷｯﾁﾝｾｯﾄ" in calls[0][1]
    assert at.session_state["proj_sample_furui_ai_proposals_src"] == "AIへの指示（見積明細）"
    # 既定は「この見積を直す」（別プランを作らない）。自分で打った指示なので高確度は最初からチェック
    assert _widget(at, "checkbox", "assist_detail_props_to_new_plan").value is False
    apply_btn = at.button(key="assist_detail_btn_apply_props")
    assert apply_btn.label == "選択した1件を反映"
    plans_before = set(at.session_state["projects"])
    apply_btn.click().run()
    _ok(at)
    assert set(at.session_state["projects"]) == plans_before
    ovs = _data(app_dir)["mods"]["overrides"]
    assert any(v.get("estimate_price") == 600000 for v in ovs.values()), ovs
    log = _log(app_dir)
    assert any(l["source"] == "AIへの指示" and "ｷｯﾁﾝｾｯﾄ" in l["summary"] for l in log[-3:]), log[-3:]


def test_ai_error_is_shown_not_crash(app_dir, monkeypatch):
    def boom(text, summary):
        raise ai_client.AIClientError("通信エラー（テスト）")
    monkeypatch.setattr(ai_client, "parse_voice_command", boom)
    at = _boot(app_dir)
    _open(at, "fb", "AIに指示")
    at.text_area(key="assist_fb_ai_text").set_value("エアコンを2台に").run()
    at.button(key="assist_fb_ai_parse").click().run()
    _ok(at)
    assert any("読み取りに失敗" in e.value for e in at.error)


def test_teach_from_history_tab_and_withdraw(app_dir):
    at = _boot(app_dir)
    _open(at, "history", "AIに教える")
    k = _select(at, "assist_history_teach_item", KITCHEN, "ｷｯﾁﾝｾｯﾄ")
    at.selectbox(key="assist_history_teach_cat").set_value("単価差").run()
    at.number_input(key=f"assist_history_teach_amount_{k}").set_value(450000).run()
    at.text_input(key="assist_history_teach_note").set_value("標準はこのグレード").run()
    at.button(key="assist_history_teach_apply").click().run()
    _ok(at)
    with open(_p(app_dir, "sample_furui_diff_notes.json"), encoding="utf-8") as f:
        notes = json.load(f)
    hit = {kk: v for kk, v in notes.items() if "ｷｯﾁﾝｾｯﾄ" in kk}
    assert len(hit) == 1
    note = list(hit.values())[0]
    assert note["fix"] is True and note["actual_amount"] == 450000 and note["reason"] == "標準はこのグレード"
    assert note["diff"] == note["ai_amount"] - 450000
    with open(_p(app_dir, "diff_reason_library.json"), encoding="utf-8") as f:
        lib = json.load(f)
    assert any(e.get("fix") for kk, r in lib.items() if "ｷｯﾁﾝｾｯﾄ" in kk for e in r.get("entries", []))
    # 登録済みの表示と取り下げ
    assert any("登録済み" in i.value for i in at.info)
    at.button(key="assist_history_teach_undo").click().run()
    _ok(at)
    with open(_p(app_dir, "sample_furui_diff_notes.json"), encoding="utf-8") as f:
        assert not [kk for kk in json.load(f) if "ｷｯﾁﾝｾｯﾄ" in kk]
    with open(_p(app_dir, "diff_reason_library.json"), encoding="utf-8") as f:
        lib = json.load(f)
    assert not [e for kk, r in lib.items() if "ｷｯﾁﾝｾｯﾄ" in kk for e in r.get("entries", [])]


def test_teach_project_only_does_not_go_to_library(app_dir):
    at = _boot(app_dir)
    _open(at, "summary", "AIに教える")
    _select(at, "assist_summary_teach_item", KITCHEN, "ｷｯﾁﾝｾｯﾄ")
    r = at.radio(key="assist_summary_teach_scope")
    r.set_value([o for o in r.options if o == "この案件のみ"][0]).run()
    at.button(key="assist_summary_teach_apply").click().run()
    _ok(at)
    with open(_p(app_dir, "sample_furui_diff_notes.json"), encoding="utf-8") as f:
        note = [v for kk, v in json.load(f).items() if "ｷｯﾁﾝｾｯﾄ" in kk][0]
    assert note["scope"] == "project" and note["fix"] is True and note["diff"] == 0   # 金額不明は差0
    lib_path = _p(app_dir, "diff_reason_library.json")
    if os.path.exists(lib_path):
        with open(lib_path, encoding="utf-8") as f:
            assert not [kk for kk in json.load(f) if "ｷｯﾁﾝｾｯﾄ" in kk]


def test_two_panels_open_at_once_do_not_collide(app_dir):
    at = _boot(app_dir)
    at.session_state["proj_sample_furui_ai_proposals"] = [
        {'category': '住宅設備機器工事', 'item_name': 'キッチン', 'change_type': 'price',
         'proposed': '514,300円', 'amount': 514300, 'confidence': 'high', 'reason': '指示'}]
    at.session_state["proj_sample_furui_ai_proposals_src"] = "音声変更"
    at.run()
    for tab in ("andpad", "detail", "meeting"):
        _open(at, tab, "AIに指示")
    _ok(at)
    # 打合せ変更タブ本体の変更案（従来のキー）と、各ページの変更案（前置き付きのキー）が両方出る
    keys = {b.key for b in at.button}
    for k in ("btn_apply_props", "assist_andpad_btn_apply_props", "assist_detail_btn_apply_props",
              "assist_meeting_btn_apply_props"):
        assert k in keys, k
