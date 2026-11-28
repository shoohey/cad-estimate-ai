"""2026-11-28 FB対応の反証テスト（2回目）で見つかった不具合の再現（画面）

D1 合計を変えて分けたあとに直した数量・名称・摘要が、「分ける前に戻す」「全ての修正をリセット」で消える
D2/D3/H3・反証3回目: 「分ける前に戻す」などで見積も戻す仕組みは、分け方のキー（ANDPADの並び順）がずれると
   別の明細の見積を戻す・戻せない不具合が続いたため廃止。合計を変えた見積はふつうの見積の修正として残し、
   分け方を戻す・捨てる操作は見積に触れない（画面にそう表示する）。ここではその動きを確かめる
D4 同じ名前の追加行の追加・削除が変更履歴に正しく残らない
D5 変更案・明細を分けるのボタンで、後ろのタブで開いたパネル・選択が消える
D6 マイナスの明細の単価を直すと、原価の連動で原価が0円になる
D8 粗利率調整中に「AIに教える」と、金額を変えていないのに差額が記録される
D9 表示名が同じ明細を個別に選べない
"""
import json
import os

import pytest
from streamlit.proto.WidgetStates_pb2 import WidgetState

import ai_client
from tests.regression.test_feedback_20260804_app import _boot, app_dir, _no_cloud  # noqa: F401
from tests.regression.test_merge_rules_1113_app import _find_id, _run_with

KYOTSU_KEY = "23_220002_0"
KYOTSU_EST = "23_1"
KITCHEN = "14_0"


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
    for name in ("sample_furui_diff_notes.json", "diff_reason_library.json", "andpad_split_library.json",
                 "sample_furui_changelog.json"):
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
    found = [w for w in getattr(at, kind) if str(w.key or '').startswith(prefix)]
    assert len(found) == 1, (prefix, [w.key for w in getattr(at, kind)])
    return found[0]


def _fix(at, tab, k):
    _open(at, tab, "明細を直す")
    at.selectbox(key=f"assist_{tab}_fix_item").set_value(k).run()
    _ok(at)


def _metric(at, label):
    return int([m for m in at.metric if m.label == label][0].value.replace("¥", "").replace(",", ""))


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


def _change_total_kyotsu(at):
    """共通仮設工事を 合計を変えて 3行に分ける（227,000円）。見積の 23_1 の原価も変わる"""
    at.button(key="andpad_split_example").click().run()
    _ok(at)
    _split(at, KYOTSU_KEY, {"0": {"施工費": 100000}, "1": {"施工費": 67000}, "2": {"施工費": 60000}},
           change_total=True)
    _ok(at)


def _grid_df(at):
    for df in at.dataframe:
        v = df.value
        if list(v.columns)[:3] == ['発注先', '工事種別', '名称'] and '施工費' in v.columns:
            return v
    raise AssertionError("ANDPAD grid not found")


# ---------------------------------------------------------------------------
# D1: 「分ける前に戻す」が、分けたあとで別の画面で直した数量（名称・摘要）を黙って消す
# ---------------------------------------------------------------------------
def _split_key_for(at, name, cat):
    ff = at.selectbox(key="andpad_split_item").format_func

    def _label(k):
        try:
            return ff(k)
        except Exception:
            return ""
    ks = [k for k in (f"{cat}_0_{n}" for n in range(8)) if f"/ {name}" in _label(k)]
    assert ks, [(k, _label(k)) for k in (f"{cat}_0_{n}" for n in range(8))]
    return ks[0]


