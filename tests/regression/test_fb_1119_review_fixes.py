"""2026-11-22 反証レビューで確定した5件の再発防止

1. fb_check.py: 未対応FBが0件でも「AI修正依頼」一覧を出す
2. 差異理由ライブラリ: 同じ品名の別の行に普通の理由を書いても「AIの金額が違う」（fix）が消えない
3. 同じ物件名の別プランの全案件共通登録も「AI要修正」として表示する（自案件判定は project_id）
4. 「この案件のみ」の AI要修正 は一覧に残る（test_fb_1119_fix_registration.py::test_register_fix_project_only）
5. ANDPAD の発注先欄に「■ 総合計」「総合計」を入れても発注先にしない
＋ 疑い A: 「変更を適用」は表で変えた明細だけを対象にし、触っていない明細の保存済み修正を消さない
"""
import io
import json
import os
from contextlib import redirect_stdout

from streamlit.proto.WidgetStates_pb2 import WidgetState

import fb_check
from andpad_converter import ANDPADAllocation, ANDPADBudget, ANDPADItem, convert_to_andpad
from andpad_grid import GRAND_TOTAL_LABEL, apply_grid_edits, build_andpad_grid, edited_item_indexes
from cad_parser import load_cad_file
from estimate_calculator import calculate_estimate, load_unit_prices
from tests.regression.test_feedback_20260804_app import SAMPLE_TXT, _boot, app_dir, _no_cloud  # noqa: F401
from tests.regression.test_fb_1119_andpad_onepage import _grid
from tests.regression.test_merge_rules_1113_app import _detail_rows, _find_id, _run_with, _setup
from ui_helpers import library_entry_is_own, library_upsert


class _Resp:
    ok = True

    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload

    def raise_for_status(self):
        pass


def test_fb_check_lists_fix_requests_even_without_open_feedback(monkeypatch):
    monkeypatch.setattr(fb_check, "_load_env", lambda: None)   # .env.local を読まない（本番の鍵を環境に入れない）
    monkeypatch.setenv("SUPABASE_URL", "http://fake.invalid")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "dummy")
    lib = {"仮設工事|外部足場組": {"item": "外部足場組", "entries": [
        {"property": "別の邸", "category": "数量拾いの差", "reason": "外周長で拾う", "diff": -18333,
         "scope": "global", "fix": True, "date": "2026-11-19"}]}}

    def fake_get(url, params=None, headers=None, timeout=None):
        assert "fake.invalid" in url
        if params.get("key") == "eq.diff_reason_library":
            return _Resp([{"key": "diff_reason_library", "value": lib}])
        return _Resp([{"key": "proj:p1:feedbacks", "value": [
            {"timestamp": "2026-11-01 10:00", "status": "対応完了", "name": "A", "body": "x"}]}])
    monkeypatch.setattr(fb_check.requests, "get", fake_get)
    buf = io.StringIO()
    with redirect_stdout(buf):
        fb_check.main()
    out = buf.getvalue()
    assert "対応待ちはありません" in out
    assert "AI修正依頼（実績比較「AIの金額が違う」・全案件共通）: 1件" in out
    assert "仮設工事 / 外部足場組" in out and "-18,333" in out and "外周長で拾う" in out


def test_library_keeps_fix_and_plain_reason_for_same_item():
    e_fix = {'key': '木工事|床ｶﾞﾛﾘ変更', 'item': '床ｶﾞﾛﾘ変更', 'category': '単価差', 'reason': '㎡単価が違う',
             'property': '甲邸', 'diff': -100, 'scope': 'global', 'fix': True, 'project_id': 'p1'}
    e_plain = {'key': '木工事|床ｶﾞﾛﾘ変更', 'item': '床ｶﾞﾛﾘ変更', 'category': '仕様・グレード差', 'reason': '無垢に変更',
               'property': '甲邸', 'diff': 5000, 'scope': 'global', 'project_id': 'p1'}
    lib = library_upsert({}, [e_fix], '2026-11-22')
    lib = library_upsert(lib, [e_plain], '2026-11-22')
    ents = lib['木工事|床ｶﾞﾛﾘ変更']['entries']
    assert [bool(x.get('fix')) for x in ents] == [False, True]      # 新しい方が先頭、fix は残る
    assert ents[1]['project_id'] == 'p1' and ents[1]['reason'] == '㎡単価が違う'
    # 同じ案件・同じ種類（fix 同士）は置き換わる
    lib = library_upsert(lib, [{**e_fix, 'reason': '外周長で拾う'}], '2026-11-23')
    ents = lib['木工事|床ｶﾞﾛﾘ変更']['entries']
    assert len(ents) == 2 and [x['reason'] for x in ents if x.get('fix')] == ['外周長で拾う']
    # 旧記録（project_id 無し）は物件名で自案件判定、新記録は project_id で判定
    assert library_entry_is_own({'property': '甲邸'}, 'p9', '甲邸') is True
    assert library_entry_is_own({'property': '甲邸', 'project_id': 'p1'}, 'p9', '甲邸') is False
    assert library_entry_is_own({'property': '甲邸', 'project_id': 'p1'}, 'p1', '乙邸') is True


def _budget():
    return ANDPADBudget(items=[
        ANDPADItem('仮設工事', '外部足場組', '', 1, '式', [ANDPADAllocation('足場', '工', 100)], 'k1'),
        ANDPADItem('木工事', '構造材', '', 1, '式',
                   [ANDPADAllocation('建材', '材', 500), ANDPADAllocation('大工', '工', 300)], 'k2'),
    ])


