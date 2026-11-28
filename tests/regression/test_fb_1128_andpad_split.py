"""2026-11-28 菰田様: ANDPAD材工分離の「●共通仮設工事」は数量データに無く、積算で手入力している部分。
複数の明細の合算合計になっているので、行を追加して合計金額を明細ごとに分けられるようにしてほしい。

- 1つの明細を、名称・摘要・発注先・材料費・施工費の違う複数の行に分けられる（行の追加）
- 分けた行は表・ANDPAD貼り付け用・CSV・Excel に、それぞれの名称・摘要で出る
- 既定では合計を元の金額に合わせる（差額は1行目で調整）。合わせない指定もできる
- 共通仮設工事は別表（積算原価⇒工務予算振り分け方法）の内訳を行の候補として入れられる
- 分け方は雛形として保存し、ほかの案件でも呼び出せる（学習）
"""
import json
import os

from streamlit.proto.WidgetStates_pb2 import WidgetState

from andpad_converter import (ANDPADAllocation, ANDPADBudget, ANDPADItem, alloc_display_name,
                              alloc_display_summary)
from andpad_grid import (SPLIT_COLUMNS, apply_grid_edits, build_andpad_grid, paste_columns,
                         split_example_rows, split_editor_rows, split_rows_to_allocs)
from tests.regression.test_feedback_20260804_app import _boot, app_dir, _no_cloud  # noqa: F401
from tests.regression.test_merge_rules_1113_app import _find_id, _run_with

KYOTSU = '●共通仮設工事'


def _kyotsu_item(allocs=None):
    return ANDPADItem('屋外付帯工事', KYOTSU, '敷地乗り入れ養生・安全対策追加分等', 1, '式',
                      allocs or [ANDPADAllocation('仮設工事', '工', 272952)], '23_220002_0')


# ---------- 純粋関数 ----------

def test_split_rows_to_allocs_fits_total_and_keeps_names():
    item = _kyotsu_item()
    rows = [
        {'名称': '共通仮設工事', '摘要': '敷地乗り入れ養生・安全対策追加分等', '発注先': '', '材料費': 0, '施工費': 272952},
        {'名称': '共通仮設工事', '摘要': '電線等の保護ｶﾊﾞｰ費用　【中電】', '発注先': '電気料金（中電）', '材料費': 0, '施工費': 67000},
        {'名称': '仮設砕石', '摘要': '', '発注先': '仮設砕石', '材料費': 30000, '施工費': 45000},
        {'名称': '草根処分', '摘要': '', '発注先': '草根処分', '材料費': 0, '施工費': 0},   # 0円の行は捨てる
    ]
    allocs, err, diff = split_rows_to_allocs(rows, item, orig_total=272952, fit_total=True)
    assert err is None
    assert diff == -(67000 + 75000)                      # 調整前の「元の金額 − 分けた合計」
    assert sum(a['amount'] for a in allocs) == 272952     # 合計は元の金額のまま
    first = allocs[0]
    assert first['vendor'] == '仮設工事' and first['kind'] == '工'   # 発注先が空なら元の主発注先
    assert first['amount'] == 272952 - 67000 - 75000      # 差額は1行目で調整
    chuden = [a for a in allocs if a['vendor'] == '電気料金（中電）'][0]
    assert chuden['summary'] == '電線等の保護ｶﾊﾞｰ費用　【中電】' and chuden['amount'] == 67000
    assert chuden['name'] == '共通仮設工事'
    saiseki = [a for a in allocs if a['vendor'] == '仮設砕石']
    assert {(a['kind'], a['amount']) for a in saiseki} == {('材', 30000), ('工', 45000)}   # 材・工の両方
    assert all(a['name'] == '仮設砕石' for a in saiseki)
    assert not [a for a in allocs if a['vendor'] == '草根処分']
    # 分けた行は名称・摘要を行ごとに持つ（1行目も表で入れた名称・摘要のまま）
    assert first['name'] == '共通仮設工事' and first['summary'] == '敷地乗り入れ養生・安全対策追加分等'
    assert saiseki[0]['summary'] == ''          # 名称の違う明細は摘要が空なら空のまま（元の摘要を借りない）


