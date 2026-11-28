"""2026-11-28 FB対応の独立レビュー・反証テストで見つかった不具合の再現（画面）

- マイナスの明細を選ぶとパネルが落ちる
- パネルの入力欄が古い値のまま残り、別の場所での修正を黙って上書きする（元に戻す・追加行の削除・別パネル）
- 名称の末尾の全角空白を削って、何も変えていないのに修正扱い・ANDPADの修正が外れる
- パネルの操作で、後ろのタブの入力状態（開いたパネル・分ける明細の選択）が消える
- 追加行の単価の修正が変更履歴に残らない
- 追加した行（AIが計上していない行）を「AIの金額が違う」として教えられる
- 「AIに指示」が、未反映の変更案を消す
- 保存した分け方が、あとで原価を変えると黙って消える
- 管理費の「合計を変える」は何も反映されないのに成功と出る
- 「分ける前に戻す」で、合計を変えたときの見積の変更が戻らない
- 数量が1でない明細の「合計を変える」で1行目がマイナスになる
"""
import json
import os

import pytest
from streamlit.proto.WidgetStates_pb2 import WidgetState

import ai_client
from tests.regression.test_feedback_20260804_app import _boot, app_dir, _no_cloud  # noqa: F401
from tests.regression.test_merge_rules_1113_app import _find_id, _run_with

KITCHEN = "14_0"          # ｷｯﾁﾝｾｯﾄ　壁付型　I-255　（名称の末尾に全角空白がある）
NEGATIVE = "3_4"          # 金物費捻出（マイナスの明細）
KYOTSU_KEY = "23_220002_0"


def _p(app_dir, name):
    return os.path.join(app_dir, "projects", name)


@pytest.fixture(autouse=True)
def _fresh_project(app_dir):
    orig_path = _p(app_dir, "sample_furui_data.json.orig")
    if not os.path.exists(orig_path):
        with open(_p(app_dir, "sample_furui_data.json"), encoding="utf-8") as f:
            orig = f.read()
        with open(orig_path, "w", encoding="utf-8") as f:
            f.write(orig)
    with open(orig_path, encoding="utf-8") as f:
        orig = json.load(f)
    orig.pop('andpad_mods', None)
    with open(_p(app_dir, "sample_furui_data.json"), "w", encoding="utf-8") as f:
        json.dump(orig, f, ensure_ascii=False)
    for name in ("sample_furui_diff_notes.json", "diff_reason_library.json", "andpad_split_library.json"):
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


def _widget(at, kind, prefix):
    """キーが prefix で始まる部品（入力欄のキーには明細の今の内容の印が付くので前方一致で探す）"""
    found = [w for w in getattr(at, kind) if str(w.key or '').startswith(prefix)]
    assert len(found) == 1, (prefix, [w.key for w in getattr(at, kind)])
    return found[0]


def _fix(at, tab, k):
    _open(at, tab, "明細を直す")
    sub = at.radio(key=f"assist_{tab}_fix_sub")
    if sub.value != "今の明細を直す":          # 直し方の選択は覚えているので、明細を直す方に切り替える
        sub.set_value("今の明細を直す").run()
    at.selectbox(key=f"assist_{tab}_fix_item").set_value(k).run()
    _ok(at)


def _fix_est(at, tab, k):
    return _widget(at, "number_input", f"assist_{tab}_fix_est_{k}_")


def _metric(at, label):
    return int([m for m in at.metric if m.label == label][0].value.replace("¥", "").replace(",", ""))


# ---------- パネル ----------

def test_negative_row_does_not_crash_panel(app_dir):
    at = _boot(app_dir)
    _fix(at, "summary", NEGATIVE)
    assert _fix_est(at, "summary", NEGATIVE).value < 0
    # 後ろの内容（見積概要の本文）まで描かれている
    _open(at, "cad")
    assert any("CADデータ解析結果" in m.value for m in at.markdown)


