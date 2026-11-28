"""ANDPAD材工分離タブの「1ページ表」（2026-11-19 ご指摘: 発注先別集計／工事種別別集計／明細一覧 に分けない）

- 発注先（細目工種）ごとに「■ 発注先」の合計行 → その明細行（配分1つにつき1行）、最後に「■ 総合計」
- 明細行は発注先欄が空（上の ■ の発注先のまま）。別の発注先へ移すときは発注先欄に名前を入れる
- 合計行（■）は編集・コピーの対象外
"""
from __future__ import annotations

import math

from andpad_converter import alloc_display_name, alloc_display_summary

VENDOR_PREFIX = '■ '
GRAND_TOTAL_LABEL = '■ 総合計'
GRID_COLUMNS = ['発注先', '工事種別', '名称', '摘要', '数量', '単位', '合計金額', '材料費', '施工費']
PASTE_COLUMNS = ['発注先', '名称', '合計金額', '材料費', '施工費']
SPLIT_COLUMNS = ['名称', '摘要', '発注先', '材料費', '施工費']   # 「明細を分ける」表の列（2026-11-28 ご指摘）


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
                '発注先': '', '工事種別': item.work_category, '名称': alloc_display_name(item, alloc),
                '摘要': alloc_display_summary(item, alloc), '数量': _qty_text(item.quantity), '単位': item.unit or '',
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
    return 0 if (math.isnan(f) or math.isinf(f)) else int(round(f))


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
        g_idx, a_idx, kind, note, group_vendor = k[:5]
        vendor = _row_vendor(rec.get('発注先'), group_vendor)
        mat = _int(rec.get('材料費'))
        lab = _int(rec.get('施工費'))
        # 「明細を分ける」で分けた行は、その行の名称・摘要を引き継ぐ（表で金額を直しても行の名前が消えない）
        extra = {}
        if budget is not None:
            try:
                src = budget.items[g_idx].allocations[a_idx]
            except (IndexError, TypeError):
                src = None
            if src is not None and getattr(src, 'name', ''):
                extra = {'name': src.name, 'summary': src.summary or ''}
        allocs = out.setdefault(g_idx, [])
        if mat != 0:
            allocs.append({'vendor': vendor, 'kind': '材', 'amount': mat, 'note': note if kind == '材' else '', **extra})
        if lab != 0:
            allocs.append({'vendor': vendor, 'kind': '工', 'amount': lab, 'note': note if kind == '工' else '', **extra})
    return out


# ===== 明細を分ける（2026-11-28 菰田様: 共通仮設工事は複数明細の合算なので、行を追加して合計を明細ごとに分けたい） =====

# 別表（積算原価⇒工務予算振り分け方法）の「共通仮設工事」の内訳。(名称, 摘要, 発注先)。
# 「敷地乗り入れ養生・安全対策追加分等」は明細そのもの（1行目）なので入れない
KYOTSU_KASETSU_EXAMPLE = [
    ('共通仮設工事', '電線等の保護ｶﾊﾞｰ費用　【中電】', '電気料金（中電）'),
    ('共通仮設工事', '電線等の保護ｶﾊﾞｰ費用　【NTT】', 'NTT'),
    ('安全対策費追加分', 'ベクセス', '仮設工事'),
    ('仮設砕石', '', '仮設砕石'),
    ('草根処分', '', '草根処分'),
    ('乗入養生', 'トランスポートナカムラ', '仮設鉄板'),
    ('乗入砕石', '基礎工事', '基礎工事'),
    ('祭事費', '長竹道路', '地祭りﾃﾝﾄ'),
]
# 別表の例の金額（参考。物件ごとに違うので表には0円で入れ、画面に参考として出す）。(見出し, 金額)
KYOTSU_KASETSU_EXAMPLE_AMOUNTS = [
    ('中電（電線等の保護ｶﾊﾞｰ）', 67000), ('NTT（電線等の保護ｶﾊﾞｰ）', 60000),
    ('敷地乗り入れ養生・安全対策追加分等', 186000), ('安全対策費追加分（ベクセス）', 47000),
    ('仮設砕石', 75000), ('草根処分', 50000), ('乗入養生（仮設鉄板）', 179600),
    ('乗入砕石（基礎工事）', 75000), ('祭事費（地祭りﾃﾝﾄ）', 20000),
]


def _text(v) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ''
    return str(v).strip()


def split_editor_rows(item) -> list[dict]:
    """「明細を分ける」表の初期行。今の配分を 名称・摘要・発注先 ごとに1行（材と工は同じ行の2列）"""
    rows: list[dict] = []
    index: dict[tuple, int] = {}
    for a in item.allocations:
        name = alloc_display_name(item, a)
        summary = alloc_display_summary(item, a)
        k = (name, summary, a.vendor)
        if k not in index:
            index[k] = len(rows)
            rows.append({'名称': name, '摘要': summary, '発注先': a.vendor, '材料費': 0, '施工費': 0})
        col = '材料費' if a.kind == '材' else '施工費'
        rows[index[k]][col] += int(a.amount)
    return rows


def has_split_example(item) -> bool:
    return '共通仮設工事' in (getattr(item, 'item_name', '') or '')