def test_grand_total_label_in_vendor_cell_is_not_a_vendor():
    b = _budget()
    rows, keys = build_andpad_grid(b, show_details=True)
    recs = [dict(r) for r in rows]
    i1 = [i for i, k in enumerate(keys) if k and k[0] == 0][0]
    i2 = [i for i, k in enumerate(keys) if k and k[0] == 1 and k[2] == '工'][0]
    recs[i1]['発注先'] = GRAND_TOTAL_LABEL
    recs[i2]['発注先'] = '総合計'
    out = apply_grid_edits(recs, keys, b)
    assert out[0][0]['vendor'] == '足場'
    assert {a['vendor'] for a in out[1]} == {'建材', '大工'}
    # 「■ 大工」と入れたら大工へ移る（■ はコピーで付いてきても構わない）
    recs[i1]['発注先'] = '■ 大工'
    assert apply_grid_edits(recs, keys, b)[0][0]['vendor'] == '大工'
    # 何も変えていない行は「変更あり」にならない（■ 総合計 / 総合計 は変更なし扱い）
    recs[i1]['発注先'] = ''
    recs[i2]['発注先'] = '総合計'
    assert edited_item_indexes(recs, rows, keys) == set()
    recs[i2]['施工費'] = 301
    assert edited_item_indexes(recs, rows, keys) == {1}


def test_apply_keeps_saved_mods_of_untouched_items(app_dir):
    """粗利率などを一時的に変えて読み飛ばされている修正は、別の明細を直して適用しても消えない"""
    _setup(app_dir)
    cad = load_cad_file(os.path.join(app_dir, SAMPLE_TXT))
    prices = load_unit_prices(os.path.join(app_dir, "tankamaster_updated.csv"))
    budget = convert_to_andpad(calculate_estimate(cad, prices))
    stale_item = budget.items[0]
    data_path = os.path.join(app_dir, "projects", "sample_furui_data.json")
    data = json.load(open(data_path, encoding="utf-8"))
    data['andpad_mods'] = {stale_item.stable_key: {
        'allocs': [{'vendor': '別の発注先', 'kind': '材', 'amount': 1, 'note': ''}],
        'item_name': stale_item.item_name, 'base_total': stale_item.total_cost + 999999}}   # 金額不一致＝読み飛ばし
    json.dump(data, open(data_path, "w", encoding="utf-8"), ensure_ascii=False)
    at = _boot(app_dir)
    grid = _grid(at).value.reset_index(drop=True)
    assert '別の発注先' not in set(grid['発注先'].astype(str).str.replace('■ ', ''))
    i = [i for i, r in grid.iterrows() if r['発注先'] == '' and r['名称'] != stale_item.item_name and r['材料費'] > 0][0]
    eid = _find_id(at, 'andpad_editor_all_1')
    btn_id = at.button(key='andpad_apply_all').proto.id
    _run_with(at, {
        eid: WidgetState(id=eid, string_value=json.dumps(
            {"edited_rows": {str(i): {"材料費": 777}}, "added_rows": [], "deleted_rows": []})),
        btn_id: WidgetState(id=btn_id, trigger_value=True)})
    mods = json.load(open(data_path, encoding="utf-8")).get('andpad_mods') or {}
    assert stale_item.stable_key in mods, "触っていない明細の保存済み修正が消えた"
    assert mods[stale_item.stable_key]['base_total'] == stale_item.total_cost + 999999
    assert any(a['amount'] == 777 for m in mods.values() for a in m['allocs'])


def test_fix_from_same_named_other_plan_is_shown(app_dir):
    """「プランを複製」した同じ物件名の別案件が全案件共通で登録した AI要修正 も、この案件に出る"""
    _setup(app_dir)
    lib_path = os.path.join(app_dir, "projects", "diff_reason_library.json")
    with open(lib_path, "w", encoding="utf-8") as f:
        json.dump({"仮設工事|外部足場組": {"item": "外部足場組", "entries": [
            {"property": "古居様邸（サンプル）", "category": "単価差", "reason": "x", "diff": -1,
             "scope": "global", "fix": True, "date": "2026-11-19", "project_id": "sample_furui_plan2"}]}}, f,
            ensure_ascii=False)
    at = _boot(app_dir)
    r = [r for r in _detail_rows(at) if r['AI品名'] == '外部足場組'][0]
    assert r['扱い'] == 'AI要修正: 単価差（全案件・登録元: 古居様邸（サンプル））'
    assert any("全案件共通 1件" in e.label for e in at.expander)
    # 旧記録（project_id 無し）で物件名が同じものは自案件の記録とみなし、扱い列には付けない（辞書側で付く）
    with open(lib_path, "w", encoding="utf-8") as f:
        json.dump({"仮設工事|外部足場組": {"item": "外部足場組", "entries": [
            {"property": "古居様邸（サンプル）", "category": "単価差", "reason": "x", "diff": -1,
             "scope": "global", "fix": True, "date": "2026-11-19"}]}}, f, ensure_ascii=False)
    at = _boot(app_dir)
    r = [r for r in _detail_rows(at) if r['AI品名'] == '外部足場組'][0]
    assert r['扱い'] == ''
    os.remove(lib_path)