def test_panel_fields_follow_changes_made_elsewhere(app_dir):
    at = _boot(app_dir)
    _fix(at, "summary", KITCHEN)
    _fix(at, "andpad", KITCHEN)
    _fix_est(at, "andpad", KITCHEN).set_value(600000).run()
    at.button(key="assist_andpad_fix_apply").click().run()
    _ok(at)
    assert _data(app_dir)["mods"]["overrides"][KITCHEN]["estimate_price"] == 600000
    # 見積概要のパネルも新しい値になっている → 数量だけ変えても 600,000 は消えない
    assert _fix_est(at, "summary", KITCHEN).value == 600000
    _widget(at, "number_input", f"assist_summary_fix_qty_{KITCHEN}_").set_value(2.0).run()
    at.button(key="assist_summary_fix_apply").click().run()
    _ok(at)
    ov = _data(app_dir)["mods"]["overrides"][KITCHEN]
    assert (ov["quantity"], ov["estimate_price"]) == (2.0, 600000), ov
    # 元に戻す → 入力欄も元の値。何も触らず「この内容で直す」を押しても修正は復活しない
    at.button(key="assist_summary_fix_revert").click().run()
    _ok(at)
    assert KITCHEN not in _data(app_dir)["mods"]["overrides"]
    assert _fix_est(at, "summary", KITCHEN).value == 514300
    at.button(key="assist_summary_fix_apply").click().run()
    _ok(at)
    assert KITCHEN not in _data(app_dir)["mods"]["overrides"]
    assert any("変更がありません" in i.value for i in at.info)


def test_untouched_apply_keeps_fullwidth_spaces_and_andpad_mods(app_dir):
    """名称の末尾の全角空白を削らない（削ると誤適用防止のチェックでANDPADの修正が外れる）"""
    at = _boot(app_dir)
    _fix(at, "detail", KITCHEN)
    at.button(key="assist_detail_fix_apply").click().run()
    _ok(at)
    assert KITCHEN not in _data(app_dir)["mods"]["overrides"]
    _widget(at, "text_input", f"assist_detail_fix_summary_{KITCHEN}_").set_value("標準").run()
    at.button(key="assist_detail_fix_apply").click().run()
    _ok(at)
    ov = _data(app_dir)["mods"]["overrides"][KITCHEN]
    assert ov["summary"] == "標準"
    assert ov.get("name", "ｷｯﾁﾝｾｯﾄ　壁付型　I-255　") == "ｷｯﾁﾝｾｯﾄ　壁付型　I-255　"


def test_panel_action_keeps_other_tabs_state(app_dir):
    """パネルで直しても、後ろのタブで開いたパネル・ANDPADの「分ける明細」の選択が消えない"""
    at = _boot(app_dir)
    _open(at, "cad", "明細を直す")
    at.selectbox(key="andpad_split_item").set_value('1_10001_0').run()
    _ok(at)
    _fix(at, "summary", KITCHEN)
    _fix_est(at, "summary", KITCHEN).set_value(600000).run()
    at.button(key="assist_summary_fix_apply").click().run()
    _ok(at)
    assert _data(app_dir)["mods"]["overrides"][KITCHEN]["estimate_price"] == 600000
    assert at.toggle(key="assist_open_cad").value is True
    assert at.selectbox(key="andpad_split_item").value == '1_10001_0'


def test_added_rows_edit_log_and_delete_shift(app_dir):
    at = _boot(app_dir)
    _open(at, "cad", "明細を直す")
    at.radio(key="assist_cad_fix_sub").set_value("行を追加する").run()
    for name, price in (("カーポート", 300000), ("物置", 100000)):
        at.text_input(key="assist_cad_add_name").set_value(name).run()
        at.number_input(key="assist_cad_add_est").set_value(price).run()
        at.button(key="assist_cad_add_apply").click().run()
        _ok(at)
        assert at.text_input(key="assist_cad_add_name").value == ""      # 追加したら入力欄は空に戻る（二重追加の防止）
    assert [n['name'] for n in _data(app_dir)["mods"]["new_items"]] == ["カーポート", "物置"]
    # 追加行の単価を直すと変更履歴に残る
    _fix(at, "history", "new_1")
    n_log = len(_log(app_dir))
    _fix_est(at, "history", "new_1").set_value(120000).run()
    at.button(key="assist_history_fix_apply").click().run()
    _ok(at)
    assert _data(app_dir)["mods"]["new_items"][1]["estimate_price"] == 120000
    assert any("物置" in l["summary"] and "120,000" in l["summary"] for l in _log(app_dir)[n_log:]), _log(app_dir)[n_log:]
    # 追加行の削除は確認のチェックが要る（元に戻せないため）
    at.selectbox(key="assist_history_fix_item").set_value("new_0").run()
    assert at.button(key="assist_history_fix_delete").disabled
    _widget(at, "checkbox", "assist_history_fix_delconfirm_new_0_").check().run()
    at.button(key="assist_history_fix_delete").click().run()
    _ok(at)
    assert [n['name'] for n in _data(app_dir)["mods"]["new_items"]] == ["物置"]
    # 繰り上がった 物置 の入力欄は 物置 の値。そのまま押しても 物置 は壊れない
    at.selectbox(key="assist_history_fix_item").set_value("new_0").run()
    assert _widget(at, "text_input", "assist_history_fix_name_new_0_").value == "物置"
    assert _fix_est(at, "history", "new_0").value == 120000
    at.button(key="assist_history_fix_apply").click().run()
    _ok(at)
    assert _data(app_dir)["mods"]["new_items"][0]["name"] == "物置"
    assert _data(app_dir)["mods"]["new_items"][0]["estimate_price"] == 120000