def test_split_rows_without_fit_keeps_entered_amounts():
    item = _kyotsu_item()
    rows = [{'名称': KYOTSU, '摘要': '', '発注先': '', '材料費': 0, '施工費': 300000},
            {'名称': '乗入養生', '摘要': '', '発注先': '仮設鉄板', '材料費': 0, '施工費': 179600}]
    allocs, err, diff = split_rows_to_allocs(rows, item, orig_total=272952, fit_total=False)
    assert err is None and sum(a['amount'] for a in allocs) == 479600 and diff == 272952 - 479600


def test_split_rows_errors():
    item = _kyotsu_item()
    _, err, _ = split_rows_to_allocs([], item, orig_total=272952, fit_total=True)
    assert err
    _, err, _ = split_rows_to_allocs([{'名称': 'a', '摘要': '', '発注先': 'x', '材料費': 0, '施工費': 0}],
                                     item, orig_total=272952, fit_total=False)
    assert err and '金額' in err
    # 差額を1行目で調整すると1行目がマイナスになる → 止める
    rows = [{'名称': KYOTSU, '摘要': '', '発注先': '', '材料費': 0, '施工費': 10000},
            {'名称': '乗入養生', '摘要': '', '発注先': '仮設鉄板', '材料費': 0, '施工費': 500000}]
    _, err, _ = split_rows_to_allocs(rows, item, orig_total=272952, fit_total=True)
    assert err and 'マイナス' in err
    # 1行目が空（0円）でも、合計合わせのときは1行目に差額が入る
    rows = [{'名称': KYOTSU, '摘要': '', '発注先': '', '材料費': 0, '施工費': 0},
            {'名称': '乗入養生', '摘要': '', '発注先': '仮設鉄板', '材料費': 0, '施工費': 100000}]
    allocs, err, _ = split_rows_to_allocs(rows, item, orig_total=272952, fit_total=True)
    assert err is None and allocs[0]['amount'] == 172952 and allocs[0]['kind'] == '工'
    # 数字でない・NaN・負の値は 0 として扱う（行は捨てる）
    rows = [{'名称': KYOTSU, '摘要': '', '発注先': None, '材料費': float('nan'), '施工費': '1000'},
            {'名称': None, '摘要': None, '発注先': 'x', '材料費': -5, '施工費': None}]
    allocs, err, _ = split_rows_to_allocs(rows, item, orig_total=1000, fit_total=False)
    assert err is None and [(a['vendor'], a['amount']) for a in allocs] == [('仮設工事', 1000)]


def test_split_editor_rows_and_example():
    item = _kyotsu_item([ANDPADAllocation('仮設工事', '工', 200000),
                         ANDPADAllocation('NTT', '工', 60000, name='共通仮設工事', summary='電線等の保護ｶﾊﾞｰ費用　【NTT】'),
                         ANDPADAllocation('仮設砕石', '材', 5000, name='仮設砕石'),
                         ANDPADAllocation('仮設砕石', '工', 7952, name='仮設砕石')])
    rows = split_editor_rows(item)
    assert list(rows[0].keys()) == SPLIT_COLUMNS
    assert rows[0] == {'名称': KYOTSU, '摘要': '敷地乗り入れ養生・安全対策追加分等', '発注先': '仮設工事',
                       '材料費': 0, '施工費': 200000}
    assert rows[1]['摘要'] == '電線等の保護ｶﾊﾞｰ費用　【NTT】' and rows[1]['発注先'] == 'NTT'
    # 同じ名称・発注先の材と工は1行にまとめる（分けた行の摘要は、その行の摘要。空なら空）
    assert rows[2] == {'名称': '仮設砕石', '摘要': '', '発注先': '仮設砕石', '材料費': 5000, '施工費': 7952}
    assert len(rows) == 3
    # 別表の例: 共通仮設工事だけにある。1行目は今の金額、ほかは0円で発注先入り
    ex = split_example_rows(_kyotsu_item())
    assert ex and ex[0]['施工費'] == 272952 and ex[0]['発注先'] == '仮設工事'
    vendors = [r['発注先'] for r in ex]
    for v in ('電気料金（中電）', 'NTT', '仮設砕石', '草根処分', '仮設鉄板', '基礎工事'):
        assert v in vendors, v
    assert all(r['材料費'] == 0 and r['施工費'] == 0 for r in ex[1:])
    assert split_example_rows(ANDPADItem('仮設工事', '外部足場組', '', 1, '式',
                                         [ANDPADAllocation('足場', '工', 1)], 'x')) == []


