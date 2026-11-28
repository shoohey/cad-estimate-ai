"""2026-11-28 FB対応の独立レビュー・反証テストで見つかった不具合の再現（直す前に失敗することを確認してから直す）

純粋関数の分（andpad_grid / ui_helpers）。画面の分は test_fb_1128_review_fixes_app.py。
"""
import math

from andpad_converter import ANDPADAllocation, ANDPADItem
from andpad_grid import (_int, split_adjust_target, split_rows_fitted, split_rows_to_allocs)
from ui_helpers import linked_estimate_price

KYOTSU = '●共通仮設工事'


def _item(allocs=None, name=KYOTSU):
    return ANDPADItem('屋外付帯工事', name, '敷地乗り入れ養生・安全対策追加分等', 1, '式',
                      allocs or [ANDPADAllocation('仮設工事', '工', 272952)], '23_220002_0')


def test_first_row_with_material_and_labor_absorbs_from_both():
    """1行目に材料費と施工費の両方があるとき、差額は施工費→材料費の順に吸収する（施工費だけで拒否しない）"""
    rows = [{'名称': KYOTSU, '摘要': '', '発注先': '', '材料費': 100000, '施工費': 20000},
            {'名称': '乗入養生', '摘要': '', '発注先': '仮設鉄板', '材料費': 0, '施工費': 50000}]
    fitted, err, diff = split_rows_fitted(rows, _item(), orig_total=100000, fit_total=True)
    assert err is None, err
    assert diff == -70000
    assert (fitted[0]['材料費'], fitted[0]['施工費']) == (50000, 0)
    assert sum(r['材料費'] + r['施工費'] for r in fitted) == 100000


def test_remainder_goes_to_the_original_row_not_whatever_is_first():
    """元の明細の行を消して内訳だけ入れたとき、差額を最初の内訳（中電）に足さない。
    元の明細と同じ名称の行 → 元の発注先の行 → 1行目 の順で調整先を決め、画面で調整先を示す"""
    item = _item()
    rows = [{'名称': '共通仮設工事', '摘要': '電線等の保護ｶﾊﾞｰ費用　【中電】', '発注先': '電気料金（中電）', '材料費': 0, '施工費': 67000},
            {'名称': '安全対策費追加分', '摘要': 'ベクセス', '発注先': '仮設工事', '材料費': 0, '施工費': 47000}]
    assert split_adjust_target(rows, item) == 1
    fitted, err, _ = split_rows_fitted(rows, item, orig_total=272952, fit_total=True)
    assert err is None
    assert fitted[0]['施工費'] == 67000                       # 中電は入れた金額のまま
    assert fitted[1]['施工費'] == 272952 - 67000
    rows.insert(0, {'名称': KYOTSU, '摘要': '', '発注先': '', '材料費': 0, '施工費': 0})
    rows.append(rows.pop(0))                                  # 元の明細の行が最後にあっても、その行で調整
    assert split_adjust_target(rows, item) == 2
    rows2 = [{'名称': 'a', '摘要': '', '発注先': 'x', '材料費': 0, '施工費': 1},
             {'名称': 'b', '摘要': '', '発注先': 'y', '材料費': 0, '施工費': 1}]
    assert split_adjust_target(rows2, item) == 0              # どれも当てはまらなければ1行目


def test_negative_items_are_refused_with_a_clear_message():
    """マイナスの明細（金物費捻出など）は分けられない。誤った「多い」のエラーにしない"""
    item = ANDPADItem('木工事', '金物費捻出', '', 1, '式', [ANDPADAllocation('金物', '材', -60000)], '3_1_0')
    rows = [{'名称': '金物費捻出', '摘要': '', '発注先': '', '材料費': -60000, '施工費': 0}]
    allocs, err, _ = split_rows_to_allocs(rows, item, orig_total=-60000, fit_total=True)
    assert allocs == [] and err and 'マイナス' in err and '多い' not in err


def test_int_handles_infinity():
    assert _int(float('inf')) == 0
    assert _int(float('-inf')) == 0
    assert isinstance(_int('12,000'), int)                     # 文字の数字でも落ちない


def test_linked_estimate_price_keeps_price_when_cost_was_zero():
    """原価0円・販価ありの明細（●33調整分など）は粗利率が分からないので、販価をそのままにする（33%で下げない）"""
    assert linked_estimate_price(475000, 0, 100000) == 475000
    # 元の原価・販価が両方無い明細は粗利33%（従来どおり）
    assert linked_estimate_price(0, 0, 67000) == 100000


def test_linked_estimate_price_keeps_loss_ratio():
    """赤字の明細（原価＞販価）も同じ比率を保つ（1.0で頭打ちにしない）"""
    assert linked_estimate_price(100, 150, 300) == 200


def test_linked_order_price_keeps_negative_items_negative():
    """マイナスの明細（金物費捻出など）は単価を直しても同じ原価率のマイナスのまま（0円にしない。2026-11-28 反証2回目）"""
    from ui_helpers import linked_order_price
    assert linked_order_price(-85800, -60000, -100000) == round(-100000 * 60000 / 85800)
    # 元が正の明細をマイナスにしたときは従来どおり0（原価率が分からない）
    assert linked_order_price(100, 67, -5) == 0