def test_added_rows_cannot_be_taught_as_ai_mistakes(app_dir):
    at = _boot(app_dir)
    _open(at, "cad", "明細を直す")
    at.radio(key="assist_cad_fix_sub").set_value("行を追加する").run()
    at.text_input(key="assist_cad_add_name").set_value("カーポート").run()
    at.number_input(key="assist_cad_add_est").set_value(300000).run()
    at.button(key="assist_cad_add_apply").click().run()
    _ok(at)
    _open(at, "cad", "AIに教える")
    sb = at.selectbox(key="assist_cad_teach_item")
    assert not [o for o in sb.options if "カーポート" in o]
    _fix(at, "cad", "new_0")
    assert not [c for c in at.checkbox if str(c.key or '').startswith("assist_cad_fix_teach_new_0")]


def test_ai_instruction_does_not_drop_pending_proposals(app_dir, monkeypatch):
    monkeypatch.setattr(ai_client, "parse_voice_command", lambda text, summary: [])
    at = _boot(app_dir)
    pending = [{'category': '住宅設備機器工事', 'item_name': 'キッチン', 'change_type': 'price',
                'proposed': '600,000円', 'amount': 600000, 'confidence': 'high', 'reason': '提案書'}]
    at.session_state["proj_sample_furui_ai_proposals"] = [dict(p) for p in pending]
    at.session_state["proj_sample_furui_ai_proposals_src"] = "提案書反映（test.pdf）"
    at.run()
    _open(at, "andpad", "AIに指示")
    assert any("未反映の変更案" in w.value for w in at.warning)
    # 提案書から読んだ変更案は、パネルでも既定で別プランに反映（元の見積を守る）
    assert _widget(at, "checkbox", "assist_andpad_props_to_new_plan").value is True
    at.text_area(key="assist_andpad_ai_text").set_value("よくわからない指示").run()
    at.button(key="assist_andpad_ai_parse").click().run()
    _ok(at)
    assert at.session_state["proj_sample_furui_ai_proposals"] == pending
    assert at.session_state["proj_sample_furui_ai_proposals_src"] == "提案書反映（test.pdf）"


# ---------- 明細を分ける ----------

def _split(at, key, edits, added=(), change_total=False, gen=1):
    if at.selectbox(key="andpad_split_item").value != key:
        at.selectbox(key="andpad_split_item").set_value(key).run()
    if change_total:
        r = at.radio(key="andpad_split_mode")
        r.set_value([o for o in r.options if o.startswith("合計を入れた金額に変える")][0]).run()
    eid = _find_id(at, f"andpad_split_editor_{key}_{gen}") if gen is not None else None
    btn_id = at.button(key="andpad_split_apply").proto.id
    states = {btn_id: WidgetState(id=btn_id, trigger_value=True)}
    if eid:
        states[eid] = WidgetState(id=eid, string_value=json.dumps(
            {"edited_rows": edits, "added_rows": list(added), "deleted_rows": []}))
    _run_with(at, states)


def test_saved_split_is_not_lost_silently_after_cost_change(app_dir):
    at = _boot(app_dir)
    at.button(key="andpad_split_example").click().run()
    _split(at, KYOTSU_KEY, {"1": {"施工費": 67000}, "2": {"施工費": 60000}})
    assert _data(app_dir)['andpad_mods'][KYOTSU_KEY]['base_total'] == 272952
    # あとで見積の原価を変える（パネルで見積単価を直す → 原価も連動）
    k = "23_1"
    _fix(at, "summary", k)
    _fix_est(at, "summary", k).set_value(500000).run()
    at.button(key="assist_summary_fix_apply").click().run()
    _ok(at)
    # 分け方は捨てずに残し、反映できていないことを知らせ、保存した分け方を表に入れて分け直せる
    assert any("反映していません" in w.value and "●共通仮設工事" in w.value for w in at.warning), [w.value for w in at.warning]
    assert KYOTSU_KEY in _data(app_dir)['andpad_mods']
    assert at.selectbox(key="andpad_split_item").value == KYOTSU_KEY
    _split(at, KYOTSU_KEY, {}, gen=None)
    m = _data(app_dir)['andpad_mods'][KYOTSU_KEY]
    new_total = _data(app_dir)['mods']['overrides'][k]['order_price']
    assert m['base_total'] == new_total == sum(a['amount'] for a in m['allocs'])
    assert ('電気料金（中電）', 67000) in {(a['vendor'], a['amount']) for a in m['allocs']}
    assert not any("反映していません" in w.value for w in at.warning)


