"""2026-11-19 菰田様: ANDPAD材工分離を『発注先別集計』『工事種別別集計』『明細一覧（編集可）』に分けず1ページに

- 発注先（大項目）の行の下に明細行（既定で開く・大項目だけにも畳める）
- 合計金額・材料費・施工費を表記、各発注先の合計行と最下部に総合計
- 列ごとにコピーできる（合計行はコピーに含めない）
- 金額・数量にカンマ
- この画面で発注先・材料費・施工費を直せる
"""
import json
import os

from streamlit.proto.WidgetStates_pb2 import WidgetState

from andpad_converter import ANDPADAllocation, ANDPADBudget, ANDPADItem
from andpad_grid import (GRAND_TOTAL_LABEL, VENDOR_PREFIX, apply_grid_edits, build_andpad_grid,
                         paste_columns)
from tests.regression.test_feedback_20260804_app import _boot, app_dir, _no_cloud  # noqa: F401
from tests.regression.test_merge_rules_1113_app import _find_id, _run_with


def _budget():
    return ANDPADBudget(items=[
        ANDPADItem('仮設工事', '外部足場組', '養生ﾈｯﾄ', 235.26, '㎡',
                   [ANDPADAllocation('足場', '工', 211734)], 'k1'),
        ANDPADItem('木工事', '構造材', 'ﾌﾟﾚｶｯﾄ', 1, '式',
                   [ANDPADAllocation('建材', '材', 1500000), ANDPADAllocation('大工', '工', 800000, '施工費分')], 'k2'),
        ANDPADItem('木工事', '床下地合板', '', 60.5, '㎡',
                   [ANDPADAllocation('建材', '材', 120000)], 'k3'),
    ])


def test_grid_rows_have_vendor_total_rows_and_grand_total():
    b = _budget()
    rows, keys = build_andpad_grid(b, show_details=True)
    assert len(rows) == len(keys)
    # 発注先の並びは予実管理表の順（by_vendor と同じ）、各発注先の先頭は合計行、最後に総合計
    vendors = list(b.by_vendor().keys())
    header_rows = [r for r in rows if str(r['発注先']).startswith(VENDOR_PREFIX) and r['発注先'] != GRAND_TOTAL_LABEL]
    assert [r['発注先'][len(VENDOR_PREFIX):] for r in header_rows] == vendors
    for r in header_rows:
        d = b.by_vendor()[r['発注先'][len(VENDOR_PREFIX):]]
        assert (r['合計金額'], r['材料費'], r['施工費']) == (d['total'], d['material'], d['labor'])
        assert r['名称'] == f"（{len(d['details'])}件）"
    assert rows[-1]['発注先'] == GRAND_TOTAL_LABEL and keys[-1] is None
    assert (rows[-1]['合計金額'], rows[-1]['材料費'], rows[-1]['施工費']) == (b.grand_total, b.total_material, b.total_labor)
    # 明細行: 発注先欄は空（上の発注先と同じ）、配分1つにつき1行、摘要に配分の補足
    detail = [(r, k) for r, k in zip(rows, keys) if k is not None]
    assert len(detail) == 4
    assert all(r['発注先'] == '' for r, _ in detail)
    k2_rows = [r for r, k in detail if k[0] == 1]
    assert {r['摘要'] for r in k2_rows} == {'ﾌﾟﾚｶｯﾄ', 'ﾌﾟﾚｶｯﾄ　※施工費分'}
    assert sum(r['合計金額'] for r, _ in detail) == b.grand_total
    # 合計行は編集の対象外（キー None）、明細行は (明細番号, 配分番号, 区分, 補足, 発注先)
    assert all(len(k) == 5 for _, k in detail)
    assert {k[4] for _, k in detail} == set(vendors)


def test_grid_without_details_keeps_only_vendor_rows():
    rows, keys = build_andpad_grid(_budget(), show_details=False)
    assert all(k is None for k in keys)
    assert [r['発注先'] for r in rows][-1] == GRAND_TOTAL_LABEL
    assert len(rows) == len(_budget().by_vendor()) + 1


def test_paste_columns_exclude_total_rows():
    b = _budget()
    rows, keys = build_andpad_grid(b, show_details=True)
    cols = paste_columns(rows, keys)
    assert set(cols) >= {'発注先', '名称', '合計金額', '材料費', '施工費'}
    n = len(cols['発注先'])
    assert n == 4 and all(len(v) == n for v in cols.values())
    assert not any(str(x).startswith(VENDOR_PREFIX) for x in cols['発注先'])
    # 先頭は予実管理表の並びで最初の発注先とその1件目の明細（発注先欄は ■ の名前で埋まる）
    first_vendor, first_data = next(iter(b.by_vendor().items()))
    assert cols['発注先'][0] == first_vendor and cols['名称'][0] == first_data['details'][0][0].item_name
    assert cols['発注先'].count('建材') == 2 and '外部足場組' in cols['名称']
    assert cols['合計金額'] == [str(r['合計金額']) for r, k in zip(rows, keys) if k is not None]
    # 発注先だけの表示なら発注先の行（合計行扱いではなく貼り付け対象）、総合計は含めない
    rows2, keys2 = build_andpad_grid(b, show_details=False)
    cols2 = paste_columns(rows2, keys2)
    assert cols2['発注先'] == list(b.by_vendor().keys())
    assert cols2['合計金額'] == [str(d['total']) for d in b.by_vendor().values()]