def test_d1_revert_discards_later_quantity_edit(app_dir):
    at = _boot(app_dir)
    _change_total_kyotsu(at)
    ov = _data(app_dir)['mods']['overrides'][KYOTSU_EST]
    assert ov['order_price'] == 227000
    # その後、パネルで数量だけ 1 → 2 に直す（単価は触らない）
    _fix(at, "summary", KYOTSU_EST)
    _widget(at, "number_input", f"assist_summary_fix_qty_{KYOTSU_EST}_").set_value(2.0).run()
    at.button(key="assist_summary_fix_apply").click().run()
    _ok(at)
    assert _data(app_dir)['mods']['overrides'][KYOTSU_EST]['quantity'] == 2.0
    # 分け方は stale になっている → 「分ける前に戻す」
    assert at.selectbox(key="andpad_split_item").value == KYOTSU_KEY
    at.button(key="andpad_split_reset").click().run()
    _ok(at)
    ov_after = _data(app_dir)['mods']['overrides'].get(KYOTSU_EST)
    # 期待: 後から直した数量 2 は残る（もしくは「その後変わっている」として見積は戻さない）
    assert ov_after is not None and ov_after.get('quantity') == 2.0, (
        f"quantity edit made after the split was silently discarded by 分ける前に戻す: {ov_after}; "
        f"flash={[s.value for s in at.success] + [i.value for i in at.info]}")


def test_d1b_reset_all_discards_later_name_edit(app_dir):
    at = _boot(app_dir)
    _change_total_kyotsu(at)
    _fix(at, "summary", KYOTSU_EST)
    _widget(at, "text_input", f"assist_summary_fix_summary_{KYOTSU_EST}_").set_value("敷地条件により変更").run()
    at.button(key="assist_summary_fix_apply").click().run()
    _ok(at)
    assert _data(app_dir)['mods']['overrides'][KYOTSU_EST]['summary'] == "敷地条件により変更"
    at.button(key="andpad_reset_all").click().run()
    _ok(at)
    ov_after = _data(app_dir)['mods']['overrides'].get(KYOTSU_EST)
    assert ov_after is not None and ov_after.get('summary') == "敷地条件により変更", (
        f"summary edit made after the split was silently discarded by 全ての修正をリセット: {ov_after}")


# ---------------------------------------------------------------------------
# D2: ANDPAD表の「変更を適用」で、分けた明細の est_change（合計を変えた記録）が消え、戻せなくなる
# ---------------------------------------------------------------------------
def test_d2_grid_apply_then_undo_split_keeps_estimate(app_dir):
    """合計を変えて分け → 表で発注先を直して「変更を適用」→「分ける前に戻す」: 分け方だけ戻り、見積の変更は残る"""
    at = _boot(app_dir)
    before = _metric(at, "発注総額")
    _change_total_kyotsu(at)
    assert _metric(at, "発注総額") == before + 227000 - 272952
    df = _grid_df(at)
    idx = [i for i, r in df.iterrows() if '中電' in str(r['摘要'])]
    assert idx, df[['名称', '摘要']].to_string()
    eid = _find_id(at, "andpad_editor_all_1")
    bid = at.button(key="andpad_apply_all").proto.id
    _run_with(at, {eid: WidgetState(id=eid, string_value=json.dumps(
                       {"edited_rows": {str(idx[0]): {"発注先": "中部電力"}}, "added_rows": [], "deleted_rows": []})),
                   bid: WidgetState(id=bid, trigger_value=True)})
    _ok(at)
    amod = _data(app_dir)['andpad_mods'][KYOTSU_KEY]
    assert ('中部電力', 67000) in {(a['vendor'], a['amount']) for a in amod['allocs']}
    at.selectbox(key="andpad_split_item").set_value(KYOTSU_KEY).run()
    at.button(key="andpad_split_reset").click().run()
    _ok(at)
    saved = _data(app_dir)
    assert KYOTSU_KEY not in (saved.get('andpad_mods') or {})
    assert saved['mods']['overrides'][KYOTSU_EST]['order_price'] == 227000
    assert _metric(at, "発注総額") == before + 227000 - 272952
    assert any("そのまま" in m.value for m in at.success), [m.value for m in at.success]


# ---------------------------------------------------------------------------
# D3: 先に追加した行を削除すると、後の追加行の「分け方」と「合計を変えた記録」が宙に浮く
# ---------------------------------------------------------------------------
def _add_rows(at, tab, rows):
    _open(at, tab, "明細を直す")
    at.radio(key=f"assist_{tab}_fix_sub").set_value("行を追加する").run()
    for name, price in rows:
        at.text_input(key=f"assist_{tab}_add_name").set_value(name).run()
        at.number_input(key=f"assist_{tab}_add_est").set_value(price).run()
        at.button(key=f"assist_{tab}_add_apply").click().run()
        _ok(at)
    at.radio(key=f"assist_{tab}_fix_sub").set_value("今の明細を直す").run()


