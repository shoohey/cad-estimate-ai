"""ANDPAD材工分離タブの「1ページ表」（2026-11-19 ご指摘: 発注先別集計／工事種別別集計／明細一覧 に分けない）

- 発注先（細目工種）ごとに「■ 発注先」の合計行 → その明細行（配分1つにつき1行）、最後に「■ 総合計」
- 明細行は発注先欄が空（上の ■ の発注先のまま）。別の発注先へ移すときは発注先欄に名前を入れる
- 合計行（■）は編集・コピーの対象外
"""
from __future__ import annotations

import math

VENDOR_PREFIX = '■ '
GRAND_TOTAL_LABEL = '■ 総合計'
GRID_COLUMNS = ['発注先', '工事種別', '名称', '摘要', '数量', '単位', '合計金額', '材料費', '施工費']
PASTE_COLUMNS = ['発注先', '名称', '合計金額', '材料費', '施工費']


def _detail_summary(item, alloc) -> str:
    """明細行の摘要（材工に分かれている明細は配分の補足を添える。従来の明細一覧と同じ）"""
    s = item.summary or ''
    if len(item.allocations) > 1 and alloc.note:
        return f"{s}　※{alloc.note}" if s else f"※{alloc.note}"
    return s


def _qty_text(q) -> str:
    """数量はカンマ付きの文字で持つ（編集しない列。数値のままだと合計行の空欄が「None」と表示される）"""
    try:
        f = float(q or 0)
    except (TypeError, ValueError):
        return ''
    return '' if math.isnan(f) else f"{f:,.2f}"


def _total_row(label: str, total: int, material: int, labor: int, name: str = '') -> dict:
    return {'発注先': label, '工事種別': '', '名称': name, '摘要': '', '数量': '', '単位': '',
            '合計金額': int(total), '材料費': int(material), '施工費': int(labor)}


def build_andpad_grid(budget, show_details: bool = True) -> tuple[list[dict], list]:
    """表の行と、行ごとの編集キーを返す。

    keys[i] は明細行なら (明細番号, 配分番号, 区分, 補足, 発注先)、合計行（■）なら None。
    発注先の並びは予実管理表の順（ANDPADBudget.by_vendor と同じ）。
    """
    index_of = {id(it): i for i, it in enumerate(budget.items)}
    alloc_index = {}
    for it in budget.items:
        for a_idx, a in enumerate(it.allocations):
            alloc_index[(id(it), id(a))] = a_idx
    rows: list[dict] = []
    keys: list = []
    for vendor, d in budget.by_vendor().items():
        rows.append(_total_row(f"{VENDOR_PREFIX}{vendor}", d['total'], d['material'], d['labor'],
                               name=f"（{len(d['details'])}件）"))
        keys.append(None)
        if not show_details:
            continue
        for item, alloc in d['details']:
            rows.append({
                '発注先': '', '工事種別': item.work_category, '名称': item.item_name,
                '摘要': _detail_summary(item, alloc), '数量': _qty_text(item.quantity), '単位': item.unit or '',
                '合計金額': int(alloc.amount),
                '材料費': int(alloc.amount) if alloc.kind == '材' else 0,
                '施工費': int(alloc.amount) if alloc.kind == '工' else 0,
            })
            keys.append((index_of[id(item)], alloc_index[(id(item), id(alloc))], alloc.kind, alloc.note or '', vendor))
    rows.append(_total_row(GRAND_TOTAL_LABEL, budget.grand_total, budget.total_material, budget.total_labor))
    keys.append(None)
    return rows, keys


def _int(v) -> int:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0
    return 0 if math.isnan(f) else int(round(f))


