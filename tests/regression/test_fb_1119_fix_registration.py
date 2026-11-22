"""2026-11-19 中村様: 「金額が違う」行の食い違いを指摘して直す欄が無い（この案件特有はできるが、全案件に渡って直せない）

対策: 登録の種類に「AIの金額が違う（実見積の数量・単価が正しい）」を追加。「金額が違う」行をチェックし、
違いの種類（数量拾いの差・単価差など）と補足を付けて、全案件共通／この案件のみ で登録できる。
全案件共通の登録は差異理由ライブラリに「AI要修正」として残り、他の案件の同じ品名にも「AI要修正」と出る。
fb_check.py（弊社の棚卸し）にも修正依頼として一覧される。
"""
import json
import os

from streamlit.proto.WidgetStates_pb2 import WidgetState

from tests.regression.test_feedback_20260804_app import _boot, app_dir, _no_cloud  # noqa: F401
from tests.regression.test_merge_rules_1113_app import (_setup, _find_id, _kasetsu_ci, _reg_table, _run_with,
                                                       _check_rows, _detail_rows)
from ui_helpers import (DETAIL_KIND_AI_ONLY, DETAIL_KIND_DIFF, FIX_LABEL, category_detail_rows,
                        detail_header, detail_kind_counts, fix_note_label, validate_fix_selection)

FIX_KIND = "AIの金額が違う（実見積の数量・単価が正しい）"


def test_validate_fix_selection():
    err, rows = validate_fix_selection([])
    assert err and not rows
    err, rows = validate_fix_selection([{'区分': DETAIL_KIND_AI_ONLY, 'AI品名': '駐車場代'}])
    assert err and '金額が違う' in err and not rows
    err, rows = validate_fix_selection([{'区分': DETAIL_KIND_DIFF, 'AI品名': '外部足場組'},
                                        {'区分': DETAIL_KIND_DIFF, 'AI品名': '廃材処分費'}])
    assert err is None and len(rows) == 2


def test_fix_note_label_and_counts():
    assert fix_note_label({'category': '数量拾いの差', 'scope': 'global'}) == 'AI要修正: 数量拾いの差（全案件）'
    assert fix_note_label({'category': '単価差', 'scope': 'project'}) == 'AI要修正: 単価差（この案件）'
    assert fix_note_label({'category': '', 'scope': 'global'}) == 'AI要修正: その他（全案件）'
    item_diff = {'matched': [{'ai_name': '外部足場組', 'ai_amount': 228942, 'actual_name': '外部足場組',
                              'actual_amount': 247275, 'ai_summary': '養生ﾈｯﾄ等含む', 'actual_summary': '養生ﾈｯﾄ等含む'},
                             {'ai_name': '仮設ﾄｲﾚ', 'ai_amount': 35800, 'actual_name': '仮設ﾄｲﾚ', 'actual_amount': 35800}],
                 'ai_only': [{'name': '駐車場代', 'amount': 171500}], 'actual_only': []}
    rows = category_detail_rows(item_diff, {('外部足場組', '養生ﾈｯﾄ等含む'): 'AI要修正: 数量拾いの差（全案件）'})
    by_name = {r['AI品名']: r for r in rows}
    assert by_name['外部足場組']['扱い'] == 'AI要修正: 数量拾いの差（全案件）'
    assert by_name['駐車場代']['扱い'] == '' and by_name['仮設ﾄｲﾚ']['扱い'] == ''
    counts = detail_kind_counts(rows)
    assert counts[FIX_LABEL] == 1
    head = detail_header({'name': '仮設工事', 'ai_total': 1, 'actual_total': 2}, counts)
    assert 'AI要修正 1' in head