def test_d3_delete_earlier_added_row_reports_orphan_and_keeps_estimate(app_dir):
    """先に追加した行を削除して分け方の明細が見つからなくなったら、黙って外さず知らせる。
    全ての修正をリセットしても、合計を変えた見積（物置 80,000）はそのまま（ほかの明細の見積にも触れない）"""
    at = _boot(app_dir)
    _add_rows(at, "cad", [("カーポート", 300000), ("物置", 100000)])
    cat = _data(app_dir)['mods']['new_items'][1]['cat_no']
    key = _split_key_for(at, "物置", cat)
    at.selectbox(key="andpad_split_item").set_value(key).run()
    _ok(at)
    _split(at, key, {"0": {"材料費": 80000}}, change_total=True, gen=0)
    _ok(at)
    assert _data(app_dir)['mods']['new_items'][1]['order_price'] == 80000
    _fix(at, "cad", "new_0")
    _widget(at, "checkbox", "assist_cad_fix_delconfirm_new_0_").check().run()
    at.button(key="assist_cad_fix_delete").click().run()
    _ok(at)
    assert [n['name'] for n in _data(app_dir)['mods']['new_items']] == ["物置"]
    assert any("見つからない" in w.value and "物置" in w.value for w in at.warning), [w.value for w in at.warning]
    at.button(key="andpad_reset_all").click().run()
    _ok(at)
    saved = _data(app_dir)
    assert not (saved.get('andpad_mods') or {})
    assert saved['mods']['new_items'][0]['order_price'] == 80000
    assert any("そのまま" in m.value for m in at.success), [m.value for m in at.success]


# ---------------------------------------------------------------------------
# D4: 同じ名前の行をパネルで2回追加すると、2回目が変更履歴に残らない
# ---------------------------------------------------------------------------
def test_d4_second_same_name_add_not_logged(app_dir):
    at = _boot(app_dir)
    _add_rows(at, "cad", [("カーポート", 300000), ("カーポート", 300000)])
    assert [n['name'] for n in _data(app_dir)['mods']['new_items']] == ["カーポート", "カーポート"]
    adds = [l for l in _log(app_dir) if "カーポート" in l.get("summary", "")]
    assert len(adds) >= 2, f"only {len(adds)} changelog entries for 2 adds: {[l['summary'] for l in _log(app_dir)]}"


def test_d4b_delete_one_of_two_same_name_rows_logged_as_edit(app_dir):
    at = _boot(app_dir)
    _add_rows(at, "cad", [("カーポート", 300000), ("カーポート", 200000)])
    n0 = len(_log(app_dir))
    _fix(at, "cad", "new_0")
    _widget(at, "checkbox", "assist_cad_fix_delconfirm_new_0_").check().run()
    at.button(key="assist_cad_fix_delete").click().run()
    _ok(at)
    new_logs = [l['summary'] for l in _log(app_dir)[n0:]]
    assert any("削除" in s for s in new_logs), f"deletion logged as: {new_logs}"


# ---------------------------------------------------------------------------
# D5: パネルの「AIに指示」の変更案ボタン（全て選択・全て解除・反映・クリア）は st.rerun() のまま
#     → 後ろのタブで開いたパネル・選択が消える（コールバック化の取りこぼし）
# ---------------------------------------------------------------------------
def test_d5_panel_proposal_buttons_close_later_tabs(app_dir):
    at = _boot(app_dir)
    pending = [{'category': '住宅設備機器工事', 'item_name': 'キッチン', 'change_type': 'price',
                'proposed': '600,000円', 'amount': 600000, 'confidence': 'high', 'reason': '指示'}]
    at.session_state["proj_sample_furui_ai_proposals"] = [dict(p) for p in pending]
    at.session_state["proj_sample_furui_ai_proposals_src"] = "AIへの指示（見積概要）"
    at.run()
    _open(at, "cad", "明細を直す")
    at.selectbox(key="andpad_split_item").set_value('1_10001_0').run()
    _ok(at)
    _open(at, "summary", "AIに指示")
    at.button(key="assist_summary_btn_props_clear_all").click().run()
    _ok(at)
    assert at.toggle(key="assist_open_cad").value is True, "CADデータ確認タブのパネルが閉じた"
    assert at.selectbox(key="andpad_split_item").value == '1_10001_0', "分ける明細の選択が消えた"