def test_apply_grid_edits_uses_group_vendor_and_ignores_total_rows():
    b = _budget()
    rows, keys = build_andpad_grid(b, show_details=True)
    recs = [dict(r) for r in rows]
    # 総合計行・発注先行をいじっても無視される
    recs[0]['材料費'] = 1
    recs[-1]['材料費'] = 999
    # 床下地合板の材料費を直す（発注先欄は空＝建材のまま）
    i3 = [i for i, k in enumerate(keys) if k and k[0] == 2][0]
    recs[i3]['材料費'] = 130000
    # 構造材の施工費分を「大工」から「外注大工」へ移す
    i2 = [i for i, k in enumerate(keys) if k and k[0] == 1 and k[2] == '工'][0]
    recs[i2]['発注先'] = '外注大工'
    out = apply_grid_edits(recs, keys, b)
    assert out[2] == [{'vendor': '建材', 'kind': '材', 'amount': 130000, 'note': ''}]
    assert {(a['vendor'], a['kind'], a['amount'], a['note']) for a in out[1]} == {
        ('建材', '材', 1500000, ''), ('外注大工', '工', 800000, '施工費分')}
    assert out[0] == [{'vendor': '足場', 'kind': '工', 'amount': 211734, 'note': ''}]


def test_apply_grid_edits_zero_row_keeps_item_with_zero():
    b = _budget()
    rows, keys = build_andpad_grid(b, show_details=True)
    recs = [dict(r) for r in rows]
    i3 = [i for i, k in enumerate(keys) if k and k[0] == 2][0]
    recs[i3]['材料費'] = 0
    out = apply_grid_edits(recs, keys, b)
    assert out[2] == []


def _grid(at):
    tables = [d for d in at.dataframe if '発注先' in list(d.value.columns) and '合計金額' in list(d.value.columns)]
    assert len(tables) == 1, len(tables)
    return tables[0]


def test_andpad_tab_is_one_page_and_editable(app_dir):
    at = _boot(app_dir)
    assert not [r for r in at.radio if r.label == '表示モード'], "表示モードの3分割が残っている"
    tg = at.toggle(key='andpad_show_details')
    assert tg.value is True
    grid = _grid(at).value
    assert grid.iloc[-1]['発注先'] == GRAND_TOTAL_LABEL
    assert (grid['発注先'] == '').sum() > 100, "明細行が開いていない"
    # 「列ごとにコピー」の枠に合計行が入らない
    codes = [c.value for c in at.code]
    assert not any(GRAND_TOTAL_LABEL in c for c in codes)
    assert any(c.startswith('細目工種\t') or c.startswith('発注先\t') for c in codes)

    # 明細行の材料費を直して「変更を適用」→ 修正が保存される
    rows = grid.reset_index(drop=True)
    i = [i for i, r in rows.iterrows() if r['発注先'] == '' and r['材料費'] > 0][0]
    name = rows.iloc[i]['名称']
    eid = _find_id(at, 'andpad_editor_all_1')
    btn_id = at.button(key='andpad_apply_all').proto.id
    _run_with(at, {
        eid: WidgetState(id=eid, string_value=json.dumps(
            {"edited_rows": {str(i): {"材料費": 123456}}, "added_rows": [], "deleted_rows": []})),
        btn_id: WidgetState(id=btn_id, trigger_value=True)})
    data = json.load(open(os.path.join(app_dir, "projects", "sample_furui_data.json"), encoding="utf-8"))
    mods = data.get('andpad_mods') or {}
    hit = [m for m in mods.values() if m.get('item_name') == name]
    assert hit and any(a['amount'] == 123456 and a['kind'] == '材' for a in hit[0]['allocs'])
    grid2 = _grid(at).value
    assert int(grid2[grid2['名称'] == name].iloc[0]['材料費']) == 123456
    assert any('件の材工修正' in c.value for c in at.info)

    # 発注先だけに畳める
    at.toggle(key='andpad_show_details').set_value(False).run()
    assert not at.exception, [str(e.value) for e in at.exception]
    grid3 = _grid(at).value
    assert (grid3['発注先'] == '').sum() == 0 and grid3.iloc[-1]['発注先'] == GRAND_TOTAL_LABEL