def test_split_names_flow_to_grid_paste_and_edits():
    item = _kyotsu_item([ANDPADAllocation('仮設工事', '工', 145952),
                         ANDPADAllocation('電気料金（中電）', '工', 67000, name='共通仮設工事',
                                          summary='電線等の保護ｶﾊﾞｰ費用　【中電】'),
                         ANDPADAllocation('NTT', '工', 60000, name='共通仮設工事',
                                          summary='電線等の保護ｶﾊﾞｰ費用　【NTT】')])
    b = ANDPADBudget(items=[item])
    assert alloc_display_name(item, item.allocations[0]) == KYOTSU
    assert alloc_display_summary(item, item.allocations[0]) == '敷地乗り入れ養生・安全対策追加分等'
    assert alloc_display_name(item, item.allocations[1]) == '共通仮設工事'
    assert alloc_display_summary(item, item.allocations[1]) == '電線等の保護ｶﾊﾞｰ費用　【中電】'
    rows, keys = build_andpad_grid(b, show_details=True)
    by_vendor = {}
    current = None
    for r, k in zip(rows, keys):
        if k is None:
            current = r['発注先']
            continue
        by_vendor.setdefault(current, []).append(r)
    assert by_vendor['■ NTT'][0]['摘要'] == '電線等の保護ｶﾊﾞｰ費用　【NTT】'
    assert by_vendor['■ 電気料金（中電）'][0]['名称'] == '共通仮設工事'
    assert rows[-1]['合計金額'] == 272952
    cols = paste_columns(rows, keys)
    assert set(cols['名称']) == {KYOTSU, '共通仮設工事'}
    # 表で金額を直しても、分けた行の名称・摘要は残る
    recs = [dict(r) for r in rows]
    i = [i for i, k in enumerate(keys) if k and k[4] == 'NTT'][0]
    recs[i]['施工費'] = 61000
    out = apply_grid_edits(recs, keys, b)
    ntt = [a for a in out[0] if a['vendor'] == 'NTT'][0]
    assert ntt == {'vendor': 'NTT', 'kind': '工', 'amount': 61000, 'note': '',
                   'name': '共通仮設工事', 'summary': '電線等の保護ｶﾊﾞｰ費用　【NTT】'}
    first = [a for a in out[0] if a['vendor'] == '仮設工事'][0]
    assert 'name' not in first and 'summary' not in first    # 分けていない行は今までどおり


# ---------- アプリ（AppTest） ----------

def _split_editor_id(at):
    return _find_id(at, [k for k in _all_keys(at) if k.startswith("andpad_split_editor_")][0])


def _all_keys(at):
    keys = []

    def walk(node):
        proto = getattr(node, 'proto', None)
        pid = getattr(proto, 'id', None) if proto is not None else None
        if isinstance(pid, str) and '-' in pid:
            keys.append(pid.split('-', 3)[-1] if pid.count('-') >= 3 else pid)
        ch = getattr(node, 'children', None)
        for c in (ch.values() if isinstance(ch, dict) else []):
            walk(c)
    walk(at._tree)
    return keys


def _data(app_dir):
    with open(os.path.join(app_dir, "projects", "sample_furui_data.json"), encoding="utf-8") as f:
        return json.load(f)