def paste_columns(rows: list[dict], keys: list) -> dict[str, list[str]]:
    """列ごとのコピー用テキスト。合計行（■）は含めない。

    明細行を開いているときは明細行（発注先は上の ■ の名前で埋める）、畳んでいるときは発注先の行が対象。
    ANDPADの数値欄に貼るため、金額はカンマ無し。
    """
    has_details = any(k is not None for k in keys)
    out: dict[str, list[str]] = {c: [] for c in PASTE_COLUMNS}
    for r, k in zip(rows, keys):
        label = str(r.get('発注先') or '')
        if label == GRAND_TOTAL_LABEL:
            continue
        if has_details:
            if k is None:
                continue
            vendor = k[4]
            name = str(r.get('名称') or '')
        else:
            vendor = label[len(VENDOR_PREFIX):] if label.startswith(VENDOR_PREFIX) else label
            name = ''
        out['発注先'].append(vendor)
        out['名称'].append(name)
        for c in ('合計金額', '材料費', '施工費'):
            out[c].append(str(_int(r.get(c))))
    return out


def paste_table_text(cols: dict[str, list[str]]) -> str:
    """表ごとコピー用（タブ区切り・見出し付き）"""
    n = len(cols.get('発注先') or [])
    lines = ["\t".join(PASTE_COLUMNS)]
    for i in range(n):
        lines.append("\t".join(cols[c][i] for c in PASTE_COLUMNS))
    return "\n".join(lines)


def _row_vendor(raw, group_vendor: str) -> str:
    """明細行の発注先欄 → 発注先名。空なら属する ■ の発注先。「■ 大工」のように ■ 付きで入れても大工として扱う。
    「■ 総合計」「総合計」は発注先にしない（属する ■ の発注先のまま）。"""
    vendor = '' if raw is None or (isinstance(raw, float) and math.isnan(raw)) else str(raw).strip()
    if vendor == GRAND_TOTAL_LABEL:
        return group_vendor
    if vendor.startswith(VENDOR_PREFIX):
        vendor = vendor[len(VENDOR_PREFIX):].strip()
    if not vendor or vendor == GRAND_TOTAL_LABEL[len(VENDOR_PREFIX):]:
        return group_vendor
    return vendor


def edited_item_indexes(records: list[dict], rows: list[dict], keys: list) -> set[int]:
    """表で実際に変えた明細の番号。発注先・材料費・施工費のどれかが元の行と違う明細だけを「変更を適用」の対象にする
    （触っていない明細の保存済み修正を消さないため。2026-11-22 反証）"""
    touched: set[int] = set()
    for rec, row, k in zip(records, rows, keys):
        if k is None:
            continue
        g_idx, _a_idx, _kind, _note, group_vendor = k
        if (_row_vendor(rec.get('発注先'), group_vendor) != _row_vendor(row.get('発注先'), group_vendor)
                or _int(rec.get('材料費')) != _int(row.get('材料費'))
                or _int(rec.get('施工費')) != _int(row.get('施工費'))):
            touched.add(g_idx)
    return touched


def apply_grid_edits(records: list[dict], keys: list, budget=None) -> dict[int, list[dict]]:
    """編集後の表 → 明細番号ごとの配分リスト。合計行（■）の編集は無視する。

    明細行の発注先欄が空なら、その行が属する ■ の発注先のまま。「■ 大工」のように ■ 付きで入れても大工として扱う。
    材料費・施工費の両方に金額があれば、同じ発注先で材・工の2配分になる（従来の明細一覧と同じ）。
    """
    out: dict[int, list[dict]] = {}
    for rec, k in zip(records, keys):
        if k is None:
            continue
        g_idx, _a_idx, kind, note, group_vendor = k
        vendor = _row_vendor(rec.get('発注先'), group_vendor)
        mat = _int(rec.get('材料費'))
        lab = _int(rec.get('施工費'))
        allocs = out.setdefault(g_idx, [])
        if mat != 0:
            allocs.append({'vendor': vendor, 'kind': '材', 'amount': mat, 'note': note if kind == '材' else ''})
        if lab != 0:
            allocs.append({'vendor': vendor, 'kind': '工', 'amount': lab, 'note': note if kind == '工' else ''})
    return out
