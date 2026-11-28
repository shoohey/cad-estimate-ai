"""
AI機能クライアントモジュール (CAD→概算見積もり生成AI / 日本住建株式会社)

Streamlitアプリの3つのAI機能の基盤を提供する:
  (A) 音声データの文字起こし (打合せ音声・音声コマンド) - OpenAI Whisper API
  (B) 提案書・打合せ記録からの見積変更案抽出 - Anthropic Messages API
  (C) 音声コマンドテキストの数量変更指示への構造化 - Anthropic Messages API
  (D) PDF図面からの数量抽出 (検証用) - Anthropic Messages API (PDF document ブロック)

設定 (環境変数 → Streamlit secrets の順で取得):
  - ANTHROPIC_API_KEY : テキスト解析用 (必須)
  - OPENAI_API_KEY    : Whisper文字起こし用 (任意)
  - AI_MODEL          : 使用モデル (デフォルト 'claude-sonnet-4-6'。PDF図面の読み取り以外)
  - AI_PDF_MODEL      : PDF図面の読み取りに使うモデル (画面で選んだ値が優先。デフォルト 'claude-fable-5-2')

依存: 標準ライブラリ + requests + pypdf + python-docx + openpyxl
"""

from __future__ import annotations

import base64
import io
import json
import math
import os
import re
import time
import unicodedata
from typing import Any

import requests

# --- 定数 ---------------------------------------------------------------

ANTHROPIC_ENDPOINT = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
OPENAI_TRANSCRIPTION_ENDPOINT = "https://api.openai.com/v1/audio/transcriptions"

DEFAULT_MODEL = "claude-sonnet-4-6"
WHISPER_MODEL = "whisper-1"

# PDF図面の読み取りに使うモデル（2026-11-28 定例: 最上位モデルに切り替え、画面で切り替えられるようにする）。
# 値: (表示名, 入力 $/100万トークン, 出力 $/100万トークン, 推論の深さ effort または None)
PDF_MODELS: dict[str, tuple[str, float, float, str | None]] = {
    "claude-fable-5-2": ("最上位（Claude Fable 5.2）", 8.0, 40.0, "high"),
    "claude-opus-5-5": ("高精度（Claude Opus 5.5）", 4.0, 20.0, "high"),
    "claude-sonnet-5-5": ("標準（Claude Sonnet 5.5）", 2.0, 10.0, None),
    "claude-sonnet-4-6": ("従来（Claude Sonnet 4.6）", 3.0, 15.0, None),
}
DEFAULT_PDF_MODEL = "claude-fable-5-2"
PDF_MAX_TOKENS = 32000   # 考える分（thinking）も出力の上限に含まれるため、テキスト用より大きくする
USD_TO_JPY = 150.0       # 料金表示の目安に使う為替
# 拒否（refusal）されたとき、同じ呼び出しの中で別のモデルに引き継ぐ（サーバー側のフォールバック）
_FALLBACK_BETA = "server-side-fallback-2026-07-01"
_FALLBACK_MODELS = {"claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5-5"}
# 断られたときに代わりに答えるモデル（選択肢には出さない）。料金の目安と画面の表示に使う
_OTHER_MODELS: dict[str, tuple[str, float, float]] = {
    "claude-opus-4-8": ("Claude Opus 4.8", 5.0, 25.0),
    "claude-opus-5": ("Claude Opus 5", 5.0, 25.0),
}

TEXT_TIMEOUT_SEC = 120   # テキスト解析 (Anthropic)
AUDIO_TIMEOUT_SEC = 300  # 音声文字起こし (Whisper)
PDF_TIMEOUT_SEC = 600    # PDF図面の数量抽出の合計の待ち時間 (Anthropic・ページ数が多い／上位モデルは考える分だけ時間がかかる)
# 図面の読み取りは応答を少しずつ受け取る（stream）。無通信がこの秒数続いたら諦める（途中で ping が届く）
PDF_STREAM_GAP_SEC = 120
CONNECT_TIMEOUT_SEC = 30
MAX_TOKENS = 8000

# PDF document ブロックの上限 (Anthropic Messages API の制約)
PDF_MAX_BYTES = 32 * 1024 * 1024   # 32MB（API のリクエスト全体の上限。互換のため残す）
PDF_MAX_REQUEST_BYTES = PDF_MAX_BYTES - 256 * 1024   # 指示文などの分を残した、PDF本体（base64）に使える量