def test_split_common_temporary_works_in_app(app_dir):
    """ANDPAD材工分離で ●共通仮設工事 を別表の例から行を入れて分け、適用すると表とCSVに分けた行で出る"""
    data = _data(app_dir)
    data.pop('andpad_mods', None)
    with open(os.path.join(app_dir, "projects", "sample_furui_data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    at = _boot(app_dir)
    sel = at.selectbox(key="andpad_split_item")
    assert sel.value == '23_220002_0'           # 既定は ●共通仮設工事
    total_before = [m for m in at.metric if m.label == "発注総額"][0].value
    # 数量データからは出ない参考額である旨の説明
    notes = [w.value for w in at.warning] + [c.value for c in at.caption]
    assert any("数量データ" in v and "参考額" in v for v in notes), notes[:40]
    at.button(key="andpad_split_example").click().run()
    assert not at.exception, [str(e.value) for e in at.exception]
    eid = _find_id(at, "andpad_split_editor_23_220002_0_1")
    # 中電・NTT に金額を入れ、仮設砕石は材料費に入れる（行番号は別表の例の並び）
    ex_rows = split_example_rows(_kyotsu_item())
    idx = {r['発注先']: i for i, r in enumerate(ex_rows)}
    edits = {str(idx['電気料金（中電）']): {"施工費": 67000}, str(idx['NTT']): {"施工費": 60000},
             str(idx['仮設砕石']): {"材料費": 75000}}
    added = [{"名称": "追加の明細", "摘要": "手入力", "発注先": "仮設工事", "材料費": 0, "施工費": 10000}]
    btn_id = at.button(key="andpad_split_apply").proto.id
    _run_with(at, {eid: WidgetState(id=eid, string_value=json.dumps(
                       {"edited_rows": edits, "added_rows": added, "deleted_rows": []})),
                   btn_id: WidgetState(id=btn_id, trigger_value=True)})
    mods = _data(app_dir).get('andpad_mods') or {}
    m = mods.get('23_220002_0')
    assert m, mods
    total = sum(a['amount'] for a in m['allocs'])
    assert total == m['base_total']                                   # 合計は元の金額のまま
    got = {(a['vendor'], a.get('summary', ''), a['kind'], a['amount']) for a in m['allocs']}
    assert ('電気料金（中電）', '電線等の保護ｶﾊﾞｰ費用　【中電】', '工', 67000) in got
    assert ('NTT', '電線等の保護ｶﾊﾞｰ費用　【NTT】', '工', 60000) in got
    assert ('仮設砕石', '', '材', 75000) in got
    assert ('仮設工事', '手入力', '工', 10000) in got
    first = m['allocs'][0]
    assert first['vendor'] == '仮設工事' and first['amount'] == m['base_total'] - 67000 - 60000 - 75000 - 10000
    # 画面の表: 分けた行が発注先ごとに出て、総合計（発注総額）は変わらない
    metric = [m for m in at.metric if m.label == "発注総額"][0]
    assert metric.value == total_before, (metric.value, total_before)
    # ANDPAD貼り付け用の列にも分けた行の名称が出る
    codes = [c.value for c in at.code]
    assert any("共通仮設工事" in c and "仮設砕石" in c and "追加の明細" in c for c in codes)
    log = json.load(open(os.path.join(app_dir, "projects", "sample_furui_changelog.json"), encoding="utf-8"))
    assert any("共通仮設工事" in json.dumps(l, ensure_ascii=False) and "分け" in json.dumps(l, ensure_ascii=False)
               for l in log[-3:]), log[-3:]
    # 「分ける前に戻す」で元に戻る
    at.button(key="andpad_split_reset").click().run()
    assert '23_220002_0' not in (_data(app_dir).get('andpad_mods') or {})


def test_split_template_saved_and_offered_elsewhere(app_dir):
    """分け方を雛形として保存すると、次からは「保存した雛形から行を入れる」が出る（全案件共通の学習）"""
    lib_path = os.path.join(app_dir, "projects", "andpad_split_library.json")
    if os.path.exists(lib_path):
        os.remove(lib_path)
    data = _data(app_dir)
    data.pop('andpad_mods', None)
    with open(os.path.join(app_dir, "projects", "sample_furui_data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    at = _boot(app_dir)
    assert not [b for b in at.button if b.key == "andpad_split_template"]   # 雛形が無いうちは出ない
    at.button(key="andpad_split_example").click().run()
    eid = _find_id(at, "andpad_split_editor_23_220002_0_1")
    at.checkbox(key="andpad_split_save_template").check().run()
    btn_id = at.button(key="andpad_split_apply").proto.id
    eid = _find_id(at, "andpad_split_editor_23_220002_0_1")
    _run_with(at, {eid: WidgetState(id=eid, string_value=json.dumps(
                       {"edited_rows": {"1": {"施工費": 67000}}, "added_rows": [], "deleted_rows": []})),
                   btn_id: WidgetState(id=btn_id, trigger_value=True)})
    lib = json.load(open(lib_path, encoding="utf-8"))
    ent = lib['屋外付帯工事|●共通仮設工事']
    assert ent['rows'][1]['発注先'] == '電気料金（中電）' and ent['rows'][1]['施工費'] == 67000
    assert ent['property']
    at.button(key="andpad_split_reset").click().run()
    at = _boot(app_dir)
    at.button(key="andpad_split_template").click().run()
    assert not at.exception, [str(e.value) for e in at.exception]
    # 雛形の行が表に入る（次の表の行に中電 67,000円）
    eid = _find_id(at, "andpad_split_editor_23_220002_0_1")
    btn_id = at.button(key="andpad_split_apply").proto.id
    _run_with(at, {btn_id: WidgetState(id=btn_id, trigger_value=True)})
    m = (_data(app_dir).get('andpad_mods') or {}).get('23_220002_0')
    assert m and ('電気料金（中電）', '工', 67000) in {(a['vendor'], a['kind'], a['amount']) for a in m['allocs']}
    at.button(key="andpad_split_reset").click().run()
    os.remove(lib_path)


def test_split_change_total_also_changes_estimate_cost(app_dir):
    """「合計を入れた金額に変える」: ANDPADの合計と見積の原価（発注単価）がずれないよう、見積の原価・見積単価も直す。
    （共通仮設工事の金額は単価マスタの参考額なので、この物件の金額に変えたい）"""
    data = _data(app_dir)
    data.pop('andpad_mods', None)
    with open(os.path.join(app_dir, "projects", "sample_furui_data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    at = _boot(app_dir)
    before = int([m for m in at.metric if m.label == "発注総額"][0].value.replace("¥", "").replace(",", ""))
    at.button(key="andpad_split_example").click().run()
    r = at.radio(key="andpad_split_mode")
    r.set_value([o for o in r.options if o.startswith("合計を入れた金額に変える")][0]).run()
    eid = _find_id(at, "andpad_split_editor_23_220002_0_1")
    btn_id = at.button(key="andpad_split_apply").proto.id
    _run_with(at, {eid: WidgetState(id=eid, string_value=json.dumps(
                       {"edited_rows": {"0": {"施工費": 100000}, "1": {"施工費": 67000}, "2": {"施工費": 60000}},
                        "added_rows": [], "deleted_rows": []})),
                   btn_id: WidgetState(id=btn_id, trigger_value=True)})
    saved = _data(app_dir)
    m = saved['andpad_mods']['23_220002_0']
    assert sum(a['amount'] for a in m['allocs']) == 227000 == m['base_total']
    ov = [v for v in saved['mods']['overrides'].values() if v.get('order_price') == 227000]
    assert len(ov) == 1, saved['mods']['overrides']
    assert ov[0]['estimate_price'] == round(227000 * 401700 / 272952)   # 見積単価は今の粗利率のまま
    after = int([m for m in at.metric if m.label == "発注総額"][0].value.replace("¥", "").replace(",", ""))
    assert after - before == 227000 - 272952
    # 次に開いても分けた形のまま（合計が変わっても誤適用防止のチェックで捨てられない）
    at = _boot(app_dir)
    assert [m for m in at.metric if m.label == "発注総額"][0].value == f"¥{after:,}"
    sb = at.selectbox(key="andpad_split_item")
    assert sb.value == '23_220002_0' and "✂分けています" in sb.options[sb.index], sb.options[sb.index]
    # 後片付け（このテストの修正を消す）
    data = _data(app_dir)
    data.pop('andpad_mods', None)
    data['mods']['overrides'] = {k: v for k, v in data['mods']['overrides'].items() if v.get('order_price') != 227000}
    with open(os.path.join(app_dir, "projects", "sample_furui_data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def test_split_apply_error_keeps_data(app_dir):
    """入れた合計が元の金額より多く、合計を元のままにすると1行目がマイナス → エラーで止め、保存しない"""
    data = _data(app_dir)
    data.pop('andpad_mods', None)
    with open(os.path.join(app_dir, "projects", "sample_furui_data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    at = _boot(app_dir)
    at.button(key="andpad_split_example").click().run()
    eid = _find_id(at, "andpad_split_editor_23_220002_0_1")
    btn_id = at.button(key="andpad_split_apply").proto.id
    _run_with(at, {eid: WidgetState(id=eid, string_value=json.dumps(
                       {"edited_rows": {"1": {"施工費": 300000}}, "added_rows": [], "deleted_rows": []})),
                   btn_id: WidgetState(id=btn_id, trigger_value=True)})
    assert any("マイナス" in e.value for e in at.error)
    assert '23_220002_0' not in (_data(app_dir).get('andpad_mods') or {})