# ---------------------------------------------------------------------------
# D6: マイナスの明細（金物費捻出 -85,800 / 原価 -60,000）の見積単価をパネルで直すと、
#     既定の「原価を連動」で原価が 0円 になる（捻出の原価 -60,000 が消え、工務予算が増える）
# ---------------------------------------------------------------------------
NEGATIVE = "3_4"


def test_d6_negative_item_linked_cost_becomes_zero(app_dir):
    at = _boot(app_dir)
    _fix(at, "summary", NEGATIVE)
    est = _widget(at, "number_input", f"assist_summary_fix_est_{NEGATIVE}_")
    assert est.value == -85800
    est.set_value(-100000).run()
    _ok(at)
    at.button(key="assist_summary_fix_apply").click().run()
    _ok(at)
    ov = _data(app_dir)['mods']['overrides'][NEGATIVE]
    assert ov['estimate_price'] == -100000
    # 同じ原価率（60000/85800 ≈ 0.699）なら原価は約 -69,930。少なくともマイナスのまま
    assert ov['order_price'] < 0, f"linked cost of a negative item became {ov['order_price']} (was -60,000)"


def test_d5b_split_buttons_close_later_tabs(app_dir):
    """ANDPAD「明細を分ける」のボタンも st.rerun() → 後ろのタブ（CADデータ確認・実績比較…）で開いたパネルが閉じる"""
    at = _boot(app_dir)
    _open(at, "cad", "明細を直す")
    _open(at, "history", "AIに教える")
    at.button(key="andpad_split_example").click().run()
    _ok(at)
    assert at.toggle(key="assist_open_cad").value is True, "CADデータ確認タブのパネルが閉じた（別表の例から行を入れる）"
    assert at.toggle(key="assist_open_history").value is True, "変更履歴タブのパネルが閉じた"


# ---------------------------------------------------------------------------
# D8: 粗利率調整中に「この修正をAIに教える」で登録すると、AI金額は調整後・正しい金額は調整前で記録され、
#     金額を変えていないのに差額が出る
# ---------------------------------------------------------------------------
def test_d8_teach_diff_mixes_adjusted_and_unadjusted_amounts(app_dir):
    at = _boot(app_dir)
    at.session_state["proj_sample_furui_target_profit_rate"] = 40.0
    at.run()
    _ok(at)
    _fix(at, "summary", KITCHEN)
    # 金額は変えず、摘要だけ直して「AIに教える」
    _widget(at, "text_input", f"assist_summary_fix_summary_{KITCHEN}_").set_value("上位グレード").run()
    _widget(at, "checkbox", f"assist_summary_fix_teach_{KITCHEN}_").check().run()
    at.button(key="assist_summary_fix_apply").click().run()
    _ok(at)
    with open(_p(app_dir, "sample_furui_diff_notes.json"), encoding="utf-8") as f:
        notes = json.load(f)
    note = [v for k, v in notes.items() if "上位グレード" in k][0]
    assert note['ai_amount'] - note['actual_amount'] == note['diff']
    assert note['diff'] == 0, (f"amount unchanged but diff={note['diff']} "
                               f"(AI金額={note['ai_amount']} adjusted, 実績金額={note['actual_amount']} unadjusted)")


