"""お客様フィードバックの棚卸し（本番 Supabase を読むだけ。書き込みはしない）

使い方: python3 fb_check.py            → 未対応・差し戻しの一覧
        python3 fb_check.py --all      → 全件（ステータス別の件数つき）
.env.local（SUPABASE_URL / SUPABASE_SERVICE_KEY）を読む。
"""
import os
import sys

import requests


def _load_env():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env.local")
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            if "=" in line and not line.startswith("#"):
                k, v = line.rstrip("\n").split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def main():
    _load_env()
    url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("SUPABASE_SERVICE_KEY", "")
    if not url or not key:
        print("SUPABASE_URL / SUPABASE_SERVICE_KEY が見つかりません（.env.local）")
        sys.exit(1)
    show_all = "--all" in sys.argv
    r = requests.get(f"{url}/rest/v1/app_store",
                     params={"select": "key,value", "key": "ilike.*:feedbacks"},
                     headers={"apikey": key, "Authorization": f"Bearer {key}"}, timeout=20)
    r.raise_for_status()
    rows = []
    for row in r.json():
        pid = row["key"][len("proj:"):-len(":feedbacks")]
        for fb in row["value"] or []:
            status = fb.get("status") or "未対応"
            if status == "対応済み":
                status = "対応完了"
            rows.append((fb.get("timestamp", ""), status, fb.get("name", ""), fb.get("property", "") or pid,
                         (fb.get("body") or fb.get("message") or "").replace("\n", " "), fb.get("status_note", "")))
    rows.sort()
    counts = {}
    for _, st, *_ in rows:
        counts[st] = counts.get(st, 0) + 1
    print("件数:", " / ".join(f"{k}: {v}" for k, v in counts.items()) or "0")
    todo = [x for x in rows if show_all or x[1] in ("未対応", "着手中", "差し戻し")]
    if not todo:
        print("対応待ちはありません。")
    else:
        print()
        for ts, st, name, prop, body, note in todo:
            print(f"[{st}] {ts} {name}様 / {prop}")
            print(f"   {body[:140]}")
            if note:
                print(f"   メモ: {note[:100]}")
    # 実績比較で「AIの金額が違う」（全案件共通）として登録された修正依頼（差異理由ライブラリ・fix フラグ）
    r2 = requests.get(f"{url}/rest/v1/app_store",
                      params={"select": "value", "key": "eq.diff_reason_library"},
                      headers={"apikey": key, "Authorization": f"Bearer {key}"}, timeout=20)
    lib = ((r2.json() or [{}])[0].get("value") or {}) if r2.ok else {}
    fixes = []
    for lk, rec in lib.items():
        for e in (rec.get("entries", []) if isinstance(rec, dict) else []):
            if isinstance(e, dict) and e.get("fix") and e.get("scope", "global") != "project":
                fixes.append((e.get("date", ""), lk, e.get("category", ""), e.get("reason", ""),
                              e.get("property", ""), e.get("diff", 0)))
    fixes.sort(reverse=True)
    print(f"\nAI修正依頼（実績比較「AIの金額が違う」・全案件共通）: {len(fixes)}件")
    for date, lk, cat, reason, prop, diff in fixes:
        try:
            diff_txt = f"{int(diff):+,}"
        except (TypeError, ValueError):
            diff_txt = str(diff)
        print(f"  {date} [{cat}] {lk.replace('|', ' / ')}  差額(AI−実績) {diff_txt}  {reason}（登録元: {prop}）")
    if not show_all and todo:
        print("\n→ 修正したらアプリの「フィードバック」タブで「高井対応済み」＋変更箇所を入力してください。")


if __name__ == "__main__":
    main()