def split_example_rows(item) -> list[dict]:
    """別表の例から入れる行（共通仮設工事のみ）。今の行の後ろに、まだ無い内訳を0円で足す"""
    if not has_split_example(item):
        return []
    rows = split_editor_rows(item)
    have = {(r['名称'], r['摘要'], r['発注先']) for r in rows}
    for name, summary, vendor in KYOTSU_KASETSU_EXAMPLE:
        if (name, summary, vendor) not in have:
            rows.append({'名称': name, '摘要': summary, '発注先': vendor, '材料費': 0, '施工費': 0})
    return rows


def template_rows(rows) -> list[dict]:
    """雛形として保存・呼び出す行（列をそろえ、金額は整数、空行は捨てる）"""
    out = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        row = {'名称': _text(r.get('名称')), '摘要': _text(r.get('摘要')), '発注先': _text(r.get('発注先')),
               '材料費': max(0, _int(r.get('材料費'))), '施工費': max(0, _int(r.get('施工費')))}
        if row['名称'] or row['発注先'] or row['材料費'] or row['施工費']:
            out.append(row)
    return out


def split_adjust_target(rows, item) -> int:
    """合計を元の金額に合わせるとき、差額を入れる行の番号。

    元の明細と同じ名称の行 → 元の発注先の行 → 1行目 の順（元の明細の行を消して内訳だけ入れたとき、
    差額を最初の内訳に足さない。2026-11-28 レビュー）
    """
    base = item.allocations[0] if getattr(item, 'allocations', None) else None
    main_vendor = base.vendor if base else (item.work_category or '')
    name0 = item.item_name or ''
    clean = [r for r in rows or [] if isinstance(r, dict)]
    for i, r in enumerate(clean):
        if (_text(r.get('名称')) or name0) == name0:
            return i
    for i, r in enumerate(clean):
        if _row_vendor(r.get('発注先'), main_vendor) == main_vendor:
            return i
    return 0


def split_rows_fitted(rows, item, orig_total: int, fit_total: bool = True):
    """「明細を分ける」表を整える。戻り値は (整えた行, エラー文 or None, 元の金額−入れた合計)。

    - 名称が空なら明細の名称、発注先が空なら明細の主発注先（1つ目の配分）
    - 金額は0以上の整数（数字でない・マイナスは0）
    - fit_total=True なら差額を1行目で調整して合計を元の金額に合わせる（1行目がマイナスになるなら止める）
    """
    base = item.allocations[0] if getattr(item, 'allocations', None) else None
    main_vendor = base.vendor if base else (item.work_category or '')
    main_kind = base.kind if base else '材'
    clean = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        clean.append({'名称': _text(r.get('名称')) or (item.item_name or ''), '摘要': _text(r.get('摘要')),
                      '発注先': _row_vendor(r.get('発注先'), main_vendor),
                      '材料費': max(0, _int(r.get('材料費'))), '施工費': max(0, _int(r.get('施工費')))})
    if int(orig_total) < 0:
        return [], 'マイナスの明細（値引き・捻出など）は分けられません。', 0
    if not clean:
        return [], '行がありません。少なくとも1行入れてください。', int(orig_total)
    entered = sum(c['材料費'] + c['施工費'] for c in clean)
    diff = int(orig_total) - entered
    if fit_total and diff != 0:
        ti = split_adjust_target(rows, item)
        ti = ti if ti < len(clean) else 0
        tgt = clean[ti]
        if diff > 0:
            col = '施工費' if (tgt['施工費'] > 0 or (tgt['材料費'] == 0 and main_kind == '工')) else '材料費'
            tgt[col] += diff
        else:
            # 減らすときは施工費 → 材料費 の順に吸収する（片方だけで足りなくても両方で足りれば止めない）
            need = -diff
            for col in ('施工費', '材料費'):
                take = min(need, tgt[col])
                tgt[col] -= take
                need -= take
            if need > 0:
                return [], (f"差額を入れる行（{ti + 1}行目「{tgt['名称']}」）がマイナスになります"
                            f"（入れた合計が元の金額より {-diff:,}円多い）。"
                            "金額を見直すか、合計を入れた金額に変える方を選んでください。"), diff
    if sum(c['材料費'] + c['施工費'] for c in clean) <= 0:
        return [], '金額が入っていません。材料費か施工費に金額を入れてください。', diff
    return clean, None, diff


def fitted_rows_to_allocs(rows) -> list[dict]:
    """整えた行 → 配分（材料費・施工費の両方に金額があれば同じ行で材・工の2配分。0円は配分にしない）"""
    allocs = []
    for c in rows:
        for kind, col in (('材', '材料費'), ('工', '施工費')):
            if c[col] > 0:
                allocs.append({'vendor': c['発注先'], 'kind': kind, 'amount': int(c[col]), 'note': '',
                               'name': c['名称'], 'summary': c['摘要']})
    return allocs


def split_rows_to_allocs(rows, item, orig_total: int, fit_total: bool = True):
    """「明細を分ける」表 → 配分リスト。戻り値は (配分, エラー文 or None, 元の金額−入れた合計)"""
    fitted, err, diff = split_rows_fitted(rows, item, orig_total, fit_total)
    if err:
        return [], err, diff
    return fitted_rows_to_allocs(fitted), None, diff