# ---------------------------------------------------------------------------
# D9: 表示名が同じ明細（建具 8_1〜8_4 の同じ片引戸・同じ数量）は、パネルでも「分ける明細」でも個別に選べない
#     （Streamlit 1.54 の selectbox は表示文字で値を持つため、同じ表示名は最後の1つになる）
# ---------------------------------------------------------------------------
def test_d9_identical_labels_cannot_be_selected_individually(app_dir):
    at = _boot(app_dir)
    _fix(at, "summary", "8_1")
    names = [w.key for w in at.text_input if str(w.key or '').startswith("assist_summary_fix_name_")]
    split_sel = at.selectbox(key="andpad_split_item").set_value("8_80011_1").run().selectbox(key="andpad_split_item").value
    assert names and names[0].startswith("assist_summary_fix_name_8_1_"), (names, "split selector ->", split_sel)


def test_h1_chain_change_total_twice_then_fit_then_undo(app_dir):
    """合計を2回変えて、合計そのままで分け直し、分ける前に戻す: 見積は最後に変えた金額のまま・分け方は消える"""
    at = _boot(app_dir)
    before = _metric(at, "発注総額")
    at.button(key="andpad_split_example").click().run()
    _split(at, KYOTSU_KEY, {"0": {"施工費": 100000}, "1": {"施工費": 67000}}, change_total=True)
    assert _data(app_dir)['mods']['overrides'][KYOTSU_EST]['order_price'] == 167000
    _split(at, KYOTSU_KEY, {"0": {"施工費": 200000}}, change_total=True, gen=2)
    assert _data(app_dir)['mods']['overrides'][KYOTSU_EST]['order_price'] == 267000
    r = at.radio(key="andpad_split_mode")
    r.set_value(r.options[0]).run()
    _split(at, KYOTSU_KEY, {"1": {"施工費": 50000}}, gen=3)
    assert _data(app_dir)['andpad_mods'][KYOTSU_KEY]['base_total'] == 267000
    at.button(key="andpad_split_reset").click().run()
    _ok(at)
    saved = _data(app_dir)
    assert KYOTSU_KEY not in (saved.get('andpad_mods') or {})
    assert saved['mods']['overrides'][KYOTSU_EST]['order_price'] == 267000
    assert _metric(at, "発注総額") == before + 267000 - 272952


def test_h2_undo_after_restart_json_roundtrip(app_dir):
    """保存したJSONから開き直しても「分ける前に戻す」が使え、分け方だけ消える"""
    at = _boot(app_dir)
    before = _metric(at, "発注総額")
    at.button(key="andpad_split_example").click().run()
    _split(at, KYOTSU_KEY, {"0": {"施工費": 100000}, "1": {"施工費": 67000}}, change_total=True)
    at2 = _boot(app_dir)
    assert _data(app_dir)['andpad_mods'][KYOTSU_KEY]['base_total'] == 167000
    assert 'est_change' not in _data(app_dir)['andpad_mods'][KYOTSU_KEY]
    at2.selectbox(key="andpad_split_item").set_value(KYOTSU_KEY).run()
    at2.button(key="andpad_split_reset").click().run()
    _ok(at2)
    assert KYOTSU_KEY not in (_data(app_dir).get('andpad_mods') or {})
    assert _metric(at2, "発注総額") == before + 167000 - 272952


def test_h3_discard_stale_split_keeps_estimate_and_says_so(app_dir):
    """反映していない分け方を捨てても見積には触れず、そのことを表示する"""
    at = _boot(app_dir)
    at.button(key="andpad_split_example").click().run()
    _split(at, KYOTSU_KEY, {"0": {"施工費": 100000}, "1": {"施工費": 67000}}, change_total=True)
    _fix(at, "summary", KYOTSU_EST)
    _widget(at, "number_input", f"assist_summary_fix_qty_{KYOTSU_EST}_").set_value(2.0).run()
    at.button(key="assist_summary_fix_apply").click().run()
    _ok(at)
    at.button(key="andpad_split_discard").click().run()
    _ok(at)
    saved = _data(app_dir)
    ov = saved['mods']['overrides'][KYOTSU_EST]
    assert KYOTSU_KEY not in (saved.get('andpad_mods') or {})
    assert (ov['quantity'], ov['order_price']) == (2.0, 167000)
    msgs = [s.value for s in at.success]
    assert any("捨てました" in m and "そのまま" in m for m in msgs), msgs