def _notes(app_dir):
    p = os.path.join(app_dir, "projects", "sample_furui_diff_notes.json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}


def _lib(app_dir):
    p = os.path.join(app_dir, "projects", "diff_reason_library.json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}


def _clear_lib(app_dir):
    p = os.path.join(app_dir, "projects", "diff_reason_library.json")
    if os.path.exists(p):
        os.remove(p)


def _register(at, ci, names, note, scope=None, fix_cat=None):
    # 適用範囲・違いの種類は先に選んで1回実行しておく（ラジオ・選択欄の値はそのまま持ち越される）
    if scope:
        at.radio(key=f"alias_scope_sample_furui_{ci}").set_value(scope)
    if fix_cat:
        at.selectbox(key=f"fix_cat_sample_furui_{ci}").set_value(fix_cat)
    if scope or fix_cat:
        at.run()
        assert not at.exception, [str(e.value) for e in at.exception]
    reg = _reg_table(at)
    idx = [i for i, r in reg.iterrows() if r["AI品名"] in names]
    assert len(idx) == len(names), (names, list(reg["AI品名"]))
    eid = _find_id(at, f"alias_editor_sample_furui_{ci}_0")
    note_id = at.text_input(key=f"reg_note_sample_furui_{ci}_0").proto.id
    btn_id = at.button(key=f"reg_btn_sample_furui_{ci}").proto.id
    _run_with(at, {eid: _check_rows(eid, idx),
                   note_id: WidgetState(id=note_id, string_value=note),
                   btn_id: WidgetState(id=btn_id, trigger_value=True)})


def test_register_fix_for_all_projects(app_dir):
    """「金額が違う」行（外部足場組）を「AIの金額が違う」・全案件共通で登録できる"""
    _setup(app_dir)
    _clear_lib(app_dir)
    at = _boot(app_dir)
    ci, _ = _kasetsu_ci(at)
    kind = at.radio(key=f"reg_kind_sample_furui_{ci}")
    assert FIX_KIND in kind.options
    kind.set_value(FIX_KIND)
    at.run()
    assert not at.exception, [str(e.value) for e in at.exception]
    # 適用範囲は選べる（この案件特有と違い、全案件共通にできる）
    assert at.radio(key=f"alias_scope_sample_furui_{ci}").disabled is False
    _register(at, ci, ["外部足場組"], "数量の拾い方は実績見積が正しい", fix_cat="数量拾いの差")

    notes = _notes(app_dir)
    hit = {k: v for k, v in notes.items() if k.startswith("仮設工事|外部足場組|")}
    assert len(hit) == 1, list(notes)
    v = list(hit.values())[0]
    assert v['fix'] is True and v['category'] == '数量拾いの差' and v['scope'] == 'global'
    assert v['reason'] == "数量の拾い方は実績見積が正しい"
    assert v['ai_amount'] > 0 and v['actual_amount'] > 0 and v['diff'] == v['ai_amount'] - v['actual_amount']
    lib = _lib(app_dir)
    ents = lib["仮設工事|外部足場組"]["entries"]
    assert ents[0]['fix'] is True and ents[0]['scope'] == 'global' and ents[0]['category'] == '数量拾いの差'

    # 画面: 扱い列と見出しに「AI要修正」、下の差異理由の表にも分類・範囲が入っている
    rows = _detail_rows(at)
    r = [r for r in rows if r['AI品名'] == '外部足場組'][0]
    assert r['扱い'] == 'AI要修正: 数量拾いの差（全案件）'
    _, heads = _kasetsu_ci(at)
    assert any(h.startswith("仮設工事") and "AI要修正 1" in h for h in heads)
    note_tables = [d.value for d in at.dataframe if '差異の理由' in list(d.value.columns)]
    assert note_tables
    nr = note_tables[0]
    row = nr[nr['品名'] == '外部足場組'].iloc[0]
    assert row['分類'] == '数量拾いの差' and row['適用範囲'] == '全案件共通'
    assert any("修正依頼" in s.value for s in at.success), [s.value for s in at.success]


def test_register_fix_rejects_rows_without_amount_difference(app_dir):
    _setup(app_dir)
    _clear_lib(app_dir)
    at = _boot(app_dir)
    ci, _ = _kasetsu_ci(at)
    at.radio(key=f"reg_kind_sample_furui_{ci}").set_value(FIX_KIND)
    at.run()
    _register(at, ci, ["駐車場代"], "")
    assert any("金額が違う" in e.value for e in at.error), [e.value for e in at.error]
    assert not {k for k in _notes(app_dir) if '駐車場代' in k}
    assert _lib(app_dir) == {}


def test_register_fix_project_only(app_dir):
    _setup(app_dir)
    _clear_lib(app_dir)
    at = _boot(app_dir)
    ci, _ = _kasetsu_ci(at)
    at.radio(key=f"reg_kind_sample_furui_{ci}").set_value(FIX_KIND)
    at.run()
    _register(at, ci, ["外部足場組"], "この物件だけ足場が広い", scope="この案件のみ", fix_cat="単価差")
    v = [v for k, v in _notes(app_dir).items() if k.startswith("仮設工事|外部足場組|")][0]
    assert v['scope'] == 'project' and v['fix'] is True and v['category'] == '単価差'
    # 「この案件のみ」はライブラリ（他案件の参考・弊社の修正依頼）に入れない（差異の理由の保存と同じ扱い）
    assert "仮設工事|外部足場組" not in _lib(app_dir)
    r = [r for r in _detail_rows(at) if r['AI品名'] == '外部足場組'][0]
    assert r['扱い'] == 'AI要修正: 単価差（この案件）'
    assert not any("修正依頼" in s.value for s in at.success)
    assert any("この案件のみ 1件" in e.label for e in at.expander), [e.label for e in at.expander if "AIの金額" in e.label]
    # 差異の理由の表を何も変えずに保存しても、一覧・扱いとも残る（2026-11-22 反証）
    at.button(key="save_diff_notes").click().run()
    assert not at.exception, [str(e.value) for e in at.exception]
    assert any("この案件のみ 1件" in e.label for e in at.expander)
    r = [r for r in _detail_rows(at) if r['AI品名'] == '外部足場組'][0]
    assert r['扱い'] == 'AI要修正: 単価差（この案件）'


def test_fix_registered_in_other_project_is_shown_here(app_dir):
    """別の案件で全案件共通として登録した「AI要修正」は、この案件の同じ品名にも出る（全案件に渡って直す）"""
    _setup(app_dir)
    with open(os.path.join(app_dir, "projects", "diff_reason_library.json"), "w", encoding="utf-8") as f:
        json.dump({"仮設工事|外部足場組": {"item": "外部足場組", "entries": [
            {"property": "別の邸", "category": "単価差", "reason": "㎡単価は実績が正しい", "diff": -10000,
             "scope": "global", "fix": True, "date": "2026-11-19"}]}}, f, ensure_ascii=False)
    at = _boot(app_dir)
    r = [r for r in _detail_rows(at) if r['AI品名'] == '外部足場組'][0]
    assert r['扱い'] == 'AI要修正: 単価差（全案件・登録元: 別の邸）'
    # この案件のみ の登録は他案件には出ない
    with open(os.path.join(app_dir, "projects", "diff_reason_library.json"), "w", encoding="utf-8") as f:
        json.dump({"仮設工事|外部足場組": {"item": "外部足場組", "entries": [
            {"property": "別の邸", "category": "単価差", "reason": "x", "diff": -1,
             "scope": "project", "fix": True, "date": "2026-11-19"}]}}, f, ensure_ascii=False)
    at = _boot(app_dir)
    r = [r for r in _detail_rows(at) if r['AI品名'] == '外部足場組'][0]
    assert r['扱い'] == ''
