"""2026-11-19 中村様: 実績比較でチェックを入れると、最初（または登録の反映後）の1回だけ案件一覧タブに戻される

原因: 登録後のメッセージ（st.success 等）がタブより前に1要素入り、タブの並び位置がずれると
Streamlit はタブ部品を作り直して先頭タブ（案件一覧）に戻す。メッセージが消える次の操作
（＝反映後の初手のチェック）でもう一度ずれて戻る。2回目以降は要素数が変わらないので戻らない。
対策: メッセージ・クラウド警告は常に存在する枠（st.container）の中に出し、タブの位置を固定する。
"""
from tests.regression.test_feedback_20260804_app import _boot, app_dir, _no_cloud  # noqa: F401


def _tabs_index(at):
    idx = [k for k, c in at.main.children.items() if getattr(c, 'type', None) == 'tab_container']
    assert len(idx) == 1, idx
    return idx[0]


def test_tab_position_is_stable_with_flash_message(app_dir):
    at = _boot(app_dir)
    base = _tabs_index(at)
    at.session_state['_flash_msgs'] = [('success', 'テスト用のメッセージ')]
    at.run()
    assert not at.exception, [str(e.value) for e in at.exception]
    assert any(s.value == 'テスト用のメッセージ' for s in at.success)
    assert _tabs_index(at) == base, "メッセージが出た実行でタブの位置がずれている"
    at.run()   # メッセージが消えた次の実行（＝初手のチェック）でも位置は同じ
    assert not any(s.value == 'テスト用のメッセージ' for s in at.success)
    assert _tabs_index(at) == base, "メッセージが消えた実行でタブの位置がずれている"


def test_tab_position_is_stable_with_cloud_warning(app_dir):
    at = _boot(app_dir)
    base = _tabs_index(at)
    at.session_state['_cloud_degraded'] = True
    at.session_state['_cloud_error_msg'] = 'テスト'
    at.run()
    assert not at.exception, [str(e.value) for e in at.exception]
    assert any('クラウド保存に接続できない' in w.value for w in at.warning)
    assert _tabs_index(at) == base