def test_orphan_split_is_reported_and_discardable(app_dir):
    """明細が見つからなくなった分け方は、黙って消さずに知らせ、捨てられる（見積には触れない）"""
    at = _boot(app_dir)
    _add_rows(at, "cad", [("カーポート", 300000), ("物置", 100000)])
    cat = _data(app_dir)['mods']['new_items'][1]['cat_no']
    key = _split_key_for(at, "物置", cat)
    at.selectbox(key="andpad_split_item").set_value(key).run()
    _split(at, key, {"0": {"材料費": 80000}}, change_total=True, gen=0)
    _fix(at, "cad", "new_0")
    _widget(at, "checkbox", "assist_cad_fix_delconfirm_new_0_").check().run()
    at.button(key="assist_cad_fix_delete").click().run()
    _ok(at)
    assert any("見つからない" in w.value and "物置" in w.value for w in at.warning), [w.value for w in at.warning]
    at.button(key="andpad_orphan_discard").click().run()
    _ok(at)
    saved = _data(app_dir)
    assert not (saved.get('andpad_mods') or {})
    assert saved['mods']['new_items'][0]['name'] == "物置"
    assert saved['mods']['new_items'][0]['order_price'] == 80000
    assert not any("見つからない" in w.value for w in at.warning)


def test_undo_on_item_that_took_over_the_key_does_not_touch_other_estimates(app_dir):
    """反証3回目: [カーポート, 物置, 倉庫] で物置を合計を変えて分け、カーポートを削除 → 物置の分け方のキーに倉庫が入る。
    倉庫を分けて「分ける前に戻す」を押しても、物置の見積（80,000）は変わらない"""
    at = _boot(app_dir)
    _add_rows(at, "cad", [("カーポート", 300000), ("物置", 100000), ("倉庫", 200000)])
    cat = _data(app_dir)['mods']['new_items'][1]['cat_no']
    key = _split_key_for(at, "物置", cat)
    at.selectbox(key="andpad_split_item").set_value(key).run()
    _split(at, key, {"0": {"材料費": 80000}}, change_total=True, gen=0)
    _ok(at)
    _fix(at, "cad", "new_0")
    _widget(at, "checkbox", "assist_cad_fix_delconfirm_new_0_").check().run()
    at.button(key="assist_cad_fix_delete").click().run()
    _ok(at)
    at = _boot(app_dir)
    at.selectbox(key="andpad_split_item").set_value(key).run()
    _ok(at)
    assert "倉庫" in at.selectbox(key="andpad_split_item").format_func(key)
    gen = 0
    _split(at, key, {"0": {"材料費": 100000}}, added=[{"名称": "倉庫基礎", "施工費": 34000}], gen=gen)
    _ok(at)
    at = _boot(app_dir)
    at.selectbox(key="andpad_split_item").set_value(key).run()
    at.button(key="andpad_split_reset").click().run()
    _ok(at)
    items = {n['name']: n for n in _data(app_dir)['mods']['new_items']}
    assert items["物置"]['order_price'] == 80000
    assert items["倉庫"]['order_price'] == 134000


def test_orphan_split_has_no_reset_button_on_the_other_item(app_dir):
    """名称が変わって別の明細の保存データになった分け方は、その明細の「分ける前に戻す」で捨てさせない（名前を取り違えた表示になる）"""
    at = _boot(app_dir)
    at.button(key="andpad_split_example").click().run()
    _split(at, KYOTSU_KEY, {"1": {"施工費": 67000}, "2": {"施工費": 60000}})
    _fix(at, "summary", KYOTSU_EST)
    _widget(at, "text_input", f"assist_summary_fix_name_{KYOTSU_EST}_").set_value("共通仮設工事（改）").run()
    at.button(key="assist_summary_fix_apply").click().run()
    _ok(at)
    assert any("見つからない" in w.value for w in at.warning), [w.value for w in at.warning]
    at.selectbox(key="andpad_split_item").set_value(KYOTSU_KEY).run()
    assert not [b for b in at.button if b.key == "andpad_split_reset"]
    assert [b for b in at.button if b.key == "andpad_orphan_discard"]
