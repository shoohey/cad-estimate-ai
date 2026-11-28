"""2026-11-28 定例のご指摘: 目標粗利率を33%で適用しても、やり直すと39.5%に戻る

本番の佐々様邸（元のプラン）を写して調べた原因:
  ① 8/29 に足した12行が原価0円のまま（見積 2,899,590円）→ 何もしない粗利率が 39.5% になる
  ② 目標粗利率はプランごと。プラン2で33%を適用しても元のプランは 39.5% のまま
  ③ スライダーのキーが全案件共通で、リセット・プラン切替のあとも前の値が残る
  ④ 33% を適用しても 33.6% になる（管理費を倍率の計算から外していた）
"""
import json
import os

import pytest

from ui_helpers import linked_order_price
from tests.regression.test_feedback_20260804_app import _boot, app_dir, _no_cloud  # noqa: F401

SLIDER_LABEL = "目標粗利率 (%)"


def _p(app_dir, name):
    return os.path.join(app_dir, "projects", name)


def _write_sample(app_dir, new_items=()):
    orig_path = _p(app_dir, "sample_furui_data.json.orig_pr")
    if not os.path.exists(orig_path):
        with open(_p(app_dir, "sample_furui_data.json"), encoding="utf-8") as f:
            raw = f.read()
        with open(orig_path, "w", encoding="utf-8") as f:
            f.write(raw)
    with open(orig_path, encoding="utf-8") as f:
        data = json.load(f)
    data.pop('target_profit_rate', None)
    mods = data.setdefault('mods', {'overrides': {}, 'deleted': {'__set__': []}, 'new_items': []})
    mods['new_items'] = list(mods.get('new_items') or []) + [dict(x) for x in new_items]
    with open(_p(app_dir, "sample_furui_data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    # プラン複製のテストで増えた案件を消す（index.json も最初の状態に戻す）
    idx_orig = _p(app_dir, "index.json.orig_pr")
    if not os.path.exists(idx_orig):
        with open(_p(app_dir, "index.json"), encoding="utf-8") as f:
            raw_idx = f.read()
        with open(idx_orig, "w", encoding="utf-8") as f:
            f.write(raw_idx)
    with open(idx_orig, encoding="utf-8") as f:
        raw_idx = f.read()
    with open(_p(app_dir, "index.json"), "w", encoding="utf-8") as f:
        f.write(raw_idx)
    for name in os.listdir(os.path.join(app_dir, "projects")):
        if name.startswith("sample_furui__plan") or name == "sample_furui_changelog.json":
            os.remove(_p(app_dir, name))


@pytest.fixture(autouse=True)
def _fresh(app_dir):
    _write_sample(app_dir)
    yield


def _data(app_dir):
    with open(_p(app_dir, "sample_furui_data.json"), encoding="utf-8") as f:
        return json.load(f)


def _ok(at):
    assert not at.exception, [str(e.value) for e in at.exception]


def _rate(at) -> float:
    return float([m for m in at.metric if m.label == "粗利率"][0].value.replace("%", "").strip())


def _slider(at):
    found = [s for s in at.slider if s.label == SLIDER_LABEL]
    assert len(found) == 1, [s.label for s in at.slider]
    return found[0]


def _btn(at, label):
    found = [b for b in at.button if b.label == label]
    assert found, (label, [b.label for b in at.button])
    return found[0]


def _apply(at, value):
    _slider(at).set_value(value).run()
    _ok(at)
    _btn(at, "粗利率を適用").click().run()
    _ok(at)


def test_applied_target_is_reached_exactly(app_dir):
    """④ 33% を適用したら画面の粗利率も 33.0%（管理費を含めた全体で合わせる）"""
    at = _boot(app_dir)
    for target in (33.0, 40.0, 25.5):
        _apply(at, target)
        assert _rate(at) == pytest.approx(target, abs=0.05), (target, _rate(at))


def test_reset_shows_current_rate_on_slider(app_dir):
    """③ リセットしたらスライダーは今の見積の粗利率（前に動かした値ではない）"""
    at = _boot(app_dir)
    natural = _rate(at)
    _apply(at, 40.0)
    _btn(at, "粗利率調整をリセット").click().run()
    _ok(at)
    assert _rate(at) == pytest.approx(natural, abs=0.05)
    assert _slider(at).value == pytest.approx(round(natural, 1)), (_slider(at).value, natural)


def test_slider_follows_each_plan(app_dir):
    """③ プランを切り替えると、スライダーはそのプランの目標（無ければ今の粗利率）になる"""
    at = _boot(app_dir)
    natural = _rate(at)
    _apply(at, 33.0)
    at.button(key="projlist_dup_sample_furui").click().run()
    _ok(at)
    plan_b = at.session_state["current_project"]
    assert plan_b != "sample_furui"
    _btn(at, "粗利率調整をリセット").click().run()
    _ok(at)
    assert _slider(at).value == pytest.approx(round(natural, 1))
    at.selectbox(key="project_selector").set_value("sample_furui").run()
    _ok(at)
    assert at.session_state["current_project"] == "sample_furui"
    assert _slider(at).value == pytest.approx(33.0)
    assert _rate(at) == pytest.approx(33.0, abs=0.05)
    at.selectbox(key="project_selector").set_value(plan_b).run()
    _ok(at)
    assert _slider(at).value == pytest.approx(round(natural, 1))


def test_zero_cost_added_rows_are_flagged_and_fixed(app_dir):
    """① 原価0円の追加行があると知らせ、ボタンで原価を粗利33%（原価率67%）で入れる"""
    zero_rows = [
        {'cat_no': 21, 'name': '☆外構工事', 'summary': '', 'quantity': 1.0, 'unit': '式',
         'estimate_price': 1730000, 'order_price': 0},
        {'cat_no': 21, 'name': '地盤改良費（新規追加）', 'summary': '', 'quantity': 2.0, 'unit': '式',
         'estimate_price': 390000, 'order_price': 0},
        # 原価を入れてある行・見積0円の行・マイナスの行は対象外
        {'cat_no': 21, 'name': '設計申請費', 'summary': '', 'quantity': 1.0, 'unit': '式',
         'estimate_price': 200000, 'order_price': 150000},
        {'cat_no': 21, 'name': 'サービス品', 'summary': '', 'quantity': 1.0, 'unit': '式',
         'estimate_price': 0, 'order_price': 0},
        {'cat_no': 21, 'name': '値引き', 'summary': '', 'quantity': 1.0, 'unit': '式',
         'estimate_price': -100000, 'order_price': 0},
    ]
    _write_sample(app_dir, zero_rows)
    at = _boot(app_dir)
    inflated = _rate(at)
    warns = [w.value for w in at.warning if "原価が0円" in w.value]
    assert warns and "2件" in warns[0], [w.value for w in at.warning]
    _btn(at, "原価を粗利33%で入れる（2件）").click().run()
    _ok(at)
    new_items = _data(app_dir)['mods']['new_items']
    by_name = {ni['name']: ni for ni in new_items}
    assert by_name['☆外構工事']['order_price'] == linked_order_price(0, 0, 1730000)
    assert by_name['地盤改良費（新規追加）']['order_price'] == linked_order_price(0, 0, 390000)
    assert by_name['設計申請費']['order_price'] == 150000
    assert by_name['サービス品']['order_price'] == 0
    assert by_name['値引き']['order_price'] == 0
    assert not [w.value for w in at.warning if "原価が0円" in w.value]
    assert _rate(at) < inflated - 1.0, (inflated, _rate(at))


def test_huge_zero_cost_row_does_not_break_slider(app_dir):
    """粗利率が50%を超えてもスライダーで落ちない（範囲内に収めて表示する）"""
    _write_sample(app_dir, [{'cat_no': 21, 'name': '大きな追加', 'summary': '', 'quantity': 1.0, 'unit': '式',
                             'estimate_price': 60000000, 'order_price': 0}])
    at = _boot(app_dir)
    assert _rate(at) > 50.0
    assert _slider(at).value == pytest.approx(50.0)


def test_manual_add_with_zero_cost_gets_default_cost(app_dir):
    """① 「新規項目の追加」で発注単価を0のまま追加すると、粗利33%の原価で入る（入れた原価はそのまま）"""
    at = _boot(app_dir)

    def _add(name, est, ord_):
        name_in = [t for t in at.text_input if t.label == "名称"]
        assert len(name_in) == 1, [t.label for t in at.text_input]
        name_in[0].set_value(name)
        [n for n in at.number_input if n.label == "見積単価（円）"][0].set_value(est)
        [n for n in at.number_input if n.label == "発注単価（円）"][0].set_value(ord_)
        _btn(at, "項目を追加").click().run()
        _ok(at)

    _add("追加A", 100000, 0)
    _add("追加B", 100000, 50000)
    new_items = {ni['name']: ni for ni in _data(app_dir)['mods']['new_items']}
    assert new_items['追加A']['order_price'] == linked_order_price(0, 0, 100000)
    assert new_items['追加B']['order_price'] == 50000