def test_change_total_refused_for_management_fee(app_dir):
    at = _boot(app_dir)
    keys = at.selectbox(key="andpad_split_item").options
    at.selectbox(key="andpad_split_item").set_value("22_1_0").run()
    _ok(at)
    before = _metric(at, "発注総額")
    eid = _find_id(at, "andpad_split_editor_22_1_0_0")
    r = at.radio(key="andpad_split_mode")
    r.set_value([o for o in r.options if o.startswith("合計を入れた金額に変える")][0]).run()
    btn_id = at.button(key="andpad_split_apply").proto.id
    _run_with(at, {eid: WidgetState(id=eid, string_value=json.dumps(
                       {"edited_rows": {"0": {"施工費": 350000, "材料費": 0}}, "added_rows": [], "deleted_rows": []})),
                   btn_id: WidgetState(id=btn_id, trigger_value=True)})
    assert any("管理費" in e.value for e in at.error), [e.value for e in at.error]
    assert "22_0" not in _data(app_dir)['mods']['overrides']
    assert "22_1_0" not in (_data(app_dir).get('andpad_mods') or {})
    assert _metric(at, "発注総額") == before
    assert keys


def test_reset_split_keeps_estimate_change_and_says_so(app_dir):
    """「合計を変える」で直した見積は見積の修正として残る。分ける前に戻す・全ての修正をリセットは分け方だけを戻し、
    見積はそのままと表示する（見積も戻す仕組みは反証3回目で廃止。test_fb_1128_review2_app.py の冒頭を参照）"""
    at = _boot(app_dir)
    before = _metric(at, "発注総額")
    n_log = len(_log(app_dir))
    at.button(key="andpad_split_example").click().run()
    _split(at, KYOTSU_KEY, {"0": {"施工費": 100000}, "1": {"施工費": 67000}, "2": {"施工費": 60000}},
           change_total=True)
    assert _metric(at, "発注総額") == before + 227000 - 272952
    assert any("分ける前に戻す" in m.value and "見積は戻りません" in m.value for m in at.success), \
        [m.value for m in at.success]
    # 変更履歴は1件にまとめる（手動修正が二重に出ない）
    new_logs = _log(app_dir)[n_log:]
    assert len(new_logs) == 1 and "原価" in new_logs[0]["summary"], new_logs
    at.button(key="andpad_split_reset").click().run()
    _ok(at)
    saved = _data(app_dir)
    assert KYOTSU_KEY not in (saved.get('andpad_mods') or {})
    assert _metric(at, "発注総額") == before + 227000 - 272952
    assert any("そのまま" in m.value for m in at.success), [m.value for m in at.success]
    # 全ての修正をリセットでも同じ
    at.button(key="andpad_split_example").click().run()
    _split(at, KYOTSU_KEY, {"0": {"施工費": 100000}, "1": {"施工費": 67000}}, change_total=True, gen=4)
    assert _metric(at, "発注総額") == before + 167000 - 272952
    at.button(key="andpad_reset_all").click().run()
    _ok(at)
    assert not (_data(app_dir).get('andpad_mods') or {})
    assert _metric(at, "発注総額") == before + 167000 - 272952


def test_change_total_with_fractional_quantity_keeps_rows_non_negative(app_dir):
    at = _boot(app_dir)
    key = "1_10001_0"     # 外部足場組 235.26㎡
    at.selectbox(key="andpad_split_item").set_value(key).run()
    _split(at, key, {"0": {"施工費": 1}}, added=[{"名称": "足場追加", "摘要": "", "発注先": "仮設足場",
                                                  "材料費": 0, "施工費": 99999}], change_total=True, gen=0)
    _ok(at)
    m = (_data(app_dir).get('andpad_mods') or {}).get(key)
    if m is None:          # 単価に直せない合計なら止める（エラー表示）
        assert at.error
    else:
        assert all(a['amount'] >= 0 for a in m['allocs']), m
        assert sum(a['amount'] for a in m['allocs']) == m['base_total']