def _pdf_request_bytes(raw_size: int) -> int:
    """PDF を base64 にしたときのバイト数（3バイト→4文字）"""
    return 4 * ((int(raw_size) + 2) // 3)


# 元のPDFで送れる上限（base64 にすると約4/3倍になるため、およそ23.8MB）
PDF_MAX_RAW_BYTES = (PDF_MAX_REQUEST_BYTES // 4) * 3
PDF_MAX_PAGES = 100

# 変更案スキーマの許容値
_CHANGE_TYPES = {"price", "quantity", "spec", "add", "remove"}
_CONFIDENCES = {"high", "medium", "low"}

# 音声ファイル拡張子 → MIMEタイプ (Whisper対応形式)
_AUDIO_MIME_TYPES = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".flac": "audio/flac",
    ".mpga": "audio/mpeg",
    ".mpeg": "audio/mpeg",
}


# --- 例外 ---------------------------------------------------------------

class AIClientError(Exception):
    """AI機能の呼び出しに失敗したときに送出する例外 (メッセージは日本語)。"""


# --- 内部ヘルパー -------------------------------------------------------

def _secret_from_env_or_streamlit(key: str) -> str:
    """環境変数 → Streamlit secrets の順で値を取得する。どちらにも無ければ空文字を返す。"""
    val = os.environ.get(key)
    if val:
        return val
    try:
        import streamlit as st  # type: ignore

        # st.secrets はファイル未配置時に StreamlitSecretNotFoundError を投げる
        return str(st.secrets.get(key, "")) if hasattr(st, "secrets") else ""
    except Exception:  # noqa: BLE001
        return ""


def _get_secret(key: str) -> str:
    """環境変数 → Streamlit secrets → クラウドの app_secrets（許可キーのみ）の順で値を取得する。"""
    val = _secret_from_env_or_streamlit(key)
    if val:
        return val
    try:
        import cloud_store

        return cloud_store.app_secret(key)
    except Exception:  # noqa: BLE001 - 取得できなければ未設定として扱う
        return ""


def _get_model() -> str:
    """使用するAnthropicモデルIDを返す。"""
    return _get_secret("AI_MODEL") or DEFAULT_MODEL


def resolve_pdf_model(model: str | None = None) -> str:
    """PDF読み取りに使うモデルID。画面で選んだ値 → 設定 AI_PDF_MODEL → 既定（最上位）の順。知らない値は既定にする"""
    for cand in (model, _get_secret("AI_PDF_MODEL")):
        if cand and str(cand).strip() in PDF_MODELS:
            return str(cand).strip()
    return DEFAULT_PDF_MODEL


def pdf_model_label(model: str) -> str:
    """画面に出すモデル名（料金は従来の Sonnet 4.6 を1とした倍率で添える）"""
    if model not in PDF_MODELS:
        return _OTHER_MODELS.get(model, (str(model or "不明なモデル"),))[0]
    name, p_in, _p_out, _eff = PDF_MODELS[model]
    base_in = PDF_MODELS["claude-sonnet-4-6"][1]
    if model == "claude-sonnet-4-6":
        return f"{name}・これまでの設定"
    return f"{name}・料金は従来の約{p_in / base_in:.1f}倍"


def _model_prices(model: str) -> tuple[float, float] | None:
    if model in PDF_MODELS:
        return PDF_MODELS[model][1], PDF_MODELS[model][2]
    if model in _OTHER_MODELS:
        return _OTHER_MODELS[model][1], _OTHER_MODELS[model][2]
    return None


def estimate_cost_jpy(model: str, input_tokens: int, output_tokens: int) -> float:
    """使ったトークン数からの料金の目安（円）。知らないモデルは0"""
    p_in, p_out = _model_prices(model) or (0.0, 0.0)
    return (int(input_tokens or 0) * p_in + int(output_tokens or 0) * p_out) / 1_000_000 * USD_TO_JPY


def served_model_note(usage: dict) -> str:
    """読み取りに使ったモデルの表示。選んだモデルが断り、代わりのモデルが読んだときはそう書く"""
    served = (usage or {}).get("model") or ""
    requested = (usage or {}).get("requested_model") or served
    if served and requested and served != requested:
        return f"{pdf_model_label(served)}（{PDF_MODELS.get(requested, (requested,))[0]}が断ったため、代わりに読み取り）"
    return pdf_model_label(served or requested)


def _int0(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _usage_summary(resp_body: dict, requested_model: str) -> dict:
    """応答の usage から、使ったトークン数と料金の目安を出す。

    断られて別のモデルが引き受けたときは、usage の一番外側は最後の試行の分だけなので、
    試行ごとの内訳（usage.iterations）を足し、それぞれのモデルの単価で計算する。単価を知らないモデルは選んだモデルの単価で見積もる。
    """
    usage = resp_body.get("usage") or {}
    served = resp_body.get("model") or requested_model

    def _in(u: dict) -> int:
        return (_int0(u.get("input_tokens")) + _int0(u.get("cache_read_input_tokens"))
                + _int0(u.get("cache_creation_input_tokens")))

    iters = [it for it in (usage.get("iterations") or []) if isinstance(it, dict)]
    if iters:
        for it in iters:
            if it.get("type") == "fallback_message" and it.get("model"):
                served = it["model"]
        parts = [(it.get("model") or requested_model, _in(it), _int0(it.get("output_tokens"))) for it in iters]
    else:
        parts = [(served, _in(usage), _int0(usage.get("output_tokens")))]
    cost = sum(estimate_cost_jpy(m if _model_prices(m) else requested_model, i, o) for m, i, o in parts)
    return {"model": served, "requested_model": requested_model,
            "input_tokens": sum(p[1] for p in parts), "output_tokens": sum(p[2] for p in parts), "cost_jpy": cost}


def _sse_lines(resp: Any):
    """応答を1行ずつ返す。SSE の行の区切りは改行だけ。

    requests の iter_lines は str.splitlines で割るため、本文の U+2028 / U+2029 / U+0085 でも行が割れ、
    その行の JSON が読めずに本文が捨てられていた（2026-11-29 反証）。バイト列のまま改行で割り、行ごとに UTF-8 で読む
    """
    buf = b""
    for chunk in resp.iter_content(chunk_size=None):
        if not chunk:
            continue
        buf += chunk
        if b"\n" not in chunk:
            continue
        *lines, buf = buf.split(b"\n")
        for line in lines:
            yield line.rstrip(b"\r").decode("utf-8", errors="replace")
    if buf:
        yield buf.rstrip(b"\r").decode("utf-8", errors="replace")


def _merge_usage(dst: dict, src: Any) -> None:
    """usage を足し込む。null の項目は無視する（入力トークン数が0で上書きされないように）"""
    if isinstance(src, dict):
        dst.update({k: v for k, v in src.items() if v is not None})


def _read_event_stream(resp: Any, acc: dict, deadline: float, total_sec: int) -> None:
    """text/event-stream の応答を読み、まとめて返す応答と同じ形（model/content/stop_reason/usage）を acc に作る"""
    blocks: dict[int, dict] = {}
    finished = False
    try:
        for line in _sse_lines(resp):
            if time.monotonic() > deadline:
                raise AIClientError(
                    f"AI解析がタイムアウトしました（合計{total_sec}秒）。図面のページを分けるか、時間をおいて再試行してください。")
            if not line or not line.startswith("data:"):
                continue
            try:
                ev = json.loads(line[5:].strip())
            except json.JSONDecodeError:
                continue
            kind = ev.get("type")
            if kind == "message_start":
                msg = ev.get("message") or {}
                acc["model"] = msg.get("model") or acc.get("model")
                acc["usage"] = {}
                _merge_usage(acc["usage"], msg.get("usage"))
            elif kind == "content_block_start":
                blocks[int(ev.get("index") or 0)] = dict(ev.get("content_block") or {})
            elif kind == "content_block_delta":
                delta = ev.get("delta") or {}
                if delta.get("type") == "text_delta":
                    blk = blocks.setdefault(int(ev.get("index") or 0), {"type": "text", "text": ""})
                    blk["text"] = (blk.get("text") or "") + (delta.get("text") or "")
            elif kind == "message_delta":
                delta = ev.get("delta") or {}
                if "stop_reason" in delta:
                    acc["stop_reason"] = delta.get("stop_reason")
                if delta.get("stop_details"):
                    acc["stop_details"] = delta["stop_details"]
                _merge_usage(acc.setdefault("usage", {}), ev.get("usage"))
            elif kind == "message_stop":
                finished = True
                break
            elif kind == "error":
                err = ev.get("error") or {}
                raise AIClientError(
                    f"AI解析APIが途中でエラーを返しました（{err.get('type') or '不明'}: {str(err.get('message') or '')[:200]}）。"
                    "時間をおいて再試行してください（混み合っている場合があります）。")
    except requests.RequestException as exc:
        raise AIClientError(f"AIの応答の受け取りが途切れました（{exc}）。時間をおいて再試行してください。") from exc
    finally:
        acc["content"] = [blocks[i] for i in sorted(blocks)]
        try:
            resp.close()
        except Exception:  # noqa: BLE001 - 閉じられなくても結果には影響しない
            pass
    if not finished:
        raise AIClientError("AIの応答が途中で途切れました。時間をおいて再試行してください。")


def _post_anthropic(system: str, content: Any, timeout: int = TEXT_TIMEOUT_SEC, *,
                    model: str | None = None, max_tokens: int | None = None, effort: str | None = None,
                    usage_out: dict | None = None, stream: bool = False) -> str:
    """Anthropic Messages API を requests 直呼びで実行し、応答テキストを返す。

    Args:
        system: システムプロンプト。
        content: user メッセージの content。文字列、または content ブロックのリスト
            (PDF document ブロック + text ブロック等)。
        timeout: 読み取りタイムアウト秒。
        model: 使うモデル（省略時は AI_MODEL か既定）。
        max_tokens: 出力の上限（省略時は MAX_TOKENS）。
        effort: 推論の深さ（output_config.effort。省略時は送らない＝モデルの既定）。
        usage_out: 渡すと、使ったモデルとトークン数・料金の目安を書き込む（途中で失敗しても、受け取れた分は書く）。
        stream: True で応答を少しずつ受け取る（図面の読み取り用）。合計の待ち時間は timeout 秒まで。
            出力の上限で切れたときはエラーにし（壊れたJSONを読まない）、断られたときは別のモデルを勧める。
            False（テキストの機能）は、上限で切れても読めたところまでを返す（これまでどおり）。
    """
    api_key = _get_secret("ANTHROPIC_API_KEY")
    if not api_key:
        raise AIClientError(
            "ANTHROPIC_API_KEY が設定されていません。環境変数または Streamlit secrets に設定してください。"
        )
    use_model = model or _get_model()
    body: dict[str, Any] = {
        "model": use_model,
        "max_tokens": int(max_tokens or MAX_TOKENS),
        "system": system,
        "messages": [{"role": "user", "content": content}],
    }
    headers = {
        "x-api-key": api_key,
        "anthropic-version": ANTHROPIC_VERSION,
        "Content-Type": "application/json",
    }
    if effort:
        body["output_config"] = {"effort": effort}
    if use_model in _FALLBACK_MODELS:
        # 安全側の判定で断られたとき、同じ呼び出しの中で別のモデルが続きを引き受ける
        body["fallbacks"] = "default"
        headers["anthropic-beta"] = _FALLBACK_BETA
    if stream:
        body["stream"] = True
    started = time.monotonic()
    try:
        if stream:
            resp = requests.post(
                ANTHROPIC_ENDPOINT,
                json=body,
                headers=headers,
                timeout=(CONNECT_TIMEOUT_SEC, min(PDF_STREAM_GAP_SEC, timeout)),
                stream=True,
            )
        else:
            resp = requests.post(
                ANTHROPIC_ENDPOINT,
                json=body,
                headers=headers,
                timeout=timeout,
            )
    except requests.Timeout as exc:
        raise AIClientError(
            f"AI解析がタイムアウトしました ({timeout}秒)。時間をおいて再試行してください。"
        ) from exc
    except requests.RequestException as exc:
        raise AIClientError(f"AI解析APIへの接続に失敗しました: {exc}") from exc

    if resp.status_code >= 300:
        raise AIClientError(
            f"AI解析APIがエラーを返しました (HTTP {resp.status_code}): {resp.text[:300]}"
        )

    resp_body: dict = {}
    try:
        content_type = str((getattr(resp, "headers", None) or {}).get("content-type", ""))
        if stream and "text/event-stream" in content_type:
            _read_event_stream(resp, resp_body, started + timeout, timeout)
        else:
            resp_body.update(resp.json())
    finally:
        if usage_out is not None and (resp_body.get("usage") or resp_body.get("model")):
            usage_out.update(_usage_summary(resp_body, use_model))
    stop_reason = resp_body.get("stop_reason")
    if stop_reason == "refusal":
        details = resp_body.get("stop_details") or {}
        hint = "別のモデルに切り替えて再試行してください。" if stream else "内容を見直して再試行してください。"
        raise AIClientError(
            "AIがこの内容の処理を断りました"
            f"（{details.get('category') or '理由不明'}）。{hint}"
        )
    if stop_reason == "max_tokens" and stream:
        raise AIClientError(
            f"AIの応答が上限（{body['max_tokens']:,}トークン）で途中で切れました。"
            "図面のページを分けるか、別のモデルで再試行してください。"
        )
    texts = [
        block.get("text", "")
        for block in resp_body.get("content", [])
        if block.get("type") == "text"
    ]
    text = "".join(texts).strip()
    if not text:
        raise AIClientError("AI解析APIの応答にテキストが含まれていませんでした。")
    return text


def _call_anthropic(system: str, user_text: str) -> str:
    """テキストのみの user メッセージで Anthropic Messages API を実行する (後方互換)。"""
    return _post_anthropic(system, user_text, TEXT_TIMEOUT_SEC)


def _strip_code_fence(text: str) -> str:
    """応答テキストから Markdown コードフェンス (```json 〜 ```) を除去する。"""
    stripped = text.strip()
    if stripped.startswith("```"):
        # 先頭行 (``` または ```json) を落とす
        lines = stripped.splitlines()
        lines = lines[1:]
        # 末尾の ``` を落とす
        while lines and lines[-1].strip() in ("```", ""):
            lines.pop()
        stripped = "\n".join(lines).strip()
    return stripped


def _parse_changes_json(text: str) -> list[dict[str, Any]]:
    """応答テキストを変更案リストとして json.loads する。失敗時は例外を送出する。"""
    parsed = json.loads(_strip_code_fence(text))
    if isinstance(parsed, dict):
        # {"changes": [...]} のようにラップされた場合は中のリストを取り出す
        for value in parsed.values():
            if isinstance(value, list):
                parsed = value
                break
        else:
            raise ValueError("JSONが配列形式ではありません")
    if not isinstance(parsed, list):
        raise ValueError("JSONが配列形式ではありません")
    return [item for item in parsed if isinstance(item, dict)]


def _normalize_change(item: dict[str, Any]) -> dict[str, Any]:
    """変更案1件を規定スキーマに正規化する。"""
    change_type = str(item.get("change_type", "")).strip().lower()
    if change_type not in _CHANGE_TYPES:
        change_type = "spec"
    confidence = str(item.get("confidence", "")).strip().lower()
    if confidence not in _CONFIDENCES:
        confidence = "low"
    return {
        "category": str(item.get("category", "") or "").strip(),
        "item_name": str(item.get("item_name", "") or "").strip(),
        "change_type": change_type,
        "current": str(item.get("current", "") or "").strip(),
        "proposed": str(item.get("proposed", "") or "").strip(),
        "reason": str(item.get("reason", "") or "").strip(),
        "confidence": confidence,
    }


_SCHEMA_INSTRUCTION = """\
出力は必ずJSON配列のみとし、説明文・前置き・コードフェンスは一切付けないこと。
各要素は以下のキーを持つオブジェクトとする:
  - "category"   : 対象の工事種別名 (例: "住宅設備機器工事")
  - "item_name"  : 対象の明細名 (例: "システムバス")
  - "change_type": 変更の種類。"price" (単価・金額の変更) / "quantity" (数量の変更) /
                   "spec" (仕様・型番・グレードの変更) / "add" (明細の追加) / "remove" (明細の削除) のいずれか
  - "current"    : 現在の見積上の内容 (数量・単価・仕様など。不明なら空文字)
  - "proposed"   : 変更後の内容
  - "reason"     : 根拠となる記述の引用 (原文からそのまま引用する)
  - "confidence" : 確度。"high" / "medium" / "low" のいずれか。
                   見積サマリ内の明細と明確に対応付けられる場合は "high"、
                   対応する明細が推測になる場合は "medium"、
                   変更対象が特定できず候補として提示する場合は "low"
重要: 「W2700」「H850」「D650」「φ100」「2700mm」のようにアルファベットや単位が付いた数値は
寸法（サイズ）であり、数量や金額ではない。数量は「1台」「2本」のように単位が付くものだけを採用し、
寸法しか書かれていない行は数量を変更せず "spec"（仕様変更）として扱うこと。
変更が読み取れない場合は空配列 [] を返すこと。"""

_RETRY_INSTRUCTION = (
    "\n\n注意: 前回の応答はJSONとして解析できませんでした。"
    "今回は必ず有効なJSON配列だけを出力してください。"
)


def _run_change_extraction(system: str, user_text: str) -> list[dict[str, Any]]:
    """変更案抽出プロンプトを実行し、JSON解析に失敗した場合は1回だけ再試行する。"""
    raw = _call_anthropic(system, user_text)
    try:
        items = _parse_changes_json(raw)
    except (json.JSONDecodeError, ValueError):
        # 1回だけ再試行 (より厳格な指示を追加)
        raw = _call_anthropic(system, user_text + _RETRY_INSTRUCTION)
        try:
            items = _parse_changes_json(raw)
        except (json.JSONDecodeError, ValueError) as exc:
            raise AIClientError(
                f"AIの応答をJSONとして解析できませんでした: {raw[:200]}"
            ) from exc
    return [_normalize_change(item) for item in items]


# --- PDF図面からの数量抽出 (内部ヘルパー) --------------------------------

# extract_quantities_from_pdf が返す dict のキー (固定)
EXTRACTION_KEYS = (
    "property_name", "structure", "floors", "total_floor_area_m2", "floor_areas",
    "building_area_m2", "perimeter_m", "rooms", "fittings", "roof",
    "exterior_wall_area_m2", "notes", "confidence", "source_pages", "built_ins",
)

_NUMBER_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")


def parse_number(value: Any) -> float | None:
    """数値らしい値を float に正規化する。読めなければ None。

    - int / float はそのまま float にする (bool・NaN・無限大は None)
    - 文字列は全角→半角 (NFKC) 正規化と桁区切りカンマ除去のうえ、最初に現れる数値を採用する
      ("115.30㎡" → 115.3、"２,７００" → 2700.0、"約 4.5 m" → 4.5)
    - それ以外 (list / dict 等) は None
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        f = float(value)
        return f if math.isfinite(f) else None
    if isinstance(value, str):
        text = unicodedata.normalize("NFKC", value).replace(",", "").strip()
        m = _NUMBER_RE.search(text)
        if not m:
            return None
        try:
            f = float(m.group(0))
        except ValueError:
            return None
        return f if math.isfinite(f) else None
    return None


def _to_positive(value: Any) -> float | None:
    """正の数値のみ返す (0 以下・読めない値は None)。面積・長さ・寸法用。"""
    f = parse_number(value)
    return f if f is not None and f > 0 else None


def _to_int(value: Any) -> int | None:
    """整数に正規化する (2.0 → 2、"2階建" → 2)。読めなければ None。"""
    f = parse_number(value)
    return int(round(f)) if f is not None else None


def _to_text(value: Any) -> str | None:
    """空白を除いた文字列を返す。None / 空文字 / bool は None。"""
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    return text or None


def _as_list(value: Any) -> list:
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return []


def normalize_extraction(raw: Any) -> dict[str, Any]:
    """AIの応答 (JSONオブジェクト) を EXTRACTION_KEYS の固定スキーマに正規化する。

    型が合わない値は None (または空) にし、例外は送出しない。
    面積・長さ・寸法は正の数値のみ採用する (0 以下や文字列混入は None)。
    """
    if not isinstance(raw, dict):
        raw = {}

    floor_areas: dict[str, float] = {}
    fa = raw.get("floor_areas")
    if isinstance(fa, dict):
        for key, val in fa.items():
            label = _to_text(key)
            area = _to_positive(val)
            if label and area is not None:
                floor_areas[label] = area
    elif isinstance(fa, list):
        # [{"floor": "1階", "area_m2": 55.5}] 形式で返ってきた場合も受け付ける
        for entry in fa:
            if not isinstance(entry, dict):
                continue
            label = _to_text(entry.get("floor") or entry.get("name"))
            area = _to_positive(entry.get("area_m2") or entry.get("area"))
            if label and area is not None:
                floor_areas[label] = area

    rooms: list[dict[str, Any]] = []
    for r in _as_list(raw.get("rooms")):
        if not isinstance(r, dict):
            continue
        name = _to_text(r.get("name"))
        if not name:
            continue
        rooms.append({
            "name": name,
            "floor": _to_text(r.get("floor")),
            "area_m2": _to_positive(r.get("area_m2")),
            # 部屋の内周 m（巾木の長さに使う。2026-11-28 定例「巾木・内周が拾えない」）
            "perimeter_m": _to_positive(r.get("perimeter_m")),
        })

    fittings: list[dict[str, Any]] = []
    for f in _as_list(raw.get("fittings")):
        if not isinstance(f, dict):
            continue
        kind = _to_text(f.get("kind"))
        name = _to_text(f.get("name"))
        if not (kind or name):
            continue
        count = _to_int(f.get("count"))
        if count is None or count < 1:
            count = 1
        fittings.append({
            "kind": kind,
            "name": name,
            "width_mm": _to_positive(f.get("width_mm")),
            "height_mm": _to_positive(f.get("height_mm")),
            "count": count,
            "location": _to_text(f.get("location")),
        })

    # 造作・収納（可動棚・カウンター・カップボード等）。単価マスタの項目に当てて見積に入れる（2026-11-12）
    built_ins: list[dict[str, Any]] = []
    for b in _as_list(raw.get("built_ins")):
        if not isinstance(b, dict):
            continue
        name = _to_text(b.get("name"))
        if not name:
            continue
        count = _to_int(b.get("count"))
        built_ins.append({
            "name": name,
            "spec": _to_text(b.get("spec")),
            "count": count if count is not None and count >= 1 else 1,
            "location": _to_text(b.get("location")),
        })

    roof_raw = raw.get("roof") if isinstance(raw.get("roof"), dict) else {}
    roof = {
        "type": _to_text(roof_raw.get("type")),
        "pitch": _to_text(roof_raw.get("pitch")),
        "area_m2": _to_positive(roof_raw.get("area_m2")),
    }

    notes = [n for n in (_to_text(x) for x in _as_list(raw.get("notes"))) if n]

    confidence = str(raw.get("confidence") or "").strip().lower()
    if confidence not in _CONFIDENCES:
        confidence = "low"

    pages = {p for p in (_to_int(x) for x in _as_list(raw.get("source_pages")))
             if p is not None and p > 0}

    return {
        "property_name": _to_text(raw.get("property_name")),
        "structure": _to_text(raw.get("structure")),
        "floors": _to_int(raw.get("floors")),
        "total_floor_area_m2": _to_positive(raw.get("total_floor_area_m2")),
        "floor_areas": floor_areas,
        "building_area_m2": _to_positive(raw.get("building_area_m2")),
        "perimeter_m": _to_positive(raw.get("perimeter_m")),
        "rooms": rooms,
        "fittings": fittings,
        "roof": roof,
        "exterior_wall_area_m2": _to_positive(raw.get("exterior_wall_area_m2")),
        "notes": notes,
        "confidence": confidence,
        "source_pages": sorted(pages),
        "built_ins": built_ins,
    }


def _parse_extraction_json(text: str) -> dict[str, Any]:
    """応答テキストをJSONオブジェクトとして解析する。失敗時は例外を送出する。"""
    stripped = _strip_code_fence(text)
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError:
        # 前置き文が付いている場合は最初の { から最後の } までを試す
        start, end = stripped.find("{"), stripped.rfind("}")
        if start < 0 or end <= start:
            raise
        parsed = json.loads(stripped[start:end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("JSONがオブジェクト形式ではありません")
    return parsed


def _count_pdf_pages(pdf_bytes: bytes) -> int | None:
    """PDFのページ数を返す。pypdf が無い環境では None (チェックをスキップ)。"""
    try:
        from pypdf import PdfReader
    except ImportError:
        return None
    try:
        return len(PdfReader(io.BytesIO(pdf_bytes)).pages)
    except Exception as exc:  # noqa: BLE001 - 破損・暗号化PDF等
        raise AIClientError(
            f"PDFとして読み取れませんでした: {type(exc).__name__}: {exc}"
        ) from exc


_PDF_EXTRACTION_SYSTEM = """\
あなたは木造住宅の積算担当者を支援するAIアシスタントです。
添付されたPDF図面 (配置図・平面図・立面図・屋根伏図・仕上表・建具表・面積表など) を読み取り、
概算見積の算出に必要な数量をJSONで出力します。図面に書かれていないことを創作してはいけません。

読み取りのルール:
- 読み取れない値・図面に記載の無い値は null にすること。推測や一般的な相場値で埋めてはいけない。
- 「W2700」「H2000」「2,730」「910」のような寸法 (サイズ・芯々距離・mm表記の数値) は数量ではない。
  部屋数・建具の本数・面積と混同しないこと。建具の寸法は width_mm / height_mm にのみ入れる。
- 単位は 面積=m² (平方メートル)、長さ=m、建具寸法=mm に統一する。
  坪・帖 (畳) 表記しか無い場合は 1坪=3.3057m²、1帖=1.62m² で換算し、換算したことを notes に書く。
- 延床面積・階別面積・建築面積は面積表 (求積表) の記載を最優先し、部屋面積の合計から求めた場合は notes に明記する。
- 外周長・屋根面積・外壁面積・部屋の内周は、数値の記載が無くても図面の寸法線 (通り芯・外形寸法)・立面図の高さ・
  屋根勾配から計算できる場合は計算して入れ、何から計算したかを notes に書く。寸法が読めず計算できないときだけ null にする。
  (例: 外形 9,100×7,280 の総2階 → 1階外周長 32.76m。部屋 2,730×3,640 → 内周 12.74m)
- バルコニー・ポーチ・小屋裏収納・吹抜など延床面積に算入しない部分は rooms に含めてよいが、floor_areas には含めない。
- 建具は建具表があればそれに従い、無ければ平面図の記号から数える。同一仕様はまとめて count に本数を入れる。
- 可動棚・カウンター・カップボード・ニッチ・枕棚パイプなどの造作・収納は built_ins に入れる（建具に含めない）。W・H・幅などの寸法は spec に書き、count には箇所数だけを入れる。
- 複数ページにまたがる場合は、根拠としたページ番号 (1始まり) を source_pages に列挙する。

出力は必ず以下のキーを全て持つJSONオブジェクトのみとし、説明文・前置き・コードフェンスは付けないこと:
{
  "property_name": 物件名・工事名 (string | null),
  "structure": 構造 (例 "在来木造", "木造軸組", "2×4") (string | null),
  "floors": 階数 (integer | null),
  "total_floor_area_m2": 延床面積 m² (number | null),
  "floor_areas": {"1階": m², "2階": m²}  ※階別床面積。無い階は省略,
  "building_area_m2": 建築面積 m² (number | null),
  "perimeter_m": 1階外周長 m (number | null),
  "rooms": [{"name": 部屋名, "floor": "1階" | "2階" | ..., "area_m2": number | null,
             "perimeter_m": 部屋の内周 m (number | null)}],
  "fittings": [{"kind": "窓" | "玄関ドア" | "勝手口" | "内部建具",
                "name": 種類 (例 "引違い窓", "FIX窓", "縦すべり出し窓", "片開きドア", "片引き戸", "折戸"),
                "width_mm": number | null, "height_mm": number | null,
                "count": integer, "location": 取付位置 | null}],
  "roof": {"type": 屋根形状・材質 (例 "切妻 ガルバリウム鋼板", "寄棟 瓦") | null,
           "pitch": 勾配 (例 "4寸") | null, "area_m2": 屋根面積 m² | null},
  "exterior_wall_area_m2": 外壁面積 m² (number | null),
  "notes": [読み取り上の注意・換算・不確かな点 (string)],
  "confidence": "high" | "medium" | "low",
  "source_pages": [根拠ページ番号 (integer)],
  "built_ins": [{"name": 造作・収納の名称 (例 "可動棚", "カウンター", "カップボード", "ニッチ", "枕棚+パイプ"),
                 "spec": 寸法・仕様 (例 "W4.5尺 5枚") ※寸法は数量にしない (string | null),
                 "count": 箇所数 (integer), "location": 場所 (例 "WIC", "洗面") | null}]
}"""

_RETRY_INSTRUCTION_OBJECT = (
    "\n\n注意: 前回の応答はJSONとして解析できませんでした。"
    "今回は必ず有効なJSONオブジェクトだけを出力してください。"
)


# --- 公開 API -----------------------------------------------------------

def ai_capabilities() -> dict:
    """利用可能なAI機能を返す。

    Returns:
        dict: {
            "text": bool,        # ANTHROPIC_API_KEY があればテキスト解析可
            "transcribe": bool,  # OPENAI_API_KEY があれば文字起こし可
        }
    """
    return {
        "text": bool(_get_secret("ANTHROPIC_API_KEY")),
        "transcribe": bool(_get_secret("OPENAI_API_KEY")),
    }


def transcribe_audio(audio_bytes: bytes, filename: str) -> str:
    """音声データを OpenAI Whisper API で日本語文字起こしする。

    Args:
        audio_bytes: 音声ファイルのバイナリデータ。
        filename: 元ファイル名 (拡張子からMIMEタイプを判定する)。

    Returns:
        str: 文字起こし結果のテキスト。

    Raises:
        AIClientError: APIキー未設定・通信エラー・APIエラーの場合。
    """
    api_key = _get_secret("OPENAI_API_KEY")
    if not api_key:
        raise AIClientError(
            "OPENAI_API_KEY が設定されていません。音声文字起こしを利用するには設定してください。"
        )
    if not audio_bytes:
        raise AIClientError("音声データが空です。")

    ext = os.path.splitext(filename)[1].lower()
    mime = _AUDIO_MIME_TYPES.get(ext, "application/octet-stream")

    try:
        resp = requests.post(
            OPENAI_TRANSCRIPTION_ENDPOINT,
            headers={"Authorization": f"Bearer {api_key}"},
            files={"file": (filename, audio_bytes, mime)},
            data={
                "model": WHISPER_MODEL,
                "language": "ja",
                "response_format": "json",
            },
            timeout=AUDIO_TIMEOUT_SEC,
        )
    except requests.Timeout as exc:
        raise AIClientError(
            f"文字起こしがタイムアウトしました ({AUDIO_TIMEOUT_SEC}秒)。音声を短く分割して再試行してください。"
        ) from exc
    except requests.RequestException as exc:
        raise AIClientError(f"文字起こしAPIへの接続に失敗しました: {exc}") from exc

    if resp.status_code >= 300:
        raise AIClientError(
            f"文字起こしAPIがエラーを返しました (HTTP {resp.status_code}): {resp.text[:300]}"
        )

    text = str(resp.json().get("text", "")).strip()
    if not text:
        raise AIClientError("文字起こし結果が空でした。音声の内容をご確認ください。")
    return text


def analyze_document_changes(doc_text: str, estimate_summary: str) -> list[dict]:
    """提案書・打合せ記録テキストから「見積のどこが変わるか」の変更案を抽出する。

    Args:
        doc_text: 提案書・打合せ記録などの本文テキスト。
        estimate_summary: 現在の見積サマリ (工事種別と主要明細のJSON文字列)。

    Returns:
        list[dict]: 変更案のリスト。各要素は
            {"category", "item_name", "change_type", "current",
             "proposed", "reason", "confidence"} のキーを持つ。

    Raises:
        AIClientError: APIキー未設定・通信エラー・JSON解析失敗 (再試行後) の場合。
    """
    if not (doc_text or "").strip():
        raise AIClientError("解析対象のテキストが空です。")

    system = (
        "あなたは住宅建築の見積担当者を支援するAIアシスタントです。"
        "提案書や打合せ記録を読み、現在の見積のどの項目がどう変わるかを正確に抽出します。"
        "文書に書かれていない変更を創作してはいけません。\n\n"
        + _SCHEMA_INSTRUCTION
    )
    user_text = (
        "## 現在の見積サマリ (JSON)\n"
        f"{estimate_summary}\n\n"
        "## 提案書・打合せ記録\n"
        f"{doc_text}\n\n"
        "上記の文書から、見積に反映すべき変更点をすべて抽出し、JSON配列で出力してください。"
    )
    return _run_change_extraction(system, user_text)


def parse_voice_command(transcript: str, estimate_summary: str) -> list[dict]:
    """音声コマンドの文字起こしテキストを数量変更指示に構造化する。

    例: 「システムバスを1.25坪タイプに変更して」「エアコンを2台に減らして」
        「キッチンの見積単価を150万に」

    Args:
        transcript: 音声コマンドの文字起こしテキスト。
        estimate_summary: 現在の見積サマリ (工事種別と主要明細のJSON文字列)。

    Returns:
        list[dict]: analyze_document_changes と同じスキーマの変更案リスト。
            変更対象が特定できない場合は confidence='low' の候補を返す。

    Raises:
        AIClientError: APIキー未設定・通信エラー・JSON解析失敗 (再試行後) の場合。
    """
    if not (transcript or "").strip():
        raise AIClientError("音声コマンドのテキストが空です。")

    system = (
        "あなたは住宅建築の見積担当者を支援するAIアシスタントです。"
        "担当者が話した音声コマンドの文字起こしを読み、見積への変更指示として構造化します。"
        "口語表現・言い間違い・単位の省略 (例: 「150万」=1,500,000円) を適切に解釈してください。"
        "指示に含まれない変更を創作してはいけません。\n\n"
        + _SCHEMA_INSTRUCTION
        + "\n変更対象の明細が見積サマリから特定できない場合も、最も近い候補を "
        '"confidence": "low" として返すこと。'
    )
    user_text = (
        "## 現在の見積サマリ (JSON)\n"
        f"{estimate_summary}\n\n"
        "## 音声コマンド (文字起こし)\n"
        f"{transcript}\n\n"
        "上記の音声コマンドを見積への変更指示として構造化し、JSON配列で出力してください。"
    )
    return _run_change_extraction(system, user_text)


def extract_text_from_upload(file_bytes: bytes, filename: str) -> str:
    """アップロードされたファイルからテキストを抽出する。

    対応形式: .pdf (pypdf) / .docx (python-docx) / .xlsx (openpyxl) / .txt

    Args:
        file_bytes: ファイルのバイナリデータ。
        filename: 元ファイル名 (拡張子で処理を分岐する)。

    Returns:
        str: 抽出したテキスト。

    Raises:
        ValueError: 未対応の拡張子の場合。
        AIClientError: ファイルの読み取りに失敗した場合。
    """
    ext = os.path.splitext(filename)[1].lower()

    try:
        if ext == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(file_bytes))
            pages = [(page.extract_text() or "") for page in reader.pages]
            return "\n\n".join(p.strip() for p in pages if p.strip())

        if ext == ".docx":
            import docx

            document = docx.Document(io.BytesIO(file_bytes))
            parts: list[str] = [
                para.text for para in document.paragraphs if para.text.strip()
            ]
            for table in document.tables:
                for row in table.rows:
                    cells = [cell.text.strip() for cell in row.cells]
                    if any(cells):
                        parts.append("\t".join(cells))
            return "\n".join(parts)

        if ext == ".xlsx":
            import openpyxl

            workbook = openpyxl.load_workbook(
                io.BytesIO(file_bytes), read_only=True, data_only=True
            )
            parts = []
            for sheet in workbook.worksheets:
                parts.append(f"## シート: {sheet.title}")
                for row in sheet.iter_rows(values_only=True):
                    cells = ["" if v is None else str(v) for v in row]
                    if any(c.strip() for c in cells):
                        parts.append("\t".join(cells))
            workbook.close()
            return "\n".join(parts)

        if ext == ".txt":
            for encoding in ("utf-8", "cp932", "shift_jis"):
                try:
                    return file_bytes.decode(encoding)
                except UnicodeDecodeError:
                    continue
            return file_bytes.decode("utf-8", errors="replace")

    except (ValueError, AIClientError):
        raise
    except Exception as exc:  # noqa: BLE001 - ライブラリ例外をまとめて変換
        raise AIClientError(
            f"ファイル「{filename}」の読み取りに失敗しました: {type(exc).__name__}: {exc}"
        ) from exc

    raise ValueError(
        f"未対応のファイル形式です: {ext or '(拡張子なし)'} "
        "(対応形式: .pdf / .docx / .xlsx / .txt)"
    )


def extract_quantities_from_pdf(pdf_bytes: bytes, filename: str,
                                hints: str = "", model: str | None = None,
                                usage_out: dict | None = None) -> dict:
    """PDF図面から概算見積に必要な数量をAIで読み取る (検証用)。

    PDF を Anthropic Messages API に document ブロックとして渡し、平面図・配置図・
    立面図・仕上表・建具表から延床面積・階別面積・部屋・建具・屋根などを JSON で抽出する。

    Args:
        pdf_bytes: PDFファイルのバイナリデータ (32MB・100ページまで)。
        filename: 元ファイル名 (エラーメッセージとプロンプトに使う)。
        hints: 担当者からの補足 (任意。例: "2階建・延床は面積表の値を採用")。
            空でなければプロンプトに添える。
        model: 使うモデル（PDF_MODELS のキー）。省略・不明なら resolve_pdf_model() の既定（最上位）。
        usage_out: 渡すと {model, input_tokens, output_tokens, cost_jpy, calls} を書き込む（再試行分も合算）。

    Returns:
        dict: EXTRACTION_KEYS を全て持つ辞書。読み取れなかった値は None または空。
            {property_name, structure, floors, total_floor_area_m2,
             floor_areas({"1階": m2, ...}), building_area_m2, perimeter_m,
             rooms([{name, floor, area_m2}]),
             fittings([{kind, name, width_mm, height_mm, count, location}]),
             roof({type, pitch, area_m2}), exterior_wall_area_m2,
             notes([str]), confidence("high"/"medium"/"low"), source_pages([int])}

    Raises:
        AIClientError: データが空・サイズ/ページ数超過・PDF破損・APIキー未設定・
            通信エラー・JSON解析失敗 (再試行後) の場合。
    """
    if not pdf_bytes:
        raise AIClientError("PDFデータが空です。")
    size = len(pdf_bytes)
    # API の上限はリクエスト全体（base64 後）で決まるので、元のPDFは約23.8MBまでしか送れない（2026-11-12 監査）
    if _pdf_request_bytes(size) > PDF_MAX_REQUEST_BYTES:
        raise AIClientError(
            f"PDF「{filename}」のサイズが {size / (1024 * 1024):.1f}MB で、"
            f"送れる上限（{PDF_MAX_RAW_BYTES / (1024 * 1024):.1f}MB）を超えています。"
            "必要な図面ページだけに分割するか、解像度を下げて再試行してください。"
        )
    pages = _count_pdf_pages(pdf_bytes)
    if pages is not None:
        if pages == 0:
            raise AIClientError(f"PDF「{filename}」にページが含まれていません。")
        if pages > PDF_MAX_PAGES:
            raise AIClientError(
                f"PDF「{filename}」は {pages} ページで、上限 {PDF_MAX_PAGES} ページを超えています。"
                "必要な図面ページだけに分割して再試行してください。"
            )

    document_block = {
        "type": "document",
        "source": {
            "type": "base64",
            "media_type": "application/pdf",
            # standard_b64encode は改行を含まない (API の要件)
            "data": base64.standard_b64encode(pdf_bytes).decode("ascii"),
        },
    }
    user_text = (
        f"添付のPDF図面「{filename}」から概算見積に必要な数量を読み取り、"
        "指定のJSONオブジェクトで出力してください。"
    )
    if (hints or "").strip():
        user_text += f"\n\n## 担当者からの補足\n{hints.strip()}"

    def _content(text: str) -> list[dict[str, Any]]:
        return [document_block, {"type": "text", "text": text}]

    use_model = resolve_pdf_model(model)
    effort = PDF_MODELS[use_model][3]
    total = {"model": use_model, "requested_model": use_model, "input_tokens": 0, "output_tokens": 0, "calls": 0}
    total_cost = [0.0]

    def _post(text: str) -> str:
        one: dict = {}
        try:
            return _post_anthropic(_PDF_EXTRACTION_SYSTEM, _content(text), PDF_TIMEOUT_SEC,
                                   model=use_model, max_tokens=PDF_MAX_TOKENS, effort=effort, usage_out=one,
                                   stream=True)
        finally:
            if one:
                total["model"] = one.get("model") or use_model
                total["input_tokens"] += one.get("input_tokens", 0)
                total["output_tokens"] += one.get("output_tokens", 0)
                total["calls"] += 1
                total_cost[0] += one.get("cost_jpy", 0.0)
                if usage_out is not None:
                    usage_out.update(total)
                    usage_out["cost_jpy"] = round(total_cost[0], 1)

    raw = _post(user_text)
    try:
        parsed = _parse_extraction_json(raw)
    except (json.JSONDecodeError, ValueError):
        # 1回だけ再試行 (より厳格な指示を追加)
        raw = _post(user_text + _RETRY_INSTRUCTION_OBJECT)
        try:
            parsed = _parse_extraction_json(raw)
        except (json.JSONDecodeError, ValueError) as exc:
            raise AIClientError(
                f"AIの応答をJSONとして解析できませんでした: {raw[:200]}"
            ) from exc
    return normalize_extraction(parsed)


# --- CLI エントリポイント -----------------------------------------------

if __name__ == "__main__":
    print("=== ai_client.py 動作確認 ===")
    print(f"利用可能な機能: {ai_capabilities()}")
