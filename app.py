"""日本住建 見積AI システム - デモアプリケーション"""
import streamlit as st
import pandas as pd
import os
import io
import csv
import math
import copy
import json
import base64
import hashlib
import re
import difflib
import unicodedata
from datetime import datetime, timedelta, timezone
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, Border, Side, PatternFill, numbers
from openpyxl.utils import get_column_letter

from cad_parser import load_cad_from_bytes, load_cad_file, CADData
from estimate_calculator import (calculate_estimate, load_unit_prices, Estimate,
                                  EstimateItem, miraie_standard_count, estimate_to_dict, estimate_from_dict)
from andpad_converter import (convert_to_andpad, ANDPADBudget,
                              ANDPADAllocation, vendor_sort_key, alloc_display_name, alloc_display_summary)
from feedback_handler import submit_feedback as send_feedback_to_company, notify_feedback_status
import cloud_store
import equipment_db
import master_lookup
import pdf_estimate
import hidden_items
import excel_diff
import html as _html
from ui_helpers import (FIX_LABEL, FIX_REASON_OPTIONS, validate_fix_selection, fix_note_label,
                        make_fix_note, library_upsert, library_entry_is_own)
from andpad_grid import (GRID_COLUMNS, PASTE_COLUMNS, build_andpad_grid, paste_columns,
                         paste_table_text, apply_grid_edits, edited_item_indexes,
                         SPLIT_COLUMNS, split_editor_rows, split_example_rows,
                         template_rows, has_split_example, KYOTSU_KASETSU_EXAMPLE_AMOUNTS, split_adjust_target,
                         split_rows_fitted, fitted_rows_to_allocs)
from ui_helpers import (proposal_number,
                        project_display_label, project_full_label, merge_proposal_edits,
                        parse_amount_jp, linked_order_price, linked_estimate_price, zero_cost_added_rows, json_safe, FB_STATUSES, FB_STATUS_FIXED,
                        normalize_fb_status, fb_status_color, validate_fb_status_change,
                        apply_fb_status_change, ACTIVE_FB_STATUSES, fb_is_archived,
                        partition_feedbacks, fb_timeline_text, release_log_rows,
                        alias_library_add, alias_library_remove, alias_library_set_scope, diff_library_remove,
                        design_master_preview, design_breakdown_rows, design_item_to_new_item,
                        search_design_master, validate_alias_pair, parse_quantity_jp,
                        proposal_value, withdrawn_note_keys, special_note_key, parse_special_note_key,
                        proposal_delta, proposal_table_values, proposal_from_row,
                        is_summary_note_key, note_library_key, resolve_note_key, library_keys_to_withdraw,
                        find_feedback_index, clean_editor_records, pdf_floor_areas, apply_note_table, split_legacy_note,
                        detail_row_note_target, split_legacy_for_rows,
                        design_category_no, design_vocabulary,
                        category_detail_rows, detail_kind_counts, detail_header,
                        DETAIL_KIND_DIFF, DETAIL_KIND_AI_ONLY, DETAIL_KIND_ACTUAL_ONLY,
                        DETAIL_KIND_SAME, make_alias_entry, alias_pairs_from_library,
                        alias_entry_exists, validate_alias_selection, alias_applies,
                        ALIAS_SCOPE_GLOBAL, ALIAS_SCOPE_PROJECT, ALIAS_SCOPE_LABEL,
                        PROJECT_SPECIFIC_LABEL, PROJECT_SPECIFIC_CATEGORY, NOTE_SCOPE_GLOBAL,
                        NOTE_SCOPE_PROJECT, validate_special_selection, special_note_name,
                        EXCLUDED_LABEL, EXCLUDED_CATEGORY, EXCLUSION_REASONS, validate_exclusion_selection,
                        FB_STATUS_WIP, MERGE_LABEL, validate_merge_selection, make_merge_entry,
                        merge_rules_from_library, merge_library_add, merge_library_remove,
                        merge_library_set_scope, merge_entry_text, merge_selection_totals,
                        suggest_merge_candidates, merge_note_target)

# ページ設定
st.set_page_config(
    page_title="日本住建 見積AI",
    page_icon="🏠",
    layout="wide",
    initial_sidebar_state="expanded",
)

# CSS - 高可読性デザイン
st.markdown("""
<style>
    /* ===== ライトテーマ強制 ===== */
    :root {
        color-scheme: light !important;
    }

    /* ===== 全体ベース ===== */
    .stApp {
        background-color: #f8f9fb !important;
        font-family: "Hiragino Kaku Gothic ProN", "Noto Sans JP", "Yu Gothic", "Meiryo", sans-serif;
        color: #23272f !important;
    }

    /* ===== サイドバー ===== */
    section[data-testid="stSidebar"] {
        background-color: #1a2744 !important;
        border-right: none;
    }
    section[data-testid="stSidebar"] p,
    section[data-testid="stSidebar"] label,
    section[data-testid="stSidebar"] h1,
    section[data-testid="stSidebar"] h2,
    section[data-testid="stSidebar"] h3,
    section[data-testid="stSidebar"] h4,
    section[data-testid="stSidebar"] h5,
    section[data-testid="stSidebar"] span,
    section[data-testid="stSidebar"] div,
    section[data-testid="stSidebar"] li,
    section[data-testid="stSidebar"] summary {
        color: #e2e8f0 !important;
    }
    section[data-testid="stSidebar"] .stMarkdown h5 {
        color: #f1f5f9 !important;
        font-weight: 700 !important;
        font-size: 0.9rem !important;
        letter-spacing: 0.04em;
        border-bottom: 1px solid #334155;
        padding-bottom: 0.3rem;
    }
    section[data-testid="stSidebar"] .stCheckbox label p,
    section[data-testid="stSidebar"] .stCheckbox label span {
        color: #cbd5e1 !important;
    }
    section[data-testid="stSidebar"] input,
    section[data-testid="stSidebar"] textarea,
    section[data-testid="stSidebar"] select {
        color: #23272f !important;
        background-color: #ffffff !important;
    }
    section[data-testid="stSidebar"] [data-baseweb="input"],
    section[data-testid="stSidebar"] [data-baseweb="textarea"],
    section[data-testid="stSidebar"] [data-baseweb="select"] > div {
        background-color: #ffffff !important;
        border-color: #475569 !important;
    }
    section[data-testid="stSidebar"] hr {
        border-color: #334155 !important;
    }
    /* サイドバーのヘルプ？アイコン */
    section[data-testid="stSidebar"] .stTooltipHoverTarget button,
    section[data-testid="stSidebar"] [data-testid="stTooltipHoverTarget"] button {
        color: #ffffff !important;
        background-color: transparent !important;
        border: 1px solid rgba(255,255,255,0.3) !important;
    }
    section[data-testid="stSidebar"] .stTooltipHoverTarget button svg,
    section[data-testid="stSidebar"] [data-testid="stTooltipHoverTarget"] button svg {
        stroke: #ffffff !important;
    }
    /* --- サイドバーボタン --- */
    section[data-testid="stSidebar"] button {
        color: #ffffff !important;
        border: 1px solid rgba(255,255,255,0.25) !important;
        background-color: rgba(255,255,255,0.12) !important;
        font-weight: 600 !important;
        border-radius: 8px !important;
        padding: 0.5rem 1rem !important;
    }
    section[data-testid="stSidebar"] button:hover {
        background-color: rgba(255,255,255,0.2) !important;
        border-color: rgba(255,255,255,0.4) !important;
    }
    section[data-testid="stSidebar"] button[kind="primary"] {
        background-color: #3b82f6 !important;
        border-color: #3b82f6 !important;
    }
    section[data-testid="stSidebar"] button[kind="primary"]:hover {
        background-color: #2563eb !important;
        border-color: #2563eb !important;
    }

    /* ===== フォント ===== */
    .stApp p, .stApp label, .stApp li,
    .stApp input, .stApp textarea, .stApp select,
    .stApp td, .stApp th,
    .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5, .stApp h6,
    .stApp [data-testid="stMarkdownContainer"],
    .stApp [data-testid="stText"] {
        font-family: "Hiragino Kaku Gothic ProN", "Noto Sans JP", "Yu Gothic", "Meiryo", sans-serif;
    }

    /* ===== メインエリア文字色 ===== */
    section.stMain p, section.stMain label, section.stMain li,
    section.stMain td, section.stMain th,
    section.stMain input, section.stMain textarea, section.stMain select,
    section.stMain summary,
    section.stMain h1, section.stMain h2, section.stMain h3,
    section.stMain h4, section.stMain h5, section.stMain h6,
    section.stMain [data-testid="stMarkdownContainer"],
    section.stMain [data-testid="stText"] {
        color: #23272f !important;
    }

    /* リンク色 */
    .stApp a:not([class*="icon"]):not([data-baseweb]),
    .stApp a:visited:not([class*="icon"]):not([data-baseweb]) {
        color: #2563eb !important;
        text-decoration: underline !important;
    }
    .stApp a:hover:not([class*="icon"]):not([data-baseweb]) {
        color: #1d4ed8 !important;
    }

    /* ===== ヘッダー ===== */
    .main-header {
        background: linear-gradient(135deg, #1e3a5f 0%, #2c4a7c 50%, #1a3055 100%);
        padding: 1.5rem 2rem;
        border-radius: 12px;
        margin-bottom: 1.5rem;
        border-bottom: 3px solid #c4a265;
        box-shadow: 0 4px 12px rgba(26,48,85,0.2);
    }
    section.stMain .main-header h1,
    section.stMain .main-header h2,
    section.stMain .main-header h3,
    section.stMain .main-header p,
    section.stMain .main-header span,
    section.stMain .main-header div,
    section.stMain .main-header label,
    section.stMain .main-header a,
    .stApp .main-header h1,
    .stApp .main-header p,
    .stApp .main-header span,
    .stApp .main-header div {
        color: #ffffff !important;
    }
    section.stMain .main-header h1,
    .stApp .main-header h1 {
        margin: 0; font-size: 1.5rem; font-weight: 700;
        color: #ffffff !important; letter-spacing: 0.08em;
        text-shadow: 0 1px 3px rgba(0,0,0,0.25);
    }
    section.stMain .main-header p,
    .stApp .main-header p {
        margin: 0.4rem 0 0 0; color: #ffffff !important;
        font-size: 0.85rem; letter-spacing: 0.04em;
        opacity: 0.9;
    }

    /* ===== 案件選択バー ===== */
    .project-bar {
        background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px;
        padding: 0.6rem 1.2rem; margin-bottom: 1rem;
        box-shadow: 0 1px 3px rgba(0,0,0,0.04);
        display: flex; align-items: center; gap: 0.8rem;
    }
    .project-badge {
        display: inline-block; background: #e0f2fe; color: #0c4a6e !important;
        font-size: 0.78rem; font-weight: 700; padding: 3px 12px; border-radius: 6px;
    }
    .project-badge-active { background: #2c5282; color: #ffffff !important; }

    /* ===== メトリクスカード ===== */
    div[data-testid="stMetric"] {
        background: #ffffff; border: 1px solid #e2e8f0;
        border-radius: 10px; padding: 16px 18px;
        box-shadow: 0 1px 4px rgba(0,0,0,0.04);
    }
    div[data-testid="stMetric"] label {
        color: #64748b !important; font-size: 0.82rem !important;
        font-weight: 600 !important;
    }
    div[data-testid="stMetric"] [data-testid="stMetricValue"] {
        color: #0f172a !important; font-size: 1.35rem !important; font-weight: 700 !important;
    }
    div[data-testid="stMetric"] [data-testid="stMetricDelta"] {
        font-size: 0.8rem !important; color: #64748b !important;
    }

    /* ===== 確認事項・警告ボックス ===== */
    .warning-box {
        background: #fffbeb; border: 1px solid #fde68a; border-left: 4px solid #f59e0b;
        padding: 0.8rem 1.1rem; margin: 0.5rem 0; border-radius: 0 8px 8px 0;
        color: #92400e !important; font-size: 0.88rem; line-height: 1.65;
    }
    .warning-box p, .warning-box span, .warning-box div,
    .warning-box a, .warning-box br { color: #92400e !important; }

    /* ===== info-box ===== */
    .info-box {
        background: #eff6ff; border: 1px solid #bfdbfe; border-left: 4px solid #3b82f6;
        padding: 0.8rem 1.1rem; margin: 0.5rem 0; border-radius: 0 8px 8px 0;
        color: #1e3a5f !important; font-size: 0.88rem; line-height: 1.65;
    }
    .info-box p, .info-box span, .info-box div { color: #1e3a5f !important; }

    /* ===== タブ ===== */
    .stTabs [data-baseweb="tab-list"] {
        gap: 2px; border-bottom: 2px solid #e2e8f0; background: transparent;
    }
    .stTabs [data-baseweb="tab"] {
        padding: 10px 20px; border-radius: 8px 8px 0 0; font-size: 0.88rem;
        font-weight: 600; color: #64748b !important;
        border: 1px solid transparent; border-bottom: none; background: transparent;
    }
    .stTabs [data-baseweb="tab"]:hover {
        color: #1e3a5f !important; background: #f1f5f9;
    }
    .stTabs [data-baseweb="tab"][aria-selected="true"] {
        color: #1e3a5f !important; border-color: #e2e8f0;
        border-bottom: 2px solid #f8f9fb; background: #f8f9fb;
    }

    /* ===== セクション見出し ===== */
    .stMarkdown h4 {
        color: #1e3a5f !important; font-weight: 700 !important; font-size: 1.08rem !important;
        padding-bottom: 0.4rem; border-bottom: 2px solid #e2e8f0;
        margin-bottom: 1rem !important; margin-top: 0.5rem !important;
    }
    section.stMain .stMarkdown h5 {
        color: #334155 !important; font-weight: 600 !important; font-size: 0.95rem !important;
    }

    /* ===== テーブル / DataFrame ===== */
    .stDataFrame { border: 1px solid #e2e8f0; border-radius: 8px; overflow: hidden; }
    .stApp [data-testid="stDataFrame"] [role="columnheader"],
    .stApp [data-testid="stDataFrame"] [role="columnheader"] span {
        background-color: #f1f5f9 !important; color: #1e3a5f !important; font-weight: 600 !important;
    }
    .stApp [data-testid="stDataFrame"] [role="gridcell"],
    .stApp [data-testid="stDataFrame"] [role="gridcell"] span {
        color: #23272f !important; background-color: #ffffff !important;
    }

    /* ==========================================================
       ボタン — section.stMain で正しくスコープ
       ========================================================== */

    /* --- メインエリア: デフォルトボタン --- */
    section.stMain button[kind="secondary"],
    section.stMain button[kind="primary"],
    section.stMain button[kind="minimal"],
    section.stMain [data-testid="stBaseButton-secondary"] button,
    section.stMain [data-testid="stBaseButton-primary"] button,
    section.stMain .stButton button,
    section.stMain .stDownloadButton button,
    section.stMain .stFormSubmitButton button,
    section.stMain [data-testid="stFormSubmitButton"] button {
        border-radius: 8px !important;
        font-weight: 600 !important;
        font-size: 0.86rem !important;
        padding: 0.5rem 1.2rem !important;
        cursor: pointer !important;
        line-height: 1.5 !important;
    }

    /* --- 通常ボタン（secondary = Streamlitのデフォルト） --- */
    section.stMain button[kind="secondary"] {
        background-color: #ffffff !important;
        color: #1e3a5f !important;
        border: 1.5px solid #cbd5e1 !important;
        box-shadow: 0 1px 2px rgba(0,0,0,0.04) !important;
    }
    section.stMain button[kind="secondary"]:hover {
        background-color: #eff6ff !important;
        border-color: #93c5fd !important;
        color: #1e40af !important;
    }

    /* --- Primaryボタン（保存・適用・送信・開く） --- */
    section.stMain button[kind="primary"] {
        background-color: #2563eb !important;
        color: #ffffff !important;
        border: 1.5px solid #2563eb !important;
        box-shadow: 0 1px 3px rgba(37,99,235,0.18) !important;
    }
    section.stMain button[kind="primary"]:hover {
        background-color: #1d4ed8 !important;
        border-color: #1d4ed8 !important;
        color: #ffffff !important;
        box-shadow: 0 2px 8px rgba(37,99,235,0.28) !important;
    }

    /* --- ボタン内テキスト色の強制上書き --- */
    section.stMain button[kind="secondary"] p,
    section.stMain button[kind="secondary"] span,
    section.stMain button[kind="secondary"] div {
        color: #1e3a5f !important;
    }
    section.stMain button[kind="primary"] p,
    section.stMain button[kind="primary"] span,
    section.stMain button[kind="primary"] div {
        color: #ffffff !important;
    }

    /* --- ダウンロードボタン（secondary = 通常DL） --- */
    section.stMain .stDownloadButton button[kind="secondary"],
    section.stMain [data-testid="stDownloadButton"] button[kind="secondary"] {
        background-color: #f0fdfa !important;
        color: #0f766e !important;
        border: 1.5px solid #99f6e4 !important;
    }
    section.stMain .stDownloadButton button[kind="secondary"]:hover,
    section.stMain [data-testid="stDownloadButton"] button[kind="secondary"]:hover {
        background-color: #ccfbf1 !important;
        border-color: #5eead4 !important;
        color: #115e59 !important;
    }
    section.stMain .stDownloadButton button[kind="secondary"] p,
    section.stMain .stDownloadButton button[kind="secondary"] span,
    section.stMain [data-testid="stDownloadButton"] button[kind="secondary"] p,
    section.stMain [data-testid="stDownloadButton"] button[kind="secondary"] span {
        color: #0f766e !important;
    }

    /* --- ダウンロードボタン（primary = 重要DL） --- */
    section.stMain .stDownloadButton button[kind="primary"],
    section.stMain [data-testid="stDownloadButton"] button[kind="primary"] {
        background-color: #0d9488 !important;
        color: #ffffff !important;
        border: 1.5px solid #0d9488 !important;
    }
    section.stMain .stDownloadButton button[kind="primary"]:hover,
    section.stMain [data-testid="stDownloadButton"] button[kind="primary"]:hover {
        background-color: #0f766e !important;
        border-color: #0f766e !important;
        color: #ffffff !important;
    }
    section.stMain .stDownloadButton button[kind="primary"] p,
    section.stMain .stDownloadButton button[kind="primary"] span,
    section.stMain [data-testid="stDownloadButton"] button[kind="primary"] p,
    section.stMain [data-testid="stDownloadButton"] button[kind="primary"] span {
        color: #ffffff !important;
    }

    /* ===== ファイルアップローダー ===== */
    section.stMain [data-testid="stFileUploader"] {
        border: 2px dashed #94a3b8; border-radius: 10px;
        padding: 1rem; background: #f1f5f9;
    }
    section.stMain [data-testid="stFileUploaderDropzone"] {
        background: #ffffff !important;
        border: 1px dashed #94a3b8 !important; border-radius: 8px;
    }

    /* ===== divider ===== */
    hr { border-color: #e2e8f0 !important; }

    /* ===== 入力フィールド ===== */
    section.stMain input, section.stMain textarea, section.stMain select {
        background-color: #ffffff !important; color: #23272f !important;
    }
    section.stMain [data-baseweb="input"],
    section.stMain [data-baseweb="textarea"] {
        background-color: #ffffff !important; border-color: #cbd5e1 !important;
    }
    section.stMain [data-baseweb="select"] > div {
        background-color: #ffffff !important; border-color: #cbd5e1 !important;
    }

    /* ===== number_input +/- ===== */
    section.stMain [data-testid="stNumberInput"] button,
    .stApp [data-testid="stNumberInput"] button {
        color: #475569 !important;
        background-color: #f1f5f9 !important;
        border: 1px solid #cbd5e1 !important;
        padding: 0.25rem 0.5rem !important;
        box-shadow: none !important;
    }
    section.stMain [data-testid="stNumberInput"] button:hover {
        background-color: #e2e8f0 !important; color: #1e3a5f !important;
    }

    /* ===== data_editor ===== */
    .stApp [data-testid="stDataEditor"] {
        border: 1px solid #e2e8f0; border-radius: 8px; overflow: hidden;
    }
    .stApp [data-testid="stDataEditor"] [role="columnheader"],
    .stApp [data-testid="stDataEditor"] [role="columnheader"] span {
        color: #1e3a5f !important; background-color: #f1f5f9 !important;
    }
    .stApp [data-testid="stDataEditor"] [role="gridcell"],
    .stApp [data-testid="stDataEditor"] [role="gridcell"] span,
    .stApp [data-testid="stDataEditor"] [role="gridcell"] input {
        color: #23272f !important;
    }

    /* ===== alertボックス ===== */
    .stApp [data-testid="stAlert"] p,
    .stApp [data-testid="stAlert"] span,
    .stApp [data-testid="stAlert"] div { color: #23272f !important; }

    /* ===== expander ===== */
    .stApp [data-testid="stExpander"] {
        border: 1px solid #e2e8f0 !important; border-radius: 10px;
        background: #ffffff; margin-bottom: 0.4rem;
    }
    .stApp [data-testid="stExpander"] summary p {
        color: #23272f !important; font-weight: 600 !important; font-size: 0.9rem !important;
    }
    .stApp [data-testid="stExpander"] [data-testid="stMarkdownContainer"] p {
        font-weight: 400 !important;
    }

    /* ===== json viewer ===== */
    .stApp [data-testid="stJson"] { color: #23272f !important; }

    /* ===== フォーム ===== */
    .stApp [data-testid="stForm"] {
        background: #f8fafc; border: 1px solid #e2e8f0;
        border-radius: 10px; padding: 1.2rem;
    }

    /* ===== file uploader text ===== */
    section.stMain [data-testid="stFileUploader"] p,
    section.stMain [data-testid="stFileUploader"] span,
    section.stMain [data-testid="stFileUploader"] label,
    section.stMain [data-testid="stFileUploader"] div,
    section.stMain [data-testid="stFileUploader"] small,
    section.stMain [data-testid="stFileUploaderDropzone"] p,
    section.stMain [data-testid="stFileUploaderDropzone"] span {
        color: #334155 !important;
    }
    section.stMain [data-testid="stFileUploader"] > label p {
        color: #1e293b !important; font-weight: 600 !important; font-size: 0.95rem !important;
    }

    /* ===== radio / checkbox / select / slider ===== */
    .stApp [role="radiogroup"] label p,
    .stApp [role="radiogroup"] label span { color: #23272f !important; }
    .stApp [data-testid="stCheckbox"] label p,
    .stApp [data-testid="stCheckbox"] label span { color: #23272f !important; }
    .stApp [data-baseweb="select"] span,
    .stApp [data-baseweb="select"] div { color: #23272f !important; }
    .stApp [data-testid="stSlider"] p,
    .stApp [data-testid="stSlider"] div { color: #23272f !important; }

    /* ===== feedback card ===== */
    .feedback-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 10px;
        padding: 1rem 1.2rem;
        margin-bottom: 0.5rem;
        box-shadow: 0 1px 3px rgba(0,0,0,0.03);
    }
    .feedback-card .fb-meta {
        font-size: 0.78rem;
        color: #64748b !important;
        margin-bottom: 0.3rem;
    }
    .feedback-card .fb-body {
        color: #23272f !important;
        font-size: 0.9rem;
        line-height: 1.6;
    }
    .feedback-card .fb-category {
        display: inline-block;
        background: #dbeafe;
        color: #1e3a5f !important;
        font-size: 0.75rem;
        font-weight: 600;
        padding: 2px 10px;
        border-radius: 4px;
        margin-right: 0.4rem;
    }

    /* ===== ウェルカム画面のステップカード ===== */
    .step-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 1.4rem 1.6rem;
        height: 100%;
        box-shadow: 0 2px 6px rgba(0,0,0,0.04);
    }
    .step-card .step-num {
        display: inline-block;
        background: #2c5282;
        color: #ffffff !important;
        font-weight: 700;
        font-size: 0.78rem;
        padding: 3px 12px;
        border-radius: 6px;
        margin-bottom: 0.6rem;
        letter-spacing: 0.06em;
    }
    .step-card h3 {
        color: #1e3a5f !important;
        font-size: 1.02rem;
        font-weight: 700;
        margin: 0.4rem 0 0.5rem 0;
    }
    .step-card p {
        color: #475569 !important;
        font-size: 0.88rem;
        line-height: 1.65;
        margin: 0;
    }
</style>
""", unsafe_allow_html=True)


def format_currency(amount: int) -> str:
    """金額をカンマ区切りフォーマット"""
    if amount < 0:
        return f"-¥{abs(amount):,}"
    return f"¥{amount:,}"


def format_number(num: float) -> str:
    """数値のフォーマット"""
    if num == int(num):
        return f"{int(num):,}"
    return f"{num:,.2f}"


def create_excel_estimate(estimate: Estimate) -> bytes:
    """Excel見積書を生成"""
    wb = Workbook()

    # ===== 表紙シート =====
    ws_cover = wb.active
    ws_cover.title = "表紙"
    ws_cover.sheet_properties.pageSetUpPr = None

    # スタイル定義
    title_font = Font(name='游ゴシック', size=18, bold=True)
    header_font = Font(name='游ゴシック', size=12, bold=True)
    normal_font = Font(name='游ゴシック', size=11)
    amount_font = Font(name='游ゴシック', size=16, bold=True, color='1a365d')
    thin_border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin'),
    )
    header_fill = PatternFill(start_color='1a365d', end_color='1a365d', fill_type='solid')
    header_font_white = Font(name='游ゴシック', size=11, bold=True, color='FFFFFF')

    # 列幅設定
    ws_cover.column_dimensions['A'].width = 5
    ws_cover.column_dimensions['B'].width = 20
    ws_cover.column_dimensions['C'].width = 30
    ws_cover.column_dimensions['D'].width = 20
    ws_cover.column_dimensions['E'].width = 20

    # 表紙内容
    ws_cover.merge_cells('B2:D2')
    ws_cover['B2'] = '概 算 見 積 書'
    ws_cover['B2'].font = title_font
    ws_cover['B2'].alignment = Alignment(horizontal='center')

    ws_cover['B4'] = '見積番号'
    ws_cover['C4'] = estimate.estimate_no or ''
    ws_cover['B5'] = '提出日'
    ws_cover['C5'] = now_jst().strftime('%Y年%m月%d日')
    ws_cover['B7'] = '施主名'
    ws_cover['C7'] = f'{estimate.owner_name} 様' if estimate.owner_name else ''
    ws_cover['B8'] = '工事名'
    ws_cover['C8'] = estimate.property_name
    ws_cover['B9'] = '工事場所'
    ws_cover['C9'] = estimate.location or ''

    ws_cover.merge_cells('B11:D11')
    ws_cover['B11'] = '見積金額（税込）'
    ws_cover['B11'].font = header_font
    ws_cover.merge_cells('B12:D12')
    ws_cover['B12'] = f'¥{estimate.total_estimate_incl_tax:,}'
    ws_cover['B12'].font = amount_font

    ws_cover['B14'] = '税抜金額'
    ws_cover['C14'] = estimate.total_estimate_excl_tax
    ws_cover['C14'].number_format = '#,##0'
    ws_cover['B15'] = '消費税(10%)'
    ws_cover['C15'] = estimate.tax
    ws_cover['C15'].number_format = '#,##0'
    ws_cover['B17'] = '延床面積'
    ws_cover['C17'] = f'{estimate.total_floor_area_m2:.2f}㎡ ({estimate.total_floor_area_tsubo:.2f}坪)'

    for row in range(4, 18):
        ws_cover[f'B{row}'].font = normal_font
        ws_cover[f'C{row}'].font = normal_font

    # ===== 明細シート =====
    ws_detail = wb.create_sheet("明細書")

    # 列幅
    col_widths = {'A': 5, 'B': 6, 'C': 30, 'D': 25, 'E': 10, 'F': 6,
                  'G': 12, 'H': 15, 'I': 12, 'J': 15}
    for col, width in col_widths.items():
        ws_detail.column_dimensions[col].width = width

    # ヘッダー
    headers = ['No', '項番', '名称', '摘要', '数量', '単位',
               '見積単価', '見積金額', '発注単価', '発注金額']
    for col_idx, header in enumerate(headers, 1):
        cell = ws_detail.cell(row=1, column=col_idx, value=header)
        cell.font = header_font_white
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center', vertical='center')
        cell.border = thin_border

    row_num = 2
    seq = 1
    for category in estimate.categories:
        # 工事種別ヘッダー
        cat_fill = PatternFill(start_color='e2e8f0', end_color='e2e8f0', fill_type='solid')
        ws_detail.cell(row=row_num, column=1, value=category.no).font = Font(bold=True)
        ws_detail.merge_cells(start_row=row_num, start_column=2,
                             end_row=row_num, end_column=3)
        ws_detail.cell(row=row_num, column=2, value=category.name).font = Font(bold=True)
        ws_detail.cell(row=row_num, column=8, value=category.estimate_total)
        ws_detail.cell(row=row_num, column=8).number_format = '#,##0'
        ws_detail.cell(row=row_num, column=8).font = Font(bold=True)
        ws_detail.cell(row=row_num, column=10, value=category.order_total)
        ws_detail.cell(row=row_num, column=10).number_format = '#,##0'
        ws_detail.cell(row=row_num, column=10).font = Font(bold=True)
        for col in range(1, 11):
            ws_detail.cell(row=row_num, column=col).fill = cat_fill
            ws_detail.cell(row=row_num, column=col).border = thin_border
        row_num += 1

        # 明細
        for item in category.items:
            ws_detail.cell(row=row_num, column=2, value=seq)
            ws_detail.cell(row=row_num, column=3, value=item.name)
            ws_detail.cell(row=row_num, column=4, value=item.summary)
            ws_detail.cell(row=row_num, column=5, value=item.quantity)
            ws_detail.cell(row=row_num, column=5).number_format = '#,##0.00'
            ws_detail.cell(row=row_num, column=6, value=item.unit)
            ws_detail.cell(row=row_num, column=7, value=item.estimate_price)
            ws_detail.cell(row=row_num, column=7).number_format = '#,##0'
            ws_detail.cell(row=row_num, column=8, value=item.estimate_amount)
            ws_detail.cell(row=row_num, column=8).number_format = '#,##0'
            ws_detail.cell(row=row_num, column=9, value=item.order_price)
            ws_detail.cell(row=row_num, column=9).number_format = '#,##0'
            ws_detail.cell(row=row_num, column=10, value=item.order_amount)
            ws_detail.cell(row=row_num, column=10).number_format = '#,##0'
            for col in range(1, 11):
                ws_detail.cell(row=row_num, column=col).border = thin_border
                ws_detail.cell(row=row_num, column=col).font = normal_font
            row_num += 1
            seq += 1

    # 合計行
    row_num += 1
    ws_detail.merge_cells(start_row=row_num, start_column=2,
                         end_row=row_num, end_column=6)
    ws_detail.cell(row=row_num, column=2, value='税抜合計').font = Font(bold=True, size=12)
    ws_detail.cell(row=row_num, column=8, value=estimate.total_estimate_excl_tax)
    ws_detail.cell(row=row_num, column=8).number_format = '#,##0'
    ws_detail.cell(row=row_num, column=8).font = Font(bold=True, size=12)
    ws_detail.cell(row=row_num, column=10, value=estimate.total_order_excl_tax)
    ws_detail.cell(row=row_num, column=10).number_format = '#,##0'
    ws_detail.cell(row=row_num, column=10).font = Font(bold=True, size=12)

    row_num += 1
    ws_detail.cell(row=row_num, column=2, value='消費税(10%)').font = Font(bold=True)
    ws_detail.cell(row=row_num, column=8, value=estimate.tax)
    ws_detail.cell(row=row_num, column=8).number_format = '#,##0'

    row_num += 1
    ws_detail.cell(row=row_num, column=2, value='税込合計').font = Font(bold=True, size=14, color='1a365d')
    ws_detail.cell(row=row_num, column=8, value=estimate.total_estimate_incl_tax)
    ws_detail.cell(row=row_num, column=8).number_format = '#,##0'
    ws_detail.cell(row=row_num, column=8).font = Font(bold=True, size=14, color='1a365d')

    # ===== 粗利表シート =====
    ws_profit = wb.create_sheet("粗利表")
    profit_headers = ['No', '工事種別', '見積金額', '発注金額', '粗利額', '粗利率']
    for col_idx, header in enumerate(profit_headers, 1):
        cell = ws_profit.cell(row=1, column=col_idx, value=header)
        cell.font = header_font_white
        cell.fill = header_fill
        cell.border = thin_border

    ws_profit.column_dimensions['A'].width = 5
    ws_profit.column_dimensions['B'].width = 25
    ws_profit.column_dimensions['C'].width = 15
    ws_profit.column_dimensions['D'].width = 15
    ws_profit.column_dimensions['E'].width = 15
    ws_profit.column_dimensions['F'].width = 10

    row_num = 2
    for cat in estimate.categories:
        ws_profit.cell(row=row_num, column=1, value=cat.no)
        ws_profit.cell(row=row_num, column=2, value=cat.name)
        ws_profit.cell(row=row_num, column=3, value=cat.estimate_total)
        ws_profit.cell(row=row_num, column=3).number_format = '#,##0'
        ws_profit.cell(row=row_num, column=4, value=cat.order_total)
        ws_profit.cell(row=row_num, column=4).number_format = '#,##0'
        ws_profit.cell(row=row_num, column=5, value=cat.profit)
        ws_profit.cell(row=row_num, column=5).number_format = '#,##0'
        ws_profit.cell(row=row_num, column=6, value=cat.profit_rate)
        ws_profit.cell(row=row_num, column=6).number_format = '0.0%'
        for col in range(1, 7):
            ws_profit.cell(row=row_num, column=col).border = thin_border
        row_num += 1

    # 合計行
    ws_profit.cell(row=row_num, column=2, value='合計').font = Font(bold=True)
    ws_profit.cell(row=row_num, column=3, value=estimate.total_estimate_excl_tax)
    ws_profit.cell(row=row_num, column=3).number_format = '#,##0'
    ws_profit.cell(row=row_num, column=3).font = Font(bold=True)
    ws_profit.cell(row=row_num, column=4, value=estimate.total_order_excl_tax)
    ws_profit.cell(row=row_num, column=4).number_format = '#,##0'
    ws_profit.cell(row=row_num, column=4).font = Font(bold=True)
    ws_profit.cell(row=row_num, column=5, value=estimate.total_profit)
    ws_profit.cell(row=row_num, column=5).number_format = '#,##0'
    ws_profit.cell(row=row_num, column=5).font = Font(bold=True)
    ws_profit.cell(row=row_num, column=6, value=estimate.total_profit_rate)
    ws_profit.cell(row=row_num, column=6).number_format = '0.0%'
    ws_profit.cell(row=row_num, column=6).font = Font(bold=True)

    # バイト出力
    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return output.getvalue()


def create_andpad_excel(budget: ANDPADBudget) -> bytes:
    """ANDPAD用Excel工務予算を生成"""
    wb = Workbook()
    ws = wb.active
    ws.title = "工務予算（材工分離）"

    header_fill = PatternFill(start_color='2d5a87', end_color='2d5a87', fill_type='solid')
    header_font = Font(name='游ゴシック', size=11, bold=True, color='FFFFFF')
    thin_border = Border(
        left=Side(style='thin'), right=Side(style='thin'),
        top=Side(style='thin'), bottom=Side(style='thin'),
    )

    headers = ['工事種別', '細目工種（発注先）', '名称', '摘要',
               '数量', '単位', '材料費', '施工費', '発注金額']
    col_widths = [18, 25, 30, 25, 10, 6, 14, 14, 14]

    for col_idx, (header, width) in enumerate(zip(headers, col_widths), 1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.border = thin_border
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    row_num = 2
    for item in budget.items:
        for alloc in item.allocations:
            # 分けた行（明細を分ける）はその行の名称・摘要。分けていない行は明細の名称・摘要＋配分の補足
            summary = alloc_display_summary(item, alloc)
            ws.cell(row=row_num, column=1, value=item.work_category)
            ws.cell(row=row_num, column=2, value=alloc.vendor)
            ws.cell(row=row_num, column=3, value=alloc_display_name(item, alloc))
            ws.cell(row=row_num, column=4, value=summary)
            ws.cell(row=row_num, column=5, value=item.quantity)
            ws.cell(row=row_num, column=5).number_format = '#,##0.00'
            ws.cell(row=row_num, column=6, value=item.unit)
            ws.cell(row=row_num, column=7, value=alloc.amount if alloc.kind == '材' else 0)
            ws.cell(row=row_num, column=7).number_format = '#,##0'
            ws.cell(row=row_num, column=8, value=alloc.amount if alloc.kind == '工' else 0)
            ws.cell(row=row_num, column=8).number_format = '#,##0'
            ws.cell(row=row_num, column=9, value=alloc.amount)
            ws.cell(row=row_num, column=9).number_format = '#,##0'
            for col in range(1, 10):
                ws.cell(row=row_num, column=col).border = thin_border
            row_num += 1

    # 合計
    row_num += 1
    ws.cell(row=row_num, column=2, value='合計').font = Font(bold=True)
    ws.cell(row=row_num, column=7, value=budget.total_material)
    ws.cell(row=row_num, column=7).number_format = '#,##0'
    ws.cell(row=row_num, column=7).font = Font(bold=True)
    ws.cell(row=row_num, column=8, value=budget.total_labor)
    ws.cell(row=row_num, column=8).number_format = '#,##0'
    ws.cell(row=row_num, column=8).font = Font(bold=True)
    ws.cell(row=row_num, column=9, value=budget.grand_total)
    ws.cell(row=row_num, column=9).number_format = '#,##0'
    ws.cell(row=row_num, column=9).font = Font(bold=True)

    # 発注先別集計シート
    ws2 = wb.create_sheet("発注先別集計")
    headers2 = ['発注先', '材料費', '施工費', '合計']
    for col_idx, header in enumerate(headers2, 1):
        cell = ws2.cell(row=1, column=col_idx, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.border = thin_border

    ws2.column_dimensions['A'].width = 30
    ws2.column_dimensions['B'].width = 14
    ws2.column_dimensions['C'].width = 14
    ws2.column_dimensions['D'].width = 14

    by_vendor = budget.by_vendor()
    row_num = 2
    for vendor, data in by_vendor.items():
        ws2.cell(row=row_num, column=1, value=vendor)
        ws2.cell(row=row_num, column=2, value=data['material'])
        ws2.cell(row=row_num, column=2).number_format = '#,##0'
        ws2.cell(row=row_num, column=3, value=data['labor'])
        ws2.cell(row=row_num, column=3).number_format = '#,##0'
        ws2.cell(row=row_num, column=4, value=data['total'])
        ws2.cell(row=row_num, column=4).number_format = '#,##0'
        for col in range(1, 5):
            ws2.cell(row=row_num, column=col).border = thin_border
        row_num += 1

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return output.getvalue()


def create_summary_csv(estimate: Estimate) -> bytes:
    """工事別内訳CSVを生成"""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['No', '工事種別', '見積金額', '発注金額', '粗利額', '粗利率'])
    for cat in estimate.categories:
        pr = f"{cat.profit_rate * 100:.1f}%" if cat.estimate_total > 0 else "-"
        writer.writerow([cat.no, cat.name, cat.estimate_total, cat.order_total, cat.profit, pr])
    writer.writerow(['', '税抜合計', estimate.total_estimate_excl_tax, estimate.total_order_excl_tax,
                     estimate.total_profit, f"{estimate.total_profit_rate * 100:.1f}%"])
    writer.writerow(['', '消費税(10%)', estimate.tax, '', '', ''])
    writer.writerow(['', '税込合計', estimate.total_estimate_incl_tax, '', '', ''])
    return output.getvalue().encode('utf-8-sig')


def create_detail_csv(estimate: Estimate) -> bytes:
    """見積明細CSVを生成"""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['工事種別', 'カテゴリ', '名称', '摘要', '数量', '単位',
                     '見積単価', '見積金額', '発注単価', '発注金額'])
    for cat in estimate.categories:
        for item in cat.items:
            writer.writerow([
                f"{cat.no}. {cat.name}", item.category or '-', item.name, item.summary,
                f"{item.quantity:.2f}", item.unit,
                item.estimate_price, item.estimate_amount,
                item.order_price, item.order_amount,
            ])
    return output.getvalue().encode('utf-8-sig')


def create_vendor_csv(budget: ANDPADBudget) -> bytes:
    """発注先別集計CSVを生成（明細付き・予実管理表の並び順）"""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['発注先（細目工種）', '材料費', '施工費', '合計', '明細数'])
    by_vendor = budget.by_vendor()
    for vendor, data in by_vendor.items():
        writer.writerow([vendor, data['material'], data['labor'], data['total'],
                         len(data['details'])])
    writer.writerow(['合計', budget.total_material, budget.total_labor,
                     budget.grand_total, ''])
    # 発注先別の明細（ANDPAD発注時のコピー＆ペースト用）
    writer.writerow([])
    writer.writerow(['【発注先別明細】'])
    for vendor, data in by_vendor.items():
        writer.writerow([])
        writer.writerow([vendor, '', '', f"合計 {data['total']}", ''])
        writer.writerow(['工事種別', '名称', '摘要', '数量', '単位', '材料費', '施工費', '金額'])
        for item, alloc in data['details']:
            summary = alloc_display_summary(item, alloc)
            writer.writerow([
                item.work_category, alloc_display_name(item, alloc), summary,
                f"{item.quantity:.2f}", item.unit,
                alloc.amount if alloc.kind == '材' else 0,
                alloc.amount if alloc.kind == '工' else 0,
                alloc.amount,
            ])
    return output.getvalue().encode('utf-8-sig')


def create_andpad_csv(budget: ANDPADBudget) -> bytes:
    """ANDPADインポート用CSVを生成（材工分離後の配分単位で1行）"""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['工事種別', '細目工種（発注先）', '名称', '摘要',
                     '数量', '単位', '材料費', '施工費', '発注金額'])
    for item in budget.items:
        for alloc in item.allocations:
            writer.writerow([
                item.work_category,
                alloc.vendor,
                alloc_display_name(item, alloc),
                alloc_display_summary(item, alloc),
                f"{item.quantity:.2f}",
                item.unit,
                alloc.amount if alloc.kind == '材' else 0,
                alloc.amount if alloc.kind == '工' else 0,
                alloc.amount,
            ])
    return output.getvalue().encode('utf-8-sig')


def apply_modifications(estimate: Estimate, mods: dict) -> Estimate:
    """修正データを見積に適用"""
    overrides = mods.get('overrides', {})
    deleted = mods.get('deleted', set())
    new_items = mods.get('new_items', [])

    for cat in estimate.categories:
        if cat.no == 22:
            continue
        items_to_keep = []
        for i, item in enumerate(cat.items):
            key = f"{cat.no}_{i}"
            if key in deleted:
                continue
            if key in overrides:
                ov = overrides[key]
                item.quantity = ov['quantity']
                item.estimate_price = ov['estimate_price']
                item.order_price = ov['order_price']
                if 'name' in ov:
                    item.name = ov['name']
                if 'summary' in ov:
                    item.summary = ov['summary']
                item.estimate_amount = int(item.quantity * item.estimate_price)
                item.order_amount = int(item.quantity * item.order_price)
            items_to_keep.append(item)
        cat.items = items_to_keep

        for new in new_items:
            if new['cat_no'] == cat.no:
                # 単価マスタから追加した行は、アプリの明細コード（あれば）でANDPADの材工分離を効かせる
                ni = EstimateItem(
                    parent_no=cat.no, child_no=int(new.get('andpad_code') or 0),
                    andpad_mapping=new.get('andpad_mapping'),
                    name=new['name'], summary=new.get('summary', ''),
                    quantity=new['quantity'], unit=new['unit'],
                    estimate_price=new['estimate_price'],
                    order_price=new['order_price'],
                    estimate_amount=int(new['quantity'] * new['estimate_price']),
                    order_amount=int(new['quantity'] * new['order_price']),
                )
                cat.items.append(ni)

    # 管理費再計算
    for cat in estimate.categories:
        if cat.no == 22:
            mgmt_est = estimate.management_fee_estimate
            mgmt_ord = estimate.management_fee_order
            cat.items = [EstimateItem(
                parent_no=22, child_no=1,
                name="管理費", summary="小計×3%/2%", unit="式",
                quantity=1,
                estimate_price=mgmt_est, order_price=mgmt_ord,
                estimate_amount=mgmt_est, order_amount=mgmt_ord,
            )]

    return estimate


_NOTICE_BOX = None   # main() 冒頭に常設する通知枠（rerun を跨ぐメッセージ・クラウド警告の表示先）


def _notice_target():
    """通知の出し先。タブより前の要素数がメッセージの有無で変わると、Streamlit はタブ部品を作り直して
    先頭の「案件一覧」に戻してしまう（2026-11-19 ご指摘「チェックを入れると一覧に戻される」）。
    常設の枠に出してタブの位置を固定する。枠がまだ無いとき（main の前）は従来どおりその場に出す。"""
    return _NOTICE_BOX if _NOTICE_BOX is not None else st


def _flash(message: str, kind: str = "success"):
    """st.rerun()を跨いで表示するメッセージを積む（main冒頭の通知枠で表示・消費）"""
    st.session_state.setdefault('_flash_msgs', []).append((kind, message))


_WIDGET_KEEP = '_widget_keep'


def keep_widget_state(key: str, options=None):
    """st.rerun() で消えた入力状態（後ろのタブのパネルの開閉・選択）を戻す。部品を作る前に呼ぶ。

    実行の途中で st.rerun() すると、その実行でまだ描いていない部品の状態は捨てられる（Streamlit 1.54）。
    控えておいた値が今の選択肢に無いときは戻さない。value= / index= を渡す部品には使わない（警告が出る）。
    """
    keep = st.session_state.get(_WIDGET_KEEP) or {}
    if key not in st.session_state and key in keep and (options is None or keep[key] in options):
        st.session_state[key] = keep[key]


def remember_widget_state(key: str):
    """keep_widget_state 用に今の値を控える（部品を作った後に呼ぶ）"""
    if key in st.session_state:
        st.session_state.setdefault(_WIDGET_KEEP, {})[key] = st.session_state[key]


def dedup_labels(keys, label_fn) -> dict:
    """表示名が同じ選択肢に「（同じ表示の2つ目）」などを付けて区別する。
    Streamlit の selectbox は表示名で選択を持つので、同じ表示名だと最後の1つしか選べない（2026-11-28 反証）"""
    labels, seen = {}, {}
    for k in keys:
        base = label_fn(k)
        seen[base] = seen.get(base, 0) + 1
        labels[k] = base if seen[base] == 1 else f"{base}　（同じ表示の{seen[base]}つ目）"
    return labels


def _render_flash():
    """フラッシュメッセージを通知枠に表示して消去する"""
    tgt = _notice_target()
    for kind, message in st.session_state.pop('_flash_msgs', []):
        getattr(tgt, kind, tgt.info)(message)


def _parse_amount_jp(text) -> float | None:
    """『150万』『1,500,000円』『2台』等の文字列から数値を取り出す。

    『W2700』『H850』『2700mm』のような寸法表記は数量・金額とみなさない
    （2026-08-07 MTG: カップボード W2700 を数量2700と誤認識した件）。
    """
    return parse_amount_jp(text)


def _find_estimate_item(estimate: Estimate, category_name: str, item_name: str):
    """カテゴリ名・明細名（部分一致）から明細を探し (cat, index, item) を返す。

    キーはベース見積のインデックスに対応させる必要があるため、
    呼び出し側は estimate_base を渡すこと。
    """
    # 商品呼称のゆれ（打合せ用語 ⇔ 見積明細名）を共通トークンに寄せる
    aliases = [
        ('ヒートポンプ式給湯器', '給湯器'), ('エコキュート', '給湯器'),
        ('システムバス', 'ub'), ('ユニットバス', 'ub'),
        ('キッチンセット', 'キッチン'),
    ]

    def _norm(s):
        # 半角カナ・全角英数の表記ゆれをNFKCで吸収する
        t = unicodedata.normalize('NFKC', (s or '')).replace(' ', '').replace('　', '').lower()
        for src, dst in aliases:
            t = t.replace(src.lower(), dst)
        return t
    cname, iname = _norm(category_name), _norm(item_name)
    if not iname:
        return None
    candidates = []
    for cat in estimate.categories:
        cat_match = bool(cname) and (cname in _norm(cat.name) or _norm(cat.name) in cname)
        for i, item in enumerate(cat.items):
            n = _norm(item.name)
            if not n:
                continue
            if iname in n or n in iname:
                candidates.append((2 if cat_match else 1, cat, i, item))
    if candidates:
        candidates.sort(key=lambda t: -t[0])
        _, cat, i, item = candidates[0]
        return cat, i, item
    # 部分一致で見つからない場合は類似度でフォールバック
    best = None
    for cat in estimate.categories:
        cat_match = bool(cname) and (cname in _norm(cat.name) or _norm(cat.name) in cname)
        for i, item in enumerate(cat.items):
            n = _norm(item.name)
            if not n:
                continue
            ratio = difflib.SequenceMatcher(None, iname, n).ratio()
            if ratio >= 0.55:
                score = ratio + (0.2 if cat_match else 0.0)
                if best is None or score > best[0]:
                    best = (score, cat, i, item)
    if best:
        return best[1], best[2], best[3]
    return None


def _distinct_summary(summary: str, name: str) -> str:
    """摘要が名称と同じ内容なら空にする（同文言の二重表示を防ぐ）"""
    s = (summary or '').strip()
    if not s or _normalize_key(s) == _normalize_key(name or ''):
        return ""
    return s[:40]


def _normalize_key(text: str) -> str:
    """名称比較用の正規化（空白・記号を除去して小文字化）"""
    s = unicodedata.normalize('NFKC', str(text or '')).lower()
    return re.sub(r'[^0-9a-z぀-ヿ㐀-鿿豈-﫿]', '', s)


def _apply_ai_proposal(estimate_base: Estimate, mods: dict, p: dict) -> str | None:
    """AI変更案を見積修正データ(mods)に変換して適用する。

    適用できた場合は変更履歴用の説明文を、対象を特定できなかった場合は
    None を返す。金額は編集画面で確定した p['amount'] を最優先で使う。
    """
    ctype = p.get('change_type', '')

    def _amount_of(proposal: dict) -> float | None:
        """変更後の数値。編集画面の金額列 → 変更後の文の順で拾う。

        仕様変更・追加では『円・万・¥』の付いた数字だけを金額とみなし、サイズや型番の数字
        （例: サザナ 1616サイズ）を単価にしない（2026-11-12 監査）。見つからなければ None。
        """
        # 見つからないときだけ None（「数量を0に」の 0 は値として使う）
        return proposal_value(proposal.get('change_type', ''), proposal.get('proposed'), proposal.get('amount'))

    if ctype == 'add':
        amount = _amount_of(p)
        cat_no = 21  # 特定できなければ雑工事に追加
        for cat in estimate_base.categories:
            if p.get('category') and p['category'].replace('工事', '') in cat.name:
                cat_no = cat.no
                break
        name = p.get('item_name', '追加項目')
        mods.setdefault('new_items', []).append({
            'cat_no': cat_no,
            'name': name,
            'summary': _distinct_summary(p.get('reason', ''), name),
            'quantity': 1.0, 'unit': '式',
            'estimate_price': int(amount or 0),
            # 原価も粗利33%（原価率67%）で入れる。0円だと粗利100%・工務予算0円になる（2026-11-12 監査）
            'order_price': linked_order_price(0, 0, int(amount or 0)),
        })
        return f"行追加: {name}（{int(amount or 0):,}円）"

    found = _find_estimate_item(estimate_base, p.get('category', ''), p.get('item_name', ''))
    if not found:
        return None
    cat, idx, item = found
    key = f"{cat.no}_{idx}"
    if ctype == 'remove':
        mods.setdefault('deleted', set()).add(key)
        return f"削除: {item.name}"
    ov = dict(mods.get('overrides', {}).get(key, {}))
    ov.setdefault('quantity', item.quantity)
    ov.setdefault('estimate_price', item.estimate_price)
    ov.setdefault('order_price', item.order_price)
    if ctype == 'quantity':
        val = _amount_of(p)
        if val is None:
            return None
        desc = f"{item.name}: 数量 {ov['quantity']:g} → {val:g}"
        ov['quantity'] = val
    elif ctype == 'price':
        val = _amount_of(p)
        delta_note = ''
        if val is None:
            # 『差額 +85,000円』『△50,000円』『2万円アップ』は今の単価に足し引きする（2026-11-12 反証）
            d = proposal_delta('price', p.get('proposed'))
            if d is None:
                return None
            val = max(0, int(ov['estimate_price']) + int(d))
            delta_note = f"（差額 {int(d):+,}円）"
        # 販価を変えたら原価（発注単価）も同じ粗利率で連動させる（2026-08-07 MTG）
        new_ord = linked_order_price(ov['estimate_price'], ov.get('order_price'), int(val))
        desc = (f"{item.name}: 見積単価 {ov['estimate_price']:,}円 → {int(val):,}円{delta_note}"
                f"（原価 {int(ov.get('order_price') or 0):,}円 → {new_ord:,}円）")
        ov['estimate_price'] = int(val)
        ov['order_price'] = new_ord
    else:  # spec: 仕様変更は名称・摘要に反映
        proposed = p.get('proposed') or item.name
        desc = f"{item.name}: 仕様変更 → {proposed}"
        ov['name'] = proposed
        # 名称と同じ文言を摘要へ重複させない。金額の指定があれば単価も更新する
        ov['summary'] = _distinct_summary(p.get('reason', ''), proposed)
        val = _amount_of(p)
        if val is None:
            d = proposal_delta('spec', p.get('proposed'))
            if d is not None:
                val = max(0, int(ov['estimate_price']) + int(d))
        if val is not None and int(val) != int(ov['estimate_price']):
            new_ord = linked_order_price(ov['estimate_price'], ov.get('order_price'), int(val))
            desc += (f"（単価 {int(ov['estimate_price']):,}円 → {int(val):,}円 / "
                     f"原価 {int(ov.get('order_price') or 0):,}円 → {new_ord:,}円）")
            ov['estimate_price'] = int(val)
            ov['order_price'] = new_ord
    mods.setdefault('overrides', {})[key] = ov
    return desc


def _int_or_zero(v) -> int:
    """表の数字 → 整数（空・数字でない・NaN は0）"""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0
    return 0 if (math.isnan(f) or math.isinf(f)) else int(round(f))


def andpad_key_estimate_ref(estimate_base: Estimate, mods: dict, stable_key: str):
    """ANDPAD明細の安定キー（工事番号_明細コード_出現順）→ 見積の明細。

    戻り値は ('override', 'cat_idx', 元の明細) ／ ('new', new_items の番号, 追加行dict) ／ None。
    convert_to_andpad と同じく、削除した明細を除いた並び（元の明細 → 追加行）で出現順を数える。
    """
    try:
        cat_s, child_s, occ_s = str(stable_key).split('_')
        cat_no, child_no, occ = int(cat_s), int(child_s), int(occ_s)
    except (ValueError, TypeError):
        return None
    if cat_no == 22:
        return None     # 管理費は見積の合計から毎回計算し直す（修正しても反映されない）
    deleted = mods.get('deleted', set()) or set()
    count = 0
    for cat in estimate_base.categories:
        if cat.no != cat_no:
            continue
        for i, it in enumerate(cat.items):
            if f"{cat.no}_{i}" in deleted or it.child_no != child_no:
                continue
            if count == occ:
                return ('override', f"{cat.no}_{i}", it)
            count += 1
    for j, new in enumerate(mods.get('new_items', []) or []):
        if new.get('cat_no') == cat_no and int(new.get('andpad_code') or 0) == child_no:
            if count == occ:
                return ('new', j, new)
            count += 1
    return None


def set_estimate_order_total(estimate_base: Estimate, mods: dict, stable_key: str, new_total: int) -> tuple[int, str] | None:
    """見積の明細の原価（発注金額）を new_total に合わせ、見積単価は今の粗利率のまま連動させる。

    ANDPAD「明細を分ける」で合計を変えたとき用（2026-11-28）。戻り値は (直した後の発注金額, 変更内容) か None。
    見積の修正としてふつうに残る（「分ける前に戻す」では戻さない。分け方は ANDPAD の並び順のキーで保存しており、
    明細の削除・名称変更でキーがずれると、見積を戻す記録が別の明細に付いてしまうため。2026-11-28 反証3回目）。
    """
    ref = andpad_key_estimate_ref(estimate_base, mods, stable_key)
    if ref is None:
        return None
    kind, key, src = ref
    if kind == 'override':
        ov = dict(mods.get('overrides', {}).get(key) or {})
        qty = float(ov.get('quantity', src.quantity) or 0)
        old_est = ov.get('estimate_price', src.estimate_price)
        old_ord = ov.get('order_price', src.order_price)
        name = ov.get('name', src.name)
    else:
        qty = float(src.get('quantity') or 0)
        old_est, old_ord, name = src.get('estimate_price'), src.get('order_price'), src.get('name', '')
    if qty <= 0:
        return None
    new_ord = int(round(int(new_total) / qty))
    new_est = linked_estimate_price(old_est, old_ord, new_ord)
    if kind == 'override':
        ov.setdefault('quantity', src.quantity)
        ov['order_price'] = new_ord
        ov['estimate_price'] = new_est
        mods.setdefault('overrides', {})[key] = ov
    else:
        src['order_price'] = new_ord
        src['estimate_price'] = new_est
    desc = (f"{name}: 原価 {int(old_ord or 0):,}円 → {new_ord:,}円"
            f"（見積単価 {int(old_est or 0):,}円 → {new_est:,}円）")
    return int(qty * new_ord), desc


def mods_log_snapshot(mods: dict) -> str:
    """変更履歴（手動修正）の差分記録に使う mods のスナップショット"""
    return json.dumps(_convert_sets({
        'overrides': mods.get('overrides', {}),
        'deleted': mods.get('deleted', set()),
        'new_items': mods.get('new_items', []),
    }), ensure_ascii=False, sort_keys=True)


def _cb_fix_zero_cost_rows(pid: str):
    """「原価を粗利33%で入れる」: 原価0円の追加行に原価率67%の原価を入れる（on_click で次の実行の最初に動く）"""
    mods = st.session_state.get(f"proj_{pid}_mods")
    rows = zero_cost_added_rows(mods)
    if not rows:
        _flash("原価が0円の追加行はありません。", "info")
        return
    details = []
    for ni in rows:
        ni['order_price'] = linked_order_price(0, 0, int(ni.get('estimate_price') or 0))
        details.append(f"{ni.get('name') or ''}（原価 0円 → {int(ni['order_price']):,}円）")
    # 「手動修正」として二重に記録しないよう、変更履歴の差分の控えを先に進めてから記録する
    st.session_state[f'_mods_logged_{pid}'] = mods_log_snapshot(mods)
    append_project_changelog(pid, '見積修正', f"原価0円の追加行{len(rows)}件に原価を入れました（粗利33%・原価率67%）",
                             " / ".join(details))
    _flash(f"原価0円の追加行{len(rows)}件に原価を入れました（粗利33%・原価率67%）。")


def _estimate_summary_json(estimate: Estimate) -> str:
    """AI解析用に現在の見積内容をJSON文字列化する"""
    data = []
    for cat in estimate.categories:
        items = [{'名称': it.name, '摘要': it.summary, '数量': it.quantity,
                  '単位': it.unit, '見積単価': it.estimate_price}
                 for it in cat.items if it.name]
        data.append({'工事種別': f"{cat.no:02d} {cat.name}", '明細': items})
    return json.dumps(data, ensure_ascii=False)


def apply_profit_rate_adjustment(estimate: Estimate, target_rate: float) -> Estimate:
    """目標粗利率に合わせて見積単価を比例調整する。
    元の見積金額の比率を維持しつつ、全体の粗利率が目標値になるよう
    一律の倍率をかける。
    倍率 m = total_order / (total_estimate_current * (1 - target_rate))
    """
    if target_rate <= 0 or target_rate >= 1:
        return estimate

    # 管理費（cat22）を除いた現在の見積・発注合計
    current_est = sum(c.estimate_total for c in estimate.categories if c.no != 22)
    current_ord = sum(c.order_total for c in estimate.categories if c.no != 22)

    if current_est <= 0 or current_ord <= 0:
        return estimate

    has_mgmt = any(c.no == 22 for c in estimate.categories)
    originals = [(item, item.estimate_price)
                 for cat in estimate.categories if cat.no != 22 for item in cat.items]

    def _recalc_mgmt():
        for cat in estimate.categories:
            if cat.no == 22:
                mgmt_est = estimate.management_fee_estimate
                mgmt_ord = estimate.management_fee_order
                cat.items = [EstimateItem(
                    parent_no=22, child_no=1,
                    name="管理費", summary="小計×3%/2%", unit="式",
                    quantity=1,
                    estimate_price=mgmt_est, order_price=mgmt_ord,
                    estimate_amount=mgmt_est, order_amount=mgmt_ord,
                )]

    def _scale(m: float):
        for item, price in originals:
            item.estimate_price = int(price * m)
            item.estimate_amount = int(item.quantity * item.estimate_price)
        _recalc_mgmt()

    # 管理費（見積=小計×3%・発注=小計×2%）を含めた全体で目標になる倍率を求める。
    # 以前は管理費を外して倍率を出していたため、33%を適用しても33.6%になっていた（2026-11-28 定例）。
    # 倍率で変わるのは見積側だけ（発注=原価は変えない）なので、発注の合計は管理費込みで先に決まる。
    _recalc_mgmt()
    total_ord = estimate.total_order_excl_tax
    sub_est = sum(c.estimate_total for c in estimate.categories if c.no <= 21)
    need_est = total_ord / (1 - target_rate)
    multiplier = need_est / (current_est + (0.03 * sub_est if has_mgmt else 0))
    _scale(multiplier)
    # 単価の円未満切り捨て分を詰める（数回で表示の小数1桁まで一致する）
    for _ in range(4):
        actual = estimate.total_estimate_excl_tax
        if actual <= 0 or abs(estimate.total_profit_rate - target_rate) < 0.0002:
            break
        multiplier *= need_est / actual
        _scale(multiplier)

    return estimate


def create_client_excel(estimate: Estimate) -> bytes:
    """お客様提出用Excel見積書（発注金額・粗利情報なし）"""
    wb = Workbook()

    # スタイル定義
    title_font = Font(name='游ゴシック', size=18, bold=True)
    header_font = Font(name='游ゴシック', size=12, bold=True)
    normal_font = Font(name='游ゴシック', size=11)
    amount_font = Font(name='游ゴシック', size=16, bold=True, color='1a365d')
    thin_border = Border(
        left=Side(style='thin'), right=Side(style='thin'),
        top=Side(style='thin'), bottom=Side(style='thin'),
    )
    header_fill = PatternFill(start_color='1a365d', end_color='1a365d', fill_type='solid')
    header_font_white = Font(name='游ゴシック', size=11, bold=True, color='FFFFFF')

    # ===== 表紙シート =====
    ws_cover = wb.active
    ws_cover.title = "表紙"
    ws_cover.column_dimensions['A'].width = 5
    ws_cover.column_dimensions['B'].width = 20
    ws_cover.column_dimensions['C'].width = 30
    ws_cover.column_dimensions['D'].width = 20

    ws_cover.merge_cells('B2:D2')
    ws_cover['B2'] = '概 算 見 積 書'
    ws_cover['B2'].font = title_font
    ws_cover['B2'].alignment = Alignment(horizontal='center')

    ws_cover['B4'] = '見積番号'
    ws_cover['C4'] = estimate.estimate_no or ''
    ws_cover['B5'] = '提出日'
    ws_cover['C5'] = now_jst().strftime('%Y年%m月%d日')
    ws_cover['B7'] = '施主名'
    ws_cover['C7'] = f'{estimate.owner_name} 様' if estimate.owner_name else ''
    ws_cover['B8'] = '工事名'
    ws_cover['C8'] = estimate.property_name
    ws_cover['B9'] = '工事場所'
    ws_cover['C9'] = estimate.location or ''

    ws_cover.merge_cells('B11:D11')
    ws_cover['B11'] = '見積金額（税込）'
    ws_cover['B11'].font = header_font
    ws_cover.merge_cells('B12:D12')
    ws_cover['B12'] = f'¥{estimate.total_estimate_incl_tax:,}'
    ws_cover['B12'].font = amount_font

    ws_cover['B14'] = '税抜金額'
    ws_cover['C14'] = estimate.total_estimate_excl_tax
    ws_cover['C14'].number_format = '#,##0'
    ws_cover['B15'] = '消費税(10%)'
    ws_cover['C15'] = estimate.tax
    ws_cover['C15'].number_format = '#,##0'
    ws_cover['B17'] = '延床面積'
    ws_cover['C17'] = f'{estimate.total_floor_area_m2:.2f}㎡ ({estimate.total_floor_area_tsubo:.2f}坪)'

    for row in range(4, 18):
        ws_cover[f'B{row}'].font = normal_font
        ws_cover[f'C{row}'].font = normal_font

    # ===== 明細シート（見積側のみ） =====
    ws_detail = wb.create_sheet("明細書")
    col_widths = {'A': 5, 'B': 6, 'C': 30, 'D': 25, 'E': 10, 'F': 6, 'G': 12, 'H': 15}
    for col, width in col_widths.items():
        ws_detail.column_dimensions[col].width = width

    headers = ['No', '項番', '名称', '摘要', '数量', '単位', '単価', '金額']
    for col_idx, header in enumerate(headers, 1):
        cell = ws_detail.cell(row=1, column=col_idx, value=header)
        cell.font = header_font_white
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center', vertical='center')
        cell.border = thin_border

    row_num = 2
    seq = 1
    for category in estimate.categories:
        cat_fill = PatternFill(start_color='e2e8f0', end_color='e2e8f0', fill_type='solid')
        ws_detail.cell(row=row_num, column=1, value=category.no).font = Font(bold=True)
        ws_detail.merge_cells(start_row=row_num, start_column=2, end_row=row_num, end_column=3)
        ws_detail.cell(row=row_num, column=2, value=category.name).font = Font(bold=True)
        ws_detail.cell(row=row_num, column=8, value=category.estimate_total)
        ws_detail.cell(row=row_num, column=8).number_format = '#,##0'
        ws_detail.cell(row=row_num, column=8).font = Font(bold=True)
        for col in range(1, 9):
            ws_detail.cell(row=row_num, column=col).fill = cat_fill
            ws_detail.cell(row=row_num, column=col).border = thin_border
        row_num += 1

        for item in category.items:
            ws_detail.cell(row=row_num, column=2, value=seq)
            ws_detail.cell(row=row_num, column=3, value=item.name)
            ws_detail.cell(row=row_num, column=4, value=item.summary)
            ws_detail.cell(row=row_num, column=5, value=item.quantity)
            ws_detail.cell(row=row_num, column=5).number_format = '#,##0.00'
            ws_detail.cell(row=row_num, column=6, value=item.unit)
            ws_detail.cell(row=row_num, column=7, value=item.estimate_price)
            ws_detail.cell(row=row_num, column=7).number_format = '#,##0'
            ws_detail.cell(row=row_num, column=8, value=item.estimate_amount)
            ws_detail.cell(row=row_num, column=8).number_format = '#,##0'
            for col in range(1, 9):
                ws_detail.cell(row=row_num, column=col).border = thin_border
                ws_detail.cell(row=row_num, column=col).font = normal_font
            row_num += 1
            seq += 1

    # 合計行
    row_num += 1
    ws_detail.merge_cells(start_row=row_num, start_column=2, end_row=row_num, end_column=6)
    ws_detail.cell(row=row_num, column=2, value='税抜合計').font = Font(bold=True, size=12)
    ws_detail.cell(row=row_num, column=8, value=estimate.total_estimate_excl_tax)
    ws_detail.cell(row=row_num, column=8).number_format = '#,##0'
    ws_detail.cell(row=row_num, column=8).font = Font(bold=True, size=12)

    row_num += 1
    ws_detail.cell(row=row_num, column=2, value='消費税(10%)').font = Font(bold=True)
    ws_detail.cell(row=row_num, column=8, value=estimate.tax)
    ws_detail.cell(row=row_num, column=8).number_format = '#,##0'

    row_num += 1
    ws_detail.cell(row=row_num, column=2, value='税込合計').font = Font(bold=True, size=14, color='1a365d')
    ws_detail.cell(row=row_num, column=8, value=estimate.total_estimate_incl_tax)
    ws_detail.cell(row=row_num, column=8).number_format = '#,##0'
    ws_detail.cell(row=row_num, column=8).font = Font(bold=True, size=14, color='1a365d')

    # ===== 工事別集計シート =====
    ws_summary = wb.create_sheet("工事別集計")
    sum_headers = ['No', '工事種別', '金額']
    for col_idx, header in enumerate(sum_headers, 1):
        cell = ws_summary.cell(row=1, column=col_idx, value=header)
        cell.font = header_font_white
        cell.fill = header_fill
        cell.border = thin_border
    ws_summary.column_dimensions['A'].width = 5
    ws_summary.column_dimensions['B'].width = 25
    ws_summary.column_dimensions['C'].width = 15

    row_num = 2
    for cat in estimate.categories:
        ws_summary.cell(row=row_num, column=1, value=cat.no)
        ws_summary.cell(row=row_num, column=2, value=cat.name)
        ws_summary.cell(row=row_num, column=3, value=cat.estimate_total)
        ws_summary.cell(row=row_num, column=3).number_format = '#,##0'
        for col in range(1, 4):
            ws_summary.cell(row=row_num, column=col).border = thin_border
        row_num += 1

    ws_summary.cell(row=row_num, column=2, value='合計').font = Font(bold=True)
    ws_summary.cell(row=row_num, column=3, value=estimate.total_estimate_excl_tax)
    ws_summary.cell(row=row_num, column=3).number_format = '#,##0'
    ws_summary.cell(row=row_num, column=3).font = Font(bold=True)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return output.getvalue()


# 表示・記録用のタイムスタンプは日本時間で統一する。
# Streamlit Community Cloud のサーバー時刻はUTCのため、datetime.now() のままでは
# 履歴やフィードバックの日時が9時間ずれる（顧客からの指摘による修正）。
JST = timezone(timedelta(hours=9))


def now_jst() -> datetime:
    """現在時刻（日本時間）"""
    return datetime.now(JST)


PROJECTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "projects")

# 概算安全率の既定値（%）。実績8物件の検証で全物件が実績以上になる最小値。
# 概算は実績より安く出る傾向（安全率0%で平均-2.2%・8物件すべてマイナス）があり、
# 受注後に足が出るより、概算段階で少し高めに出したいという運用方針による。
DEFAULT_SAFETY_RATE_PCT = 5.0
os.makedirs(PROJECTS_DIR, exist_ok=True)


def _warn_cloud_error(exc: Exception):
    """クラウド接続エラー時: 以降このセッションはローカルのみで動作させ、バナーで通知する。

    サーキットブレーカー: 一度エラーを検知したら _cloud_ok() が False になり、
    以降のクラウド読み書きを全てスキップする（タイムアウトの連鎖でUIが
    ブロックするのを防ぎ、古いローカルindexでクラウドを上書きする事故も防ぐ）。
    バナーは main() 冒頭で毎rerun表示される。
    """
    st.session_state['_cloud_degraded'] = True
    st.session_state['_cloud_error_msg'] = str(exc)
    _notice_target().warning(
        f"クラウド保存に接続できませんでした。変更はアプリ再起動時に失われる可能性があります。({exc})")


def _cloud_ok() -> bool:
    """クラウド永続化が使用可能か（構成済み かつ このセッションで障害未検知）"""
    return cloud_store.enabled() and not st.session_state.get('_cloud_degraded')


def _load_project_list_local() -> dict:
    index_path = os.path.join(PROJECTS_DIR, "index.json")
    if os.path.exists(index_path):
        with open(index_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}


def _seed_cloud_from_local(local_index: dict):
    """クラウド初回起動時、リポジトリ同梱のローカルデータを初期投入する"""
    try:
        for pid in local_index:
            dpath = os.path.join(PROJECTS_DIR, f"{pid}_data.json")
            if os.path.exists(dpath):
                with open(dpath, 'r', encoding='utf-8') as f:
                    cloud_store.put(f"proj:{pid}:data", json.load(f))
            cpath = os.path.join(PROJECTS_DIR, f"{pid}.txt")
            if os.path.exists(cpath):
                with open(cpath, 'rb') as f:
                    cloud_store.put(f"proj:{pid}:cad",
                                    {"b64": base64.b64encode(f.read()).decode('ascii')})
            fpath = os.path.join(PROJECTS_DIR, f"{pid}_feedbacks.json")
            if os.path.exists(fpath):
                with open(fpath, 'r', encoding='utf-8') as f:
                    cloud_store.put(f"proj:{pid}:feedbacks", json.load(f))
        # indexは最後に書く（途中で失敗した場合は次回起動時に再シードされる）
        cloud_store.put("index", local_index)
    except cloud_store.CloudStoreError as exc:
        _warn_cloud_error(exc)


def load_project_list() -> dict:
    """保存済み案件一覧を読み込む（クラウド優先・ローカルフォールバック）"""
    local = _load_project_list_local()
    if _cloud_ok():
        try:
            cloud = cloud_store.get("index")
            if cloud is None:
                _seed_cloud_from_local(local)
                return local
            # jsonbはキー順を保持しないため、作成日時順（従来の登録順）に並べ直す
            return dict(sorted(cloud.items(), key=lambda kv: (kv[1] or {}).get('created', '')))
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)
    return local


def save_project_list(projects: dict):
    """案件一覧を保存（ローカル＋クラウド）"""
    index_path = os.path.join(PROJECTS_DIR, "index.json")
    with open(index_path, 'w', encoding='utf-8') as f:
        json.dump(projects, f, ensure_ascii=False, indent=2)
    if _cloud_ok():
        try:
            cloud_store.put("index", projects)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)


def _convert_sets(obj):
    """再帰的にsetをJSON互換形式に変換"""
    if isinstance(obj, set):
        return {'__set__': list(obj)}
    if isinstance(obj, dict):
        return {k: _convert_sets(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_convert_sets(item) for item in obj]
    return obj


def save_project_data(proj_id: str, data: dict):
    """案件の修正データ等を保存（ローカル＋クラウド）"""
    path = os.path.join(PROJECTS_DIR, f"{proj_id}_data.json")
    save_data = _convert_sets(data)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(save_data, f, ensure_ascii=False, indent=2)
    if _cloud_ok():
        # 毎rerunの自動保存で内容が変わっていない時はクラウド送信をスキップする
        digest = hashlib.sha1(
            json.dumps(save_data, ensure_ascii=False, sort_keys=True).encode('utf-8')
        ).hexdigest()
        cache_key = f'_cloud_saved_{proj_id}'
        if st.session_state.get(cache_key) == digest:
            return
        try:
            cloud_store.put(f"proj:{proj_id}:data", save_data)
            st.session_state[cache_key] = digest
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)


def save_pdf_state(proj_id: str, payload: dict) -> bool:
    """PDF見積（検証）の読み取り結果と概算を保存する（ローカル＋クラウド）。

    案件データ（毎回の自動保存）とは別の記録にし、その画面でPDFの状態を変えたときだけ書く。
    同じ案件を開いたままの別の画面の自動保存で、料金をかけた読み取りが消えないようにするため（2026-11-29 反証）。
    戻り値: クラウドに書けたら True（クラウドを使っていない環境も True）。書けなければ False（次の保存でもう一度書く）
    """
    path = os.path.join(PROJECTS_DIR, f"{proj_id}_pdf.json")
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False)
    if not cloud_store.enabled():
        return True
    if not _cloud_ok():
        return False
    try:
        cloud_store.put(f"proj:{proj_id}:pdf", payload)
        return True
    except cloud_store.CloudStoreError as exc:
        _warn_cloud_error(exc)
        return False


def _load_pdf_state_with_source(proj_id: str) -> tuple:
    """PDF見積（検証）の記録と、読んだ場所（'cloud' / 'local' / None）"""
    if _cloud_ok():
        try:
            val = cloud_store.get(f"proj:{proj_id}:pdf")
            if isinstance(val, dict):
                return val, 'cloud'
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)
    path = os.path.join(PROJECTS_DIR, f"{proj_id}_pdf.json")
    if os.path.exists(path):
        try:
            with open(path, 'r', encoding='utf-8') as f:
                val = json.load(f)
        except (OSError, ValueError):
            return None, None
        return (val, 'local') if isinstance(val, dict) else (None, None)
    return None, None


def load_pdf_state(proj_id: str) -> dict | None:
    """PDF見積（検証）の記録を読む（クラウド優先・ローカルフォールバック）。記録が無ければ None"""
    return _load_pdf_state_with_source(proj_id)[0]


def load_project_data(proj_id: str) -> dict:
    """案件の修正データ等を読み込む（クラウド優先・ローカルフォールバック）"""
    if _cloud_ok():
        try:
            val = cloud_store.get(f"proj:{proj_id}:data")
            if val is not None:
                return _restore_sets(val)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)
    path = os.path.join(PROJECTS_DIR, f"{proj_id}_data.json")
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return _restore_sets(data)
    return {}


def _restore_sets(obj):
    """再帰的に__set__マーカーをsetに復元"""
    if isinstance(obj, dict):
        if '__set__' in obj and len(obj) == 1:
            return set(obj['__set__'])
        return {k: _restore_sets(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_restore_sets(item) for item in obj]
    return obj


def save_cad_file(proj_id: str, file_bytes: bytes):
    """CADファイルを保存（ローカル＋クラウド）"""
    path = os.path.join(PROJECTS_DIR, f"{proj_id}.txt")
    with open(path, 'wb') as f:
        f.write(file_bytes)
    if _cloud_ok():
        try:
            cloud_store.put(f"proj:{proj_id}:cad",
                            {"b64": base64.b64encode(file_bytes).decode('ascii')})
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)


def save_actual_file(proj_id: str, file_bytes: bytes, file_name: str):
    """実績見積の元Excelを保存（ローカル＋クラウド）。突合ロジックを改善したときに再解析できるようにする"""
    path = os.path.join(PROJECTS_DIR, f"{proj_id}_actual.xlsx")
    with open(path, 'wb') as f:
        f.write(file_bytes)
    st.session_state.setdefault('_actual_file_cache', {})[proj_id] = (file_bytes, file_name)
    if _cloud_ok():
        try:
            cloud_store.put(f"proj:{proj_id}:actual_file",
                            {"b64": base64.b64encode(file_bytes).decode('ascii'), "name": file_name})
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)


def load_actual_file(proj_id: str):
    """保存済みの実績見積Excel (bytes, name) を返す。無ければ None"""
    cache = st.session_state.setdefault('_actual_file_cache', {})
    if proj_id in cache:
        return cache[proj_id]
    result = None
    if _cloud_ok():
        try:
            val = cloud_store.get(f"proj:{proj_id}:actual_file")
            if isinstance(val, dict) and val.get("b64"):
                result = (base64.b64decode(val["b64"]), val.get("name", "actual.xlsx"))
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)
    if result is None:
        path = os.path.join(PROJECTS_DIR, f"{proj_id}_actual.xlsx")
        if os.path.exists(path):
            with open(path, 'rb') as f:
                result = (f.read(), os.path.basename(path))
    cache[proj_id] = result
    return result


def dedupe_feedbacks(fbs: list) -> list:
    """同じ内容が二重に登録されたフィードバックを1件にまとめる。

    送信ログ(feedbacks.json)を起動時の移行処理が取り込んでいた不具合により、
    「アプリが記録したもの」と「送信モジュールが記録したもの」が同日に
    重複して残っている。日付＋カテゴリ＋本文が同じものは同一とみなし、
    対応状況(status)を持つ側（アプリが記録した方）を残す。
    """
    picked: dict[tuple, dict] = {}
    order: list[tuple] = []
    for fb in fbs or []:
        body = (fb.get('body') or fb.get('message') or '').strip()
        key = ((fb.get('timestamp') or '')[:10], fb.get('category', ''), body)
        if key not in picked:
            picked[key] = fb
            order.append(key)
        elif 'status' in fb and 'status' not in picked[key]:
            picked[key] = fb   # 対応状況を持つ側を優先して残す
    return [picked[k] for k in order]


def load_project_feedbacks(proj_id: str) -> list:
    """案件ごとのフィードバックを読み込む（クラウド優先・ローカルフォールバック）

    フィードバックタブは毎rerunで読み直すため、セッション内キャッシュで
    クラウドへのGET連発を抑える（保存・削除時にキャッシュを更新）。
    """
    cache = st.session_state.setdefault('_fb_cache', {})
    if proj_id in cache:
        return cache[proj_id]
    result = None
    if _cloud_ok():
        try:
            val = cloud_store.get(f"proj:{proj_id}:feedbacks")
            if val is not None:
                result = val
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)
    if result is None:
        path = os.path.join(PROJECTS_DIR, f"{proj_id}_feedbacks.json")
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as f:
                result = json.load(f)
        else:
            result = []
    result = dedupe_feedbacks(result)
    cache[proj_id] = result
    return result


def save_project_feedbacks(proj_id: str, fbs: list):
    """案件ごとのフィードバックを保存（ローカル＋クラウド）"""
    path = os.path.join(PROJECTS_DIR, f"{proj_id}_feedbacks.json")
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(fbs, f, ensure_ascii=False, indent=2)
    st.session_state.setdefault('_fb_cache', {})[proj_id] = fbs
    if _cloud_ok():
        try:
            cloud_store.put(f"proj:{proj_id}:feedbacks", fbs)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)


FEEDBACK_FILE_MAX_CLOUD_BYTES = 5 * 1024 * 1024  # クラウド保存する1ファイルの上限


def save_feedback_files(proj_id: str, feedback_id: str, uploads: list) -> list:
    """フィードバック添付をローカル＋クラウドへ保存し、メタ情報を返す。

    クラウド（Supabase）に置くことで、同じURLを開く全員が後から
    ダウンロードできる。上限を超えるファイルは保存せず、その旨を残す。
    """
    saved = []
    for idx, up in enumerate(uploads or []):
        data = up.get('data') or b''
        meta = {'name': up.get('name', ''), 'size': len(data), 'index': idx}
        if not data:
            meta['error'] = 'ファイルの中身を取得できませんでした'
            saved.append(meta)
            continue
        fname = f"{proj_id}_fb_{feedback_id[:8]}_{idx}_{up.get('name', 'file')}"
        try:
            with open(os.path.join(PROJECTS_DIR, fname), 'wb') as f:
                f.write(data)
            meta['local'] = fname
        except OSError as exc:
            meta['error'] = f'ローカル保存に失敗: {exc}'
        if len(data) > FEEDBACK_FILE_MAX_CLOUD_BYTES:
            meta['error'] = (f'{FEEDBACK_FILE_MAX_CLOUD_BYTES // (1024 * 1024)}MB超のため'
                             'クラウド保存は行いません（弊社へのメール添付は送信済み）')
        elif _cloud_ok():
            try:
                cloud_store.put(
                    f"proj:{proj_id}:fbfile:{feedback_id[:8]}:{idx}",
                    {'name': up.get('name', ''),
                     'b64': base64.b64encode(data).decode('ascii')})
                meta['cloud'] = True
            except cloud_store.CloudStoreError as exc:
                _warn_cloud_error(exc)
        saved.append(meta)
    return saved


def load_feedback_file(proj_id: str, feedback_id: str, meta: dict):
    """保存済みのフィードバック添付を取り出す（無ければ None）"""
    local = meta.get('local')
    if local:
        path = os.path.join(PROJECTS_DIR, local)
        if os.path.exists(path):
            with open(path, 'rb') as f:
                return f.read()
    if meta.get('cloud') and _cloud_ok():
        try:
            val = cloud_store.get(
                f"proj:{proj_id}:fbfile:{(feedback_id or '')[:8]}:{meta.get('index', 0)}")
            if val and val.get('b64'):
                return base64.b64decode(val['b64'])
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)
    return None


def load_all_feedbacks(projects: dict) -> list:
    """全案件のフィードバックを読み込み、案件IDを付与して返す"""
    all_fbs = []
    for pid in projects:
        for fb in load_project_feedbacks(pid):
            # キャッシュ上のdictを汚さないようコピーに表示用キーを付与する
            fb2 = dict(fb)
            fb2['_proj_id'] = pid
            fb2['_proj_name'] = project_full_label(projects[pid]) or pid
            all_fbs.append(fb2)
    all_fbs.sort(key=lambda x: x.get('timestamp', ''), reverse=True)
    return all_fbs


def migrate_global_feedbacks(projects: dict, base_dir: str):
    """旧グローバルfeedbacks.jsonを案件別に移行"""
    fb_file = os.path.join(base_dir, "feedbacks.json")
    if not os.path.exists(fb_file):
        return
    with open(fb_file, 'r', encoding='utf-8') as f:
        old_fbs = json.load(f)
    if not old_fbs:
        os.rename(fb_file, fb_file + ".bak")
        return
    # property名で案件を特定して振り分け
    proj_by_prop = {}
    for pid, pinfo in projects.items():
        proj_by_prop[pinfo.get('name', '')] = pid
    first_pid = list(projects.keys())[0] if projects else None
    for fb in old_fbs:
        prop = fb.get('property', '')
        target_pid = proj_by_prop.get(prop, first_pid)
        if target_pid:
            # 旧グローバル形式は本文キーが 'message'。表示側の 'body' に正規化する
            if 'body' not in fb and 'message' in fb:
                fb = dict(fb)
                fb['body'] = fb.pop('message')
            existing = load_project_feedbacks(target_pid)
            existing.append(fb)
            # 同じ内容の取り込みを繰り返さないよう、保存前に重複を落とす
            save_project_feedbacks(target_pid, dedupe_feedbacks(existing))
    os.rename(fb_file, fb_file + ".bak")


def load_cad_for_project(proj_id: str):
    """保存済みCADファイルを読み込む（クラウド優先・ローカルフォールバック）"""
    if _cloud_ok():
        try:
            val = cloud_store.get(f"proj:{proj_id}:cad")
            if val and val.get("b64"):
                return load_cad_from_bytes(base64.b64decode(val["b64"]))
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)
    path = os.path.join(PROJECTS_DIR, f"{proj_id}.txt")
    if os.path.exists(path):
        with open(path, 'rb') as f:
            return load_cad_from_bytes(f.read())
    return None


def delete_project_storage(proj_id: str):
    """案件のローカルファイルとクラウドデータを削除する"""
    for suffix in (".txt", "_data.json", "_feedbacks.json", "_changelog.json", "_actual.json",
                   "_actual.xlsx", "_diff_notes.json", "_hidden_feedback.json", "_pdf.json"):
        p = os.path.join(PROJECTS_DIR, f"{proj_id}{suffix}")
        if os.path.exists(p):
            os.remove(p)
    st.session_state.get('_fb_cache', {}).pop(proj_id, None)
    st.session_state.get('_cl_cache', {}).pop(proj_id, None)
    st.session_state.get('_actual_cache', {}).pop(proj_id, None)
    # 差異理由・実績ファイル・図面外の判定のキャッシュも消す（同じIDで作り直した案件に引き継がない）
    st.session_state.get('_diffnote_cache', {}).pop(proj_id, None)
    st.session_state.get('_actual_file_cache', {}).pop(proj_id, None)
    for _k in [k for k in list(st.session_state.keys()) if str(k).startswith(f"_store_proj:{proj_id}:")]:
        st.session_state.pop(_k, None)
    st.session_state.pop(f'_cloud_saved_{proj_id}', None)
    # 同名ファイル再取込時に旧modsとの偽の差分履歴が記録されるのを防ぐ
    st.session_state.pop(f'_mods_logged_{proj_id}', None)
    st.session_state.pop(f'_pdf_sig_{proj_id}', None)
    if _cloud_ok():
        try:
            for key_suffix in ("data", "cad", "feedbacks", "changelog", "actual", "actual_file",
                               "diff_notes", "hidden_feedback", "pdf"):
                cloud_store.delete(f"proj:{proj_id}:{key_suffix}")
        except cloud_store.CloudStoreError as exc:
            # 障害検知時点でサーキットブレーカーが働くため以降の削除は中断。
            # クラウド側に残ったデータは再起動後に復活し得る（バナーで通知済み）
            _warn_cloud_error(exc)


# ===== 設備マスター（全案件共通） =====

EQUIPMENT_MASTER_PATH = os.path.join(PROJECTS_DIR, "equipment_master.json")


def get_equipment_master(prices: dict) -> dict:
    """設備マスターを取得する（セッションキャッシュ付き。初回は自動シード）

    標準オプション('std')は取得のたびに単価マスターCSVの現行値へ同期する
    （tankamaster更新が見積へ反映され続けるようにするため）。
    """
    if '_equip_master' in st.session_state:
        return st.session_state['_equip_master']
    master = None
    if _cloud_ok():
        try:
            master = cloud_store.get("equipment_master")
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)
    if master is None and os.path.exists(EQUIPMENT_MASTER_PATH):
        with open(EQUIPMENT_MASTER_PATH, 'r', encoding='utf-8') as f:
            master = json.load(f)
    if not master:
        master = equipment_db.seed_master_from_prices(prices)
        save_equipment_master(master)
    equipment_db.refresh_std_options(master, prices)
    st.session_state['_equip_master'] = master
    # 編集競合検出用（保存時に他ユーザーの更新と比較する）
    st.session_state['_equip_master_snapshot'] = json.dumps(
        master, ensure_ascii=False, sort_keys=True)
    return master


def save_equipment_master(master: dict):
    """設備マスターを保存（ローカル＋クラウド）"""
    st.session_state['_equip_master'] = master
    with open(EQUIPMENT_MASTER_PATH, 'w', encoding='utf-8') as f:
        json.dump(master, f, ensure_ascii=False, indent=2)
    if _cloud_ok():
        try:
            cloud_store.put("equipment_master", master)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)


# ===== 変更履歴ログ =====

def load_project_changelog(proj_id: str) -> list:
    """案件の変更履歴を読み込む（クラウド優先・セッションキャッシュ付き）"""
    cache = st.session_state.setdefault('_cl_cache', {})
    if proj_id in cache:
        return cache[proj_id]
    result = None
    if _cloud_ok():
        try:
            result = cloud_store.get(f"proj:{proj_id}:changelog")
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)
    if result is None:
        path = os.path.join(PROJECTS_DIR, f"{proj_id}_changelog.json")
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as f:
                result = json.load(f)
        else:
            result = []
    cache[proj_id] = result
    return result


def append_project_changelog(proj_id: str, source: str, summary: str, detail: str = ""):
    """変更履歴に1件追記する（直近500件を保持）

    source: 手動修正 / 設備変更 / 音声変更 / 提案書反映 / 実績取込 / 粗利調整 / システム
    """
    if not proj_id:
        return
    logs = list(load_project_changelog(proj_id))
    logs.append({
        'timestamp': now_jst().strftime('%Y-%m-%d %H:%M:%S'),
        'source': source,
        'summary': summary,
        'detail': detail,
    })
    logs = logs[-500:]
    st.session_state.setdefault('_cl_cache', {})[proj_id] = logs
    path = os.path.join(PROJECTS_DIR, f"{proj_id}_changelog.json")
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(logs, f, ensure_ascii=False, indent=2)
    if _cloud_ok():
        try:
            cloud_store.put(f"proj:{proj_id}:changelog", logs)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)


def _summarize_mods_diff(old: dict, new: dict) -> list:
    """mods（見積修正データ）の差分を日本語の短い説明リストにする（変更履歴用）"""
    def _deleted_set(m):
        d = m.get('deleted')
        if isinstance(d, dict):
            return set(d.get('__set__', []))
        return set(d or [])

    changes = []
    old_ov = old.get('overrides', {}) or {}
    new_ov = new.get('overrides', {}) or {}
    for k, v in new_ov.items():
        if old_ov.get(k) != v:
            desc = f"明細{k}"
            if v.get('name'):
                desc += f"({v['name']})"
            changes.append(
                f"{desc}を修正: 数量{v.get('quantity')} 見積単価{v.get('estimate_price'):,}円")
    for k in old_ov:
        if k not in new_ov:
            changes.append(f"明細{k}の修正を取消")
    old_del, new_del = _deleted_set(old), _deleted_set(new)
    for k in sorted(new_del - old_del):
        changes.append(f"明細{k}を削除")
    for k in sorted(old_del - new_del):
        changes.append(f"明細{k}を復元")
    old_items = [n for n in old.get('new_items', []) or [] if isinstance(n, dict)]
    new_items = [n for n in new.get('new_items', []) or [] if isinstance(n, dict)]
    fields = ('name', 'quantity', 'estimate_price', 'order_price', 'summary', 'unit')

    def _sig(n):
        return tuple(n.get(f) for f in fields)

    # 追加行を組にする（同じ名前の行が複数あっても1行ずつ数える。2026-11-28 反証）:
    # ①まったく同じ行 → ②同じ名前の行（中身を直した）→ ③残りは、件数が同じなら順番どおり（名前を直した）
    pairs, used_o, used_n = [], set(), set()
    for match in (lambda o, n: _sig(o) == _sig(n), lambda o, n: o.get('name', '') == n.get('name', '')):
        for ni, n in enumerate(new_items):
            if ni in used_n:
                continue
            oi = next((i for i, o in enumerate(old_items) if i not in used_o and match(o, n)), None)
            if oi is not None:
                used_o.add(oi)
                used_n.add(ni)
                pairs.append((oi, ni))
    rest_o = [i for i in range(len(old_items)) if i not in used_o]
    rest_n = [i for i in range(len(new_items)) if i not in used_n]
    if len(rest_o) == len(rest_n):
        pairs.extend(zip(rest_o, rest_n))
        rest_o, rest_n = [], []
    for ni in rest_n:
        changes.append(f"行追加: {new_items[ni].get('name', '')}")
    for oi in rest_o:
        changes.append(f"追加行を削除: {old_items[oi].get('name', '')}")
    for oi, ni in sorted(pairs, key=lambda p: p[1]):
        o, n = old_items[oi], new_items[ni]
        if _sig(o) == _sig(n):
            continue
        name_txt = (f"{o.get('name', '')} → {n.get('name', '')}" if o.get('name', '') != n.get('name', '')
                    else n.get('name', ''))
        changes.append(f"追加行を修正: {name_txt} 数量{n.get('quantity')} "
                       f"見積単価{int(n.get('estimate_price') or 0):,}円")
    return changes


# ===== 実績見積（提出見積Excel取込データ） =====

def load_project_actual(proj_id: str):
    """案件の実績見積（取込済みパース結果）を読み込む

    実績比較タブは毎rerunで参照するため、セッション内キャッシュで
    クラウドへのGET連発を防ぐ（保存・削除時にキャッシュを更新）。
    """
    cache = st.session_state.setdefault('_actual_cache', {})
    if proj_id in cache:
        return cache[proj_id]
    result = None
    if _cloud_ok():
        try:
            result = cloud_store.get(f"proj:{proj_id}:actual")
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)
    if result is None:
        path = os.path.join(PROJECTS_DIR, f"{proj_id}_actual.json")
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as f:
                result = json.load(f)
    cache[proj_id] = result
    return result


def save_project_actual(proj_id: str, parsed: dict):
    """案件の実績見積を保存（ローカル＋クラウド）"""
    path = os.path.join(PROJECTS_DIR, f"{proj_id}_actual.json")
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(parsed, f, ensure_ascii=False, indent=2)
    st.session_state.setdefault('_actual_cache', {})[proj_id] = parsed
    if _cloud_ok():
        try:
            cloud_store.put(f"proj:{proj_id}:actual", parsed)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)


# ===== 差異理由（実績との差をなぜ生んだかの記録＝学習データ） =====

DIFF_REASON_CATEGORIES = [
    "",
    "案件特有（図面に表れない項目）",
    "AI項目の除外（不要）",
    "仕様・グレード差",
    "数量拾いの差",
    "AIの計上漏れ",
    "AIの過大計上",
    "単価差",
    "現場条件・特殊要因",
    "実績側の値引き・調整",
    "その他",
]
DIFF_LIBRARY_KEY = "diff_reason_library"   # 全案件横断の学習ライブラリ
DIFF_LIBRARY_MAX_ENTRIES = 20              # 1項目あたりの保持件数


def diff_note_key(cat_name: str, item_name: str) -> str:
    """差異理由を項目に紐付けるキー（工事種別＋品名）"""
    return f"{cat_name}|{item_name}"


def load_project_diff_notes(proj_id: str) -> dict:
    """案件の差異理由を読み込む（クラウド優先・セッションキャッシュ付き）"""
    cache = st.session_state.setdefault('_diffnote_cache', {})
    if proj_id in cache:
        return cache[proj_id]
    result = None
    if _cloud_ok():
        try:
            result = cloud_store.get(f"proj:{proj_id}:diff_notes")
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)
    if result is None:
        path = os.path.join(PROJECTS_DIR, f"{proj_id}_diff_notes.json")
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as f:
                result = json.load(f)
        else:
            result = {}
    cache[proj_id] = result
    return result


def save_project_diff_notes(proj_id: str, notes: dict):
    """案件の差異理由を保存（ローカル＋クラウド）"""
    path = os.path.join(PROJECTS_DIR, f"{proj_id}_diff_notes.json")
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(notes, f, ensure_ascii=False, indent=2)
    st.session_state.setdefault('_diffnote_cache', {})[proj_id] = notes
    if _cloud_ok():
        try:
            cloud_store.put(f"proj:{proj_id}:diff_notes", notes)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)


def load_diff_reason_library() -> dict:
    """全案件横断の差異理由ライブラリを読み込む（同じ品名の過去の理由を再利用する）"""
    if '_diff_lib' in st.session_state:
        return st.session_state['_diff_lib']
    result = None
    if _cloud_ok():
        try:
            result = cloud_store.get(DIFF_LIBRARY_KEY)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)
    if result is None:
        path = os.path.join(PROJECTS_DIR, "diff_reason_library.json")
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as f:
                result = json.load(f)
        else:
            result = {}
    st.session_state['_diff_lib'] = result
    return result


ITEM_ALIAS_KEY = "item_alias_library"   # 「同じ商品」の名寄せ辞書（全案件横断・案件特有分も同居）


def load_item_alias_library(fresh: bool = False) -> list:
    """利用者が登録した「AI明細 ⇔ 実績明細 は同じ商品」の辞書を読み込む。

    fresh=True はセッションのキャッシュを使わずに読み直す（登録・解除の保存直前に使い、
    その間に別の担当者が登録した組を消さないようにする。2026-11-12 監査）。
    """
    if fresh:
        st.session_state.pop('_alias_lib', None)
    if '_alias_lib' in st.session_state:
        return st.session_state['_alias_lib']
    result = None
    if _cloud_ok():
        try:
            result = cloud_store.get(ITEM_ALIAS_KEY)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)
    if result is None:
        path = os.path.join(PROJECTS_DIR, "item_alias_library.json")
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as f:
                result = json.load(f)
        else:
            result = []
    if not isinstance(result, list):
        result = []
    st.session_state['_alias_lib'] = result
    return result


def save_item_alias_library(lib: list):
    """同じ商品辞書を保存（ローカル＋クラウド）"""
    path = os.path.join(PROJECTS_DIR, "item_alias_library.json")
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(lib, f, ensure_ascii=False, indent=2)
    st.session_state['_alias_lib'] = lib
    if _cloud_ok():
        try:
            cloud_store.put(ITEM_ALIAS_KEY, lib)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)


ITEM_MERGE_KEY = "item_merge_library"   # 「まとめて計上」の登録（複数行の合計が相手側の1行。2026-11-13）

# 実績比較でチェックした行の登録の種類（2026-11-13 打合せ: 二択しか選べず、実見積での扱いを登録できなかった）
def _clean_pid(v) -> str:
    return str(v or '').strip()


REG_KIND_MERGE = "まとめて計上（複数の行が実見積では1行）"
REG_KIND_ALIAS = "同じ商品（名前の書き方が違うだけ）"
REG_KIND_FIX = "AIの金額が違う（実見積の数量・単価が正しい）"
REG_KIND_SPECIAL = "この案件特有（図面に表れない項目）"
REG_KIND_EXCLUDE = "不要（AIが計上したが要らない）"
REG_KINDS = [REG_KIND_MERGE, REG_KIND_ALIAS, REG_KIND_FIX, REG_KIND_SPECIAL, REG_KIND_EXCLUDE]
REG_KIND_CAPTIONS = {
    REG_KIND_MERGE: "AIの複数の行が、実見積では1行にまとめてある（例: 駐車場代・整地費用・基礎廻り養生シートを"
                    "安全対策費に含めている）。「金額が違う」行と「AIにしかない」行をチェック。逆向きも登録できます",
    REG_KIND_ALIAS: "「AIにしかない」1行と「実績にしかない」1行が同じもの",
    REG_KIND_FIX: "「金額が違う」行をチェック。数量の拾い方・単価のどこが違うかを記録します。「全案件共通」で登録すると"
                  "他の案件の同じ品名にも「AI要修正」と出て、弊社に修正依頼として届きます（AIの計算を直す材料になります）",
    REG_KIND_SPECIAL: "この物件だけの項目。他の案件の参考には出しません",
    REG_KIND_EXCLUDE: "「AIにしかない」「金額が違う」行のうち不要なもの。理由を選びます",
}
REG_KIND_PLACEHOLDERS = {
    REG_KIND_MERGE: "例: お客様に見せないため、安全対策費に含めて計上している",
    REG_KIND_ALIAS: "例: 同じ製品の型番違い",
    REG_KIND_FIX: "例: 数量の拾い方は実績見積が正しい（外周長で拾う）",
    REG_KIND_SPECIAL: "例: 施主支給のため / 敷地条件で追加",
    REG_KIND_EXCLUDE: "例: 平屋のため2階分は不要",
}


def load_item_merge_library(fresh: bool = False) -> list:
    """「まとめて計上」の登録一覧を読み込む（全案件共通／この案件のみ の両方が同居）"""
    if fresh:
        st.session_state.pop('_merge_lib', None)
    if '_merge_lib' in st.session_state:
        return st.session_state['_merge_lib']
    result = None
    if _cloud_ok():
        try:
            result = cloud_store.get(ITEM_MERGE_KEY)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)
    if result is None:
        path = os.path.join(PROJECTS_DIR, "item_merge_library.json")
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as f:
                result = json.load(f)
        else:
            result = []
    if not isinstance(result, list):
        result = []
    st.session_state['_merge_lib'] = result
    return result


def save_item_merge_library(lib: list):
    """「まとめて計上」の登録一覧を保存（ローカル＋クラウド）"""
    path = os.path.join(PROJECTS_DIR, "item_merge_library.json")
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(lib, f, ensure_ascii=False, indent=2)
    st.session_state['_merge_lib'] = lib
    if _cloud_ok():
        try:
            cloud_store.put(ITEM_MERGE_KEY, lib)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)


ANDPAD_SPLIT_KEY = "andpad_split_library"   # ANDPAD「明細を分ける」の雛形（全案件共通。2026-11-28 ご指摘）


def andpad_split_template_key(work_category: str, item_name: str) -> str:
    return f"{work_category}|{item_name}"


def load_andpad_split_library(fresh: bool = False) -> dict:
    """「明細を分ける」の雛形 {'工事種別|名称': {'rows': [...], 'property': str, 'updated_at': str}} を読む"""
    if fresh:
        st.session_state.pop('_andpad_split_lib', None)
    if '_andpad_split_lib' in st.session_state:
        return st.session_state['_andpad_split_lib']
    result = None
    if _cloud_ok():
        try:
            result = cloud_store.get(ANDPAD_SPLIT_KEY)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)
    if result is None:
        path = os.path.join(PROJECTS_DIR, "andpad_split_library.json")
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as f:
                result = json.load(f)
        else:
            result = {}
    if not isinstance(result, dict):
        result = {}
    st.session_state['_andpad_split_lib'] = result
    return result


def save_andpad_split_library(lib: dict):
    """「明細を分ける」の雛形を保存（ローカル＋クラウド）"""
    path = os.path.join(PROJECTS_DIR, "andpad_split_library.json")
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(lib, f, ensure_ascii=False, indent=2)
    st.session_state['_andpad_split_lib'] = lib
    if _cloud_ok():
        try:
            cloud_store.put(ANDPAD_SPLIT_KEY, lib)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)


AI_SETTINGS_KEY = "ai_settings"   # AIの設定（全案件共通。PDF図面の読み取りモデルなど。2026-11-28 定例）


def load_ai_settings() -> dict:
    """AIの設定 {'pdf_model': str, 'updated_at': str} を読む（無ければ空）"""
    if '_ai_settings' in st.session_state:
        return st.session_state['_ai_settings']
    result = None
    if _cloud_ok():
        try:
            result = cloud_store.get(AI_SETTINGS_KEY)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)
    if result is None:
        path = os.path.join(PROJECTS_DIR, "ai_settings.json")
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as f:
                result = json.load(f)
    result = result if isinstance(result, dict) else {}
    st.session_state['_ai_settings'] = result
    return result


def save_ai_settings(settings: dict):
    """AIの設定を保存（ローカル＋クラウド）"""
    path = os.path.join(PROJECTS_DIR, "ai_settings.json")
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(settings, f, ensure_ascii=False, indent=2)
    st.session_state['_ai_settings'] = settings
    if _cloud_ok():
        try:
            cloud_store.put(AI_SETTINGS_KEY, settings)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)


def _cb_save_pdf_model():
    """PDF読み取りのモデルを選び直したら、全案件共通の設定として保存する"""
    import ai_client   # app.py では ai_client を main の中で読み込んでいるため、ここでも読み込む
    chosen = st.session_state.get('pdf_model_select')
    if chosen not in ai_client.PDF_MODELS:
        return
    settings = dict(load_ai_settings())
    if settings.get('pdf_model') == chosen:
        return
    settings.update({'pdf_model': chosen, 'updated_at': now_jst().strftime('%Y-%m-%d %H:%M')})
    save_ai_settings(settings)
    _flash(f"図面の読み取りに使うモデルを「{ai_client.PDF_MODELS[chosen][0]}」にしました（全案件共通）。")


DESIGN_MASTER_KEY = "design_price_master"   # 設計部の単価マスタ（類似候補の語彙に使う）


def load_design_master() -> dict:
    """設計部から取り込んだ単価マスタ {'rows': [...], 'file': str, 'at': str} を読む（無ければ空）"""
    if '_design_master' in st.session_state:
        return st.session_state['_design_master']
    result = None
    if _cloud_ok():
        try:
            result = cloud_store.get(DESIGN_MASTER_KEY)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)
    if result is None:
        path = os.path.join(PROJECTS_DIR, "design_price_master.json")
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as f:
                result = json.load(f)
    if not isinstance(result, dict) or not isinstance(result.get('rows'), list):
        result = {'rows': [], 'file': '', 'at': ''}
    st.session_state['_design_master'] = result
    return result


def save_design_master(data: dict):
    path = os.path.join(PROJECTS_DIR, "design_price_master.json")
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
    st.session_state['_design_master'] = data
    if _cloud_ok():
        try:
            cloud_store.put(DESIGN_MASTER_KEY, data)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)


def _load_store_value(key: str, local_name: str, default):
    """app_store の key（無ければローカル projects/<local_name>）を読む。セッション内キャッシュ付き"""
    cache_key = f"_store_{key}"
    if cache_key in st.session_state:
        return st.session_state[cache_key]
    result = None
    if _cloud_ok():
        try:
            result = cloud_store.get(key)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)
    if result is None:
        path = os.path.join(PROJECTS_DIR, local_name)
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as f:
                result = json.load(f)
    if result is None or type(result) is not type(default):
        result = copy.deepcopy(default)
    st.session_state[cache_key] = result
    return result


def _save_store_value(key: str, local_name: str, value):
    path = os.path.join(PROJECTS_DIR, local_name)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
    st.session_state[f"_store_{key}"] = value
    if _cloud_ok():
        try:
            cloud_store.put(key, value)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)


HIDDEN_PATTERNS_KEY = "hidden_item_patterns"    # 図面に現れない項目のパターン（口頭で聞く内容のセット）
HIDDEN_STATS_KEY = "hidden_item_stats"          # 実績から導いた「図面に無いが出やすい項目」の統計
HIDDEN_FEEDBACK_KEY = "hidden_item_feedback"    # 必要／不要の判定（学習）


def load_hidden_patterns() -> list:
    return _load_store_value(HIDDEN_PATTERNS_KEY, "hidden_item_patterns.json", [])


def save_hidden_patterns(lib: list):
    _save_store_value(HIDDEN_PATTERNS_KEY, "hidden_item_patterns.json", lib)


def load_hidden_stats() -> dict:
    return _load_store_value(HIDDEN_STATS_KEY, "hidden_item_stats.json", {'items': [], 'at': '', 'n_properties': 0})


def save_hidden_stats(data: dict):
    _save_store_value(HIDDEN_STATS_KEY, "hidden_item_stats.json", data)


def load_hidden_feedback() -> dict:
    return _load_store_value(HIDDEN_FEEDBACK_KEY, "hidden_item_feedback.json", {})


def save_hidden_feedback(data: dict):
    _save_store_value(HIDDEN_FEEDBACK_KEY, "hidden_item_feedback.json", data)


def load_project_hidden_feedback(pid: str) -> dict:
    """この案件だけの図面外項目の判定（必要／不要）。他の案件の採用確率には入れない"""
    return _load_store_value(f"proj:{pid}:hidden_feedback", f"{pid}_hidden_feedback.json", {})


def save_project_hidden_feedback(pid: str, data: dict):
    _save_store_value(f"proj:{pid}:hidden_feedback", f"{pid}_hidden_feedback.json", data)


def append_hidden_judgment_log(entries: list):
    """図面外項目の判定の記録（判定・不要の理由・適用範囲・案件）。学習の根拠として残す"""
    log = list(_load_store_value("hidden_item_judgment_log", "hidden_item_judgment_log.json", []))
    log.extend(entries or [])
    _save_store_value("hidden_item_judgment_log", "hidden_item_judgment_log.json", log[-2000:])


def recompute_hidden_stats(projects: dict, prices: dict) -> dict:
    """実績見積を取り込んだ全案件から「実績にはあるがAI概算に無い項目」を集計する"""
    alias_lib = load_item_alias_library()
    merge_lib = load_item_merge_library()
    samples = []
    for pid, pinfo in projects.items():
        actual = load_project_actual(pid)
        if not actual:
            continue
        cad = load_cad_for_project(pid)
        if cad is None:
            continue
        solar = any('太陽光' in c.get('name', '') and c.get('total', 0) > 0 for c in actual.get('categories', []))
        est = calculate_estimate(cad, prices, include_solar=solar, safety_rate=DEFAULT_SAFETY_RATE_PCT / 100.0)
        diff = excel_diff.diff_estimates(est, actual, alias_pairs_from_library(alias_lib, pid),
                                         merges=merge_rules_from_library(merge_lib, pid))
        notes = load_project_diff_notes(pid) or {}
        actual_only = []
        for cat_name, d in diff.get('item_diffs', {}).items():
            for x in d.get('actual_only', []):
                # 「この案件特有」と登録した行は、他の案件の候補（統計）に入れない（2026-11-12 監査）
                note = (notes.get(special_note_key(cat_name, x.get('name', ''), x.get('summary', '')))
                        or notes.get(diff_note_key(cat_name, x.get('name', ''))) or {})
                if note.get('scope') == 'project' or note.get('category') == PROJECT_SPECIFIC_CATEGORY:
                    continue
                actual_only.append({'category': cat_name, 'name': x.get('name', ''), 'summary': x.get('summary', ''),
                                    'quantity': x.get('quantity', 0), 'unit': x.get('unit', ''),
                                    'amount': int(x.get('amount', 0))})
        samples.append({'property': project_full_label(pinfo), 'actual_only': actual_only})
    stats = hidden_items.derive_hidden_item_stats(samples)
    data = {'items': stats, 'at': now_jst().strftime('%Y-%m-%d %H:%M'), 'n_properties': len(samples)}
    save_hidden_stats(data)
    return data


def tanka_master_rows(csv_path: str) -> list:
    """アプリの単価マスタ（tankamaster_updated.csv）の行。AI見積が実際に出す名称の一覧でもある"""
    if '_tanka_master_rows' not in st.session_state:
        try:
            with open(csv_path, 'rb') as f:
                rows, _errs = master_lookup.parse_price_master(f.read(), os.path.basename(csv_path))
        except Exception:  # noqa: BLE001
            rows = []
        st.session_state['_tanka_master_rows'] = rows
    return st.session_state['_tanka_master_rows']


def master_vocabulary(csv_path: str) -> list:
    """類似候補に使うマスタ行。設計部の単価マスタがあればそれ、無ければアプリの単価マスタ"""
    design = load_design_master()
    if design.get('rows'):
        return design['rows']
    return tanka_master_rows(csv_path)


def save_diff_reason_library(lib: dict):
    """差異理由ライブラリを丸ごと保存する（理由の取り消しに使う）"""
    st.session_state['_diff_lib'] = lib
    path = os.path.join(PROJECTS_DIR, "diff_reason_library.json")
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(lib, f, ensure_ascii=False, indent=2)
    if _cloud_ok():
        try:
            cloud_store.put(DIFF_LIBRARY_KEY, lib)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)


def update_diff_reason_library(entries: list):
    """差異理由をライブラリへ蓄積する（同一項目は新しいものを先頭に最大20件）

    entries: [{'key','item','category','reason','property','diff'}]
    """
    if not entries:
        return
    st.session_state.pop('_diff_lib', None)      # 他の担当者の登録を消さないよう、保存直前に読み直す
    # 同じ案件の記録は置き換え、「AIの金額が違う」（fix）と普通の差異理由は両方残す（ui_helpers.library_upsert）
    lib = library_upsert(load_diff_reason_library(), entries, now_jst().strftime('%Y-%m-%d'),
                         max_entries=DIFF_LIBRARY_MAX_ENTRIES)
    st.session_state['_diff_lib'] = lib
    path = os.path.join(PROJECTS_DIR, "diff_reason_library.json")
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(lib, f, ensure_ascii=False, indent=2)
    if _cloud_ok():
        try:
            cloud_store.put(DIFF_LIBRARY_KEY, lib)
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)


def past_reason_hint(lib: dict, key: str, current_property: str) -> str:
    """他案件で登録済みの理由を1行に要約する（入力の参考として表示）"""
    # ライブラリは『工事種別|品名』で引く。摘要付きのキーで入った古い記録も拾う
    lk = note_library_key(key)
    recs = [r for k, r in (lib or {}).items()
            if isinstance(r, dict) and (k == lk or k.startswith(lk + '|'))]
    if not recs:
        return ""
    others = [e for r in recs for e in r.get('entries', [])
              if e.get('property') != current_property and e.get('reason')
              and e.get('scope', 'global') != 'project']
    if not others:
        return ""
    return " / ".join(
        f"{e['reason']}（{e.get('property', '')}）" for e in others[:2])


def get_project_state(key: str, default=None):
    """現在の案件のsession_state値を取得"""
    proj_id = st.session_state.get('current_project', '')
    proj_key = f"proj_{proj_id}_{key}"
    return st.session_state.get(proj_key, default)


def set_project_state(key: str, value):
    """現在の案件のsession_state値を設定"""
    proj_id = st.session_state.get('current_project', '')
    proj_key = f"proj_{proj_id}_{key}"
    st.session_state[proj_key] = value


_PDF_STATE_KEYS = ('pdf_extracted', 'pdf_estimate')


def _pdf_state_payload(proj_id: str) -> dict:
    """PDF見積（検証）の読み取り結果と概算を、保存する形にする（表の作業用の控え editor_base は保存しない）"""
    out = {}
    pdf_ex = st.session_state.get(f"proj_{proj_id}_pdf_extracted")
    if pdf_ex:
        out['pdf_extracted'] = json_safe({k: v for k, v in pdf_ex.items() if k != 'editor_base'})
    pdf_pe = st.session_state.get(f"proj_{proj_id}_pdf_estimate")
    if pdf_pe and pdf_pe.get('est') is not None:
        if pdf_pe.get('est_saved') is None:
            pdf_pe['est_saved'] = estimate_to_dict(pdf_pe['est'])
        out['pdf_estimate'] = json_safe({**{k: v for k, v in pdf_pe.items() if k not in ('est', 'est_saved')},
                                         'est': pdf_pe['est_saved']})
    return out


def _pdf_state_sig(payload: dict) -> str:
    return hashlib.sha1(json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
                        .encode('utf-8')).hexdigest()


def _hydrate_pdf_state(proj_id: str, data: dict) -> None:
    """保存データから PDF見積（検証）の状態を画面に戻す。形の崩れたものは読まずに、作り直してもらう"""
    ex = data.get('pdf_extracted')
    ex_ok = None
    if isinstance(ex, dict):
        raw = ex.get('raw') if isinstance(ex.get('raw'), dict) else None
        cur = ex.get('data') if isinstance(ex.get('data'), dict) else None
        if raw is not None or cur is not None:
            ex_ok = {**ex, 'raw': raw if raw is not None else cur, 'data': cur if cur is not None else raw,
                     'file': str(ex.get('file') or '（ファイル名なし）')}
    if ex is not None and ex_ok is None:
        _flash("保存していたPDFの読み取り結果を読み込めませんでした。もう一度読み取ってください。", "warning")
    st.session_state[f"proj_{proj_id}_pdf_extracted"] = ex_ok
    pe_saved = data.get('pdf_estimate')
    pe_ok = None
    if pe_saved is not None:
        try:
            if not isinstance(pe_saved, dict) or not isinstance(pe_saved.get('est'), dict):
                raise ValueError("概算の形が違います")
            pe_ok = {**{k: v for k, v in pe_saved.items() if k != 'est'},
                     'est': estimate_from_dict(pe_saved['est']), 'est_saved': pe_saved['est']}
            pe_ok['file'] = str(pe_ok.get('file') or '')
        except Exception as exc:  # noqa: BLE001 - 形の違う古いデータで起動のたびに落ちないようにする
            pe_ok = None
            _flash(f"保存していたPDF由来の概算を読み込めませんでした（{exc}）。もう一度作成してください。", "warning")
    st.session_state[f"proj_{proj_id}_pdf_estimate"] = pe_ok
    # この画面が読み込んだ状態の印。印から変わったとき（この画面で読み取り・修正・概算の作成をしたとき）だけ保存する
    st.session_state[f"_pdf_sig_{proj_id}"] = _pdf_state_sig(_pdf_state_payload(proj_id))


def persist_project_mods():
    """現在の案件の修正データをファイルに永続化"""
    proj_id = st.session_state.get('current_project', '')
    if not proj_id:
        return
    data = {}
    mods = get_project_state('mods')
    if mods:
        data['mods'] = {
            'overrides': mods.get('overrides', {}),
            'deleted': mods.get('deleted', set()),
            'new_items': mods.get('new_items', []),
        }
    andpad_mods = get_project_state('andpad_mods')
    if andpad_mods:
        data['andpad_mods'] = andpad_mods
    tp = get_project_state('target_profit_rate')
    if tp is not None:
        data['target_profit_rate'] = tp
    owner = get_project_state('owner_name')
    if owner:
        data['owner_name'] = owner
    loc = get_project_state('location')
    if loc:
        data['location'] = loc
    est_no = get_project_state('estimate_no')
    if est_no:
        data['estimate_no'] = est_no
    inc_adj = get_project_state('include_adjustment')
    if inc_adj is not None:
        data['include_adjustment'] = inc_adj
    inc_solar = get_project_state('include_solar')
    if inc_solar is not None:
        data['include_solar'] = inc_solar
    for opt_key in ('include_custom_furniture', 'safety_rate_pct'):
        opt_val = get_project_state(opt_key)
        if opt_val is not None:
            data[opt_key] = opt_val
    equipment = get_project_state('equipment')
    if equipment:
        data['equipment'] = equipment
    # PDF見積（検証）の読み取り結果と概算も残す。画面の中だけに持っていたため、閉じると消えていた
    # （2026-11-28 定例「作成した見積書が画面を閉じると消える」）。
    # 案件データとは別の記録にし、この画面で変えたときだけ書く。開いたままの別の画面の自動保存で、
    # 料金をかけた読み取りが消えたり、別の画面で直した値が戻ったりしないようにする（2026-11-29 反証2回）。
    # 案件データより先に書く: クラウドに書けなければ以降のクラウド書き込みが止まり、
    # build .1 の案件データの中の分（旧キー）がクラウドから先に消えることがない（反証3回目）
    sig_key = f"_pdf_sig_{proj_id}"
    pdf_payload = _pdf_state_payload(proj_id)
    pdf_sig = _pdf_state_sig(pdf_payload)
    if sig_key not in st.session_state and not pdf_payload:
        pass   # この画面で開いていない案件（サンプルの再読込・同名CADの取り込み直し）の空の状態では書かない
    elif st.session_state.get(sig_key) != pdf_sig:
        if save_pdf_state(proj_id, pdf_payload):
            st.session_state[sig_key] = pdf_sig
    save_project_data(proj_id, data)

    # 手動修正の変更履歴（前回rerun時とのmods差分を記録）
    if 'mods' in data:
        snap_key = f'_mods_logged_{proj_id}'
        new_snap = mods_log_snapshot(data['mods'])
        old_snap = st.session_state.get(snap_key)
        if old_snap is not None and old_snap != new_snap:
            diff_lines = _summarize_mods_diff(json.loads(old_snap), json.loads(new_snap))
            if diff_lines:
                append_project_changelog(proj_id, '手動修正', ' / '.join(diff_lines[:8]))
        st.session_state[snap_key] = new_snap


# ===== 案件のツリー管理（お施主様 > プラン） =====

UNGROUPED_LABEL = "未分類"


def project_group(pinfo: dict) -> str:
    """案件が属するお施主様（グループ）名。未設定なら案件名から推定する。

    「古居徹朗様・古居百恵様邸新築工事」→「古居徹朗様・古居百恵様邸」のように
    “邸”まで、無ければ“様”までを施主の区切りとみなす。
    """
    grp = (pinfo.get('group') or '').strip()
    if grp:
        return grp
    name = (pinfo.get('name') or '').strip()
    if not name:
        return UNGROUPED_LABEL
    for sep in ('邸', '様'):
        idx = name.rfind(sep)
        if idx > 0:
            return name[:idx + len(sep)]
    return name


def project_plan(pinfo: dict) -> str:
    """案件のプラン名（仕様違いの識別名）。未設定なら空文字。"""
    return (pinfo.get('plan') or '').strip()


def project_tree(projects: dict) -> dict:
    """{お施主様: [(pid, pinfo), ...]} の形にまとめる（登録順を維持）"""
    tree: dict[str, list] = {}
    for pid, pinfo in projects.items():
        tree.setdefault(project_group(pinfo), []).append((pid, pinfo))
    return tree


def project_label(pinfo: dict) -> str:
    """一覧・選択欄に出す表示名。

    変更見積（別プラン）はプラン名（作成時に入力したタイトル）のみを返す。
    元見積名を前に連結すると選択欄でタイトルが切れて区別できないため
    （2026-08-04 ご指摘）。選択欄はお施主様ごとに絞られているので識別できる。
    """
    return project_display_label(pinfo)


def duplicate_project(src_pid: str, projects: dict, plan_name: str) -> str:
    """案件を複製して別プランを作る（CAD・修正内容・設備選択を引き継ぐ）

    仕様違いの見積を並べて比較するための機能。複製先は同じお施主様に属する。
    """
    base = projects.get(src_pid, {})
    n = 2
    while f"{src_pid}__plan{n}" in projects:
        n += 1
    new_pid = f"{src_pid}__plan{n}"

    # 修正データ（mods・設備選択など）をそのままコピー
    save_project_data(new_pid, _convert_sets(load_project_data(src_pid)))
    save_pdf_state(new_pid, load_pdf_state(src_pid) or {})
    # CADファイルをコピー
    cad_bytes = None
    src_path = os.path.join(PROJECTS_DIR, f"{src_pid}.txt")
    if os.path.exists(src_path):
        with open(src_path, 'rb') as f:
            cad_bytes = f.read()
    elif _cloud_ok():
        try:
            val = cloud_store.get(f"proj:{src_pid}:cad")
            if val and val.get('b64'):
                cad_bytes = base64.b64decode(val['b64'])
        except cloud_store.CloudStoreError as exc:
            _warn_cloud_error(exc)
    if cad_bytes:
        save_cad_file(new_pid, cad_bytes)

    projects[new_pid] = {
        'name': base.get('name', ''),
        'file_name': base.get('file_name', ''),
        'created': now_jst().strftime('%Y-%m-%d %H:%M'),
        'group': project_group(base),
        'plan': plan_name or f"プラン{n}",
        'copied_from': src_pid,
    }
    save_project_list(projects)
    append_project_changelog(
        new_pid, 'システム',
        f"「{project_full_label(base)}」を複製して作成（プラン: {projects[new_pid]['plan']}）")
    return new_pid


def restore_project_to_session(proj_id: str):
    """保存済みデータをsession_stateに復元"""
    data = load_project_data(proj_id)
    if 'mods' in data:
        m = data['mods']
        if isinstance(m.get('deleted'), list):
            m['deleted'] = set(m['deleted'])
        st.session_state[f"proj_{proj_id}_mods"] = m
    if 'andpad_mods' in data:
        st.session_state[f"proj_{proj_id}_andpad_mods"] = data['andpad_mods']
    if 'target_profit_rate' in data:
        st.session_state[f"proj_{proj_id}_target_profit_rate"] = data['target_profit_rate']
    if 'owner_name' in data:
        st.session_state[f"proj_{proj_id}_owner_name"] = data['owner_name']
    if 'location' in data:
        st.session_state[f"proj_{proj_id}_location"] = data['location']
    if 'estimate_no' in data:
        st.session_state[f"proj_{proj_id}_estimate_no"] = data['estimate_no']
    if 'include_adjustment' in data:
        st.session_state[f"proj_{proj_id}_include_adjustment"] = data['include_adjustment']
    if 'include_solar' in data:
        st.session_state[f"proj_{proj_id}_include_solar"] = data['include_solar']
    for opt_key in ('include_custom_furniture', 'safety_rate_pct'):
        if opt_key in data:
            st.session_state[f"proj_{proj_id}_{opt_key}"] = data[opt_key]
    if 'equipment' in data:
        st.session_state[f"proj_{proj_id}_equipment"] = data['equipment']
    pdf_state, pdf_src = _load_pdf_state_with_source(proj_id)
    legacy_pdf = {k: data[k] for k in _PDF_STATE_KEYS if k in data}
    if pdf_state is None and legacy_pdf:
        # build 2026-11-29.1 は案件データの中に保存していた。開いた時点で1回だけ別の記録に移す
        # （次の保存まで待つと、何もしていない画面が他の画面の新しい読み取りを上書きしていた。反証3回目）
        _hydrate_pdf_state(proj_id, legacy_pdf)
        push_pdf = True
    else:
        _hydrate_pdf_state(proj_id, pdf_state or {})
        # クラウドに書けずローカルにだけある記録は、クラウドが使えるうちに書き直す（再起動で消えないように）
        push_pdf = pdf_src == 'local' and _cloud_ok()
    if push_pdf:
        payload = _pdf_state_payload(proj_id)
        if not save_pdf_state(proj_id, payload):
            st.session_state[f"_pdf_sig_{proj_id}"] = None   # 書けなかった: 次の保存でもう一度書く
    # CADデータ復元
    cad = load_cad_for_project(proj_id)
    if cad:
        st.session_state[f"proj_{proj_id}_cad_data"] = cad


def _render_project_list_tab(projects: dict, restore_fn):
    """案件一覧タブの中身を描画"""
    st.markdown("#### 案件一覧")

    if not projects:
        st.markdown("")
        st.info("まだ案件がありません。サイドバーからCADデータをアップロードするか「サンプルデータで試す」で始めてください。")
        st.markdown("")
        col1, col2, col3 = st.columns(3, gap="medium")
        with col1:
            st.markdown("""
            <div class="step-card">
                <span class="step-num">STEP 1</span>
                <h3>データ入力</h3>
                <p>ARCHITREND ZEROから出力したCAD数量データ（TXT）をアップロードしてください。サイドバーの「サンプルデータで試す」から動作確認も可能です。</p>
            </div>
            """, unsafe_allow_html=True)
        with col2:
            st.markdown("""
            <div class="step-card">
                <span class="step-num">STEP 2</span>
                <h3>概算見積の自動生成</h3>
                <p>24工事種別の概算見積書を自動で算出します。単価マスタ・計算式マスタに基づき、見積金額・発注金額・粗利を一括計算します。</p>
            </div>
            """, unsafe_allow_html=True)
        with col3:
            st.markdown("""
            <div class="step-card">
                <span class="step-num">STEP 3</span>
                <h3>ANDPAD工務予算出力</h3>
                <p>積算原価を材料費と施工費に分離し、発注先別に集計します。ANDPAD取込用のCSV形式で出力できます。</p>
            </div>
            """, unsafe_allow_html=True)
        return

    current_pid = st.session_state.get('current_project', '')
    tree = project_tree(projects)
    st.markdown(f"お施主様 **{len(tree)}** 件 ／ 案件（プラン） **{len(projects)}** 件")
    st.caption(
        "同じお施主様の仕様違い（A案・B案など）は「プランを複製」で増やせます。"
        "案件名・お施主様名・プラン名はいつでも変更できます。")
    st.markdown("")

    for group_name, members in tree.items():
        has_current = any(pid == current_pid for pid, _ in members)
        with st.expander(f"🏠 {group_name}（{len(members)}プラン）", expanded=has_current):
            for pid, pinfo in members:
                is_current = (pid == current_pid)
                border_color = "#2563eb" if is_current else "#e2e8f0"
                bg = "#eff6ff" if is_current else "#ffffff"
                badge = ('<span style="background:#2563eb;color:#fff;font-size:0.72rem;'
                         'font-weight:700;padding:2px 10px;border-radius:4px;margin-left:0.5rem;">'
                         '表示中</span>') if is_current else ''
                plan = project_plan(pinfo)
                # 変更見積（別プラン）は入力したプラン名を見出しにし、元見積名は小さく添える
                # （2026-08-04 ご指摘: 元見積名の後ろに連結すると、どの変更か分からない）
                title = _html.escape(project_display_label(pinfo))
                base_line = (f'元の見積: {_html.escape(str(pinfo.get("name", "")))}<br>'
                             if plan else '')
                st.markdown(
                    f'<div style="background:{bg};border:1.5px solid {border_color};border-radius:10px;'
                    f'padding:0.8rem 1.2rem;margin-bottom:0.5rem;box-shadow:0 1px 3px rgba(0,0,0,0.04);">'
                    f'<span style="font-weight:700;font-size:1rem;color:#1e3a5f;">{title}</span>'
                    f'{badge}<br>'
                    f'<span style="font-size:0.8rem;color:#64748b;">{base_line}登録: {pinfo.get("created", "-")}'
                    f'　ファイル: {pinfo.get("file_name", "-")}</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
                col_a, col_b, col_c, col_d = st.columns([2, 1.4, 1.4, 1])
                with col_b:
                    if not is_current:
                        if st.button("この案件を開く", key=f"projlist_open_{pid}",
                                     use_container_width=True, type="primary"):
                            st.session_state['current_project'] = pid
                            if get_project_state('cad_data') is None:
                                restore_fn(pid)
                            st.rerun()
                with col_c:
                    if st.button("プランを複製", key=f"projlist_dup_{pid}",
                                 use_container_width=True,
                                 help="同じCADデータ・修正内容のまま、仕様違いの見積を作ります"):
                        new_pid = duplicate_project(pid, st.session_state['projects'], "")
                        st.session_state['current_project'] = new_pid
                        restore_fn(new_pid)
                        _flash("プランを複製しました。仕様を変更して比較できます。")
                        st.rerun()
                with col_d:
                    if st.button("削除", key=f"projlist_del_{pid}",
                                 use_container_width=True, type="secondary"):
                        # CADファイル等（ローカル＋クラウド）も削除
                        delete_project_storage(pid)
                        for k in list(st.session_state.keys()):
                            if k.startswith(f"proj_{pid}_"):
                                del st.session_state[k]
                        del st.session_state['projects'][pid]
                        save_project_list(st.session_state['projects'])
                        remaining = list(st.session_state['projects'].keys())
                        st.session_state['current_project'] = remaining[0] if remaining else ''
                        if st.session_state['current_project']:
                            restore_fn(st.session_state['current_project'])
                        st.rerun()

                with st.expander("名前を変更", expanded=False):
                    with st.form(f"rename_form_{pid}"):
                        rn_c1, rn_c2, rn_c3 = st.columns(3)
                        new_name = rn_c1.text_input("案件名", value=pinfo.get('name', ''),
                                                    key=f"rn_name_{pid}")
                        new_group = rn_c2.text_input("お施主様（グループ）",
                                                     value=project_group(pinfo),
                                                     key=f"rn_grp_{pid}",
                                                     help="同じ名前にした案件が1つのツリーにまとまります")
                        new_plan = rn_c3.text_input("プラン名", value=plan,
                                                    key=f"rn_plan_{pid}",
                                                    placeholder="例: A-1 標準仕様")
                        if st.form_submit_button("保存", type="primary"):
                            pinfo['name'] = new_name.strip() or pinfo.get('name', '')
                            pinfo['group'] = new_group.strip()
                            pinfo['plan'] = new_plan.strip()
                            save_project_list(st.session_state['projects'])
                            _flash("案件名を変更しました。")
                            st.rerun()

    st.markdown("")
    st.markdown(
        '<div class="info-box">新しいCADファイルをアップロードすると新規案件として自動登録されます。'
        'サイドバーのドロップダウンからも案件を切り替えできます。</div>',
        unsafe_allow_html=True,
    )


def main():
    global _NOTICE_BOX
    _NOTICE_BOX = None   # 通知枠は見出しの直後に作る（下記）
    # 簡易アクセス制限（Secretsに APP_PASSCODE を設定した場合のみ有効）
    passcode = cloud_store._get_secret("APP_PASSCODE")
    if passcode and not st.session_state.get('_authed'):
        st.markdown("### 日本住建株式会社　見積AIシステム")
        code_input = st.text_input("アクセスコードを入力してください",
                                   type="password", key="passcode_input")
        if st.button("ログイン", type="primary"):
            if code_input == passcode:
                st.session_state['_authed'] = True
                st.rerun()
            else:
                st.error("アクセスコードが正しくありません。")
        st.stop()

    # ヘッダー
    st.markdown("""
    <div class="main-header">
        <h1>日本住建株式会社　見積AIシステム</h1>
        <p>ARCHITREND ZERO 数量データ &rarr; 概算見積書 &rarr; ANDPAD 工務予算（材工分離）</p>
    </div>
    """, unsafe_allow_html=True)

    base_dir = os.path.dirname(os.path.abspath(__file__))

    # 通知枠（常設）。メッセージの有無でタブより前の要素数が変わると、Streamlit がタブ部品を作り直して
    # 先頭の「案件一覧」に戻ってしまう（2026-11-19 ご指摘）。常に1枠を置き、メッセージ・警告はこの中に出す
    _NOTICE_BOX = st.container()
    # 直前の操作結果（rerunを跨いだ成功/警告メッセージ）を表示
    _render_flash()

    # クラウド接続障害時はセッション中ずっとバナーを表示する
    if st.session_state.get('_cloud_degraded'):
        _NOTICE_BOX.warning(
            "クラウド保存に接続できないため、一時的にローカル保存で動作しています。"
            "この間の変更はアプリ再起動時に失われる可能性があります。"
            f"（{st.session_state.get('_cloud_error_msg', '')}）"
        )

    # 自動保存：rerunの度に現在の案件データを永続化
    if st.session_state.get('current_project') and st.session_state.get('projects_loaded'):
        persist_project_mods()

    # 案件管理の初期化（ファイルから復元）
    if 'projects_loaded' not in st.session_state:
        st.session_state['projects'] = load_project_list()
        st.session_state['current_project'] = ''
        # 最初の案件を選択して復元（他案件は切替時に遅延復元し、起動時の通信を抑える）
        if st.session_state['projects']:
            first_id = list(st.session_state['projects'].keys())[0]
            st.session_state['current_project'] = first_id
            restore_project_to_session(first_id)
        # 旧グローバルfeedbacks.jsonがあれば案件別に移行
        migrate_global_feedbacks(st.session_state['projects'], base_dir)
        st.session_state['projects_loaded'] = True

    if 'projects' not in st.session_state:
        st.session_state['projects'] = {}
    if 'current_project' not in st.session_state:
        st.session_state['current_project'] = ''

    # サイドバー
    with st.sidebar:
        st.markdown("""
        <div style="text-align:center; padding:0.8rem 0 1rem 0; border-bottom:1px solid #334155; margin-bottom:1rem;">
            <div style="font-size:0.75rem; color:#94a3b8; letter-spacing:0.06em;">日本住建株式会社</div>
            <div style="font-size:1rem; font-weight:700; color:#e2e8f0; margin-top:2px;">見積AIシステム</div>
        </div>
        """, unsafe_allow_html=True)

        # 案件管理セクション
        st.markdown("##### 案件管理")
        projects = st.session_state['projects']

        if projects:
            # お施主様 → プラン の2段で選ぶ（仕様違いを並行して持てるようにするため）
            tree = project_tree(projects)
            group_names = list(tree.keys())
            cur_pid = st.session_state['current_project']
            cur_group = project_group(projects.get(cur_pid, {})) if cur_pid in projects else group_names[0]
            # 反映・複製・「この案件を開く」などプログラム側で案件が切り替わったときは、
            # 選択欄の保持値を追従させる（追従しないと選択欄の旧値で元の案件に戻されてしまう）
            if st.session_state.get('_selector_synced_pid') != cur_pid and cur_pid in projects:
                st.session_state['project_group_selector'] = cur_group
                st.session_state['project_selector'] = cur_pid
                st.session_state['_selector_synced_pid'] = cur_pid
            selected_group = st.selectbox(
                "お施主様を選択",
                group_names,
                index=group_names.index(cur_group) if cur_group in group_names else 0,
                key="project_group_selector",
            )
            proj_options = [pid for pid, _ in tree.get(selected_group, [])]
            current_idx = proj_options.index(cur_pid) if cur_pid in proj_options else 0
            # 表示はプラン名のみ。同じ名前が並ぶときだけ元見積名も併記して区別する
            opt_labels = {pid: project_label(projects[pid]) for pid in proj_options}
            dup_labels = {lb for lb in opt_labels.values() if list(opt_labels.values()).count(lb) > 1}
            selected_proj = st.selectbox(
                "案件（プラン）を選択",
                proj_options,
                index=current_idx,
                format_func=lambda x: (project_full_label(projects[x])
                                       if opt_labels[x] in dup_labels else opt_labels[x]),
                key="project_selector",
                help="同じお施主様で仕様違いの見積を持てます。追加は案件一覧タブの「プランを複製」から。",
            )
            if selected_proj != st.session_state['current_project']:
                # 現在の案件を保存してから切り替え
                persist_project_mods()
                st.session_state['current_project'] = selected_proj
                st.session_state['_selector_synced_pid'] = selected_proj
                # 切り替え先のデータがsession_stateになければ復元
                if get_project_state('cad_data') is None:
                    restore_project_to_session(selected_proj)
                st.rerun()

            # 案件削除
            if st.button("この案件を削除", use_container_width=True, type="secondary"):
                pid = st.session_state['current_project']
                # ファイル削除（ローカル＋クラウド）
                delete_project_storage(pid)
                # session_state削除
                keys_to_del = [k for k in list(st.session_state.keys()) if k.startswith(f"proj_{pid}_")]
                for k in keys_to_del:
                    del st.session_state[k]
                del st.session_state['projects'][pid]
                save_project_list(st.session_state['projects'])
                remaining = list(st.session_state['projects'].keys())
                st.session_state['current_project'] = remaining[0] if remaining else ''
                if st.session_state['current_project']:
                    restore_project_to_session(st.session_state['current_project'])
                st.rerun()

        st.divider()

        st.markdown("##### 物件情報")
        owner_name = st.text_input("施主名", placeholder="例: 山田太郎",
                                    value=get_project_state('owner_name', ''),
                                    key="sidebar_owner")
        location = st.text_input("工事場所", placeholder="例: 愛知県安城市",
                                  value=get_project_state('location', ''),
                                  key="sidebar_location")
        estimate_no = st.text_input("見積番号", placeholder="例: 25-2601-001",
                                     value=get_project_state('estimate_no', ''),
                                     key="sidebar_estimate_no")

        # 入力値を案件stateに保存
        if st.session_state['current_project']:
            set_project_state('owner_name', owner_name)
            set_project_state('location', location)
            set_project_state('estimate_no', estimate_no)

        st.divider()
        st.markdown("##### オプション")
        include_adjustment = st.checkbox(
            "調整分（●33）を含める",
            value=get_project_state('include_adjustment', True),
            help="見積調整項目（建材・下地材/大工手間 各475,000円、発注0円）。実績見積では標準的に計上されます。")
        if st.session_state['current_project']:
            set_project_state('include_adjustment', include_adjustment)
        include_solar = st.checkbox(
            "太陽光発電を含める",
            value=get_project_state('include_solar', False),
            help="太陽光本体＋対応分電盤＋HEMS一式を計上します。CADの条件フラグは実仕様と食い違う事例が多いため、採用時に手動でONにしてください（参考: 約100万円〜、機種により約220万円）。")
        if st.session_state['current_project']:
            set_project_state('include_solar', include_solar)
        include_custom_furniture = st.checkbox(
            "造作家具の概算含みを計上する",
            value=bool(get_project_state('include_custom_furniture', False)),
            help="造作収納・カウンター類（脱衣カウンター・トイレ収納等）の概算です。"
                 "大工・建具屋の手作り特殊品で図面から拾えないため既定はOFFです。"
                 "採用が決まっている場合のみONにしてください。")
        if st.session_state['current_project']:
            set_project_state('include_custom_furniture', include_custom_furniture)
        _cad_for_miraie = get_project_state('cad_data')
        if _cad_for_miraie is not None:
            _miraie_n = miraie_standard_count(_cad_for_miraie.total_floor_area())
            st.caption(
                f"制震ダンパー（ミライエ）: {_miraie_n}本を自動計上 "
                f"（延床{_cad_for_miraie.total_floor_area():.1f}㎡。"
                "140㎡以下=4本、超過70㎡ごとに+2本）")
        safety_rate_pct = st.number_input(
            "概算安全率（+%）", min_value=0.0, max_value=10.0, step=0.5,
            value=float(get_project_state('safety_rate_pct', DEFAULT_SAFETY_RATE_PCT)),
            help="CADに現れない打合せ造作・グレードアップ・現場条件で実績が上振れするため、"
                 "工事費計に対する予備費を「25 概算調整」として計上します。"
                 f"実績8物件の検証では+{DEFAULT_SAFETY_RATE_PCT:g}%で全物件が実績以上（+0.9〜+4.2%）になります。"
                 "0にすると計上しません。")
        if st.session_state['current_project']:
            set_project_state('safety_rate_pct', safety_rate_pct)

        # 案件保存ボタン
        if st.session_state['current_project']:
            st.divider()
            if st.button("案件データを保存", use_container_width=True, type="primary"):
                persist_project_mods()
                save_project_list(st.session_state['projects'])
                st.toast("案件データを保存しました")

        st.divider()
        use_sample = st.button("サンプルデータで試す",
                                help="古居様邸のデータで動作確認", use_container_width=True)

        # 保存モード表示（クラウド永続化の有効/無効を画面上で確認できるようにする）
        if _cloud_ok():
            st.caption("💾 データ保存: クラウド永続化 有効")
        else:
            st.caption("⚠️ データ保存: 一時保存（再起動で消える場合があります）")
        st.caption("build 2026-11-29.3")

    # 単価マスタ読み込み
    csv_path = os.path.join(base_dir, "tankamaster_updated.csv")

    if not os.path.exists(csv_path):
        st.error("単価マスタファイル (tankamaster_updated.csv) が見つかりません。")
        return

    prices = load_unit_prices(csv_path)

    # ファイルアップロード
    uploaded_file = st.file_uploader(
        "CAD数量データ（TXTファイル）をアップロード（新規案件として登録）",
        type=['txt', 'TXT'],
        help="ARCHITREND ZEROから出力されたShift-JIS形式の数量データTXTファイル",
    )

    # サンプルデータ処理
    if use_sample:
        sample_path = os.path.join(base_dir, "16-古居徹朗様・古居百恵様邸新築工事【数量データ】.TXT")
        if os.path.exists(sample_path):
            cad_data = load_cad_file(sample_path)
            proj_id = "sample_furui"
            st.session_state['projects'][proj_id] = {
                'name': '古居様邸（サンプル）',
                'file_name': 'サンプルデータ',
                'created': now_jst().strftime('%Y-%m-%d %H:%M'),
            }
            save_project_list(st.session_state['projects'])
            st.session_state['current_project'] = proj_id
            set_project_state('cad_data', cad_data)
            set_project_state('file_name', "古居様邸サンプルデータ")
            set_project_state('owner_name', '古居徹朗')
            # CADファイルも保存
            with open(sample_path, 'rb') as f:
                save_cad_file(proj_id, f.read())
            persist_project_mods()
            st.rerun()
        else:
            st.warning("サンプルデータファイルが見つかりません。")
            return

    if uploaded_file is not None:
        file_bytes = uploaded_file.read()
        try:
            cad_data = load_cad_from_bytes(file_bytes)
        except Exception:
            st.error("ファイルの読み込みに失敗しました。ARCHITREND ZEROから出力された数量データTXTファイルかご確認ください。")
            st.stop()
        if not cad_data.rooms:
            st.error(
                "部屋データが見つかりませんでした。アップロードされたファイルが【数量データ】のTXTファイルかご確認ください。"
                "（【積算データ】や他の形式のファイルは読み込めません）")
            st.stop()
        # ファイル名ベースのプロジェクトID（安全な文字列に変換）
        safe_name = uploaded_file.name.replace(' ', '_').replace('/', '_').replace('\\', '_')
        proj_id = f"upload_{safe_name}"
        # 同名ファイルが既にあるか確認
        existing = [pid for pid, p in projects.items()
                    if p.get('file_name') == uploaded_file.name]
        if existing:
            proj_id = existing[0]
        st.session_state['projects'][proj_id] = {
            'name': cad_data.property_name or uploaded_file.name,
            'file_name': uploaded_file.name,
            'created': now_jst().strftime('%Y-%m-%d %H:%M'),
        }
        save_project_list(st.session_state['projects'])
        st.session_state['current_project'] = proj_id
        set_project_state('cad_data', cad_data)
        set_project_state('file_name', uploaded_file.name)
        # CADファイルを永続化
        save_cad_file(proj_id, file_bytes)
        persist_project_mods()
        st.rerun()

    # データがロードされている場合
    cad_data = get_project_state('cad_data')

    # --- 案件一覧タブは常に表示、見積タブはデータがある場合のみ ---
    if cad_data is None:
        # データ未選択: 案件一覧のみ表示
        tab_projects_only, = st.tabs(["案件一覧"])
        with tab_projects_only:
            _render_project_list_tab(projects, restore_project_to_session)
        return

    # 案件バー表示（案件が1件になって消えてもタブの位置がずれないよう、枠は常に置く。2026-11-19 ご指摘の対策と同じ）
    project_bar = st.container()
    if len(st.session_state['projects']) > 1:
        badges = []
        for pid, pinfo in st.session_state['projects'].items():
            cls = "project-badge project-badge-active" if pid == st.session_state['current_project'] else "project-badge"
            badges.append(f'<span class="{cls}">{_html.escape(project_full_label(pinfo))}</span>')
        project_bar.markdown(f'<div class="project-bar">{"".join(badges)}</div>', unsafe_allow_html=True)

    # 設備マスターの反映（案件の設備選択で単価を上書き）
    equip_master = get_equipment_master(prices)
    prices_effective = equipment_db.apply_equipment(
        prices, equip_master, get_project_state('equipment'))

    # 見積計算（ベース）
    estimate_base = calculate_estimate(
        cad_data, prices_effective,
        owner_name=owner_name,
        location=location,
        estimate_no=estimate_no,
        include_adjustment=include_adjustment,
        include_solar=include_solar,
        safety_rate=safety_rate_pct / 100.0,
        include_custom_furniture=include_custom_furniture,
    )

    # 修正の初期化と適用
    mods = get_project_state('mods')
    if mods is None:
        mods = {'overrides': {}, 'deleted': set(), 'new_items': []}
        set_project_state('mods', mods)

    estimate = copy.deepcopy(estimate_base)
    if mods['overrides'] or mods['deleted'] or mods['new_items']:
        apply_modifications(estimate, mods)

    # 粗利率調整の適用
    target_profit = get_project_state('target_profit_rate')
    if target_profit is not None:
        target_rate = target_profit / 100.0
        estimate = apply_profit_rate_adjustment(estimate, target_rate)

    # ANDPAD変換
    andpad_budget = convert_to_andpad(estimate)

    # ANDPAD材工分離の修正適用
    andpad_mods = get_project_state('andpad_mods')
    if andpad_mods is None:
        andpad_mods = {}
        set_project_state('andpad_mods', andpad_mods)
    andpad_items_by_key = {it.stable_key: it for it in andpad_budget.items}
    # 保存時から明細の名称・金額が変わって反映していない修正（黙って消さず、画面で知らせて分け直せるようにする）
    andpad_stale = {}
    andpad_orphans = {}     # 明細が見つからない（削除・名称変更などで別の明細になった）保存データ
    andpad_applied = 0
    for mod_key, amod in list(andpad_mods.items()):
        if not isinstance(amod, dict):
            continue
        item = None
        if mod_key in andpad_items_by_key:
            item = andpad_items_by_key[mod_key]
            # 保存時と明細内容が変わっていたら適用しない（誤適用防止）
            if amod.get('item_name') and amod['item_name'] != item.item_name:
                andpad_orphans[mod_key] = amod
                continue
            if 'base_total' in amod and amod['base_total'] != item.total_cost:
                andpad_stale[mod_key] = {'amod': amod, 'item': item}
                continue
        elif mod_key.isdigit():
            # 旧・位置インデックスキー（旧バージョンの保存データ）
            idx = int(mod_key)
            if idx < len(andpad_budget.items):
                item = andpad_budget.items[idx]
        else:
            andpad_orphans[mod_key] = amod
            continue
        if item is None:
            continue
        andpad_applied += 1

        if 'allocs' in amod:
            item.allocations = [
                ANDPADAllocation(
                    vendor=a['vendor'], kind=a['kind'],
                    amount=int(a['amount']), note=a.get('note', ''),
                    name=a.get('name', '') or '', summary=a.get('summary', '') or '',
                )
                for a in amod['allocs']
            ]
        else:
            # 旧形式（material_cost/labor_cost/vendor）からの移行。
            # 旧UIでは明細全体（材・工とも）が指定の発注先に集計されていた
            vendor = amod.get('vendor') or item.vendor
            new_allocs = []
            if amod.get('material_cost', 0) != 0:
                new_allocs.append(ANDPADAllocation(vendor, '材', int(amod['material_cost'])))
            if amod.get('labor_cost', 0) != 0:
                new_allocs.append(ANDPADAllocation(vendor, '工', int(amod['labor_cost'])))
            if not new_allocs:
                new_allocs.append(ANDPADAllocation(vendor, '材', 0))
            item.allocations = new_allocs

    current_pid = st.session_state.get('current_project', '')

    def _render_proposals_review(kp: str = "", default_new_plan: bool = True):
        """AIが読み取った変更案の確認・修正・反映（打合せ変更タブと、各ページの「AIに指示」で同じもの）。

        kp はウィジェットのキーの前置き（打合せ変更タブは空＝従来のキーのまま。2026-11-28 どのページからでも同じ機能）。
        """
        proposals = get_project_state('ai_proposals')
        if proposals:
            st.markdown("---")
            st.markdown(f"##### 抽出された変更案（{len(proposals)}件）— 内容を修正してから反映できます")
            conf_mark = {'high': '🟢 高', 'medium': '🟡 中', 'low': '🔴 低'}
            # 提案書由来の変更案は内容の偽装リスクがあるため初期チェックを
            # 付けない（音声指示のみ高確度を初期チェック）
            src_now = get_project_state('ai_proposals_src', '')
            default_check_ok = src_now.startswith(('音声', 'AIへの指示'))   # 自分で話した・打った指示は高確度を初期チェック
            if not default_check_ok:
                st.caption("⚠️ 書類から抽出した変更案です。内容をご確認のうえ、反映するものにチェックしてください。")
            st.caption(
                "読み取りが正しくない行は、品名・変更後の内容・金額を"
                "この表で直してから反映してください。"
                "金額が空欄（0円）の「追加」は見積の行にせず、打合せメモとして変更履歴にのみ記録します。")

            ctype_label = {'price': '単価変更', 'quantity': '数量変更',
                           'add': '追加', 'remove': '削除', 'spec': '仕様変更'}
            label_to_ctype = {v: k for k, v in ctype_label.items()}
            # 表（data_editor）を作り直すための世代番号。全て選択／全て解除や
            # 変更案の再抽出で +1 して、古い編集状態を引きずらないようにする
            editor_epoch = int(get_project_state('ai_proposals_epoch', 0) or 0)
            prop_rows = []
            for p in proposals:
                # 変更の種類ごとに数字の読み方を変える（仕様変更のサイズ数字を金額にしない）。
                # 金額は整数の『金額(円)』、数量は小数のまま『数量』に入れる（30.5m を 30 にしない）
                init_vals = proposal_table_values(p)
                prop_rows.append({
                    '反映': (bool(p['apply']) if isinstance(p.get('apply'), bool)
                             else bool(default_check_ok and p.get('confidence') == 'high')),
                    '工事種別': p.get('category', ''),
                    '品名': p.get('item_name', ''),
                    '変更の種類': ctype_label.get(p.get('change_type'), '仕様変更'),
                    '変更後の内容': p.get('proposed', ''),
                    '金額(円)': init_vals['金額(円)'],
                    '数量': init_vals['数量'],
                    '読み取り': conf_mark.get(p.get('confidence'), '⚪'),
                    '根拠': p.get('reason', ''),
                })
            edited_props = st.data_editor(
                pd.DataFrame(prop_rows),
                key=f"{kp}prop_editor_{current_pid}_{len(proposals)}_{editor_epoch}",
                use_container_width=True, hide_index=True,
                column_config={
                    '反映': st.column_config.CheckboxColumn('反映', width='small'),
                    '変更の種類': st.column_config.SelectboxColumn(
                        '変更の種類', options=list(ctype_label.values()), width='small'),
                    '金額(円)': st.column_config.NumberColumn(
                        '金額(円)', min_value=0, step=100, format='localized',
                        help="単価変更・仕様変更・追加の金額。増減額（差額 +85,000円 など）は空欄のまま反映すると今の単価に足し引きします"),
                    '数量': st.column_config.NumberColumn(
                        '数量', min_value=0.0, step=0.01, format='%g', help="数量変更の数量（小数可）"),
                    '読み取り': st.column_config.TextColumn('読み取り', width='small'),
                    '根拠': st.column_config.TextColumn('根拠', width='large'),
                },
                disabled=['読み取り'],
            )
            # 反映チェックの一括操作（2026-08-04 ご指摘）。表で直した品名・金額などを
            # 変更案へ書き戻してから表を作り直すので、修正内容は失われない
            bulk_apply = None
            sel_c1, sel_c2, _sel_sp = st.columns([1, 1, 4])
            with sel_c1:
                if st.button("全て選択", key=f"{kp}btn_props_select_all"):
                    bulk_apply = True
            with sel_c2:
                if st.button("全て解除", key=f"{kp}btn_props_clear_all"):
                    bulk_apply = False
            if bulk_apply is not None:
                set_project_state('ai_proposals', merge_proposal_edits(
                    proposals, edited_props.to_dict('records'), label_to_ctype,
                    apply_all=bulk_apply))
                set_project_state('ai_proposals_epoch', editor_epoch + 1)
                st.rerun()

            checked = []
            for ri, row in enumerate(edited_props.to_dict('records')):
                if not row.get('反映'):
                    continue
                # 数字の列を触っていなければ、直した内容・種類から読み直す（2026-11-12 反証）
                checked.append(proposal_from_row(proposals[ri] if ri < len(proposals) else {}, row,
                                                 label_to_ctype))

            # 反映先: 元の見積を守るため、既定では変更見積（別プラン）を作る
            st.markdown("")
            to_new_plan = st.checkbox(
                "元の見積は変えず、変更見積（別プラン）を作成して反映する",
                value=default_new_plan,
                key=(f"{kp}props_to_new_plan_{editor_epoch}" if kp else "props_to_new_plan"),
                help="ONにすると現在の見積を複製した新しいプランに反映します。"
                     "元の見積はそのまま残り、案件一覧のツリーで並べて比較できます。")
            plan_default = f"打合せ変更 {now_jst().strftime('%m/%d %H:%M')}"
            new_plan_name = st.text_input(
                "変更見積のプラン名", value=plan_default,
                key=f"{kp}props_plan_name") if to_new_plan else ""

            col_a, col_b = st.columns([1, 1])
            with col_a:
                if st.button(f"選択した{len(checked)}件を反映", type="primary",
                             disabled=not checked, key=f"{kp}btn_apply_props"):
                    src = get_project_state('ai_proposals_src', 'AI変更')
                    src_pid = current_pid

                    # 金額のない「追加」は見積行にせず打合せメモへ回す
                    to_apply, memos = [], []
                    for p in checked:
                        if p['change_type'] == 'add' and not proposal_value('add', p['proposed'], p['amount']):
                            memos.append(f"{p['item_name']}: {p['proposed'] or p['reason']}")
                        else:
                            to_apply.append(p)

                    # 反映先の決定（別プラン or 現在の見積）
                    if to_new_plan:
                        persist_project_mods()  # 現在の状態を保存してから複製
                        target_pid = duplicate_project(
                            src_pid, st.session_state['projects'],
                            new_plan_name or plan_default)
                        st.session_state['current_project'] = target_pid
                        restore_project_to_session(target_pid)
                        target_mods = st.session_state.get(f"proj_{target_pid}_mods")
                        if not target_mods:
                            target_mods = {'overrides': {}, 'deleted': set(),
                                           'new_items': []}
                        if isinstance(target_mods.get('deleted'), list):
                            target_mods['deleted'] = set(target_mods['deleted'])
                    else:
                        target_pid = src_pid
                        target_mods = mods

                    applied, failed, unread = [], [], []
                    for p in to_apply:
                        desc = _apply_ai_proposal(estimate_base, target_mods, p)
                        if desc:
                            applied.append(desc)
                        elif (p.get('change_type') in ('quantity', 'price')
                              and _find_estimate_item(estimate_base, p.get('category', ''), p.get('item_name', ''))):
                            # 明細は見つかったが、数字が読めなかった（2026-11-12 反証: 理由を出し分ける）
                            unread.append(f"{p.get('category', '')}/{p.get('item_name', '')}")
                        else:
                            failed.append(f"{p.get('category', '')}/{p.get('item_name', '')}")

                    if applied or memos:
                        st.session_state[f"proj_{target_pid}_mods"] = target_mods
                        # 変更履歴フックのスナップショットを先に更新し、
                        # 「手動修正」としての二重記録を防いだうえで
                        # 正しい種別（音声変更/提案書反映）で記録する
                        snap = json.dumps(_convert_sets({
                            'overrides': target_mods.get('overrides', {}),
                            'deleted': target_mods.get('deleted', set()),
                            'new_items': target_mods.get('new_items', []),
                        }), ensure_ascii=False, sort_keys=True)
                        st.session_state[f'_mods_logged_{target_pid}'] = snap
                        persist_project_mods()
                        if applied:
                            append_project_changelog(
                                target_pid, src.split('（')[0], ' / '.join(applied[:10]))
                        for memo in memos:
                            append_project_changelog(target_pid, '打合せメモ', memo)

                    # 変更案は複製元・複製先の両方でクリアする
                    st.session_state[f"proj_{src_pid}_ai_proposals"] = None
                    st.session_state[f"proj_{src_pid}_ai_transcript"] = ''
                    st.session_state[f"proj_{target_pid}_ai_proposals"] = None
                    st.session_state[f"proj_{target_pid}_ai_transcript"] = ''
                    if failed:
                        _flash("対象の明細を特定できず反映できなかった変更: " + " / ".join(failed), "warning")
                    if unread:
                        _flash("数量・金額を読み取れず反映できなかった変更（表の『数量』『金額(円)』に入れてから反映してください）: "
                               + " / ".join(unread), "warning")
                    if memos:
                        _flash(f"金額のない{len(memos)}件は見積行にせず、打合せメモとして変更履歴に記録しました。", "info")
                    if applied:
                        where = (f"変更見積「{new_plan_name or plan_default}」"
                                 if to_new_plan else "この見積")
                        _flash(f"{len(applied)}件を{where}に反映しました（変更履歴に記録済み）。")
                    st.rerun()
            with col_b:
                if st.button("変更案をクリア", key=f"{kp}btn_clear_props"):
                    set_project_state('ai_proposals', None)
                    st.rerun()

    # ===== どのページからでも「修正・AIへの指示・学習」（2026-11-28 菰田様の差し戻し:
    #       どのページからでも修正やAIへの指示などができるように同じ機能をつけてください） =====
    ASSIST_MODE_FIX = "明細を直す・行を追加する"
    ASSIST_MODE_AI = "AIに指示する"
    ASSIST_MODE_TEACH = "AIに教える（学習）"
    TEACH_KIND_FIX = "AIの金額が違う（正しい数量・金額を教える）"
    TEACH_KIND_EXCLUDE = "不要（AIが計上したが要らない）"
    TEACH_SCOPE_GLOBAL = "全案件共通（ほかの案件にも「AI要修正」と出て、弊社へ修正依頼として届きます）"
    TEACH_SCOPE_PROJECT = "この案件のみ"

    def _assist_items(m: dict | None = None) -> dict:
        """直す・教える対象の明細（見積修正と同じ内容）。キーは元の明細 'cat_idx'／追加した行 'new_j'"""
        m = mods if m is None else m
        opts = {}
        deleted = m.get('deleted', set()) or set()
        overrides = m.get('overrides', {}) or {}
        for cat in estimate_base.categories:
            if cat.no == 22:
                continue
            for i, it in enumerate(cat.items):
                k = f"{cat.no}_{i}"
                if k in deleted or not it.name:
                    continue
                ov = overrides.get(k, {})
                opts[k] = {'cat_no': cat.no, 'cat_name': cat.name, 'name': ov.get('name', it.name),
                           'summary': ov.get('summary', it.summary) or '', 'unit': it.unit or '',
                           'quantity': float(ov.get('quantity', it.quantity) or 0),
                           'estimate_price': int(ov.get('estimate_price', it.estimate_price) or 0),
                           'order_price': int(ov.get('order_price', it.order_price) or 0),
                           'changed': bool(ov), 'is_new': False}
        for j, new in enumerate(m.get('new_items', []) or []):
            cat_name = next((c.name for c in estimate_base.categories if c.no == new.get('cat_no')), '')
            opts[f"new_{j}"] = {'cat_no': new.get('cat_no'), 'cat_name': cat_name, 'name': new.get('name', ''),
                                'summary': new.get('summary', '') or '', 'unit': new.get('unit', '') or '',
                                'quantity': float(new.get('quantity') or 0),
                                'estimate_price': int(new.get('estimate_price') or 0),
                                'order_price': int(new.get('order_price') or 0),
                                'changed': True, 'is_new': True}
        return opts

    def _assist_sig(o: dict) -> str:
        """明細の今の内容の印。入力欄のキーに付け、どこかで内容が変わったら入力欄を作り直す
        （Streamlit はキーが同じだと value= を無視するため、古い値で上書きしてしまう。2026-11-28 反証）"""
        raw = json.dumps([o['name'], o['summary'], o['quantity'], o['estimate_price'], o['order_price']],
                         ensure_ascii=False)
        return hashlib.md5(raw.encode('utf-8')).hexdigest()[:8]

    def _assist_label(opts: dict, k: str) -> str:
        o = opts[k]
        summ = f"（{o['summary']}）" if o['summary'] else ''
        mark = "　✚追加した行" if o['is_new'] else ("　✏修正済み" if o['changed'] else '')
        amount = int(o['quantity'] * o['estimate_price'])
        return (f"{int(o['cat_no'] or 0):02d} {o['cat_name']} / {o['name']}{summ}　"
                f"{o['quantity']:g}{o['unit']} × {o['estimate_price']:,}円 = {amount:,}円{mark}")

    def _assist_current_amount(k: str, o: dict) -> int:
        """今の見積（粗利率調整の後）でのこの明細の金額。実績比較・AI修正依頼と同じ金額で教える"""
        try:
            if k.startswith('new_'):
                j = int(k.split('_')[1])
                cat_no = o['cat_no']
                base_cat = next(c for c in estimate_base.categories if c.no == cat_no)
                kept = [i for i in range(len(base_cat.items)) if f"{cat_no}_{i}" not in (mods.get('deleted') or set())]
                pos = len(kept) + sum(1 for n in (mods.get('new_items') or [])[:j] if n.get('cat_no') == cat_no)
            else:
                cat_no, idx = (int(x) for x in k.split('_'))
                base_cat = next(c for c in estimate_base.categories if c.no == cat_no)
                kept = [i for i in range(len(base_cat.items)) if f"{cat_no}_{i}" not in (mods.get('deleted') or set())]
                pos = kept.index(idx)
            cur_cat = next(c for c in estimate.categories if c.no == cat_no)
            return int(cur_cat.items[pos].estimate_amount)
        except (StopIteration, ValueError, IndexError):
            return int(o['quantity'] * o['estimate_price'])

    def _assist_saved(msg: str, kind: str = "success"):
        # 見積修正タブの表・ANDPADの表の編集途中の状態を捨てて、新しい内容で作り直す
        for sk_ in [sk_ for sk_ in list(st.session_state.keys())
                    if str(sk_).startswith(("editor_", "andpad_editor_"))]:
            del st.session_state[sk_]
        persist_project_mods()   # 変更履歴（手動修正）にも記録される
        _flash(msg, kind)

    def _assist_register(o: dict, note: dict, lib_entry: dict | None, log_text: str):
        """「AIに教える」の登録（実績比較の「AIの金額が違う」「不要」と同じ辞書・同じ学習データ）"""
        key_ = special_note_key(o['cat_name'], o['name'], o['summary'])
        new_notes = dict(load_project_diff_notes(current_pid))
        new_notes[key_] = note
        save_project_diff_notes(current_pid, new_notes)
        if lib_entry is not None:
            update_diff_reason_library([{**lib_entry, 'key': note_library_key(key_)}])
        append_project_changelog(current_pid, 'AIに教える', log_text)

    # パネルのボタンは on_click で処理する（st.rerun() を使うと、後ろのタブの入力状態＝開いたパネル・
    # 選択・表の未反映の編集が捨てられる。2026-11-28 反証）。コールバックは次の実行の最初に動くので、
    # 画面全体が直した内容で描かれる
    def _cb_fix_apply(kp: str, k: str, sig: str, tab_label: str, prop_name_: str):
        m = get_project_state('mods')
        o = _assist_items(m).get(k) if m is not None else None
        if o is None or _assist_sig(o) != sig:
            _flash("明細の内容がほかの画面で変わったため反映しませんでした。表示し直した内容で、もう一度お試しください。", "warning")
            return
        ss = st.session_state
        new_name = ss.get(f"{kp}fix_name_{k}_{sig}", o['name'])
        new_name = new_name if (new_name or '').strip() else o['name']     # 全角空白は削らない（名称の照合が外れる）
        new_summary = ss.get(f"{kp}fix_summary_{k}_{sig}", o['summary']) or ''
        new_qty = float(ss.get(f"{kp}fix_qty_{k}_{sig}", o['quantity']) or 0)
        new_est = int(ss.get(f"{kp}fix_est_{k}_{sig}", o['estimate_price']) or 0)
        if ss.get(f"{kp}fix_link_{k}_{sig}", True):
            new_ord = (o['order_price'] if new_est == o['estimate_price']
                       else linked_order_price(o['estimate_price'], o['order_price'], new_est))
        else:
            new_ord = int(ss.get(f"{kp}fix_ord_{k}_{sig}", o['order_price']) or 0)
        new_vals = {'name': new_name, 'summary': new_summary, 'quantity': new_qty,
                    'estimate_price': new_est, 'order_price': new_ord}
        if (new_name == o['name'] and new_summary == o['summary'] and abs(new_qty - o['quantity']) < 1e-9
                and new_est == o['estimate_price'] and new_ord == o['order_price']):
            _flash("変更がありません。", "info")
            return
        if o['is_new']:
            m['new_items'][int(k.split('_')[1])].update(new_vals)
        else:
            ov = dict(m.setdefault('overrides', {}).get(k, {}))
            ov.update(new_vals)
            m['overrides'][k] = ov
        teach = (not o['is_new']) and bool(ss.get(f"{kp}fix_teach_{k}_{sig}"))
        if teach:
            q_changed = abs(new_qty - o['quantity']) >= 1e-9
            fix_cat = '数量拾いの差' if q_changed else ('単価差' if new_est != o['estimate_price'] else 'その他')
            ai_amt = _assist_current_amount(k, o)
            base_old = o['quantity'] * o['estimate_price']
            # 粗利率調整中は AI金額が調整後なので、直した金額も同じ調整をかけた金額で比べる（2026-11-28 反証）
            ok_amt = (int(round(ai_amt * (new_qty * new_est) / base_old)) if base_old
                      else int(new_qty * new_est))
            reason = (f"{tab_label}で修正: 数量 {o['quantity']:g} → {new_qty:g}、"
                      f"見積単価 {o['estimate_price']:,}円 → {new_est:,}円")
            note = make_fix_note(fix_cat, reason, 'global', {'AI金額': ai_amt, '実績金額': ok_amt},
                                 now_jst().strftime('%Y-%m-%d %H:%M'))
            o_new = {**o, 'name': new_name, 'summary': new_summary}   # 実績比較に出る今の名称で登録する
            _assist_register(o_new, note, {'item': new_name, 'category': note['category'],
                                           'reason': note['reason'], 'property': prop_name_,
                                           'diff': note['diff'], 'scope': 'global', 'fix': True,
                                           'project_id': current_pid},
                             f"AIの金額が違うとして登録: {new_name}（{fix_cat}・全案件共通）{reason}")
        _assist_saved(f"「{new_name}」を直しました" + ("（AIにも教えました）。" if teach else "。"))

    def _cb_fix_delete(k: str, sig: str):
        m = get_project_state('mods')
        o = _assist_items(m).get(k) if m is not None else None
        if o is None or _assist_sig(o) != sig:
            _flash("明細の内容がほかの画面で変わったため削除しませんでした。表示し直した内容で、もう一度お試しください。", "warning")
            return
        if o['is_new']:
            m['new_items'].pop(int(k.split('_')[1]))
            _assist_saved(f"追加した行「{o['name']}」を削除しました。")
        else:
            if not isinstance(m.get('deleted'), set):
                m['deleted'] = set(m.get('deleted') or [])
            m['deleted'].add(k)
            m.get('overrides', {}).pop(k, None)
            _assist_saved(f"「{o['name']}」を削除しました（見積修正タブで「削除」のチェックを外すと戻せます）。")

    def _cb_fix_revert(k: str):
        m = get_project_state('mods')
        if m is None or k not in (m.get('overrides') or {}):
            return
        name_ = m['overrides'][k].get('name', k)
        m['overrides'].pop(k, None)
        _assist_saved(f"「{name_}」を元の内容に戻しました。")

    def _cb_add_row(kp: str):
        ss = st.session_state
        name_ = ss.get(f"{kp}add_name", '') or ''
        qty_ = float(ss.get(f"{kp}add_qty", 1.0) or 0)
        if not name_.strip():
            _flash("名称を入れてください。", "error")
            return
        if qty_ <= 0:
            _flash("数量を0より大きくしてください。", "error")
            return
        est_ = int(ss.get(f"{kp}add_est", 0) or 0)
        m = get_project_state('mods')
        if m is None:
            return
        m.setdefault('new_items', []).append({
            'cat_no': int(ss.get(f"{kp}add_cat")), 'name': name_.strip(),
            'summary': _distinct_summary(ss.get(f"{kp}add_summary", '') or '', name_.strip()),
            'quantity': qty_, 'unit': (ss.get(f"{kp}add_unit") or '').strip() or '式',
            'estimate_price': est_, 'order_price': int(linked_order_price(0, 0, est_))})
        for f_ in ('add_name', 'add_summary', 'add_est'):      # 二重追加を防ぐため入力欄を空に戻す
            ss.pop(f"{kp}{f_}", None)
        _assist_saved(f"「{name_.strip()}」を追加しました。")

    def _cb_teach(kp: str, k: str, tab_label: str, prop_name_: str):
        o = _assist_items(get_project_state('mods') or {}).get(k)
        if o is None or o['is_new']:
            return
        ss = st.session_state
        kind = ss.get(f"{kp}teach_kind", TEACH_KIND_FIX)
        teach_note = (ss.get(f"{kp}teach_note", '') or '').strip()
        scope_ = 'project' if ss.get(f"{kp}teach_scope") == TEACH_SCOPE_PROJECT else 'global'
        scope_txt = 'この案件のみ' if scope_ == 'project' else '全案件共通'
        stamp = now_jst().strftime('%Y-%m-%d %H:%M')
        ai_amt = _assist_current_amount(k, o)
        if kind == TEACH_KIND_FIX:
            fix_cat = ss.get(f"{kp}teach_cat", FIX_REASON_OPTIONS[0])
            ok_amount = int(ss.get(f"{kp}teach_amount_{k}", 0) or 0)
            ok_amt = ok_amount if ok_amount > 0 else ai_amt
            note = make_fix_note(fix_cat, teach_note or f"{fix_cat}（{tab_label}から登録）", scope_,
                                 {'AI金額': ai_amt, '実績金額': ok_amt}, stamp)
            if ok_amount <= 0:
                note['diff'] = 0
            lib_e = (None if scope_ == 'project' else
                     {'item': o['name'], 'category': note['category'], 'reason': note['reason'],
                      'property': prop_name_, 'diff': note['diff'], 'scope': scope_, 'fix': True,
                      'project_id': current_pid})
            amt_txt = f" 正しい金額 {ok_amt:,}円（AI {ai_amt:,}円）" if ok_amount > 0 else ''
            _assist_register(o, note, lib_e,
                             f"AIの金額が違うとして登録: {o['name']}（{note['category']}・{scope_txt}）{amt_txt}"
                             + (f" 補足: {teach_note}" if teach_note else ''))
            _flash(f"「{o['name']}」を「AIの金額が違う」（{note['category']}・{scope_txt}）として登録しました。"
                   + ("弊社へ修正依頼として届きます。" if scope_ != 'project' else ''))
        else:
            reason_text = ss.get(f"{kp}teach_reason", EXCLUSION_REASONS[0]) + (f"：{teach_note}" if teach_note else "")
            note = {'category': EXCLUDED_CATEGORY, 'reason': reason_text, 'scope': scope_,
                    'diff': ai_amt, 'updated_at': stamp}
            _assist_register(o, note, {'item': o['name'], 'category': EXCLUDED_CATEGORY,
                                       'reason': reason_text, 'property': prop_name_,
                                       'diff': ai_amt, 'scope': scope_, 'project_id': current_pid},
                             f"不要（除外）として登録: {o['name']}（{reason_text}・{scope_txt}）")
            _flash(f"「{o['name']}」を「不要（除外）」として登録しました（{reason_text}）。")

    def _cb_teach_undo(k: str, prop_name_: str):
        o = _assist_items(get_project_state('mods') or {}).get(k)
        if o is None:
            return
        key_ = special_note_key(o['cat_name'], o['name'], o['summary'])
        new_notes = dict(load_project_diff_notes(current_pid))
        new_notes.pop(key_, None)
        save_project_diff_notes(current_pid, new_notes)
        withdrawn = library_keys_to_withdraw([key_], new_notes)
        if withdrawn:
            st.session_state.pop('_diff_lib', None)
            lib_now = load_diff_reason_library()
            lib_new = diff_library_remove(lib_now, withdrawn, prop_name_)
            if lib_new != lib_now:
                save_diff_reason_library(lib_new)
        append_project_changelog(current_pid, 'AIに教える', f"登録を取り下げ: {o['name']}")
        _flash(f"「{o['name']}」の登録を取り下げました。")

    def _render_assist_panel(tab_id: str, tab_label: str):
        kp = f"assist_{tab_id}_"
        with st.container(border=True):
            open_key = f"assist_open_{tab_id}"
            keep_widget_state(open_key)
            is_open = st.toggle("✏️ 修正・AIへの指示・学習（どのページからでも同じ機能が使えます）", key=open_key)
            remember_widget_state(open_key)
            if not is_open:
                return
            pinfo_ = st.session_state.get('projects', {}).get(current_pid, {})
            st.caption(f"対象の見積: {pinfo_.get('name', current_pid)}　— ここで直した内容は見積修正・見積明細・"
                       "ANDPAD材工分離などすべてのページに反映され、変更履歴に記録されます。")
            mode_opts = [ASSIST_MODE_FIX, ASSIST_MODE_AI, ASSIST_MODE_TEACH]
            keep_widget_state(f"{kp}mode", mode_opts)
            mode = st.radio("やること", mode_opts, horizontal=True, key=f"{kp}mode")
            remember_widget_state(f"{kp}mode")
            opts = _assist_items()
            prop_name_ = pinfo_.get('name', '')
            if mode == ASSIST_MODE_FIX:
                sub_opts = ["今の明細を直す", "行を追加する"]
                keep_widget_state(f"{kp}fix_sub", sub_opts)
                sub = st.radio("直し方", sub_opts, horizontal=True, key=f"{kp}fix_sub",
                               label_visibility="collapsed")
                remember_widget_state(f"{kp}fix_sub")
                if sub == "今の明細を直す":
                    if not opts:
                        st.info("直せる明細がありません。")
                        return
                    fix_labels = dedup_labels(list(opts), lambda x: _assist_label(opts, x))
                    keep_widget_state(f"{kp}fix_item", list(opts))
                    k = st.selectbox("直す明細（名前の一部を入れると絞り込めます）", list(opts),
                                     format_func=lambda x: fix_labels[x], key=f"{kp}fix_item")
                    remember_widget_state(f"{kp}fix_item")
                    o = opts[k]
                    sig = _assist_sig(o)
                    n1, n2 = st.columns(2)
                    n1.text_input("名称", value=o['name'], key=f"{kp}fix_name_{k}_{sig}")
                    n2.text_input("摘要", value=o['summary'], key=f"{kp}fix_summary_{k}_{sig}")
                    c1, c2, c3 = st.columns(3)
                    # 値引き・捻出などマイナスの明細があるので、単価に下限は付けない（2026-11-28 レビュー）
                    new_qty = c1.number_input(f"数量（{o['unit']}）" if o['unit'] else "数量",
                                              min_value=min(0.0, float(o['quantity'])),
                                              value=float(o['quantity']), step=0.01, format="%.2f",
                                              key=f"{kp}fix_qty_{k}_{sig}")
                    new_est = c2.number_input("見積単価（円）", value=int(o['estimate_price']), step=100,
                                              key=f"{kp}fix_est_{k}_{sig}")
                    link = st.checkbox("原価（発注単価）を見積単価に連動させる（今の粗利率のまま）", value=True,
                                       key=f"{kp}fix_link_{k}_{sig}")
                    if link:
                        new_ord = (o['order_price'] if int(new_est) == o['estimate_price']
                                   else linked_order_price(o['estimate_price'], o['order_price'], int(new_est)))
                        c3.metric("原価（発注単価）", f"{new_ord:,}円")
                    else:
                        new_ord = int(c3.number_input("原価（発注単価・円）", value=int(o['order_price']),
                                                      step=100, key=f"{kp}fix_ord_{k}_{sig}"))
                    st.caption(f"金額: {int(o['quantity'] * o['estimate_price']):,}円 → "
                               f"{int(float(new_qty) * int(new_est)):,}円（原価 {int(o['quantity'] * o['order_price']):,}円 → "
                               f"{int(float(new_qty) * new_ord):,}円）")
                    if not o['is_new']:
                        st.checkbox("この修正をAIに教える（全案件共通の「AIの金額が違う」として登録し、弊社へ修正依頼として届きます）",
                                    key=f"{kp}fix_teach_{k}_{sig}")
                    del_ok = True
                    if o['is_new']:
                        del_ok = st.checkbox("この追加した行を削除する（削除すると元に戻せません）",
                                             key=f"{kp}fix_delconfirm_{k}_{sig}")
                    b1, b2, b3 = st.columns(3)
                    b1.button("この内容で直す", key=f"{kp}fix_apply", type="primary",
                              on_click=_cb_fix_apply, args=(kp, k, sig, tab_label, prop_name_))
                    b2.button("この明細を削除", key=f"{kp}fix_delete", disabled=not del_ok,
                              on_click=_cb_fix_delete, args=(k, sig))
                    if not o['is_new'] and o['changed']:
                        b3.button("この明細を元に戻す", key=f"{kp}fix_revert", on_click=_cb_fix_revert, args=(k,))
                else:
                    cat_opts = [c for c in estimate_base.categories if c.no != 22]
                    st.selectbox("追加する工事種別", [c.no for c in cat_opts],
                                 format_func=lambda no: next(f"{c.no:02d} {c.name}" for c in cat_opts if c.no == no),
                                 key=f"{kp}add_cat")
                    a1, a2 = st.columns(2)
                    a1.text_input("名称", key=f"{kp}add_name", placeholder="例: カーポート")
                    a2.text_input("摘要", key=f"{kp}add_summary", placeholder="例: 2台用")
                    a3, a4, a5 = st.columns(3)
                    a3.number_input("数量", min_value=0.0, value=1.0, step=0.01, format="%.2f", key=f"{kp}add_qty")
                    a4.text_input("単位", value="式", key=f"{kp}add_unit")
                    add_est = a5.number_input("見積単価（円）", value=0, step=100, key=f"{kp}add_est")
                    st.caption(f"原価（発注単価）は粗利33%で {linked_order_price(0, 0, int(add_est)):,}円 にします"
                               "（あとから見積修正タブで直せます）。")
                    st.button("この行を追加", key=f"{kp}add_apply", type="primary", on_click=_cb_add_row, args=(kp,))
            elif mode == ASSIST_MODE_AI:
                try:
                    import ai_client as _ai
                except Exception as exc:
                    st.warning(f"AIモジュールを読み込めませんでした: {exc}")
                    return
                caps_ = _ai.ai_capabilities()
                if not caps_.get('text'):
                    st.info("AI機能を使うには ANTHROPIC_API_KEY の設定が必要です。")
                    return
                text_key = f"{kp}ai_text"
                if caps_.get('transcribe') and hasattr(st, 'audio_input'):
                    mic_ = st.audio_input("マイクで指示（話した内容を文字にします）", key=f"{kp}ai_mic")
                    if mic_ is not None and st.button("話した内容を文字にする", key=f"{kp}ai_transcribe"):
                        audio_ = mic_.read()
                        if len(audio_) > 25 * 1024 * 1024:
                            st.error(f"音声が大きすぎます（{len(audio_) / 1024 / 1024:.0f}MB）。文字起こしは25MBまでです。")
                        else:
                            try:
                                with st.spinner("文字起こし中..."):
                                    st.session_state[text_key] = _ai.transcribe_audio(audio_, "mic.wav")
                            except Exception as exc:
                                st.error(f"文字起こしに失敗しました: {exc}")
                pending = get_project_state('ai_proposals')
                if pending:
                    st.warning(f"未反映の変更案が{len(pending)}件あります（{get_project_state('ai_proposals_src', '')}）。"
                               "新しく読み取ると置き換わります。先に下で反映するか「変更案をクリア」してください。")
                instr = st.text_area("AIへの指示", key=text_key, height=90,
                                     placeholder="例: キッチンの見積単価を150万円に／エアコンを2台に減らして／カーポート2台用を追加 30万円")
                if st.button("AIに読み取らせる", key=f"{kp}ai_parse", type="primary"):
                    if not (instr or '').strip():
                        st.error("指示を入れてください。")
                    else:
                        try:
                            with st.spinner("指示を読み取り中..."):
                                props_ = _ai.parse_voice_command(instr, _estimate_summary_json(estimate))
                            if not props_:
                                # 何も読み取れなかったときは、未反映の変更案を消さない（2026-11-28 反証）
                                st.info("この指示から見積の変更点を特定できませんでした。言い方を変えてお試しください。")
                            else:
                                set_project_state('ai_proposals', props_)
                                set_project_state('ai_proposals_epoch',
                                                  int(get_project_state('ai_proposals_epoch', 0) or 0) + 1)
                                set_project_state('ai_proposals_src', f"AIへの指示（{tab_label}）")
                        except Exception as exc:
                            st.error(f"読み取りに失敗しました: {exc}")
                st.caption("読み取った変更案は下に出ます。内容を確かめて「反映」してください（打合せ変更タブと同じ変更案です。"
                           "自分で入れた指示は既定でこの見積を直し、提案書から読んだ変更案は別プランに反映します）。")
                # 提案書から読んだ変更案は、打合せ変更タブと同じく既定で別プランへ（元の見積を守る）
                _render_proposals_review(
                    kp, default_new_plan=str(get_project_state('ai_proposals_src', '') or '').startswith('提案書'))
            else:
                t_opts = {k_: v_ for k_, v_ in opts.items() if not v_['is_new']}   # 追加した行はAIの計上ではない
                if not t_opts:
                    st.info("教えられる明細がありません。")
                    return
                teach_labels = dedup_labels(list(t_opts), lambda x: _assist_label(t_opts, x))
                keep_widget_state(f"{kp}teach_item", list(t_opts))
                k = st.selectbox("教える明細（AIが計上した明細）", list(t_opts),
                                 format_func=lambda x: teach_labels[x], key=f"{kp}teach_item")
                remember_widget_state(f"{kp}teach_item")
                o = t_opts[k]
                key_ = special_note_key(o['cat_name'], o['name'], o['summary'])
                existing = load_project_diff_notes(current_pid).get(key_)
                if isinstance(existing, dict) and existing.get('category'):
                    label_ = (fix_note_label(existing) if existing.get('fix')
                              else f"{existing.get('category')}（{'この案件' if existing.get('scope') == 'project' else '全案件'}）")
                    st.info(f"登録済み: {label_}　{existing.get('reason', '')}")
                kind = st.radio("教える内容", [TEACH_KIND_FIX, TEACH_KIND_EXCLUDE], horizontal=True, key=f"{kp}teach_kind")
                if kind == TEACH_KIND_FIX:
                    t1, t2 = st.columns(2)
                    t1.selectbox("違いの種類", FIX_REASON_OPTIONS, key=f"{kp}teach_cat")
                    t2.number_input("正しい金額（円・わからなければ0のまま）", value=0, step=1000,
                                    key=f"{kp}teach_amount_{k}")
                else:
                    st.selectbox("不要の理由", EXCLUSION_REASONS, key=f"{kp}teach_reason")
                st.text_input("補足（任意）", key=f"{kp}teach_note",
                              placeholder="例: 共通仮設は敷地条件で毎回違う／平屋のため2階分は不要")
                st.radio("範囲", [TEACH_SCOPE_GLOBAL, TEACH_SCOPE_PROJECT], key=f"{kp}teach_scope")
                tb1, tb2 = st.columns(2)
                tb1.button("AIに教える", key=f"{kp}teach_apply", type="primary",
                           on_click=_cb_teach, args=(kp, k, tab_label, prop_name_))
                if isinstance(existing, dict):
                    tb2.button("この登録を取り下げる", key=f"{kp}teach_undo",
                               on_click=_cb_teach_undo, args=(k, prop_name_))

    # タブ構成（案件一覧を先頭に追加）
    (tab_proj, tab1, tab_mod, tab2, tab3, tab4,
     tab_actual, tab_meeting, tab_equip, tab_master, tab_pdf, tab_history, tab_fb) = st.tabs([
        "案件一覧", "見積概要", "見積修正", "見積明細", "ANDPAD材工分離", "CADデータ確認",
        "実績比較", "打合せ変更", "設備設定", "マスタ・対応表", "PDF見積（検証）", "変更履歴", "フィードバック"
    ])

    # ===== 案件一覧タブ =====
    with tab_proj:
        _render_assist_panel("proj", "案件一覧")
        _render_project_list_tab(projects, restore_project_to_session)

    # ===== タブ1: 見積概要 =====
    with tab1:
        _render_assist_panel("summary", "見積概要")
        st.markdown(f"**物件名：** {cad_data.property_name}　／　"
                    f"**構造：** {cad_data.structure}　／　"
                    f"**日付：** {cad_data.date}")

        st.markdown("")

        # メトリクス
        col1, col2, col3, col4 = st.columns(4, gap="medium")
        with col1:
            st.metric("見積金額（税込）", f"¥{estimate.total_estimate_incl_tax:,}")
        with col2:
            st.metric("税抜金額", f"¥{estimate.total_estimate_excl_tax:,}")
        with col3:
            st.metric("延床面積",
                       f"{estimate.total_floor_area_m2:.2f} ㎡",
                       f"{estimate.total_floor_area_tsubo:.2f} 坪")
        with col4:
            rate = estimate.total_profit_rate * 100
            st.metric("粗利率", f"{rate:.1f} %",
                       f"粗利額 ¥{estimate.total_profit:,}")

        st.markdown("")

        # 粗利率調整
        st.markdown("#### 粗利率調整")
        st.markdown(
            '<div class="info-box">目標粗利率を設定すると、元の見積単価の比率を維持しつつ全体の粗利率が目標値になるよう一律調整します。</div>',
            unsafe_allow_html=True,
        )
        zero_cost_rows = zero_cost_added_rows(get_project_state('mods'))
        if zero_cost_rows:
            zc_total = sum(int(float(ni.get('quantity') or 0) * float(ni.get('estimate_price') or 0))
                           for ni in zero_cost_rows)
            zc_names = "、".join(str(ni.get('name') or '') for ni in zero_cost_rows[:5])
            st.warning(f"原価が0円の追加行が{len(zero_cost_rows)}件あります（見積 {zc_total:,}円 分: {zc_names}"
                       f"{' ほか' if len(zero_cost_rows) > 5 else ''}）。原価0円の分だけ粗利率が高く出ています。"
                       "ボタンで原価を粗利33%（原価率67%）で入れられます。原価が分かる行は「既存項目の修正」で直してください。")
            st.button(f"原価を粗利33%で入れる（{len(zero_cost_rows)}件）", key="fix_zero_cost_rows",
                      on_click=_cb_fix_zero_cost_rows, args=(current_pid,))
        adj_col1, adj_col2, adj_col3 = st.columns([2, 1, 1], gap="medium")
        with adj_col1:
            current_rate = get_project_state('target_profit_rate')
            default_val = current_rate if current_rate is not None else round(rate, 1)
            default_val = min(max(float(default_val), 5.0), 50.0)
            # スライダーは案件（プラン）ごと・適用中の目標ごとに別の部品にする。
            # 全案件で1つのキーだと、プラン切替やリセットのあとも前に動かした値が残り、
            # そのまま「適用」すると別の値が掛かっていた（2026-11-28 定例「やり直すと39.5%に戻る」）
            slider_sig = (f"{current_rate:g}" if current_rate is not None else f"none{round(rate, 1):g}")
            target_rate = st.slider(
                "目標粗利率 (%)",
                min_value=5.0, max_value=50.0,
                value=default_val,
                step=0.5,
                key=f"profit_rate_slider_{hashlib.md5(str(current_pid).encode('utf-8')).hexdigest()[:8]}_{slider_sig}",
            )
        with adj_col2:
            if st.button("粗利率を適用", type="primary", use_container_width=True):
                set_project_state('target_profit_rate', target_rate)
                st.rerun()
        with adj_col3:
            if st.button("粗利率調整をリセット", use_container_width=True, type="secondary"):
                set_project_state('target_profit_rate', None)
                st.rerun()

        if get_project_state('target_profit_rate') is not None:
            st.info(f"目標粗利率 {get_project_state('target_profit_rate'):.1f}% で調整中です。リセットボタンで元の見積に戻ります。")

        st.markdown("")

        # 警告メッセージ
        if estimate.warnings:
            st.markdown("#### 確認事項")
            for warning in estimate.warnings:
                st.markdown(f'<div class="warning-box">{warning}</div>',
                           unsafe_allow_html=True)
            st.markdown("")

        # 工事別内訳表
        st.markdown("#### 工事別内訳")

        summary_data = []
        for cat in estimate.categories:
            profit_rate = f"{cat.profit_rate * 100:.1f}%" if cat.estimate_total > 0 else "-"
            summary_data.append({
                "No": cat.no,
                "工事種別": cat.name,
                "見積金額": cat.estimate_total,
                "発注金額": cat.order_total,
                "粗利額": cat.profit,
                "粗利率": profit_rate,
            })

        df_summary = pd.DataFrame(summary_data)
        st.dataframe(
            df_summary.style.format({
                "見積金額": "¥{:,.0f}",
                "発注金額": "¥{:,.0f}",
                "粗利額": "¥{:,.0f}",
            }),
            use_container_width=True,
            hide_index=True,
            height=700,
        )

        # 工事別グラフ
        st.markdown("#### 工事別構成比")
        chart_data = pd.DataFrame({
            '工事種別': [c.name for c in estimate.categories if c.estimate_total > 0],
            '見積金額': [c.estimate_total for c in estimate.categories if c.estimate_total > 0],
        })
        st.bar_chart(chart_data.set_index('工事種別'), height=400)

        # ダウンロード
        st.markdown("")
        st.markdown("#### ファイル出力")

        file_label = f"{owner_name}様邸" if owner_name else "概算"

        st.markdown("##### Excel出力")
        ex_col1, ex_col2 = st.columns(2, gap="medium")
        with ex_col1:
            excel_data = create_excel_estimate(estimate)
            st.download_button(
                label="社内用見積書（Excel）",
                data=excel_data,
                file_name=f"{file_label}_社内見積.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="secondary",
                use_container_width=True,
            )
        with ex_col2:
            client_excel = create_client_excel(estimate)
            st.download_button(
                label="お客様提出用見積書（Excel）",
                data=client_excel,
                file_name=f"{file_label}_お客様提出用見積書.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
                use_container_width=True,
            )

        st.markdown("##### CSV出力")
        csv_col1, csv_col2, csv_col3, csv_col4 = st.columns(4, gap="small")
        with csv_col1:
            st.download_button(
                label="工事別内訳（CSV）",
                data=create_summary_csv(estimate),
                file_name=f"{file_label}_工事別内訳.csv",
                mime="text/csv",
                use_container_width=True,
            )
        with csv_col2:
            st.download_button(
                label="見積明細（CSV）",
                data=create_detail_csv(estimate),
                file_name=f"{file_label}_見積明細.csv",
                mime="text/csv",
                use_container_width=True,
            )
        with csv_col3:
            st.download_button(
                label="発注先別集計（CSV）",
                data=create_vendor_csv(andpad_budget),
                file_name=f"{file_label}_発注先別集計.csv",
                mime="text/csv",
                use_container_width=True,
            )
        with csv_col4:
            st.download_button(
                label="ANDPAD工務予算（CSV）",
                data=create_andpad_csv(andpad_budget),
                file_name=f"{file_label}_ANDPAD工務予算.csv",
                mime="text/csv",
                use_container_width=True,
            )

    # ===== 見積修正タブ =====
    with tab_mod:
        _render_assist_panel("mod", "見積修正")
        st.markdown("#### 見積修正入力")
        st.markdown(
            '<div class="warning-box">お客様からの修正依頼をここで入力してください。'
            '工事種別を開いて数量・単価を変更し「変更を適用」を押すと、見積全体が自動再計算されます。</div>',
            unsafe_allow_html=True,
        )
        st.markdown("")

        mod_cat_options = [f"{c.no}. {c.name}" for c in estimate_base.categories if c.no != 22]

        # --- 全工事種別を一覧表示 ---
        for base_cat in estimate_base.categories:
            if base_cat.no == 22:
                continue
            if not base_cat.items:
                continue

            # この工事に修正があるか判定
            cat_mod_count = sum(
                1 for k in mods['overrides'] if k.startswith(f"{base_cat.no}_")
            ) + sum(
                1 for k in mods['deleted'] if k.startswith(f"{base_cat.no}_")
            ) + sum(
                1 for ni in mods['new_items'] if ni['cat_no'] == base_cat.no
            )

            # 現在の小計（修正適用後）
            mod_cat = None
            for c in estimate.categories:
                if c.no == base_cat.no:
                    mod_cat = c
                    break
            cat_est_total = mod_cat.estimate_total if mod_cat else 0
            cat_ord_total = mod_cat.order_total if mod_cat else 0

            mod_badge = f"  [{cat_mod_count}件修正中]" if cat_mod_count > 0 else ""
            exp_label = (
                f"{base_cat.no}. {base_cat.name}　—　"
                f"見積: ¥{cat_est_total:,} / 発注: ¥{cat_ord_total:,}"
                f"{mod_badge}"
            )

            with st.expander(exp_label, expanded=False):
                edit_rows = []
                for i, item in enumerate(base_cat.items):
                    key = f"{base_cat.no}_{i}"
                    is_del = key in mods['deleted']
                    ov = mods['overrides'].get(key, {})
                    edit_rows.append({
                        '削除': is_del,
                        # 名称・摘要も上書き値を反映する（AI変更等で名称が
                        # 変更済みの場合に旧名称で上書き消去されるのを防ぐ）
                        '名称': ov.get('name', item.name),
                        '摘要': ov.get('summary', item.summary),
                        '数量': ov.get('quantity', item.quantity),
                        '単位': item.unit,
                        '見積単価': ov.get('estimate_price', item.estimate_price),
                        '発注単価': ov.get('order_price', item.order_price),
                    })

                df_edit = pd.DataFrame(edit_rows)

                edited = st.data_editor(
                    df_edit,
                    disabled=['単位'],
                    use_container_width=True,
                    hide_index=True,
                    key=f"editor_{base_cat.no}",
                    column_config={
                        '削除': st.column_config.CheckboxColumn("削除", default=False),
                        '名称': st.column_config.TextColumn("名称", help="項目名を直接編集できます"),
                        '摘要': st.column_config.TextColumn("摘要", help="摘要を直接編集できます"),
                        '数量': st.column_config.NumberColumn("数量", format="localized", min_value=0.0),
                        '見積単価': st.column_config.NumberColumn("見積単価", format="localized", min_value=0),
                        '発注単価': st.column_config.NumberColumn("発注単価", format="localized", min_value=0),
                    },
                )

                col_a, col_b = st.columns(2)
                with col_a:
                    if st.button("変更を適用", type="primary",
                                 use_container_width=True, key=f"apply_{base_cat.no}"):
                        for i, item in enumerate(base_cat.items):
                            key = f"{base_cat.no}_{i}"
                            row = edited.iloc[i]
                            if row['削除']:
                                mods['deleted'].add(key)
                                mods['overrides'].pop(key, None)
                            else:
                                mods['deleted'].discard(key)
                                new_name = str(row['名称'])
                                new_summary = str(row['摘要']) if row['摘要'] is not None else ''
                                changed = (
                                    abs(float(row['数量']) - item.quantity) > 0.001
                                    or int(row['見積単価']) != item.estimate_price
                                    or int(row['発注単価']) != item.order_price
                                    or new_name != item.name
                                    or new_summary != (item.summary or '')
                                )
                                if changed:
                                    mods['overrides'][key] = {
                                        'quantity': float(row['数量']),
                                        'estimate_price': int(row['見積単価']),
                                        'order_price': int(row['発注単価']),
                                        'name': new_name,
                                        'summary': new_summary,
                                    }
                                else:
                                    mods['overrides'].pop(key, None)
                        st.rerun()

                with col_b:
                    if st.button("リセット", use_container_width=True,
                                 key=f"reset_{base_cat.no}", type="secondary"):
                        to_del = [k for k in mods['overrides']
                                  if k.startswith(f"{base_cat.no}_")]
                        for k in to_del:
                            del mods['overrides'][k]
                        mods['deleted'] = {
                            k for k in mods['deleted']
                            if not k.startswith(f"{base_cat.no}_")
                        }
                        editor_key = f"editor_{base_cat.no}"
                        if editor_key in st.session_state:
                            del st.session_state[editor_key]
                        st.rerun()

        st.divider()

        # 図面に現れない項目（パターン）を、PDFを読み取らなくても入れられるようにする（2026-11-12 監査）
        mod_patterns = load_hidden_patterns()
        st.markdown("#### 図面に現れない項目（パターン）から追加")
        if mod_patterns:
            mp1, mp2 = st.columns([3, 1])
            sel_mod_patterns = mp1.multiselect("この案件のパターン", [p['name'] for p in mod_patterns], key="mod_patterns",
                                               help="口頭で聞いた仕様のセットです。「PDF見積（検証）」タブの「パターンの管理」で登録・編集できます")
            if mp2.button("選んだパターンの項目を見積に追加", key="btn_mod_patterns", disabled=not sel_mod_patterns):
                pat_cands = hidden_items.build_candidates([], 1.01, [p for p in mod_patterns if p['name'] in sel_mod_patterns])
                existing = {it.get('hidden_key') for it in mods['new_items'] if isinstance(it, dict)}
                new_rows = [it for it in hidden_items.to_new_items(pat_cands, [(c.no, c.name) for c in estimate_base.categories])
                            if it.get('hidden_key') not in existing]
                if new_rows:
                    mods['new_items'].extend(new_rows)
                    persist_project_mods()
                    append_project_changelog(current_pid, '図面外項目',
                                             f"パターン（{'・'.join(sel_mod_patterns)}）から追加: " + " / ".join(r['name'] for r in new_rows[:10]))
                    _flash(f"{len(new_rows)}件を追加しました。")
                else:
                    _flash("追加する新しい項目はありません（すでに追加済みです）。", "info")
                st.rerun()
        else:
            st.caption("パターンはまだありません。「PDF見積（検証）」タブの「パターンの管理」で登録できます。")
        st.divider()

        # 設計部の単価マスタから追加（図面に出ない造作・可動棚などを、33％販価と設計原価のまま入れる）
        design_rows_all = load_design_master().get('rows') or []
        if design_rows_all:
            st.markdown("#### 設計部の単価マスタから追加")
            st.caption("図面に出ない造作（可動棚・カウンターなど）は、ここで選ぶと販価（33％）と設計原価が入ります。")
            dm1, dm2 = st.columns([1, 2])
            dm_q = dm1.text_input("品名で検索", key="dm_search", placeholder="例: 可動棚 / カウンター / 深基礎")
            if dm_q.strip():
                dm_sugg = (search_design_master(design_rows_all, dm_q, limit=20)
                           or master_lookup.suggest_similar(dm_q.strip(), '', design_vocabulary(design_rows_all), top_n=10))
                if dm_sugg:
                    dm_i = dm2.selectbox(
                        "項目", list(range(len(dm_sugg))), key="dm_pick",
                        format_func=lambda i: (f"{dm_sugg[i]['name']}{'｜' + dm_sugg[i]['summary'] if dm_sugg[i].get('summary') else ''}"
                                               f"（{int(dm_sugg[i].get('estimate_price') or 0):,}円/{dm_sugg[i].get('unit') or '-'}・"
                                               f"{dm_sugg[i].get('category') or '-'}）"))
                    dm_sel = dm_sugg[dm_i]
                    dm_bd = design_breakdown_rows(design_rows_all, dm_sel.get('code'))
                    if dm_bd:
                        st.caption("内訳: " + " / ".join(f"{b['name']}（{int(b.get('estimate_price') or 0):,}円）" for b in dm_bd))
                    dm_cat_no = design_category_no(dm_sel, [(c.no, c.name) for c in estimate_base.categories if c.no != 22],
                                                   tanka_rows=tanka_master_rows(csv_path))
                    dm_default = next((i for i, o in enumerate(mod_cat_options) if int(o.split(".")[0]) == dm_cat_no), 0)
                    dm3, dm4, dm5 = st.columns([2, 1, 1])
                    # 項目を選び直したら追加先も選び直されるよう、キーは項目ごとに変える
                    # （設計部マスタのコードは一意でないため、コード・名称・摘要・単価から作る）
                    dm_uid = hashlib.md5("|".join(str(dm_sel.get(k) or '') for k in
                                                  ('code', 'name', 'summary', 'estimate_price', 'row_no')).encode('utf-8')).hexdigest()[:10]
                    dm_cat = dm3.selectbox("追加先の工事種別", mod_cat_options, index=dm_default,
                                           key=f"dm_cat_{dm_uid}")
                    dm_qty = dm4.number_input("数量", min_value=0.01, value=1.0, format="%.2f", key="dm_qty")
                    dm_price_in = None
                    if not dm_sel.get('estimate_price'):
                        # 0円（別途見積）の項目は、追加する前に単価を入れてもらう（追加後に直す場所が無いため）
                        st.caption("単価が0円（別途見積）の項目です。見積単価を入れてから追加してください。")
                        dz1, dz2 = st.columns(2)
                        dm_price_in = dz1.number_input("見積単価（円）", min_value=0, step=1000, value=0, key=f"dm_price_{dm_uid}")
                        dm_cost_in = dz2.number_input("発注単価（円・空欄なら粗利33%）", min_value=0, step=1000, value=0,
                                                      key=f"dm_cost_{dm_uid}")
                    if dm5.button("見積に追加", key="dm_add", type="primary",
                                  disabled=dm_price_in is not None and dm_price_in <= 0):
                        ni = design_item_to_new_item(dm_sel, int(dm_cat.split(".")[0]), dm_qty,
                                                     tanka_rows=tanka_master_rows(csv_path), design_rows=design_rows_all)
                        if dm_price_in:
                            ni['estimate_price'] = int(dm_price_in)
                            ni['order_price'] = int(dm_cost_in) if dm_cost_in else linked_order_price(0, 0, int(dm_price_in))
                        mods['new_items'].append(ni)
                        persist_project_mods()
                        append_project_changelog(current_pid, '見積修正',
                                                 f"単価マスタから追加: {ni['name']}（{ni['quantity']:g}{ni['unit']} × {ni['estimate_price']:,}円）")
                        _flash(f"「{ni['name']}」を追加しました。")
                        st.rerun()
                else:
                    dm2.caption("見つかりませんでした。別の言葉で検索してください。")
            st.divider()

        # 新規項目追加
        st.markdown("#### 新規項目の追加")
        with st.form("new_item_form"):
            ni_cat = st.selectbox("追加先の工事種別", mod_cat_options, key="ni_cat")
            col1, col2 = st.columns(2)
            with col1:
                ni_name = st.text_input("名称", placeholder="例: 追加オプション工事")
            with col2:
                ni_summary = st.text_input("摘要", placeholder="例: お客様要望による追加")
            col1, col2, col3 = st.columns(3)
            with col1:
                ni_qty = st.number_input("数量", value=1.0, min_value=0.01, format="%.2f")
            with col2:
                ni_unit = st.text_input("単位", value="式")
            with col3:
                pass
            col1, col2 = st.columns(2)
            with col1:
                ni_ep = st.number_input("見積単価（円）", value=0, min_value=0)
            with col2:
                ni_op = st.number_input("発注単価（円）", value=0, min_value=0)
            st.caption("発注単価を0のまま追加すると、粗利33%（原価率67%）の原価で入れます。"
                       "原価0円だと粗利率が高く出るため（2026-11-28 定例）。")
            if st.form_submit_button("項目を追加"):
                if ni_name:
                    ni_order = int(ni_op)
                    if ni_order == 0 and int(ni_ep) > 0:
                        ni_order = linked_order_price(0, 0, int(ni_ep))
                        _flash(f"「{ni_name}」を追加しました。発注単価が0円だったため、原価 {ni_order:,}円"
                               "（粗利33%）で入れました。", "info")
                    mods['new_items'].append({
                        'cat_no': int(ni_cat.split(".")[0]),
                        'name': ni_name,
                        'summary': ni_summary,
                        'quantity': ni_qty,
                        'unit': ni_unit,
                        'estimate_price': ni_ep,
                        'order_price': ni_order,
                    })
                    st.rerun()

        # 追加済み項目一覧
        if mods['new_items']:
            st.markdown("##### 追加済み項目")
            for idx, ni in enumerate(mods['new_items']):
                cat_name = ""
                for c in estimate_base.categories:
                    if c.no == ni['cat_no']:
                        cat_name = c.name
                        break
                col1, col2 = st.columns([5, 1])
                with col1:
                    est_amt = int(ni['quantity'] * ni['estimate_price'])
                    st.markdown(
                        f"**{cat_name}** > {ni['name']}"
                        f"（{ni['quantity']} {ni['unit']}）— 見積: ¥{est_amt:,}"
                    )
                with col2:
                    if st.button("削除", key=f"del_new_{idx}", type="secondary"):
                        mods['new_items'].pop(idx)
                        st.rerun()

        # 修正サマリ
        mods_summary = mods
        has_any_mods = mods_summary['overrides'] or mods_summary['deleted'] or mods_summary['new_items']
        if has_any_mods:
            st.divider()
            st.markdown("#### 修正サマリ")
            mod_count = (len(mods_summary['overrides'])
                         + len(mods_summary['deleted'])
                         + len(mods_summary['new_items']))
            st.info(f"合計 {mod_count} 件の修正が適用されています。")

            if mods_summary['overrides']:
                st.markdown("**単価・数量変更:**")
                for key, ov in mods_summary['overrides'].items():
                    parts = key.split('_')
                    c_no, c_idx = int(parts[0]), int(parts[1])
                    for c in estimate_base.categories:
                        if c.no == c_no and c_idx < len(c.items):
                            orig = c.items[c_idx]
                            changes = []
                            if abs(ov['quantity'] - orig.quantity) > 0.001:
                                changes.append(f"数量: {orig.quantity} → {ov['quantity']}")
                            if ov['estimate_price'] != orig.estimate_price:
                                changes.append(
                                    f"見積単価: ¥{orig.estimate_price:,} → ¥{ov['estimate_price']:,}"
                                )
                            if ov['order_price'] != orig.order_price:
                                changes.append(
                                    f"発注単価: ¥{orig.order_price:,} → ¥{ov['order_price']:,}"
                                )
                            if changes:
                                st.markdown(f"- **{c.name}** > {orig.name}: {', '.join(changes)}")

            if mods_summary['deleted']:
                st.markdown("**削除項目:**")
                for key in mods_summary['deleted']:
                    parts = key.split('_')
                    c_no, c_idx = int(parts[0]), int(parts[1])
                    for c in estimate_base.categories:
                        if c.no == c_no and c_idx < len(c.items):
                            st.markdown(f"- ~~{c.name} > {c.items[c_idx].name}~~")

            st.markdown("")
            if st.button("全修正をリセット", type="secondary"):
                set_project_state('mods', {'overrides': {}, 'deleted': set(), 'new_items': []})
                keys_to_clear = [k for k in list(st.session_state.keys()) if k.startswith("editor_")]
                for k in keys_to_clear:
                    del st.session_state[k]
                st.rerun()

    # ===== タブ2: 見積明細 =====
    with tab2:
        _render_assist_panel("detail", "見積明細")
        st.markdown("#### 見積明細書")

        # 工事種別フィルター
        cat_names = ["全て"] + [f"{c.no}. {c.name}" for c in estimate.categories]
        selected_cat = st.selectbox("工事種別フィルター", cat_names)

        detail_data = []
        for cat in estimate.categories:
            if selected_cat != "全て" and f"{cat.no}. {cat.name}" != selected_cat:
                continue
            for item in cat.items:
                detail_data.append({
                    "工事種別": f"{cat.no}. {cat.name}",
                    "カテゴリ": item.category or "-",
                    "名称": item.name,
                    "摘要": item.summary,
                    "数量": item.quantity,
                    "単位": item.unit,
                    "見積単価": item.estimate_price,
                    "見積金額": item.estimate_amount,
                    "発注単価": item.order_price,
                    "発注金額": item.order_amount,
                })

        if detail_data:
            df_detail = pd.DataFrame(detail_data)
            st.dataframe(
                df_detail.style.format({
                    "数量": "{:.2f}",
                    "見積単価": "¥{:,.0f}",
                    "見積金額": "¥{:,.0f}",
                    "発注単価": "¥{:,.0f}",
                    "発注金額": "¥{:,.0f}",
                }),
                use_container_width=True,
                hide_index=True,
                height=600,
            )

            # 選択中カテゴリの小計
            if selected_cat != "全て":
                total_est = sum(d["見積金額"] for d in detail_data)
                total_ord = sum(d["発注金額"] for d in detail_data)
                st.markdown(f"**小計 - 見積: ¥{total_est:,} / 発注: ¥{total_ord:,}**")

            st.markdown("")
            file_label_d = f"{owner_name}様邸" if owner_name else "概算"
            st.download_button(
                label="見積明細をCSVダウンロード",
                data=create_detail_csv(estimate),
                file_name=f"{file_label_d}_見積明細.csv",
                mime="text/csv",
            )

    # ===== タブ3: ANDPAD材工分離 =====
    with tab3:
        _render_assist_panel("andpad", "ANDPAD材工分離")
        # 2026-11-19 ご指摘: 発注先別集計／工事種別別集計／明細一覧（編集可）に分けず1ページに。
        # 発注先（■）の行の下に明細行、合計行と総合計、列ごとのコピー（合計行は含めない）、カンマ区切り、この画面で修正
        st.markdown("#### ANDPAD工務予算 ― 材工分離")
        st.markdown("積算原価を材料費と施工費に分離し、発注先（細目工種）別に集計します。"
                    "■ の行が発注先ごとの合計、その下が明細行です。明細行の発注先・材料費・施工費はこの表で直せます。")

        am1, am2, am3 = st.columns(3, gap="medium")
        am1.metric("発注総額", f"¥{andpad_budget.grand_total:,}")
        am2.metric("材料費合計", f"¥{andpad_budget.total_material:,}")
        am3.metric("施工費合計", f"¥{andpad_budget.total_labor:,}")

        show_details = st.toggle("明細行を開く（OFFにすると発注先の行だけ）", value=True, key="andpad_show_details")
        grid_rows, grid_keys = build_andpad_grid(andpad_budget, show_details)
        st.caption("■ の行（発注先の合計・総合計）は編集できません。明細行の発注先欄が空なら上の ■ の発注先のままです。"
                   "別の発注先に移すときは発注先欄にその名前を入れ、「変更を適用」を押してください。")
        edited_grid = st.data_editor(
            pd.DataFrame(grid_rows, columns=GRID_COLUMNS),
            key=f"andpad_editor_all_{int(show_details)}",
            use_container_width=True, hide_index=True,
            height=min(60 + 35 * len(grid_rows), 760),
            disabled=['工事種別', '名称', '摘要', '数量', '単位', '合計金額'],
            column_config={
                '発注先': st.column_config.TextColumn('発注先（細目工種）', width='medium'),
                '工事種別': st.column_config.TextColumn('工事種別', width='small'),
                '名称': st.column_config.TextColumn('名称', width='medium'),
                '摘要': st.column_config.TextColumn('摘要', width='medium'),
                '数量': st.column_config.TextColumn('数量', width='small'),
                '単位': st.column_config.TextColumn('単位', width='small'),
                '合計金額': st.column_config.NumberColumn('合計金額', format='localized'),
                '材料費': st.column_config.NumberColumn('材料費', format='localized'),
                '施工費': st.column_config.NumberColumn('施工費', format='localized'),
            },
        )
        ab1, ab2, ab3 = st.columns([1, 1, 2])
        if ab1.button("変更を適用", key="andpad_apply_all", type="primary", disabled=not show_details):
            edited_records = edited_grid.to_dict('records')
            new_allocs_by_item = apply_grid_edits(edited_records, grid_keys, andpad_budget)
            # 表で実際に変えた明細だけを対象にする（触っていない明細の保存済み修正を消さない）
            touched_items = edited_item_indexes(edited_records, grid_rows, grid_keys)
            # 元のANDPADデータ（修正前）と比較して差分のみ保存
            orig_budget = convert_to_andpad(estimate)
            orig_by_key = {it.stable_key: it for it in orig_budget.items}
            for g_idx, cur_item in enumerate(andpad_budget.items):
                if g_idx not in touched_items:
                    continue
                mod_key = cur_item.stable_key
                orig_item = orig_by_key.get(mod_key)
                if orig_item is None:
                    continue
                new_allocs = new_allocs_by_item.get(g_idx, [])
                if not new_allocs:
                    # 全て0にされた場合も明細は残す（金額0・元の区分を維持）
                    base = orig_item.allocations[0] if orig_item.allocations else None
                    new_allocs = [{'vendor': base.vendor if base else orig_item.vendor,
                                   'kind': base.kind if base else '材', 'amount': 0, 'note': ''}]
                # 金額0の配分は比較から除外（幽霊修正の防止）
                # 分けた行の名称・摘要も比べる（分けた明細の金額を元に戻しても、分けた形は残す）
                orig_sig = sorted((a.vendor, a.kind, a.amount, a.name or '', a.summary or '')
                                  for a in orig_item.allocations if a.amount != 0)
                new_sig = sorted((a['vendor'], a['kind'], a['amount'], a.get('name', ''), a.get('summary', ''))
                                 for a in new_allocs if a['amount'] != 0)
                if new_sig != orig_sig:
                    andpad_mods[mod_key] = {'allocs': new_allocs, 'item_name': orig_item.item_name,
                                            'base_total': orig_item.total_cost}
                else:
                    andpad_mods.pop(mod_key, None)
                andpad_mods.pop(str(g_idx), None)   # 旧・位置インデックスキーの残骸は掃除
            for k in [k for k in list(st.session_state.keys()) if k.startswith("andpad_editor_")]:
                del st.session_state[k]
            _flash("材工分離の変更を適用しました。")
            st.rerun()
        if ab2.button("全ての修正をリセット", key="andpad_reset_all", type="secondary", disabled=not andpad_mods):
            set_project_state('andpad_mods', {})
            for k in [k for k in list(st.session_state.keys()) if k.startswith("andpad_editor_")]:
                del st.session_state[k]
            persist_project_mods()
            append_project_changelog(current_pid, '手動修正', "ANDPAD材工分離: 全ての修正をリセット")
            _flash("材工分離の修正を全てリセットしました（見積の原価・見積単価はそのままです）。")
            st.rerun()
        if andpad_applied:
            ab3.info(f"{andpad_applied} 件の材工修正が適用されています。")
        if andpad_stale:
            st.warning(
                f"保存した材工修正・分け方のうち {len(andpad_stale)}件を反映していません"
                "（保存したあとで、見積の原価や名称が変わったため）: "
                + "、".join(f"{v['item'].item_name}（保存時 {int(v['amod'].get('base_total', 0) or 0):,}円 → "
                           f"今 {int(v['item'].total_cost):,}円）" for v in andpad_stale.values())
                + "。下の「✂ 明細を分ける」で今の金額に合わせて分け直すか、「保存した分け方を捨てる」を押してください。")
        if andpad_orphans:
            st.warning(
                f"保存した材工修正・分け方のうち {len(andpad_orphans)}件は、保存したときの明細が見つからないため反映していません"
                "（明細の削除や名称の変更のため）: "
                + "、".join(f"{v.get('item_name') or k}（合計 {int(v.get('base_total', 0) or 0):,}円）"
                           for k, v in andpad_orphans.items())
                + "。必要なら「✂ 明細を分ける」で分け直してください。")
            if st.button("見つからない明細の分け方を捨てる", key="andpad_orphan_discard"):
                for ok_ in andpad_orphans:
                    andpad_mods.pop(ok_, None)
                set_project_state('andpad_mods', andpad_mods)
                for k in [k for k in list(st.session_state.keys()) if k.startswith("andpad_editor_")]:
                    del st.session_state[k]
                names_ = "、".join(v.get('item_name') or k for k, v in andpad_orphans.items())
                append_project_changelog(current_pid, '手動修正', f"ANDPAD材工分離: 見つからない明細の分け方を捨てました（{names_}）")
                persist_project_mods()
                _flash(f"見つからない明細の分け方を捨てました（{names_}）。見積の原価・見積単価はそのままです。")
                st.rerun()

        # ===== 明細を分ける（2026-11-28 菰田様: ●共通仮設工事 は複数明細の合算。行を追加して合計を明細ごとに分けたい） =====
        with st.expander("✂ 明細を分ける（行を追加して、合計金額を明細ごとに分ける）", expanded=True):
            st.caption("共通仮設工事のように、1つの明細が複数の明細の合計になっているときに使います。"
                       "下の表で行を追加して名称・摘要・発注先・材料費・施工費を入れ、「この分け方で反映」を押すと、"
                       "上の表・ANDPAD貼り付け用・CSVに分けた行で出ます。")
            split_orig_by_key = {it.stable_key: it for it in convert_to_andpad(estimate).items}
            split_cur_by_key = {it.stable_key: it for it in andpad_budget.items}
            split_keys = [it.stable_key for it in andpad_budget.items if it.stable_key in split_orig_by_key]
            if not split_keys:
                st.info("分けられる明細がありません。")
            else:
                def _split_label(k):
                    it = split_cur_by_key[k]
                    mark = ("　⚠保存した分け方を反映していません" if k in andpad_stale
                            else "　✂分けています" if any(a.name for a in it.allocations) else "")
                    summ = f"（{it.summary}）" if it.summary else ""
                    return f"{it.work_category} / {it.item_name}{summ}　{it.total_cost:,}円{mark}"
                default_split = next((k for k in split_keys if k in andpad_stale),
                                     next((k for k in split_keys if has_split_example(split_cur_by_key[k])), split_keys[0]))
                split_labels = dedup_labels(split_keys, _split_label)
                # 選択は st.rerun() でも消えないように控えから戻す（index= は使わず、無い・選べない値のときだけ既定にする）
                keep_widget_state("andpad_split_item", split_keys)
                if st.session_state.get("andpad_split_item") not in split_keys:
                    st.session_state["andpad_split_item"] = default_split
                sk = st.selectbox("分ける明細", split_keys, key="andpad_split_item",
                                  format_func=lambda x: split_labels[x])
                remember_widget_state("andpad_split_item")
                cur_it, orig_it = split_cur_by_key[sk], split_orig_by_key[sk]
                orig_total = int(orig_it.total_cost)
                try:
                    split_child = int(sk.split('_')[1])
                except (IndexError, ValueError):
                    split_child = None
                if split_child is not None and '物件別設定' in str(prices.get(split_child, {}).get('note', '')):
                    st.warning("この明細は数量データ（CAD）からは出ない項目です（積算で手入力している部分）。"
                               f"金額 {orig_total:,}円 は単価マスタの参考額（※物件別設定・過去の物件の金額）なので、"
                               "この物件の金額に合わせて直してください。")
                gen_key = f"_andpad_split_gen_{current_pid}_{sk}"
                pre_key = f"_andpad_split_rows_{current_pid}_{sk}"
                split_gen = st.session_state.get(gen_key, 0)
                split_lib = load_andpad_split_library()
                tpl_key = andpad_split_template_key(cur_it.work_category, cur_it.item_name)
                tpl = split_lib.get(tpl_key) if isinstance(split_lib.get(tpl_key), dict) else None
                sb1, sb2, _sb3 = st.columns([1, 1, 1])
                if has_split_example(cur_it) and sb1.button("別表の例から行を入れる", key="andpad_split_example"):
                    st.session_state[pre_key] = split_example_rows(cur_it)
                    st.session_state[gen_key] = split_gen + 1
                    st.rerun()
                if tpl and tpl.get('rows') and sb2.button("保存した雛形から行を入れる", key="andpad_split_template"):
                    st.session_state[pre_key] = template_rows(tpl['rows'])
                    st.session_state[gen_key] = split_gen + 1
                    st.rerun()
                if tpl and tpl.get('rows'):
                    st.caption(f"保存した雛形: {tpl.get('property') or '（物件名なし）'} で保存"
                               f"（{tpl.get('updated_at', '')}・{len(tpl['rows'])}行）")
                if has_split_example(cur_it):
                    st.caption("別表の例の金額（参考・物件ごとに違います）: " + " ／ ".join(
                        f"{v} {amt:,}円" for v, amt in KYOTSU_KASETSU_EXAMPLE_AMOUNTS))
                stale_ = andpad_stale.get(sk)
                if stale_:
                    st.info(f"保存した分け方（保存時の合計 {int(stale_['amod'].get('base_total', 0) or 0):,}円）を表に入れています。"
                            f"「この分け方で反映」で今の金額 {orig_total:,}円 に合わせて分け直せます。")
                    if st.button("保存した分け方を捨てる", key="andpad_split_discard"):
                        andpad_mods.pop(sk, None)
                        set_project_state('andpad_mods', andpad_mods)
                        st.session_state.pop(pre_key, None)
                        st.session_state[gen_key] = split_gen + 1
                        for k in [k for k in list(st.session_state.keys()) if k.startswith("andpad_editor_")]:
                            del st.session_state[k]
                        append_project_changelog(current_pid, '手動修正',
                                                 f"ANDPAD材工分離: {orig_it.item_name} の保存した分け方を捨てました")
                        persist_project_mods()
                        _flash(f"「{orig_it.item_name}」の保存した分け方を捨てました（見積の原価・見積単価はそのままです）。")
                        st.rerun()
                if st.session_state.get(pre_key):
                    split_rows = st.session_state[pre_key]
                elif stale_ and stale_['amod'].get('allocs'):
                    saved_it = copy.copy(cur_it)
                    saved_it.allocations = [ANDPADAllocation(vendor=a.get('vendor', ''), kind=a.get('kind', '工'),
                                                             amount=int(a.get('amount') or 0), note=a.get('note', ''),
                                                             name=a.get('name', '') or '',
                                                             summary=a.get('summary', '') or '')
                                            for a in stale_['amod']['allocs']]
                    split_rows = split_editor_rows(saved_it)
                else:
                    split_rows = split_editor_rows(cur_it)
                edited_split = st.data_editor(
                    pd.DataFrame(split_rows, columns=SPLIT_COLUMNS),
                    key=f"andpad_split_editor_{sk}_{split_gen}", num_rows="dynamic",
                    use_container_width=True, hide_index=True,
                    column_config={
                        '名称': st.column_config.TextColumn('名称', width='medium'),
                        '摘要': st.column_config.TextColumn('摘要', width='medium'),
                        '発注先': st.column_config.TextColumn('発注先（細目工種）', width='medium',
                                                              help="空欄なら元の発注先"),
                        '材料費': st.column_config.NumberColumn('材料費', format='localized', min_value=0, step=1),
                        '施工費': st.column_config.NumberColumn('施工費', format='localized', min_value=0, step=1),
                    },
                )
                split_records = edited_split.to_dict('records')
                entered_total = sum(max(0, _int_or_zero(r.get('材料費'))) + max(0, _int_or_zero(r.get('施工費')))
                                    for r in split_records)
                sm1, sm2, sm3 = st.columns(3)
                sm1.metric("元の金額（見積の原価）", f"¥{orig_total:,}")
                sm2.metric("入れた合計", f"¥{entered_total:,}")
                sm3.metric("差（元の金額−入れた合計）", f"¥{orig_total - entered_total:,}")
                SPLIT_MODE_FIT = "合計は元の金額のまま（差額は元の明細の行で調整）"
                SPLIT_MODE_CHANGE = "合計を入れた金額に変える（見積の原価・見積単価も直す）"
                keep_widget_state("andpad_split_mode", [SPLIT_MODE_FIT, SPLIT_MODE_CHANGE])
                split_mode = st.radio("合計の扱い", [SPLIT_MODE_FIT, SPLIT_MODE_CHANGE], key="andpad_split_mode",
                                      horizontal=True)
                remember_widget_state("andpad_split_mode")
                if split_mode == SPLIT_MODE_CHANGE:
                    st.caption("見積の原価（発注単価）を入れた合計に変え、見積単価も今の粗利率のまま直します（見積の修正として"
                               "変更履歴に残ります）。あとで「分ける前に戻す」を押しても見積は戻りません。"
                               "戻すときは見積修正タブか、各ページの「修正」パネルで直してください。")
                if split_mode == SPLIT_MODE_FIT and orig_total != entered_total and split_records:
                    ti_ = split_adjust_target(split_records, orig_it)
                    st.caption(f"差額 {orig_total - entered_total:+,}円は {ti_ + 1}行目"
                               f"「{split_records[ti_].get('名称') or orig_it.item_name}」の金額で調整します。")
                if orig_total < 0:
                    st.info("マイナスの明細（値引き・捻出など）は分けられません。")
                save_tpl = st.checkbox("この分け方を雛形として保存する（ほかの案件でも「保存した雛形から行を入れる」で使えます）",
                                       key="andpad_split_save_template")
                sa1, sa2, _sa3 = st.columns([1, 1, 1])
                if sa1.button("この分け方で反映", key="andpad_split_apply", type="primary"):
                    fit = split_mode == SPLIT_MODE_FIT
                    fitted, split_err, _diff = split_rows_fitted(split_records, orig_it, orig_total, fit)
                    if split_err:
                        st.error(split_err)
                    else:
                        new_allocs = fitted_rows_to_allocs(fitted)
                        new_total = sum(a['amount'] for a in new_allocs)
                        base_total, est_desc = orig_total, ''
                        mods_backup = copy.deepcopy(mods)
                        if not fit and new_total != orig_total:
                            res = set_estimate_order_total(estimate_base, mods, sk, new_total)
                            if res is None:
                                if sk.startswith("22_"):
                                    st.error("管理費は見積の合計から自動で計算し直すため、合計を変えられません。"
                                             "「合計は元の金額のまま」を選んでください。")
                                else:
                                    st.error("見積の明細が見つからないため、合計を変えられません。"
                                             "「合計は元の金額のまま」を選ぶか、見積修正タブで原価を直してください。")
                                new_allocs = None
                            else:
                                base_total, est_desc = res
                                # 数量が1でない明細は単価の丸めで数円ずれるので、いちばん大きい行で合わせる
                                round_diff = int(base_total) - new_total
                                big = max(range(len(new_allocs)), key=lambda i_: new_allocs[i_]['amount'])
                                if int(base_total) <= 0 or new_allocs[big]['amount'] + round_diff < 0:
                                    st.error("この合計は単価に直せません（数量で割ると0円以下になります）。金額を見直してください。")
                                    mods.clear()
                                    mods.update(mods_backup)
                                    new_allocs = None
                                else:
                                    new_allocs[big]['amount'] += round_diff
                        if new_allocs is not None:
                            andpad_mods[sk] = {'allocs': new_allocs, 'item_name': orig_it.item_name,
                                               'base_total': int(base_total)}
                            andpad_mods.pop(str(andpad_budget.items.index(cur_it)), None)
                            set_project_state('andpad_mods', andpad_mods)
                            if save_tpl:
                                lib_new = dict(load_andpad_split_library(fresh=True))
                                lib_new[tpl_key] = {
                                    'rows': template_rows(fitted),
                                    'property': st.session_state['projects'].get(current_pid, {}).get('name', ''),
                                    'project_id': current_pid,
                                    'updated_at': now_jst().strftime('%Y-%m-%d %H:%M'),
                                }
                                save_andpad_split_library(lib_new)
                            parts = " / ".join(f"{r['名称']}{('（' + r['摘要'] + '）') if r['摘要'] else ''}"
                                               f" {r['発注先']} {r['材料費'] + r['施工費']:,}円"
                                               for r in fitted if r['材料費'] + r['施工費'] > 0)
                            append_project_changelog(
                                current_pid, '手動修正',
                                f"ANDPAD材工分離: {orig_it.item_name} を {len([r for r in fitted if r['材料費'] + r['施工費'] > 0])}行に分けました"
                                f"（合計 {int(base_total):,}円）: {parts}"
                                + (f"（見積も合わせて変更: {est_desc}）" if est_desc else '')
                                + ("（雛形として保存）" if save_tpl else ''))
                            st.session_state.pop(pre_key, None)
                            st.session_state[gen_key] = split_gen + 1
                            for k in [k for k in list(st.session_state.keys())
                                      if k.startswith(("andpad_editor_", "editor_"))]:
                                del st.session_state[k]
                            # 見積の変更は上の1件にまとめて記録する（手動修正の二重記録を防ぐ）
                            st.session_state[f'_mods_logged_{current_pid}'] = mods_log_snapshot(mods)
                            persist_project_mods()
                            _flash(f"「{orig_it.item_name}」を分けて反映しました（合計 {int(base_total):,}円）。"
                                   + (f"見積も直しました（{est_desc}）。「分ける前に戻す」では見積は戻りません。"
                                      if est_desc else "")
                                   + ("雛形としても保存しました。" if save_tpl else ""))
                            st.rerun()
                if (sk in andpad_mods and sk not in andpad_orphans   # 別の明細の保存データ（見つからない明細）は上の警告から捨てる
                        and sa2.button("分ける前に戻す", key="andpad_split_reset")):
                    andpad_mods.pop(sk, None)
                    set_project_state('andpad_mods', andpad_mods)
                    st.session_state.pop(pre_key, None)
                    st.session_state[gen_key] = split_gen + 1
                    for k in [k for k in list(st.session_state.keys()) if k.startswith("andpad_editor_")]:
                        del st.session_state[k]
                    append_project_changelog(current_pid, '手動修正',
                                             f"ANDPAD材工分離: {orig_it.item_name} を分ける前に戻しました")
                    persist_project_mods()
                    _flash(f"「{orig_it.item_name}」を分ける前に戻しました（見積の原価・見積単価はそのままです）。")
                    st.rerun()

        with st.expander("ANDPAD貼り付け用（列ごとにコピー・合計行は含みません）", expanded=False):
            st.caption("各枠の右上のコピーボタンで列ごとにコピーできます。上の表に合わせて、明細行を開いていれば明細行、"
                       "畳んでいれば発注先の行が対象です。■ の合計行・総合計は含みません"
                       "（ANDPADの数値欄に貼るため金額はカンマ無し）。")
            paste_cols = paste_columns(grid_rows, grid_keys)
            pc = st.columns([2.2, 2.2, 1, 1, 1])
            for col, cname in zip(pc, PASTE_COLUMNS):
                col.markdown(f"**{cname}**")
                col.code("\n".join(paste_cols[cname]), language=None)
            st.markdown("**表ごとコピー（タブ区切り／Excel・ANDPADへそのまま貼付）**")
            st.code(paste_table_text(paste_cols), language=None)

        with st.expander("工事種別ごとの集計", expanded=False):
            by_cat = andpad_budget.by_work_category()
            cat_summary = []
            for cat_name, data in by_cat.items():
                material_ratio = data['material'] / data['total'] * 100 if data['total'] > 0 else 0
                cat_summary.append({"工事種別": cat_name, "材料費": data['material'], "施工費": data['labor'],
                                    "合計": data['total'], "材料比率": f"{material_ratio:.1f}%"})
            st.dataframe(
                pd.DataFrame(cat_summary).style.format({"材料費": "¥{:,.0f}", "施工費": "¥{:,.0f}", "合計": "¥{:,.0f}"}),
                use_container_width=True, hide_index=True)

        # ANDPAD CSV ダウンロード
        st.markdown("")
        andpad_csv_dl = create_andpad_csv(andpad_budget)
        file_label_andpad = f"{owner_name}様邸" if owner_name else "概算"
        st.download_button(
            label="ANDPAD工務予算（CSV）をダウンロード",
            data=andpad_csv_dl,
            file_name=f"{file_label_andpad}_ANDPAD工務予算.csv",
            mime="text/csv",
            type="primary",
        )

    # ===== タブ4: CADデータ確認 =====
    with tab4:
        _render_assist_panel("cad", "CADデータ確認")
        st.markdown("#### CADデータ解析結果")

        col1, col2 = st.columns(2)

        with col1:
            st.markdown("##### 物件情報")
            info_data = {
                "物件番号": cad_data.property_number,
                "物件名": cad_data.property_name,
                "図面名": cad_data.drawing_name,
                "担当者": cad_data.designer,
                "日付": cad_data.date,
                "構造": cad_data.structure,
            }
            st.json(info_data)

            st.markdown("##### 面積情報")
            area_data = {
                "延床面積（㎡）": f"{cad_data.total_floor_area():.2f}",
                "延床面積（坪）": f"{cad_data.total_floor_area_tsubo():.2f}",
            }
            for floor in cad_data.get_floor_names():
                area = cad_data.floor_area(floor)
                area_data[f"{floor}面積（㎡）"] = f"{area:.2f}"
            st.json(area_data)

        with col2:
            st.markdown("##### 特長条件")
            cond_data = []
            cond_meanings = {
                "R000051": "鋼板屋根",
                "R000052": "準防火地域",
                "R000053": "IH採用",
                "R000054": "太陽光発電",
            }
            for cond in cad_data.conditions:
                if cond.code in cond_meanings:
                    cond_data.append({
                        "コード": cond.code,
                        "条件名": cond_meanings.get(cond.code, cond.name),
                        "値": "ON" if cond.value == 1 else "OFF",
                    })
            if cond_data:
                st.dataframe(pd.DataFrame(cond_data), hide_index=True)

            st.markdown("##### 部屋一覧")
            room_data = []
            for room in cad_data.rooms:
                room_data.append({
                    "階": room.floor,
                    "部屋名": room.name,
                    "床面積(㎡)": f"{room.quantities.get('N000001', 0):.2f}",
                    "天井面積(㎡)": f"{room.quantities.get('N000003', 0):.2f}",
                    "天井高(m)": f"{room.quantities.get('N000050', 0):.2f}",
                })
            if room_data:
                st.dataframe(pd.DataFrame(room_data),
                            use_container_width=True, hide_index=True, height=400)

        st.markdown("##### 建具一覧")
        fitting_data = []
        for f in cad_data.fittings:
            fitting_data.append({
                "種別": f.category,
                "形式": f.type_name,
                "材質": f.material,
                "コード": f.code,
                "数量": int(f.quantities.get("T100001", 0)),
                "幅(m)": f"{f.quantities.get('T100010', 0):.3f}",
                "高(m)": f"{f.quantities.get('T100012', 0):.3f}",
            })
        if fitting_data:
            st.dataframe(pd.DataFrame(fitting_data),
                        use_container_width=True, hide_index=True)

    # ===== 実績比較タブ =====
    with tab_actual:
        _render_assist_panel("actual", "実績比較")
        st.markdown("#### 実績見積との比較")
        st.markdown(
            "実際に提出した見積書（Excel）を取り込むと、AI見積との差分を区分別・明細別に表示します。"
            "差分はフィードバックとして送信でき、見積精度の改善に活用されます。")
        try:
            import excel_diff
        except Exception as exc:
            excel_diff = None
            st.warning(f"実績比較モジュールを読み込めませんでした: {exc}")
        if excel_diff is not None:
            up_actual = st.file_uploader(
                "提出見積Excel（.xlsx）をアップロード", type=['xlsx'], key="actual_upload")
            if up_actual is not None and st.button("実績見積を取り込む", type="primary"):
                try:
                    actual_bytes = up_actual.getvalue()
                    parsed = excel_diff.parse_actual_estimate(actual_bytes)
                    save_project_actual(current_pid, parsed)
                    save_actual_file(current_pid, actual_bytes, up_actual.name)
                    append_project_changelog(
                        current_pid, '実績取込',
                        f"実績見積を取込（税抜 {parsed.get('total_excl_tax', 0):,}円 / {up_actual.name}）")
                    _flash(f"実績見積を取り込みました（税抜 {parsed.get('total_excl_tax', 0):,}円）")
                    # 読み取り時の注意（金額の再計算・0円の種別など）は必ず伝える
                    for warn in parsed.get('warnings', []):
                        _flash(warn, "warning")
                    st.rerun()
                except ValueError as exc:
                    # パーサが原因を特定できた場合はその説明をそのまま出す
                    st.error(str(exc))
                except Exception as exc:  # noqa: BLE001 - 想定外の形式も画面で伝える
                    st.error(f"Excelの解析に失敗しました。提出見積の形式（明細書シート）かご確認ください: {exc}")

            if st.button("最新の内容に更新", key="reload_actual",
                         help="他の担当者が保存した実績見積・差異理由をサーバーから読み直します"):
                for cache_key in ('_actual_cache', '_diffnote_cache', '_fb_cache', '_alias_lib', '_design_master',
                                  '_diff_lib', '_actual_file_cache', '_merge_lib'):
                    st.session_state.pop(cache_key, None)
                for cache_key in [k for k in st.session_state.keys() if str(k).startswith('_store_')]:
                    st.session_state.pop(cache_key, None)
                _flash("サーバーの最新内容を読み込みました。")
                st.rerun()

            actual = load_project_actual(current_pid)
            if actual is None:
                st.info("この案件の実績見積はまだ取り込まれていません。")
            else:
                # 突合ロジック改善前に取り込んだ実績は内訳（N-M-K）が展開されていない。
                # 元Excelが保存されていれば再解析、無ければ再アップロードを案内する
                has_groups = any(c.get('groups') for c in actual.get('categories', []))
                if not has_groups:
                    saved_file = load_actual_file(current_pid)
                    rc1, rc2 = st.columns([3, 1])
                    rc1.info("この実績見積は以前の読み取り方式で取り込まれています。"
                             "最新の突合（内訳行の展開）を使うには再解析してください。"
                             + ("" if saved_file else "元のExcelが保存されていないため、再アップロードをお願いします。"))
                    if saved_file and rc2.button("最新の方式で再解析", key="reparse_actual", type="primary"):
                        try:
                            parsed = excel_diff.parse_actual_estimate(saved_file[0])
                            save_project_actual(current_pid, parsed)
                            append_project_changelog(current_pid, '実績取込', f"実績見積を最新の方式で再解析（{saved_file[1]}）")
                            _flash("実績見積を再解析しました。")
                            st.rerun()
                        except Exception as exc:  # noqa: BLE001
                            st.error(f"再解析に失敗しました: {exc}")
                # 取り込み時の注意は差分を見るたびに参照できるようにしておく
                actual_warnings = actual.get('warnings') or []
                if actual_warnings:
                    with st.expander(f"⚠ 読み取り時の注意 {len(actual_warnings)}件", expanded=False):
                        for warn in actual_warnings:
                            st.markdown(f"- {warn}")
                alias_lib = load_item_alias_library()
                merge_lib = load_item_merge_library()
                diff = excel_diff.diff_estimates(
                    estimate, actual, alias_pairs_from_library(alias_lib, current_pid),
                    merges=merge_rules_from_library(merge_lib, current_pid))
                alias_prop_name = st.session_state['projects'].get(current_pid, {}).get('name', '')
                ai_total = diff['total_ai']
                act_total = diff['total_actual']
                rate_pct = (ai_total - act_total) / act_total * 100 if act_total else 0.0
                c1, c2, c3 = st.columns(3)
                c1.metric("AI見積（税抜）", f"{ai_total:,}円")
                c2.metric("実績見積（税抜）", f"{act_total:,}円")
                c3.metric("差額（AI−実績）", f"{ai_total - act_total:+,}円", f"{rate_pct:+.1f}%")
                if rate_pct < 0:
                    st.warning(
                        f"AI概算が実績を{abs(rate_pct):.1f}%下回っています。"
                        "サイドバーの「概算安全率」を上げると、概算段階で高めに出せます"
                        f"（既定+{DEFAULT_SAFETY_RATE_PCT:g}%）。")

                with st.expander("この見積をどう計算したか（算出根拠）"):
                    st.markdown(
                        "AI概算は「CADから拾った数量 × 単価マスターの単価」で1行ずつ積み上げています。"
                        "下表がその計算内容です（数量の出どころはCADの実測集計値・部屋データ・建具データ）。")
                    basis_rows = []
                    for c in estimate.categories:
                        for it in c.items:
                            basis_rows.append({
                                '工事種別': c.name, '品名': it.name, '摘要': it.summary,
                                '数量': it.quantity, '単位': it.unit,
                                '単価': it.estimate_price, '金額': it.estimate_amount,
                                '計算式': it.formula,
                            })
                    st.dataframe(pd.DataFrame(basis_rows), use_container_width=True,
                                 hide_index=True, height=320)
                    safety_cat = next((c for c in estimate.categories if c.no == 25), None)
                    if safety_cat:
                        st.info(
                            f"概算安全率として {safety_cat.estimate_total:,}円 を計上しています"
                            f"（{safety_cat.items[0].formula}）。CADに現れない打合せ造作・"
                            "グレードアップ・現場条件で実績が上振れする分の予備費です。"
                            "サイドバーで率を変更できます。")
                    else:
                        st.info("概算安全率は0%（計上なし）です。サイドバーで設定できます。")

                st.markdown("##### 工事種別ごとの差分")
                rows = []
                for cd in diff['category_diffs']:
                    rows.append({
                        '工事種別': cd['name'],
                        'AI見積': cd['ai_total'],
                        '実績見積': cd['actual_total'],
                        '差額(AI−実績)': cd['ai_total'] - cd['actual_total'],
                    })
                df_cat = pd.DataFrame(rows)
                st.dataframe(
                    df_cat.style.format({'AI見積': '{:,}', '実績見積': '{:,}', '差額(AI−実績)': '{:+,}'}),
                    use_container_width=True, hide_index=True)

                st.markdown("##### 明細の内訳（工事種別をクリックして詳細を見る）")
                st.caption(
                    "各工事種別を開くと、明細ごとに「金額が違う／AIにしかない／実績にしかない／一致」が"
                    "確認できます。同じ品名の明細は実績見積の粒度に合わせて1行にまとめて比較しています"
                    "（合計金額は変わりません）。")
                item_diffs = diff.get('item_diffs', {})
                kind_bg = {DETAIL_KIND_DIFF: '#fff7e6', DETAIL_KIND_AI_ONLY: '#e8f1ff',
                           DETAIL_KIND_ACTUAL_ONLY: '#ffecec', DETAIL_KIND_SAME: ''}

                def _detail_row_style(row):
                    bg = kind_bg.get(row['区分'], '')
                    return [f'background-color: {bg}' if bg else '' for _ in row]

                proj_notes = load_project_diff_notes(current_pid)
                fix_lib = load_diff_reason_library()

                def _special_names_of(cat_name: str) -> dict:
                    """この種別で登録済みの扱い {品名: ラベル}（案件特有／除外: 理由／AI要修正）。

                    他の案件で「全案件共通」として登録した「AIの金額が違う」も、ライブラリ（品名だけのキー）から拾って
                    同じ品名に「AI要修正（登録元: ○○邸）」と出す（2026-11-19 ご指摘: 全案件に渡って直したい）。
                    この案件自身の登録が後から上書きする。
                    """
                    out = {}
                    for lk, rec in fix_lib.items():
                        if not isinstance(rec, dict):
                            continue
                        kc, kn, _ks = parse_special_note_key(lk)
                        if kc != cat_name or not kn:
                            continue
                        # 自案件の登録は proj_notes 側で付ける。同じ物件名の別プランは別案件として扱う（project_id で判定）
                        ents = [e for e in rec.get('entries', [])
                                if isinstance(e, dict) and e.get('fix') and e.get('scope', 'global') != 'project'
                                and not library_entry_is_own(e, current_pid, alias_prop_name)]
                        if ents:
                            out[kn] = fix_note_label(ents[0], ents[0].get('property', ''))
                    for k, v in proj_notes.items():
                        if not isinstance(v, dict):
                            continue
                        kc, kn, ks = parse_special_note_key(k)
                        if kc != cat_name or not kn:
                            continue
                        if v.get('category') == PROJECT_SPECIFIC_CATEGORY:
                            label = PROJECT_SPECIFIC_LABEL
                        elif v.get('category') == EXCLUDED_CATEGORY:
                            label = f"{EXCLUDED_LABEL}: {str(v.get('reason') or '').split('：')[0][:20]}"
                        elif v.get('fix'):
                            label = fix_note_label(v)
                        else:
                            continue
                        out[(kn, ks) if is_summary_note_key(k) else kn] = label
                    return out

                # 部品のキーは工事種別の番号ではなく並び順で作る。実績にしかない種別は実績側の番号を持つため、
                # AI側の種別と番号が重なり重複キーで画面が止まることがあった（2026-11-12 監査）
                for ci, cd in enumerate(diff['category_diffs']):
                    detail_rows = category_detail_rows(item_diffs.get(cd['name']),
                                                       _special_names_of(cd['name']))
                    counts = detail_kind_counts(detail_rows)
                    with st.expander(detail_header(cd, counts), expanded=False):
                        if not detail_rows:
                            st.caption("明細がありません。")
                        else:
                            st.dataframe(
                                pd.DataFrame(detail_rows).style
                                .apply(_detail_row_style, axis=1)
                                .format({'AI金額': '{:,}', '実績金額': '{:,}', '差額(AI−実績)': '{:+,}'}),
                                use_container_width=True, hide_index=True,
                                height=min(60 + 35 * len(detail_rows), 520))
                            # 「まとめて計上」で突き合わせた行は、何をまとめたかを表の下に出す
                            for m_mg in (item_diffs.get(cd['name']) or {}).get('matched', []):
                                if not m_mg.get('via_merge'):
                                    continue
                                mg = m_mg.get('merge') or {}
                                ai_txt = '＋'.join(f"{x['name']} {int(x['amount']):,}円" for x in mg.get('ai_members', []))
                                ac_txt = '＋'.join(f"{x['name']} {int(x['amount']):,}円" for x in mg.get('actual_members', []))
                                line = (f"{MERGE_LABEL}: AI「{ai_txt}」＝{int(m_mg['ai_amount']):,}円 → "
                                        f"実績「{ac_txt}」＝{int(m_mg['actual_amount']):,}円")
                                if mg.get('missing'):
                                    line += f"（この物件に無い行: {'・'.join(mg['missing'])}）"
                                if mg.get('note'):
                                    line += f"　補足: {mg['note']}"
                                st.caption(line)
                            # 登録できる行: 金額が違う／AIにしかない／実績にしかない（「まとめ」済みの行は下の一覧で解除）
                            reg_rows = [r for r in detail_rows
                                        if r['区分'] in (DETAIL_KIND_DIFF, DETAIL_KIND_AI_ONLY, DETAIL_KIND_ACTUAL_ONLY)
                                        and not str(r.get('扱い') or '').startswith(MERGE_LABEL)]
                            if reg_rows:
                                reg_gen = st.session_state.get(f'_reg_gen_{ci}', 0)   # 登録した工事種別だけ表と補足を作り直す
                                st.markdown(
                                    "**チェックした行の登録**: 下の表で行にチェックを付け、実見積での扱い方を選んで"
                                    "登録すると、次回から自動で突き合わせます。")
                                reg_cols = ('区分', '扱い', 'AI品名', 'AI摘要', 'AI金額', '実績品名', '実績摘要', '実績金額',
                                            '差額(AI−実績)')
                                reg_df = pd.DataFrame([{'選択': False, **{k: r[k] for k in reg_cols}}
                                                       for r in reg_rows])
                                edited_reg = st.data_editor(
                                    reg_df, hide_index=True, use_container_width=True,
                                    key=f"alias_editor_{current_pid}_{ci}_{reg_gen}",
                                    disabled=list(reg_cols),
                                    column_config={
                                        '選択': st.column_config.CheckboxColumn('選択', width='small'),
                                        # 金額はカンマ区切りで（2026-11-19 ご指摘）
                                        'AI金額': st.column_config.NumberColumn('AI金額', format='localized'),
                                        '実績金額': st.column_config.NumberColumn('実績金額', format='localized'),
                                        '差額(AI−実績)': st.column_config.NumberColumn('差額(AI−実績)', format='localized'),
                                    })
                                selected = [r for r in edited_reg.to_dict('records') if r.get('選択')]
                                reg_kind = st.radio(
                                    "実見積での扱い（登録の種類）", REG_KINDS, key=f"reg_kind_{current_pid}_{ci}",
                                    captions=[REG_KIND_CAPTIONS[k] for k in REG_KINDS])
                                rk1, rk2 = st.columns([1, 2])
                                scope_label = rk1.radio(
                                    "適用範囲", ["全案件共通", "この案件のみ"], horizontal=True,
                                    key=f"alias_scope_{current_pid}_{ci}",
                                    disabled=(reg_kind == REG_KIND_SPECIAL),
                                    help="日本住建で常に同じ扱いなら「全案件共通」、この物件だけなら「この案件のみ」。"
                                         "後から一覧で変更できます（「この案件特有」は常にこの案件のみ）")
                                reg_note = rk2.text_input(
                                    "補足・どう処理しているか（任意）", key=f"reg_note_{current_pid}_{ci}_{reg_gen}",
                                    placeholder=REG_KIND_PLACEHOLDERS[reg_kind])
                                fix_cat = ''
                                if reg_kind == REG_KIND_FIX:
                                    fix_cat = st.selectbox(
                                        "違いの種類", FIX_REASON_OPTIONS, key=f"fix_cat_{current_pid}_{ci}",
                                        help="AIのどこが違うか。全案件共通で登録すると、他の案件の同じ品名にも"
                                             "「AI要修正」と出て、弊社に修正依頼として届きます")
                                ex_reason = ''
                                if reg_kind == REG_KIND_EXCLUDE:
                                    ex_reason = st.selectbox("不要の理由", EXCLUSION_REASONS,
                                                             key=f"excl_reason_{current_pid}_{ci}")
                                if reg_kind == REG_KIND_MERGE and selected:
                                    ai_t, ac_t = merge_selection_totals(selected)
                                    msg = f"AI側 {ai_t:,}円 ／ 実績側 {ac_t:,}円（差 {ai_t - ac_t:+,}円）"
                                    if ai_t == ac_t:
                                        st.success("チェックした行をまとめると合計が一致します: " + msg)
                                    else:
                                        st.caption("チェックした行をまとめたときの合計: " + msg)

                                def _register_merge(ai_m, ac_m, _cat=cd['name'], _note=reg_note, _scope=scope_label):
                                    scope = ALIAS_SCOPE_PROJECT if _scope.startswith("この案件") else ALIAS_SCOPE_GLOBAL
                                    entry = make_merge_entry(ai_m, ac_m, _cat, alias_prop_name,
                                                             now_jst().strftime('%Y-%m-%d %H:%M'), scope=scope,
                                                             project_id=current_pid, note=_note)
                                    latest_m, added_m = merge_library_add(load_item_merge_library(fresh=True), entry)
                                    if not added_m:
                                        _flash("この組み合わせは「まとめて計上」として登録済みです。", "info")
                                    else:
                                        save_item_merge_library(latest_m)
                                        append_project_changelog(
                                            current_pid, '実績取込',
                                            f"まとめて計上として登録: {merge_entry_text(entry)}（{ALIAS_SCOPE_LABEL[scope]}）"
                                            + (f" 補足: {entry['note']}" if entry['note'] else ''))
                                        _flash(f"「まとめて計上」として登録しました（{ALIAS_SCOPE_LABEL[scope]}）: "
                                               f"{merge_entry_text(entry)}")
                                    st.session_state[f'_reg_gen_{ci}'] = reg_gen + 1
                                    st.rerun()

                                if st.button("チェックした行を登録", key=f"reg_btn_{current_pid}_{ci}", type="primary"):
                                    if reg_kind == REG_KIND_MERGE:
                                        err, ai_m, ac_m = validate_merge_selection(selected)
                                        if err:
                                            st.error(err)
                                        else:
                                            _register_merge(ai_m, ac_m)
                                    elif reg_kind == REG_KIND_ALIAS:
                                        err, ai_row, ac_row = validate_alias_selection(selected)
                                        if err:
                                            st.error(err)
                                        else:
                                            scope = (ALIAS_SCOPE_PROJECT if scope_label.startswith("この案件")
                                                     else ALIAS_SCOPE_GLOBAL)
                                            entry = make_alias_entry(
                                                ai_row, ac_row, cd['name'], alias_prop_name,
                                                now_jst().strftime('%Y-%m-%d %H:%M'), scope=scope,
                                                project_id=current_pid)
                                            entry['note'] = reg_note.strip()
                                            latest_lib, added = alias_library_add(load_item_alias_library(fresh=True), entry)
                                            if not added:
                                                _flash("この組み合わせは登録済みです。", "info")
                                            else:
                                                save_item_alias_library(latest_lib)
                                                append_project_changelog(
                                                    current_pid, '実績取込',
                                                    f"同じ商品として登録: {entry['ai_name']} ⇔ {entry['actual_name']}"
                                                    f"（{ALIAS_SCOPE_LABEL[scope]}）"
                                                    + (f" 補足: {entry['note']}" if entry['note'] else ''))
                                                _flash(f"「{entry['ai_name']}」と「{entry['actual_name']}」を同じ商品として"
                                                       f"登録しました（{ALIAS_SCOPE_LABEL[scope]}）。")
                                            st.session_state[f'_reg_gen_{ci}'] = reg_gen + 1
                                            st.rerun()
                                    elif reg_kind == REG_KIND_FIX:
                                        # 「金額が違う」行の食い違いを、全案件共通／この案件のみ で記録する（2026-11-19 ご指摘）。
                                        # 差異理由と同じ辞書に fix フラグ付きで入れ、全案件共通はライブラリ経由で他案件にも出す
                                        err, rows_sel = validate_fix_selection(selected)
                                        if err:
                                            st.error(err)
                                        else:
                                            scope = ('project' if scope_label.startswith("この案件") else 'global')
                                            stamp = now_jst().strftime('%Y-%m-%d %H:%M')
                                            new_notes = dict(proj_notes)
                                            lib_entries = []
                                            for r in rows_sel:
                                                new_notes = split_legacy_for_rows(new_notes, cd['name'], r, detail_rows)
                                                nm, sm = detail_row_note_target(r)
                                                key = special_note_key(cd['name'], nm, sm)
                                                new_notes[key] = make_fix_note(fix_cat, reg_note, scope, r, stamp)
                                                lib_entries.append({
                                                    'key': note_library_key(key), 'item': nm,
                                                    'category': new_notes[key]['category'],
                                                    'reason': new_notes[key]['reason'],
                                                    'property': alias_prop_name, 'diff': new_notes[key]['diff'],
                                                    'scope': scope, 'fix': True, 'project_id': current_pid})
                                            save_project_diff_notes(current_pid, new_notes)
                                            # 「この案件のみ」はライブラリに入れない（差異の理由の保存と同じ扱い。2026-11-22 反証）
                                            if scope != 'project':
                                                update_diff_reason_library(lib_entries)
                                            scope_txt = 'この案件のみ' if scope == 'project' else '全案件共通'
                                            cat_txt = new_notes[key]['category']
                                            append_project_changelog(
                                                current_pid, '実績取込',
                                                f"AIの金額が違うとして登録: " + " / ".join(e['item'] for e in lib_entries)
                                                + f"（{cat_txt}・{scope_txt}）"
                                                + (f" 補足: {reg_note.strip()}" if reg_note.strip() else ''))
                                            if scope == 'project':
                                                _flash(f"{len(rows_sel)}件を「AIの金額が違う」（{cat_txt}・この案件のみ）として登録しました。")
                                            else:
                                                _flash(f"{len(rows_sel)}件を「AIの金額が違う」（{cat_txt}・全案件共通）として登録しました。"
                                                       "他の案件の同じ品名にも「AI要修正」と表示され、弊社へ修正依頼として届きます。")
                                            st.session_state[f'_reg_gen_{ci}'] = reg_gen + 1
                                            st.rerun()
                                    elif reg_kind == REG_KIND_SPECIAL:
                                        err, rows_sel = validate_special_selection(selected)
                                        if err:
                                            st.error(err)
                                        else:
                                            new_notes = dict(proj_notes)
                                            lib_entries = []
                                            for r in rows_sel:
                                                # 旧形式（品名だけ）の理由は同じ品名の各行へ移してから登録する（書いた理由を引き継ぐ・
                                                # 見えない旧キーが残って取り下げが止まるのを防ぐ。2026-11-12 反証）
                                                new_notes = split_legacy_for_rows(new_notes, cd['name'], r, detail_rows)
                                                nm, sm = detail_row_note_target(r)   # 差異理由の表と同じキー（AI側があればAI側）
                                                key = special_note_key(cd['name'], nm, sm)
                                                prev = new_notes.get(key, {})
                                                new_notes[key] = {
                                                    'category': PROJECT_SPECIFIC_CATEGORY,
                                                    'reason': (reg_note.strip() or prev.get('reason')
                                                               or '図面に表れない物件固有の項目'),
                                                    'scope': 'project',
                                                    'diff': int(r.get('差額(AI−実績)') or 0),
                                                    'updated_at': now_jst().strftime('%Y-%m-%d %H:%M'),
                                                }
                                                lib_entries.append({
                                                    'key': note_library_key(key), 'item': nm,
                                                    'category': PROJECT_SPECIFIC_CATEGORY,
                                                    'reason': new_notes[key]['reason'],
                                                    'property': alias_prop_name,
                                                    'diff': new_notes[key]['diff'], 'scope': 'project',
                                                })
                                            save_project_diff_notes(current_pid, new_notes)
                                            update_diff_reason_library(lib_entries)
                                            append_project_changelog(
                                                current_pid, '実績取込',
                                                f"案件特有として登録: " + " / ".join(e['item'] for e in lib_entries))
                                            _flash(f"{len(rows_sel)}件を「この案件特有（全案件には該当しない）」として登録しました。")
                                            st.session_state[f'_reg_gen_{ci}'] = reg_gen + 1
                                            st.rerun()
                                    else:   # 不要（除外）: 理由（構造・条例など）付きで登録し、学習の材料にする
                                        err, rows_sel = validate_exclusion_selection(selected, ex_reason)
                                        if err:
                                            st.error(err)
                                        else:
                                            scope = ('project' if scope_label.startswith("この案件") else 'global')
                                            reason_text = ex_reason + (f"：{reg_note.strip()}" if reg_note.strip() else "")
                                            new_notes = dict(proj_notes)
                                            lib_entries = []
                                            for r in rows_sel:
                                                new_notes = split_legacy_for_rows(new_notes, cd['name'], r, detail_rows)
                                                nm, sm = detail_row_note_target(r)
                                                key = special_note_key(cd['name'], nm, sm)
                                                new_notes[key] = {
                                                    'category': EXCLUDED_CATEGORY, 'reason': reason_text, 'scope': scope,
                                                    'diff': int(r.get('差額(AI−実績)') or 0),
                                                    'updated_at': now_jst().strftime('%Y-%m-%d %H:%M'),
                                                }
                                                lib_entries.append({'key': note_library_key(key), 'item': nm,
                                                                    'category': EXCLUDED_CATEGORY,
                                                                    'reason': reason_text, 'property': alias_prop_name,
                                                                    'diff': new_notes[key]['diff'], 'scope': scope})
                                            save_project_diff_notes(current_pid, new_notes)
                                            update_diff_reason_library(lib_entries)
                                            append_project_changelog(
                                                current_pid, '実績取込',
                                                f"不要（除外）として登録: " + " / ".join(e['item'] for e in lib_entries)
                                                + f"（{reason_text}・{'この案件のみ' if scope == 'project' else '全案件共通'}）")
                                            _flash(f"{len(rows_sel)}件を「不要（除外）」として登録しました（{reason_text}）。")
                                            st.session_state[f'_reg_gen_{ci}'] = reg_gen + 1
                                            st.rerun()
                                # 合計が一致する組み合わせ（まとめの候補）: チェックしなくてもワンクリックで登録できる
                                if reg_kind == REG_KIND_MERGE:
                                    # 案件特有・除外として登録済みの行は候補に入れない
                                    labeled = {(r['AI品名'], r['AI摘要']) for r in detail_rows if r.get('扱い')} | \
                                              {(r['実績品名'], r['実績摘要']) for r in detail_rows if r.get('扱い')}
                                    for si, sg in enumerate(suggest_merge_candidates(item_diffs.get(cd['name']), labeled)):
                                        if si == 0:
                                            st.markdown("**合計が一致する組み合わせ（まとめの候補）**")
                                        sc1, sc2 = st.columns([5, 1.4])
                                        sc1.caption(
                                            "AI「" + "＋".join(f"{m['name']} {m['amount']:,}" for m in sg['ai'])
                                            + f"」＝{sg['ai_total']:,}円 → 実績「"
                                            + "＋".join(f"{m['name']} {m['amount']:,}" for m in sg['actual'])
                                            + f"」＝{sg['actual_total']:,}円")
                                        if sc2.button("この組をまとめて登録", key=f"merge_sugg_{current_pid}_{ci}_{si}"):
                                            _register_merge(sg['ai'], sg['actual'])
                                # 単価マスタから類似候補を拾う。重いので要求時のみ計算（2026-11-12 監査で作り直し）
                                #  - 設計部マスタ（無ければアプリの単価マスタ）の項目は「見積に追加」する
                                #  - 「同じ商品」の登録先は、AI見積が実際に出す名称（AIにしかない行・アプリの単価マスタ）から選ぶ
                                if st.checkbox("単価マスタから類似候補を表示（実績にしかない行）",
                                               key=f"cand_toggle_{current_pid}_{ci}"):
                                    ac_rows = [r for r in reg_rows if r['区分'] == DETAIL_KIND_ACTUAL_ONLY][:20]
                                    ai_only_rows = [r for r in reg_rows if r['区分'] == DETAIL_KIND_AI_ONLY]
                                    design_rows = load_design_master().get('rows') or []
                                    tanka_rows = tanka_master_rows(csv_path)
                                    add_vocab = design_vocabulary(design_rows) or tanka_rows

                                    def _cand_label(sg):
                                        price = (f"・{int(sg['estimate_price']):,}円/{sg.get('unit') or '-'}"
                                                 if sg.get('estimate_price') else '')
                                        return (f"{sg['name']}{'｜' + sg['summary'] if sg.get('summary') else ''}"
                                                f"（{sg.get('score', 0):.2f}{price}）")
                                    if not ac_rows:
                                        st.caption("実績にしかない行はありません。")
                                    else:
                                        cand_rows = []
                                        for r in ac_rows:
                                            sugg = master_lookup.suggest_similar(
                                                r['実績品名'], r['実績摘要'], add_vocab, top_n=3, category=cd['name'])
                                            labels = [_cand_label(sg) for sg in sugg]
                                            cand_rows.append({'実績品名': r['実績品名'], '実績摘要': r['実績摘要'],
                                                              '実績数量': r.get('実績数量', ''),
                                                              '候補1': labels[0] if len(labels) > 0 else '',
                                                              '候補2': labels[1] if len(labels) > 1 else '',
                                                              '候補3': labels[2] if len(labels) > 2 else ''})
                                        st.dataframe(pd.DataFrame(cand_rows), use_container_width=True, hide_index=True)
                                        tgt_labels = [f"{r['実績品名']}｜{r['実績摘要']}" if r['実績摘要'] else r['実績品名']
                                                      for r in ac_rows]
                                        tgt_i = st.selectbox("対象の実績明細", list(range(len(ac_rows))),
                                                             format_func=lambda i: tgt_labels[i],
                                                             key=f"cand_target_{current_pid}_{ci}")
                                        tgt = ac_rows[tgt_i]
                                        # ---- 単価マスタの項目を、この案件の見積に追加する ----
                                        st.markdown("**設計部の単価マスタから見積に追加**" if design_rows
                                                    else "**単価マスタから見積に追加**")
                                        d_sugg = master_lookup.suggest_similar(
                                            tgt['実績品名'], tgt['実績摘要'], add_vocab, top_n=5, category=cd['name'])
                                        if d_sugg:
                                            dc1, dc2, dc3 = st.columns([3, 1, 1])
                                            d_i = dc1.selectbox("追加する項目", list(range(len(d_sugg))),
                                                                format_func=lambda i: _cand_label(d_sugg[i]),
                                                                key=f"cand_pick_{current_pid}_{ci}")
                                            sg = d_sugg[d_i]
                                            qty0 = parse_quantity_jp(tgt.get('実績数量'), allow_bare=True) or 1.0
                                            d_qty = dc2.number_input("数量", min_value=0.01, value=float(qty0),
                                                                     key=f"cand_qty_{current_pid}_{ci}_{tgt_i}")
                                            bd = design_breakdown_rows(design_rows, sg.get('code')) if design_rows else []
                                            if bd:
                                                st.caption("内訳: " + " / ".join(
                                                    f"{b['name']}（{int(b.get('estimate_price') or 0):,}円）" for b in bd))
                                            if not sg.get('estimate_price'):
                                                st.caption("この項目は単価が0円（別途見積）です。見積修正タブで単価を入れて追加してください。")
                                            if dc3.button("見積に追加", key=f"cand_add_{current_pid}_{ci}",
                                                          disabled=not sg.get('estimate_price')):
                                                cat_pairs = [(c.no, c.name) for c in estimate_base.categories]
                                                ai_cat = next((c for c in estimate_base.categories if c.name == cd['name']), None)
                                                cat_no = ai_cat.no if ai_cat else design_category_no(sg, cat_pairs, tanka_rows=tanka_rows)
                                                ni = design_item_to_new_item(sg, cat_no, d_qty, tanka_rows=tanka_rows,
                                                                             design_rows=design_rows)
                                                mods.setdefault('new_items', []).append(ni)
                                                set_project_state('mods', mods)
                                                persist_project_mods()
                                                append_project_changelog(
                                                    current_pid, '見積修正',
                                                    f"単価マスタから追加: {ni['name']}（{ni['quantity']:g}{ni['unit']} × "
                                                    f"{ni['estimate_price']:,}円）")
                                                _flash(f"「{ni['name']}」をこの案件の見積に追加しました（見積修正タブで直せます）。")
                                                st.rerun()
                                        else:
                                            st.caption("似ている項目は見つかりませんでした。")
                                        # ---- AI見積の明細と同じ商品として登録する ----
                                        st.markdown("**AI見積の明細と同じ商品として登録**")
                                        # 登録先は、この工事種別でAI見積が実際に出している明細（名称＋摘要）から選ぶ。
                                        # 単価マスタの摘要と見積の摘要（CAD由来）が違い、登録しても突き合わない
                                        # ことがあったため（2026-11-12 反証）
                                        ai_opts = [{'name': r['AI品名'], 'summary': r['AI摘要'],
                                                    'label': f"AIにしかない行: {r['AI品名']}{'｜' + r['AI摘要'] if r['AI摘要'] else ''}"}
                                                   for r in ai_only_rows]
                                        seen_ai = {(o['name'], o['summary']) for o in ai_opts}
                                        # すでに実績と突き合っているAIの明細は出さない（選ぶと正しい一致を崩すか、何も変わらない）
                                        seen_ai |= {(r.get('AI品名', ''), r.get('AI摘要', '')) for r in detail_rows
                                                    if r['区分'] in (DETAIL_KIND_SAME, DETAIL_KIND_DIFF)}
                                        est_cat = next((c for c in estimate.categories if c.name == cd['name']), None)
                                        est_rows = [{'name': it.name, 'summary': it.summary or '', 'estimate_price': int(it.estimate_price or 0),
                                                     'unit': it.unit, 'category': cd['name']}
                                                    for it in (est_cat.items if est_cat else [])]
                                        for s2 in master_lookup.suggest_similar(tgt['実績品名'], tgt['実績摘要'], est_rows,
                                                                                top_n=5, category=cd['name']):
                                            if (s2['name'], s2.get('summary', '')) not in seen_ai:
                                                seen_ai.add((s2['name'], s2.get('summary', '')))
                                                ai_opts.append({'name': s2['name'], 'summary': s2.get('summary', ''),
                                                                'label': f"AI見積の明細: {_cand_label(s2)}"})
                                        if ai_opts:
                                            ac1, ac2 = st.columns([3, 1])
                                            a_i = ac1.selectbox("AI側の名称", list(range(len(ai_opts))),
                                                                format_func=lambda i: ai_opts[i]['label'],
                                                                key=f"cand_ai_{current_pid}_{ci}")
                                            if ac2.button("同じ商品として登録", key=f"cand_reg_{current_pid}_{ci}"):
                                                o = ai_opts[a_i]
                                                err = validate_alias_pair(o['name'], o['summary'], tgt['実績品名'], tgt['実績摘要'])
                                                if err:
                                                    st.error(err)
                                                else:
                                                    scope = (ALIAS_SCOPE_PROJECT if scope_label.startswith("この案件")
                                                             else ALIAS_SCOPE_GLOBAL)
                                                    entry = make_alias_entry(
                                                        {'AI品名': o['name'], 'AI摘要': o['summary']}, tgt,
                                                        cd['name'], alias_prop_name, now_jst().strftime('%Y-%m-%d %H:%M'),
                                                        scope=scope, project_id=current_pid)
                                                    latest_lib, added = alias_library_add(load_item_alias_library(fresh=True), entry)
                                                    if not added:
                                                        _flash("この組み合わせは登録済みです。", "info")
                                                    else:
                                                        save_item_alias_library(latest_lib)
                                                        append_project_changelog(
                                                            current_pid, '実績取込',
                                                            f"同じ商品として登録（単価マスタ）: {entry['ai_name']} ⇔ {entry['actual_name']}"
                                                            f"（{ALIAS_SCOPE_LABEL[scope]}）")
                                                        _flash(f"「{entry['ai_name']}」と「{entry['actual_name']}」を同じ商品として"
                                                               f"登録しました（{ALIAS_SCOPE_LABEL[scope]}）。")
                                                    st.rerun()
                # ===== 登録済みの「同じ商品」一覧（適用範囲の変更・解除） =====
                visible_aliases = [(i, e) for i, e in enumerate(alias_lib) if alias_applies(e, current_pid)]
                other_project_aliases = len(alias_lib) - len(visible_aliases)
                with st.expander(f"登録済みの「同じ商品」（この案件に適用 {len(visible_aliases)}件"
                                 f"{'・他案件特有 ' + str(other_project_aliases) + '件は非表示' if other_project_aliases else ''}）"):
                    if not visible_aliases:
                        st.caption("まだ登録がありません。各工事種別を開いて登録できます。")
                    for i, e in visible_aliases:
                        is_project = e.get('scope') == ALIAS_SCOPE_PROJECT
                        ai_txt = e.get('ai_name', '') + (f"｜{e['ai_summary']}" if e.get('ai_summary') else '')
                        ac_txt = e.get('actual_name', '') + (f"｜{e['actual_summary']}" if e.get('actual_summary') else '')
                        ac1, ac2, ac3 = st.columns([5, 1.6, 0.8])
                        ac1.markdown(
                            f"AI「{_html.escape(ai_txt)}」 ⇔ 実績「{_html.escape(ac_txt)}」　"
                            f"<span style='font-size:0.8rem;color:#4a5568;'>{_html.escape(e.get('category', ''))}・"
                            f"<b>{ALIAS_SCOPE_LABEL.get(e.get('scope'), '全案件共通')}</b>・{e.get('at', '')}・"
                            f"登録元: {_html.escape(e.get('property', ''))}</span>"
                            + (f"<br><span style='font-size:0.85rem;color:#4a5568;'>補足: {_html.escape(e['note'])}</span>"
                               if e.get('note') else ''), unsafe_allow_html=True)
                        # 「この案件のみ」は登録元の案件に限る、の意味。別の案件から見たときは文言で示す（2026-11-13 反証）
                        own = (_clean_pid(e.get('project_id')) or current_pid) == current_pid
                        if ac2.button("全案件共通に変更" if is_project
                                      else ("この案件のみに変更" if own else "登録元の案件のみに変更"),
                                      key=f"alias_scope_toggle_{i}"):
                            save_item_alias_library(alias_library_set_scope(
                                load_item_alias_library(fresh=True), e,
                                ALIAS_SCOPE_GLOBAL if is_project else ALIAS_SCOPE_PROJECT, current_pid))
                            _flash("適用範囲を変更しました。")
                            st.rerun()
                        if ac3.button("解除", key=f"alias_del_{i}"):
                            # 並び順ではなく中身で特定して消す（その間に他の登録が増えても別の組を消さない）
                            save_item_alias_library(alias_library_remove(load_item_alias_library(fresh=True), e))
                            _flash("同じ商品の登録を解除しました。")
                            st.rerun()

                # ===== 登録済みの「まとめて計上」一覧（適用範囲の変更・解除） =====
                visible_merges = [(i, e) for i, e in enumerate(merge_lib) if alias_applies(e, current_pid)]
                other_project_merges = len(merge_lib) - len(visible_merges)
                with st.expander(f"登録済みの「まとめて計上」（この案件に適用 {len(visible_merges)}件"
                                 f"{'・他案件特有 ' + str(other_project_merges) + '件は非表示' if other_project_merges else ''}）"):
                    if not visible_merges:
                        st.caption("まだ登録がありません。各工事種別を開き、行にチェックして「まとめて計上」で登録できます。")
                    for i, e in visible_merges:
                        is_project = e.get('scope') == ALIAS_SCOPE_PROJECT
                        mc1, mc2, mc3 = st.columns([5, 1.6, 0.8])
                        mc1.markdown(
                            f"{_html.escape(merge_entry_text(e))}　"
                            f"<span style='font-size:0.8rem;color:#4a5568;'>"
                            f"<b>{ALIAS_SCOPE_LABEL.get(e.get('scope'), '全案件共通')}</b>・{_html.escape(e.get('at', ''))}・"
                            f"登録元: {_html.escape(e.get('property', ''))}</span>"
                            + (f"<br><span style='font-size:0.85rem;color:#4a5568;'>補足: {_html.escape(e['note'])}</span>"
                               if e.get('note') else ''), unsafe_allow_html=True)
                        own = (_clean_pid(e.get('project_id')) or current_pid) == current_pid
                        if mc2.button("全案件共通に変更" if is_project
                                      else ("この案件のみに変更" if own else "登録元の案件のみに変更"),
                                      key=f"merge_scope_toggle_{i}"):
                            save_item_merge_library(merge_library_set_scope(
                                load_item_merge_library(fresh=True), e,
                                ALIAS_SCOPE_GLOBAL if is_project else ALIAS_SCOPE_PROJECT, current_pid))
                            _flash("適用範囲を変更しました。")
                            st.rerun()
                        if mc3.button("解除", key=f"merge_del_{i}"):
                            save_item_merge_library(merge_library_remove(load_item_merge_library(fresh=True), e))
                            append_project_changelog(current_pid, '実績取込', f"まとめて計上を解除: {merge_entry_text(e)}")
                            _flash("「まとめて計上」の登録を解除しました。")
                            st.rerun()

                # ===== 登録済みの「AIの金額が違う」一覧（全案件共通は他案件の登録も見える） =====
                # 全案件共通はライブラリ（他案件の登録も含む）、この案件のみ はこの案件の辞書から数える
                fix_rows = []
                for lk, rec in fix_lib.items():
                    if not isinstance(rec, dict):
                        continue
                    kc_f, kn_f, _ = parse_special_note_key(lk)
                    for e in rec.get('entries', []):
                        if not (isinstance(e, dict) and e.get('fix')) or e.get('scope', 'global') == 'project':
                            continue
                        fix_rows.append({'工事種別': kc_f, '品名': kn_f, '違いの種類': e.get('category', ''),
                                         '補足': e.get('reason', ''), '適用範囲': '全案件共通',
                                         '登録元': e.get('property', ''), '登録日': e.get('date', '')})
                for k_f, v_f in proj_notes.items():
                    if isinstance(v_f, dict) and v_f.get('fix') and v_f.get('scope') == 'project':
                        kc_f, kn_f, _ = parse_special_note_key(k_f)
                        fix_rows.append({'工事種別': kc_f, '品名': kn_f, '違いの種類': v_f.get('category', ''),
                                         '補足': v_f.get('reason', ''), '適用範囲': 'この案件のみ',
                                         '登録元': alias_prop_name, '登録日': str(v_f.get('updated_at', ''))[:10]})
                n_fix_global = sum(1 for r in fix_rows if r['適用範囲'] == '全案件共通')
                with st.expander(f"登録済みの「AIの金額が違う」（全案件共通 {n_fix_global}件・"
                                 f"この案件のみ {len(fix_rows) - n_fix_global}件）"):
                    if not fix_rows:
                        st.caption("まだ登録がありません。各工事種別を開き、「金額が違う」行にチェックして"
                                   "「AIの金額が違う」で登録できます。")
                    else:
                        st.caption("全案件共通の登録は、他の案件の同じ品名にも「AI要修正」と出て、弊社に修正依頼として届きます。"
                                   "取り下げるときは、下の「差異の理由」の表でその行の分類と理由を空にして保存してください。")
                        st.dataframe(pd.DataFrame(fix_rows), use_container_width=True, hide_index=True)

                # ===== 差異の理由を記入して学習させる =====
                st.markdown("")
                st.markdown("##### 差異の理由を記入（学習データになります）")
                st.caption(
                    "「なぜこの金額差が出たのか」を記入して保存すると、案件をまたいで蓄積され、"
                    "同じ品名が別の案件で出たときに過去の理由が参考として表示されます。"
                    "AI側の数量・単位・単価はそのまま「どう計算して出した金額か」を表しています。")

                notes = load_project_diff_notes(current_pid)
                lib = load_diff_reason_library()
                prop_name = st.session_state['projects'].get(current_pid, {}).get('name', '')

                note_rows = []
                for cat_name, d in diff.get('item_diffs', {}).items():
                    for m in d.get('matched', []):
                        if m['diff'] == 0:
                            continue
                        # 「まとめ」で突き合わせた行は、理由を1行側（実績の安全対策費など）に紐づける
                        nt_name, nt_sum = merge_note_target(m) if m.get('via_merge') else (m['ai_name'], None)
                        note_rows.append({
                            '_摘要候補': ([nt_sum] if nt_sum is not None
                                      else [m.get('ai_summary', ''), m.get('actual_summary', '')]),
                            '工事種別': cat_name, '区分': 'まとめ' if m.get('via_merge') else '金額差', '品名': nt_name,
                            '摘要': (nt_sum if nt_sum is not None
                                   else (m.get('actual_summary') or m.get('ai_summary', ''))),
                            'AI数量': m.get('ai_quantity', 0), '実績数量': m.get('actual_quantity', 0),
                            '単位': m.get('unit', ''),
                            'AI金額': m['ai_amount'], '実績金額': m['actual_amount'],
                            '差額': m['diff'],
                        })
                    for x in d.get('ai_only', []):
                        note_rows.append({
                            '_摘要候補': [x.get('summary', '')],
                            '工事種別': cat_name, '区分': 'AIのみ', '品名': x['name'],
                            '摘要': x.get('summary', ''),
                            'AI数量': x.get('quantity', 0), '実績数量': 0,
                            '単位': x.get('unit', ''),
                            'AI金額': x['amount'], '実績金額': 0, '差額': x['amount'],
                        })
                    for x in d.get('actual_only', []):
                        note_rows.append({
                            '_摘要候補': [x.get('summary', '')],
                            '工事種別': cat_name, '区分': '実績のみ', '品名': x['name'],
                            '摘要': x.get('summary', ''),
                            'AI数量': 0, '実績数量': x.get('quantity', 0),
                            '単位': x.get('unit', ''),
                            'AI金額': 0, '実績金額': x['amount'], '差額': -x['amount'],
                        })
                note_rows.sort(key=lambda r: -abs(r['差額']))

                if not note_rows:
                    st.info("金額差のある明細はありません。")
                else:
                    only_unfilled = st.checkbox(
                        "未記入のみ表示", value=False, key="diff_note_filter")
                    for r in note_rows:
                        # 読んだキーにそのまま書く（摘要付きの登録を品名だけのキーへ複製しない。2026-11-12 反証）
                        key = resolve_note_key(notes, r['工事種別'], r['品名'], r.pop('_摘要候補'))
                        r['_key'] = key
                        saved = notes.get(key) or {}
                        r['分類'] = saved.get('category', '')
                        r['適用範囲'] = (NOTE_SCOPE_PROJECT if saved.get('scope') == 'project'
                                     or saved.get('category') == PROJECT_SPECIFIC_CATEGORY
                                     else NOTE_SCOPE_GLOBAL)
                        r['差異の理由'] = saved.get('reason', '')
                        r['過去の理由（参考）'] = past_reason_hint(lib, key, prop_name)
                    shown = [r for r in note_rows
                             if not only_unfilled or not r['差異の理由']]
                    st.caption(f"差額の大きい順に {len(shown)} 件（金額差のある明細のみ）")
                    edited = st.data_editor(
                        pd.DataFrame(shown),
                        key=f"diff_notes_editor_{current_pid}",
                        use_container_width=True, hide_index=True,
                        column_config={
                            '分類': st.column_config.SelectboxColumn(
                                '分類', options=DIFF_REASON_CATEGORIES, width='small'),
                            '適用範囲': st.column_config.SelectboxColumn(
                                '適用範囲', options=[NOTE_SCOPE_GLOBAL, NOTE_SCOPE_PROJECT], width='small',
                                help="普遍的な理由なら「全案件共通」（他案件の参考に出る）、"
                                     "この物件だけの事情なら「この案件のみ」"),
                            '差異の理由': st.column_config.TextColumn(
                                '差異の理由（なぜ金額が違うか）', width='large'),
                            '過去の理由（参考）': st.column_config.TextColumn(
                                '過去の理由（参考）', width='medium'),
                            'AI金額': st.column_config.NumberColumn('AI金額', format='localized'),
                            '実績金額': st.column_config.NumberColumn('実績金額', format='localized'),
                            '差額': st.column_config.NumberColumn('差額(AI−実績)', format='localized'),
                            '_key': None,
                        },
                        disabled=['工事種別', '区分', '品名', '摘要', 'AI数量', '実績数量',
                                  '単位', 'AI金額', '実績金額', '差額', '過去の理由（参考）'],
                    )
                    if st.button("差異の理由を保存して学習させる", type="primary",
                                 key="save_diff_notes"):
                        # 旧形式（品名だけ）のキーを読んでいた行は、その行の『工事種別|品名|摘要』へ書き分ける。
                        # 同じキーの行が複数あるときは、読み込んだ値から変わった行を優先する（2026-11-12 反証）
                        new_notes, raw_entries = apply_note_table(
                            notes, edited.to_dict('records'), [r['_key'] for r in note_rows],
                            now_jst().strftime('%Y-%m-%d %H:%M'))
                        lib_entries = [{**e, 'property': prop_name, 'project_id': current_pid} for e in raw_entries]
                        save_project_diff_notes(current_pid, new_notes)
                        # 理由を消した行・「この案件のみ」に変えた行は、他案件の参考（ライブラリ）からも外す
                        withdrawn_proj = withdrawn_note_keys(notes, new_notes)
                        withdrawn = library_keys_to_withdraw(withdrawn_proj, new_notes)
                        if withdrawn:
                            st.session_state.pop('_diff_lib', None)
                            lib_now = load_diff_reason_library()
                            lib_new = diff_library_remove(lib_now, withdrawn, prop_name)
                            if lib_new != lib_now:
                                save_diff_reason_library(lib_new)
                        # 同じ品名の別の行に理由が残っていて取り下げなかった項目は、残っている理由で書き直す
                        # （取り下げた文が他案件の参考に残らないように）
                        kept_lib = {note_library_key(k) for k in withdrawn_proj} - set(withdrawn)
                        have = {e['key'] for e in lib_entries}
                        for k, v in new_notes.items():
                            lk = note_library_key(k)
                            if (lk in kept_lib and lk not in have and isinstance(v, dict) and v.get('reason')
                                    and v.get('scope') != 'project'):
                                lib_entries.append({'key': lk, 'item': parse_special_note_key(k)[1],
                                                    'category': v.get('category', ''), 'reason': v['reason'],
                                                    'property': prop_name, 'diff': int(v.get('diff') or 0),
                                                    'scope': 'global'})
                                have.add(lk)
                        update_diff_reason_library([e for e in lib_entries if e.get('scope') != 'project'])
                        append_project_changelog(
                            current_pid, '実績取込',
                            f"差異理由を{len(lib_entries)}件登録（学習データへ蓄積）")
                        _flash(f"差異の理由を保存しました（{len(lib_entries)}件を学習データへ蓄積）。")
                        st.rerun()

                st.markdown("")
                diff_files = st.file_uploader(
                    "差分レポートに添付するファイル（任意・複数可）",
                    accept_multiple_files=True, key="diff_fb_files",
                    help="実績見積のExcelや根拠資料を添付して弊社へ送れます（1ファイル10MB／合計20MBまで）")
                if st.button("この差分をフィードバックとして送信", key="send_diff_fb"):
                    summary_text = excel_diff.diff_summary_text(diff)
                    reason_lines = [
                        f"  [{k.split('|')[0]}] {k.split('|', 1)[1]}: "
                        f"{v.get('category', '')} / {v.get('reason', '')}"
                        for k, v in load_project_diff_notes(current_pid).items()
                        if v.get('reason')
                    ]
                    if reason_lines:
                        summary_text += ("\n■ 差異の理由（現場記入）\n"
                                         + "\n".join(reason_lines[:30]))
                    uploads = [{'name': f.name, 'data': f.getvalue()}
                               for f in (diff_files or [])]
                    result = send_feedback_to_company(
                        name="実績差分レポート（自動）", email="",
                        category="実績差分レポート", message=summary_text,
                        attachments=uploads,
                        property_name=prop_name,
                    )
                    if result.get('success'):
                        fbs = load_project_feedbacks(current_pid)
                        fb_id = result.get('feedback_id', '')
                        fbs.append({
                            'timestamp': now_jst().strftime('%Y-%m-%d %H:%M'),
                            'category': '実績差分レポート', 'name': '自動生成',
                            'body': summary_text, 'priority': '通常', 'status': '未対応',
                            'feedback_id': fb_id,
                            'attachments': save_feedback_files(current_pid, fb_id, uploads),
                        })
                        save_project_feedbacks(current_pid, fbs)
                        st.success("差分レポートをフィードバックとして送信しました。")
                    else:
                        st.error("送信に失敗しました: " + " / ".join(result.get('errors', [])))

    # ===== 打合せ変更タブ =====
    with tab_meeting:
        _render_assist_panel("meeting", "打合せ変更")
        st.markdown("#### 打合せによる変更の反映")
        st.markdown(
            "お客様との打合せ音声・提案書・議事録をアップすると、AIが「見積のどこが変わるか」を抽出します。"
            "内容を確認して承認すると見積に反映され、変更履歴に記録されます。")
        try:
            import ai_client
        except Exception as exc:
            ai_client = None
            st.warning(f"AIモジュールを読み込めませんでした: {exc}")

        if ai_client is not None:
            caps = ai_client.ai_capabilities()
            if not caps.get('text'):
                st.info(
                    "AI機能を使うには ANTHROPIC_API_KEY の設定が必要です"
                    "（Streamlit CloudのSecretsに追加してください）。")
            else:
                src_doc, src_voice = st.tabs(["📄 提案書・議事録から", "🎤 音声から"])

                with src_doc:
                    up_doc = st.file_uploader(
                        "提案書・議事録・打合せメモ（PDF / Word / Excel / テキスト）",
                        type=['pdf', 'docx', 'xlsx', 'txt'], key="meeting_doc")
                    if up_doc is not None and st.button("この書類から変更点を抽出", key="btn_doc_analyze"):
                        try:
                            with st.spinner("書類を解析中..."):
                                doc_text = ai_client.extract_text_from_upload(up_doc.read(), up_doc.name)
                                proposals = ai_client.analyze_document_changes(
                                    doc_text, _estimate_summary_json(estimate))
                            if not proposals:
                                _flash("この書類から見積の変更点は見つかりませんでした。", "info")
                            set_project_state('ai_proposals', proposals)
                            set_project_state('ai_proposals_epoch',
                                              int(get_project_state('ai_proposals_epoch', 0) or 0) + 1)
                            set_project_state('ai_proposals_src', f"提案書反映（{up_doc.name}）")
                            st.rerun()
                        except Exception as exc:
                            st.error(f"解析に失敗しました: {exc}")

                with src_voice:
                    if not caps.get('transcribe'):
                        st.info("音声機能には OPENAI_API_KEY の設定が必要です。")
                    else:
                        audio_bytes = None
                        audio_name = ""
                        up_audio = st.file_uploader(
                            "打合せ音声ファイル（mp3 / m4a / wav）",
                            type=['mp3', 'm4a', 'wav'], key="meeting_audio")
                        if up_audio is not None:
                            audio_bytes, audio_name = up_audio.read(), up_audio.name
                        if hasattr(st, 'audio_input'):
                            mic = st.audio_input(
                                "またはマイクで指示を録音（例:「システムバスを1616に変更して」）",
                                key="meeting_mic")
                            if mic is not None:
                                audio_bytes, audio_name = mic.read(), "mic.wav"
                        if audio_bytes and st.button("文字起こしする", key="btn_transcribe"):
                            if len(audio_bytes) > 25 * 1024 * 1024:
                                st.error(
                                    f"音声ファイルが大きすぎます（{len(audio_bytes) / 1024 / 1024:.0f}MB）。"
                                    "文字起こしは25MBまでです。長い打合せ音声は分割してアップしてください。")
                            else:
                                try:
                                    with st.spinner("文字起こし中..."):
                                        transcript = ai_client.transcribe_audio(audio_bytes, audio_name)
                                    set_project_state('ai_transcript', transcript)
                                    st.rerun()
                                except Exception as exc:
                                    st.error(f"文字起こしに失敗しました: {exc}")
                        transcript = get_project_state('ai_transcript', '')
                        if transcript:
                            edited_transcript = st.text_area(
                                "文字起こし結果（修正可）", value=transcript, height=120,
                                key="transcript_edit")
                            if st.button("この内容から変更点を抽出", key="btn_voice_analyze"):
                                try:
                                    with st.spinner("変更指示を解析中..."):
                                        proposals = ai_client.parse_voice_command(
                                            edited_transcript, _estimate_summary_json(estimate))
                                    if not proposals:
                                        _flash("この指示から見積の変更点を特定できませんでした。言い方を変えてお試しください。", "info")
                                    set_project_state('ai_proposals', proposals)
                                    set_project_state('ai_proposals_epoch',
                                                      int(get_project_state('ai_proposals_epoch', 0) or 0) + 1)
                                    set_project_state('ai_proposals_src', '音声変更')
                                    st.rerun()
                                except Exception as exc:
                                    st.error(f"解析に失敗しました: {exc}")

                # --- 変更案の確認・修正・承認 ---
                _render_proposals_review("", True)

    # ===== 設備設定タブ =====
    with tab_equip:
        _render_assist_panel("equip", "設備設定")
        st.markdown("#### 住宅設備の設定")
        sub_sel, sub_master = st.tabs(["この案件の設備選択", "設備マスター編集（全案件共通）"])

        with sub_sel:
            st.markdown("案件の初期設定として、採用する住宅設備を選択します。選択内容は見積の住設項目に反映されます。")
            current_sel = dict(get_project_state('equipment') or {})
            eff = equipment_db.effective_selection(equip_master, current_sel)
            new_sel = {}
            for code_str in sorted(equip_master.keys()):
                entry = equip_master[code_str]
                opts = entry.get('options', [])
                if not opts:
                    continue
                ids = [o['id'] for o in opts]
                names = {o['id']: (f"{o['name']}（標準・単価マスター連動 {o['estimate_price']:,}円）"
                                   if o['id'] == 'std'
                                   else f"{o['name']}（見積 {o['estimate_price']:,}円）")
                         for o in opts}
                cur = eff.get(code_str, ids[0])
                idx = ids.index(cur) if cur in ids else 0
                new_sel[code_str] = st.selectbox(
                    entry.get('label', code_str), ids, index=idx,
                    format_func=lambda i, names_=names: names_.get(i, i),
                    key=f"equip_sel_{code_str}")
            if st.button("この案件の設備選択を保存", type="primary", key="btn_save_equip_sel"):
                changes = equipment_db.selection_changes(equip_master, current_sel, new_sel)
                set_project_state('equipment', new_sel)
                persist_project_mods()
                if changes:
                    append_project_changelog(current_pid, '設備変更', ' / '.join(changes))
                _flash("設備選択を保存しました。見積に反映されています。")
                st.rerun()

        with sub_master:
            st.markdown(
                "設備の選択肢（メーカー・型番・単価）を編集します。行を追加すると新しい選択肢になります。"
                "**ここでの変更は全案件に共通で適用されます。**")
            st.caption(
                "「標準（単価マスター連動）」は単価マスターCSVの現行値と常に連動するため、"
                "この画面では編集できません。単価を変えたい場合は行を追加してください。")
            edited_master = {}
            for code_str in sorted(equip_master.keys()):
                entry = equip_master[code_str]
                options = entry.get('options', [])
                std_opt = next((o for o in options if o.get('id') == 'std'), None)
                user_opts = [o for o in options if o.get('id') != 'std']
                with st.expander(f"{entry.get('label', code_str)}（選択肢 {len(options)}件）"):
                    if std_opt:
                        st.caption(
                            f"標準（単価マスター連動）: {std_opt['name']}"
                            f"（見積 {std_opt['estimate_price']:,}円）")
                    df_opts = pd.DataFrame([
                        {'ID': o.get('id', ''), '名称': o.get('name', ''),
                         '摘要': o.get('summary', ''),
                         '見積単価': o.get('estimate_price', 0),
                         '発注単価': o.get('order_price', 0)}
                        for o in user_opts],
                        columns=['ID', '名称', '摘要', '見積単価', '発注単価'])
                    edited_df = st.data_editor(
                        df_opts, num_rows="dynamic", use_container_width=True,
                        column_config={'ID': st.column_config.TextColumn(disabled=True)},
                        key=f"equip_ed_{code_str}")
                    names_list = ['標準（単価マスター連動）'] + [
                        str(n) for n in edited_df['名称'].tolist() if str(n).strip()]
                    default_opt = equipment_db.get_option(
                        equip_master, code_str, entry.get('default_id', 'std'))
                    default_name = (default_opt or {}).get('name', '')
                    d_idx = names_list.index(default_name) if default_name in names_list else 0
                    default_choice = st.selectbox(
                        "標準（初期設定）にする選択肢", names_list,
                        index=d_idx, key=f"equip_def_{code_str}")
                    edited_master[code_str] = (entry, edited_df, default_choice)
            if st.button("設備マスターを保存（全案件共通）", type="primary", key="btn_save_equip_master"):
                # 編集競合の検出: 他ユーザーが保存済みなら上書きせず再読込を促す
                conflict = False
                if _cloud_ok():
                    try:
                        current_cloud = cloud_store.get("equipment_master")
                        if current_cloud is not None:
                            equipment_db.refresh_std_options(current_cloud, prices)
                            if json.dumps(current_cloud, ensure_ascii=False, sort_keys=True) \
                                    != st.session_state.get('_equip_master_snapshot'):
                                conflict = True
                    except cloud_store.CloudStoreError as exc:
                        _warn_cloud_error(exc)
                if conflict:
                    st.session_state.pop('_equip_master', None)
                    _flash("他のユーザーが設備マスターを更新しています。最新の内容を再読込しました。"
                           "内容を確認のうえ、必要な変更を再度行ってください。", "error")
                    st.rerun()
                import uuid as uuid_mod
                new_master = {}
                for code_str, (entry, edited_df, default_choice) in edited_master.items():
                    std_opt = next((o for o in entry.get('options', [])
                                    if o.get('id') == 'std'), None)
                    options = [std_opt] if std_opt else []
                    default_id = 'std' if default_choice == '標準（単価マスター連動）' else None
                    for _, row in edited_df.iterrows():
                        name = str(row.get('名称', '') or '').strip()
                        if not name or name == 'nan':
                            continue
                        # 既存行はIDを維持し、新規行のみ新しいIDを採番する
                        # （位置ベースの再採番は案件の選択を別商品にすり替えるため禁止）
                        oid = str(row.get('ID', '') or '').strip()
                        if not oid or oid == 'nan':
                            oid = f"opt_{uuid_mod.uuid4().hex[:8]}"
                        options.append({
                            'id': oid, 'name': name,
                            'summary': str(row.get('摘要', '') or '').replace('nan', ''),
                            'estimate_price': int(_parse_amount_jp(row.get('見積単価')) or 0),
                            'order_price': int(_parse_amount_jp(row.get('発注単価')) or 0),
                        })
                        if default_id is None and name == default_choice:
                            default_id = oid
                    if options:
                        new_master[code_str] = {
                            'label': entry.get('label', code_str),
                            'default_id': default_id or 'std',
                            'options': options,
                        }
                save_equipment_master(new_master)
                st.session_state['_equip_master_snapshot'] = json.dumps(
                    new_master, ensure_ascii=False, sort_keys=True)
                append_project_changelog(current_pid, 'システム', "設備マスターを更新（全案件共通）")
                _flash("設備マスターを保存しました。")
                st.rerun()

    # ===== 変更履歴タブ =====
    # ===== マスタ・対応表タブ =====
    with tab_master:
        _render_assist_panel("master", "マスタ・対応表")
        st.markdown("#### 単価マスタ・対応表の取込")
        st.caption("設計部の単価マスタを取り込むと、実績比較の「類似候補」がそのマスタの名称で拾われます。"
                   "対応表（図面表記 ⇔ 実績の名称）を取り込むと「同じ商品」辞書にまとめて登録できます。")
        design = load_design_master()
        alias_lib_m = load_item_alias_library()
        m1, m2, m3 = st.columns(3)
        m1.metric("設計部 単価マスタ", f"{len(design.get('rows', []))} 行",
                  help=f"{design.get('file', '')} {design.get('at', '')}".strip() or None)
        m2.metric("同じ商品 辞書", f"{len(alias_lib_m)} 件")
        m3.metric("アプリ内 単価マスタ", f"{len(tanka_master_rows(csv_path))} 行")

        col_m, col_a = st.columns(2)
        with col_m:
            st.markdown("##### 設計部の単価マスタ（CSV / Excel）")
            up_master = st.file_uploader("単価マスタを選択", type=['csv', 'xlsx'], key="design_master_upload",
                                         help="列: 工事コード/名称/摘要/単位/発注単価/見積単価（列名のゆれは自動で吸収します）")
            if up_master is not None:
                rows_m, errs_m = master_lookup.parse_price_master(up_master.getvalue(), up_master.name)
                st.caption(f"読み取り: {len(rows_m)} 行" + (f"（読めなかった行 {len(errs_m)}）" if errs_m else ""))
                if rows_m:
                    st.caption("見積単価には販価の列（30％と33％があるときは33％）、発注単価には原価（設計原価）の列を使います。"
                               "「内訳の親」があるのは材・工の内訳行で、似ている項目の候補には出しません。")
                    st.dataframe(pd.DataFrame(design_master_preview(rows_m)), use_container_width=True,
                                 hide_index=True, height=240)
                    if st.button("この単価マスタを保存して類似候補に使う", key="btn_save_design_master", type="primary"):
                        save_design_master({'rows': rows_m, 'file': up_master.name,
                                            'at': now_jst().strftime('%Y-%m-%d %H:%M')})
                        _flash(f"設計部の単価マスタを保存しました（{len(rows_m)} 行）。")
                        st.rerun()
                if errs_m:
                    with st.expander(f"読めなかった行（{len(errs_m)}）"):
                        for e in errs_m[:50]:
                            st.markdown(f"- {e}")
            if design.get('rows') and st.button("保存済みの単価マスタを削除", key="btn_del_design_master"):
                save_design_master({'rows': [], 'file': '', 'at': ''})
                _flash("設計部の単価マスタを削除しました（アプリ内の単価マスタで候補を拾います）。")
                st.rerun()

        with col_a:
            st.markdown("##### 対応表（図面表記 ⇔ 実績の名称）")
            st.download_button(
                "対応表のテンプレートをダウンロード（CSV）",
                data="図面表記,AI摘要,実績品名,実績摘要,工事種別,適用範囲\n"
                     "カウンター,,造作カウンター,,木工事,全案件共通\n"
                     "可動棚,,可動棚 ﾌｨｯﾄﾗｯｸ,材工,内部建具工事,全案件共通\n".encode('utf-8-sig'),
                file_name="taiouhyou_template.csv", mime="text/csv", key="dl_alias_template")
            up_alias = st.file_uploader("対応表を選択", type=['csv', 'xlsx'], key="alias_table_upload",
                                        help="列: 図面表記（またはAI品名）/ 実績品名（またはマスタ名）/ 工事種別 / 適用範囲（全案件共通・この案件のみ）")
            if up_alias is not None:
                entries_a, errs_a = master_lookup.parse_alias_table(
                    up_alias.getvalue(), up_alias.name,
                    st.session_state['projects'].get(current_pid, {}).get('name', ''), current_pid,
                    now_jst().strftime('%Y-%m-%d %H:%M'))
                st.caption(f"読み取り: {len(entries_a)} 件" + (f"（スキップ {len(errs_a)}）" if errs_a else ""))
                if entries_a:
                    st.dataframe(pd.DataFrame([{
                        '図面表記/AI': e['ai_name'], 'AI摘要': e['ai_summary'], '実績品名': e['actual_name'],
                        '実績摘要': e['actual_summary'], '工事種別': e['category'],
                        '適用範囲': ALIAS_SCOPE_LABEL.get(e.get('scope'), '全案件共通')} for e in entries_a[:100]]),
                        use_container_width=True, hide_index=True, height=240)
                    if st.button("この対応表を「同じ商品」辞書に追加", key="btn_merge_alias_table", type="primary"):
                        new_lib, added = master_lookup.merge_alias_entries(load_item_alias_library(fresh=True), entries_a)
                        save_item_alias_library(new_lib)
                        append_project_changelog(current_pid, '実績取込', f"対応表を取込: {added}件を同じ商品辞書に追加")
                        _flash(f"対応表から {added} 件を辞書に追加しました（重複 {len(entries_a) - added} 件は除外）。")
                        st.rerun()
                if errs_a:
                    with st.expander(f"スキップした行（{len(errs_a)}）"):
                        for e in errs_a[:50]:
                            st.markdown(f"- {e}")

    # ===== PDF見積（検証）タブ =====
    with tab_pdf:
        _render_assist_panel("pdf", "PDF見積（検証）")
        st.markdown("#### PDF図面から概算見積（検証）")
        st.caption("正の情報源は数量データTXTです。ここではPDF図面をAIが読み取り、同じ計算エンジンで概算して、"
                   "TXT由来の見積とどれだけ差が出るかを検証します。読めなかった数量は延床面積からの比率で補い、注意として表示します。")
        pdf_caps = ai_client.ai_capabilities()
        if not pdf_caps.get('text'):
            st.info("ANTHROPIC_API_KEY が未設定のため、図面の読み取りは利用できません。")
        pdf_model = ai_client.resolve_pdf_model(load_ai_settings().get('pdf_model'))
        model_ids = list(ai_client.PDF_MODELS)
        if 'pdf_model_select' not in st.session_state or st.session_state['pdf_model_select'] not in model_ids:
            st.session_state['pdf_model_select'] = pdf_model
        st.selectbox("図面の読み取りに使うAIモデル（全案件共通）", model_ids, key="pdf_model_select",
                     format_func=ai_client.pdf_model_label, on_change=_cb_save_pdf_model)
        pdf_model = st.session_state['pdf_model_select']
        st.caption("上のモデルほど図面を細かく読みますが、時間と料金がかかります（最上位は1回に数分かかることがあります）。"
                   "上位のモデルは考える分の出力が増えるため、実際の料金は倍率より少し高くなります。"
                   "読み取りのたびに、実際にかかった料金の目安を表示します。")
        up_pdf = st.file_uploader("図面PDF（平面図・配置図・立面図・建具表など）", type=['pdf'], key="pdf_est_upload")
        pdf_hints = st.text_area(
            "AI読み取りのヒント（例: 吹抜あり／1階の土間が広い）。見積に項目を足すときは、下の「パターン」で選んでください",
            key="pdf_hints", height=70)
        if up_pdf is not None and st.button("図面を読み取る（AI）", key="btn_pdf_extract", type="primary",
                                            disabled=not pdf_caps.get('text')):
            pdf_usage: dict = {}
            try:
                with st.spinner(f"図面を読み取り中（{ai_client.PDF_MODELS[pdf_model][0]}。数分かかることがあります）..."):
                    extracted = ai_client.extract_quantities_from_pdf(up_pdf.getvalue(), up_pdf.name,
                                                                      hints=pdf_hints or "", model=pdf_model,
                                                                      usage_out=pdf_usage)
                prev_ex = get_project_state('pdf_extracted') or {}
                # 読み取り結果は案件ごとに持つ。読み直すたびに番号を変え、前回の画面入力を引き継がない
                set_project_state('pdf_extracted', {
                    'file': up_pdf.name, 'raw': extracted, 'data': copy.deepcopy(extracted),
                    'seq': int(prev_ex.get('seq', 0) or 0) + 1, 'usage': pdf_usage,
                    'read_at': now_jst().strftime('%Y-%m-%d %H:%M')})
                set_project_state('pdf_estimate', None)
                persist_project_mods()   # 読み取りは料金がかかるので、すぐ保存する
                st.rerun()
            except Exception as exc:  # noqa: BLE001
                cost_note = (f"（このときの料金の目安: 約{pdf_usage.get('cost_jpy', 0):,.0f}円）"
                             if pdf_usage.get('calls') else "")
                st.error(f"読み取りに失敗しました: {exc}{cost_note}")
        ex = get_project_state('pdf_extracted')
        if ex:
            # 表と入力欄にはAIの元の読み取り結果を入れ続け、直した値は ex['data'] にだけ保存する。
            # 直した値を表の入力に戻すと表のIDが変わり、続けて直した内容が1回おきに消えていた（2026-11-12 監査）
            raw = ex.get('raw') or ex.get('data') or {}
            ex_file = str(ex.get('file') or '（ファイル名なし）')
            st.markdown(f"##### 読み取り結果（{ex_file}）　確度: {raw.get('confidence') or '-'}")
            usage = ex.get('usage') or {}
            if usage.get('calls'):
                used = ai_client.served_model_note(usage)
                st.caption(f"読み取り: {ex.get('read_at') or '-'}／モデル: {used}／"
                           f"入力 {int(usage.get('input_tokens') or 0):,}・出力 {int(usage.get('output_tokens') or 0):,} トークン"
                           f"／料金の目安 約{float(usage.get('cost_jpy') or 0):,.1f}円（1ドル{ai_client.USD_TO_JPY:.0f}円で計算）")
            st.caption("読み取りが違っていればここで直してください。直した値で概算を作成します。"
                       "0 のままの欄は延床面積からの比率で推定します（部屋・建具は行の追加・削除もできます）。")
            pdf_key = f"{hashlib.md5(str(current_pid).encode('utf-8')).hexdigest()[:8]}_{int(ex.get('seq', 0) or 0)}"
            file_key = re.sub(r'[^0-9A-Za-z_]+', '_', ex_file)

            def _num(v) -> float:
                try:
                    f = float(v)
                    return f if f > 0 and not math.isnan(f) else 0.0
                except (TypeError, ValueError):
                    return 0.0
            # 入力欄の初期値は「直した値」（ex['data']）。別の案件を開いている間に入力欄の状態が消えても、
            # 戻ったときに直した値で作り直す（2026-11-12 反証）
            cur = ex.get('data') or raw
            prev_data_json = json.dumps(json_safe(ex.get('data')), sort_keys=True, ensure_ascii=False, default=str)
            # 階の表記は計算エンジンと同じ正規化（一階→1階、地下1階→B1階）を使う。
            # 『1・2階合計』『中2階』『延床』のような1つの階でないものは足し込まない
            cur_fa, fa_skipped = pdf_floor_areas(cur.get('floor_areas') if isinstance(cur.get('floor_areas'), dict) else {})
            raw_roof = cur.get('roof') if isinstance(cur.get('roof'), dict) else {}
            # 階数の警告はAIの元の読み（raw）で判定し、入力欄の初期値は直した値（cur）を使う
            raw_floors = int(_num(raw.get('floors')))
            cur_floors = int(_num(cur.get('floors')))
            p1, p2, p3 = st.columns(3)
            v_total = p1.number_input("延床面積（㎡）", min_value=0.0, step=0.01,
                                      value=_num(cur.get('total_floor_area_m2')), key=f"{pdf_key}_pdf_total_{file_key}")
            v_floors = p2.number_input("階数", min_value=0, max_value=4, step=1,
                                       value=min(cur_floors, 4), key=f"{pdf_key}_pdf_floors_{file_key}")
            v_build = p3.number_input("建築面積（㎡）", min_value=0.0, step=0.01,
                                      value=_num(cur.get('building_area_m2')), key=f"{pdf_key}_pdf_build_{file_key}")
            if raw_floors > 4:
                st.warning(f"AIは階数を {raw_floors} と読みました。4階までしか計算できないため、4として扱っています。")
            if fa_skipped:
                st.caption("階別床面積のうち、1つの階を表さない項目は使っていません: " + "、".join(fa_skipped))
            q1, q2, q3 = st.columns(3)
            v_f1 = q1.number_input("1階 床面積（㎡）", min_value=0.0, step=0.01, value=cur_fa.get('1階', 0.0),
                                   key=f"{pdf_key}_pdf_f1_{file_key}")
            v_f2 = q2.number_input("2階 床面積（㎡）", min_value=0.0, step=0.01, value=cur_fa.get('2階', 0.0),
                                   key=f"{pdf_key}_pdf_f2_{file_key}")
            v_perim = q3.number_input("外周長（m）", min_value=0.0, step=0.01, value=_num(cur.get('perimeter_m')),
                                      key=f"{pdf_key}_pdf_perim_{file_key}")
            r1, r2, r3 = st.columns(3)
            v_roof_type = r1.text_input("屋根の種類（例: ガルバリウム鋼板 切妻／瓦 寄棟）",
                                        value=str(raw_roof.get('type') or ''), key=f"{pdf_key}_pdf_rooftype_{file_key}")
            v_roof_area = r2.number_input("屋根面積（㎡）", min_value=0.0, step=0.01, value=_num(raw_roof.get('area_m2')),
                                          key=f"{pdf_key}_pdf_roofarea_{file_key}")
            v_wall = r3.number_input("外壁面積（㎡）", min_value=0.0, step=0.01,
                                     value=_num(cur.get('exterior_wall_area_m2')), key=f"{pdf_key}_pdf_wall_{file_key}")

            # 表の入力: 表の状態があるあいだは同じ入力を使い続け（IDを変えない）、
            # 状態が無いとき（初回・別の案件から戻ったとき）だけ直した値から作り直す
            editor_base = ex.setdefault('editor_base', {})

            def _editor_rows(field: str, wkey: str) -> list:
                if wkey not in st.session_state or field not in editor_base:
                    editor_base[field] = copy.deepcopy(cur.get(field) or [])
                return editor_base[field]
            pc1, pc2 = st.columns(2)
            with pc1:
                st.markdown("**部屋**")
                rooms_df = pd.DataFrame(_editor_rows('rooms', f"{pdf_key}_pdf_rooms_{file_key}"),
                                        columns=['name', 'floor', 'area_m2', 'perimeter_m'])
                ed_rooms = st.data_editor(rooms_df, num_rows="dynamic", use_container_width=True, hide_index=True,
                                          height=260, key=f"{pdf_key}_pdf_rooms_{file_key}",
                                          column_config={'name': '部屋名', 'floor': '階', 'area_m2': st.column_config.NumberColumn('面積(㎡)', format='%.2f'),
                                                         'perimeter_m': st.column_config.NumberColumn('内周(m)', format='%.2f',
                                                                                                      help='巾木の長さに使います（全部の部屋に入っているときだけ）')})
            with pc2:
                st.markdown("**建具**")
                fit_df = pd.DataFrame(_editor_rows('fittings', f"{pdf_key}_pdf_fit_{file_key}"),
                                      columns=['kind', 'name', 'width_mm', 'height_mm', 'count', 'location'])
                ed_fit = st.data_editor(fit_df, num_rows="dynamic", use_container_width=True, hide_index=True,
                                        height=260, key=f"{pdf_key}_pdf_fit_{file_key}",
                                        column_config={'kind': '種類', 'name': '名称', 'width_mm': 'W(mm)', 'height_mm': 'H(mm)',
                                                       'count': '数', 'location': '場所'})
            floor_areas = {k: v for k, v in (('1階', v_f1), ('2階', v_f2)) if v > 0}
            for k, v in cur_fa.items():   # 3階以上・地下・R階などをAIが読んでいれば残す
                if k not in ('1階', '2階'):
                    floor_areas[k] = v
            # 直した値で読み取り結果を作る（概算作成・比較はこの値を使う）
            data = {**raw, 'total_floor_area_m2': v_total or None, 'floors': int(v_floors) or None,
                    'building_area_m2': v_build or None, 'floor_areas': floor_areas or None,
                    'perimeter_m': v_perim or None, 'exterior_wall_area_m2': v_wall or None,
                    'roof': {**raw_roof, 'type': v_roof_type.strip() or None, 'area_m2': v_roof_area or None},
                    # 表の結果は型を整えてから保存（NaN→None、2.0→2）。作り直したときに値が変わらないように
                    'rooms': [r for r in clean_editor_records(ed_rooms.to_dict('records'), int_cols=('floor',))
                              if str(r.get('name') or '').strip()],
                    'fittings': [r for r in clean_editor_records(ed_fit.to_dict('records'),
                                                                 int_cols=('width_mm', 'height_mm', 'count'))
                                 if str(r.get('name') or r.get('kind') or '').strip()]}
            ex['data'] = data
            set_project_state('pdf_extracted', ex)
            data_sig = hashlib.md5(json.dumps(data, sort_keys=True, ensure_ascii=False, default=str).encode('utf-8')).hexdigest()
            # ---- 造作・収納（可動棚・カウンターなど）→ 単価マスタの項目に当てる ----
            st.markdown("**造作・収納（可動棚・カウンターなど）**")
            bi_df = pd.DataFrame(_editor_rows('built_ins', f"{pdf_key}_pdf_builtins_{file_key}"),
                                 columns=['name', 'spec', 'count', 'location'])
            ed_bi = st.data_editor(bi_df, num_rows="dynamic", use_container_width=True, hide_index=True,
                                   key=f"{pdf_key}_pdf_builtins_{file_key}",
                                   column_config={'name': '名称', 'spec': '寸法・仕様', 'count': '箇所数', 'location': '場所'})
            built_ins = [r for r in clean_editor_records(ed_bi.to_dict('records'), int_cols=('count',))
                         if str(r.get('name') or '').strip()]
            data['built_ins'] = built_ins
            ex['data'] = data
            set_project_state('pdf_extracted', ex)
            # 自動保存は実行の最初に走るため、ここで直した値はその場で保存する（直してすぐ閉じても残す）
            if json.dumps(json_safe(data), sort_keys=True, ensure_ascii=False, default=str) != prev_data_json:
                persist_project_mods()
            bi_vocab = design_vocabulary(load_design_master().get('rows') or []) or tanka_master_rows(csv_path)
            bi_items = []
            cat_pairs_case = [(c.no, c.name) for c in estimate_base.categories]
            for b in built_ins:
                sg = next(iter(master_lookup.suggest_similar(str(b.get('name') or ''), str(b.get('spec') or ''),
                                                             bi_vocab, top_n=1)), None)
                if not sg or sg.get('score', 0) < 0.5:
                    continue
                try:
                    qty = float(b.get('count') or 1)
                except (TypeError, ValueError):
                    qty = 1.0
                ni = design_item_to_new_item(sg, design_category_no(sg, cat_pairs_case, tanka_rows=tanka_master_rows(csv_path)), qty,
                                             tanka_rows=tanka_master_rows(csv_path),
                                             design_rows=load_design_master().get('rows') or [])
                ni['built_in_key'] = f"{b.get('name')}|{b.get('spec')}|{b.get('location')}"
                bi_items.append((b, sg, ni))
            if bi_items:
                st.dataframe(pd.DataFrame([{
                    '図面の造作': f"{b.get('name')} {b.get('spec') or ''}".strip(), '箇所数': ni['quantity'],
                    '単価マスタの項目': f"{sg['name']}{'｜' + sg['summary'] if sg.get('summary') else ''}",
                    '一致度': round(sg.get('score', 0), 2), '見積単価': ni['estimate_price'], '原価': ni['order_price']}
                    for b, sg, ni in bi_items]), use_container_width=True, hide_index=True)
                if st.button("造作をこの案件の見積（数量TXT由来）に追加", key="btn_builtins_to_case",
                             help="同じ造作は二重に追加しません。追加した行は「見積修正」タブで直したり消したりできます"):
                    existing = {it.get('built_in_key') for it in mods.get('new_items', []) if isinstance(it, dict)}
                    new_rows = [ni for _, _, ni in bi_items if ni['built_in_key'] not in existing]
                    if new_rows:
                        mods.setdefault('new_items', []).extend(new_rows)
                        set_project_state('mods', mods)
                        persist_project_mods()
                        append_project_changelog(current_pid, '図面外項目',
                                                 "図面の造作を見積に追加: " + " / ".join(r['name'] for r in new_rows[:10]))
                        _flash(f"{len(new_rows)}件の造作をこの案件の見積に追加しました（見積修正タブで確認できます）。")
                    else:
                        _flash("追加する新しい造作はありません（すでに追加済みです）。", "info")
                    st.rerun()
            elif built_ins:
                st.caption("単価マスタに似ている項目が見つからない造作です。見積修正タブで手入力してください。")
            data_sig = hashlib.md5(json.dumps(data, sort_keys=True, ensure_ascii=False, default=str).encode('utf-8')).hexdigest()
            if raw.get('notes'):
                with st.expander(f"読み取り時の注意（{len(raw['notes'])}）"):
                    for n in raw['notes']:
                        st.markdown(f"- {n}")
            # ---- 図面に現れない項目（パターン／統計）を見積に反映する ----
            st.markdown("##### 図面に現れない項目を反映する")
            st.caption("口頭で聞いた内容は「パターン」として登録しておき、この図面がどのパターンかを選びます。"
                       "さらに、実績見積にはあるのに図面（CAD数量）には出てこなかった項目を統計的に含められます。"
                       "見積後に必要／不要を判定して保存すると、次回の採用確率に反映されます。")
            patterns = load_hidden_patterns()
            hidden_stats = load_hidden_stats()
            # 全案件共通の判定 ＋ この案件だけの判定 を足して採用確率を補正する
            hidden_fb = hidden_items.merge_feedback(load_hidden_feedback(), load_project_hidden_feedback(current_pid))
            hp1, hp2, hp3 = st.columns([2, 1, 1])
            sel_pattern_names = hp1.multiselect("この図面のパターン", [p['name'] for p in patterns],
                                                key="pdf_sel_patterns")
            use_stats = hp2.checkbox("統計的に出やすい項目を含める", value=True, key="pdf_use_stats")
            threshold = hp3.slider("採用する確率", 0.3, 1.0, 0.5, 0.05, key="pdf_stats_threshold",
                                   help="実績見積に出てきた物件の割合（必要／不要の判定で補正）がこの値以上の項目を含めます")
            if not hidden_stats.get('items'):
                st.caption("統計がまだありません。実績見積を取り込んだ案件から集計できます。")
            sc1, sc2 = st.columns([1, 3])
            if sc1.button("統計を更新（実績を取り込んだ全案件から）", key="btn_recompute_hidden"):
                with st.spinner("集計中..."):
                    hidden_stats = recompute_hidden_stats(st.session_state['projects'], prices)
                _flash(f"{hidden_stats['n_properties']}案件の実績から {len(hidden_stats['items'])} 項目を集計しました。")
                st.rerun()
            if hidden_stats.get('at'):
                sc2.caption(f"統計: {hidden_stats.get('n_properties', 0)}案件・{len(hidden_stats.get('items', []))}項目（{hidden_stats.get('at')}）")
            stats_adj = hidden_items.apply_feedback(hidden_stats.get('items', []), hidden_fb)
            candidates = hidden_items.build_candidates(
                stats_adj, threshold if use_stats else 1.01,
                [p for p in patterns if p['name'] in sel_pattern_names])
            if candidates:
                st.dataframe(pd.DataFrame([{
                    '出どころ': c['source'], '工事種別': c['category'], '品名': c['name'], '摘要': c['summary'],
                    '確率': round(c['prob'], 2), '数量': c['quantity'], '単位': c['unit'],
                    '見積単価': c['estimate_price'], '原価': c['order_price']} for c in candidates]),
                    use_container_width=True, hide_index=True, height=min(60 + 35 * len(candidates), 360))
                # 検証見積だけでなく、この案件の本来の見積（数量TXT由来）にも入れられるようにする
                if st.button("これらの項目をこの案件の見積（数量TXT由来）に追加", key="btn_hidden_to_case",
                             help="同じ項目は二重に追加しません。追加した行は「見積修正」タブで直したり消したりできます"):
                    existing = {it.get('hidden_key') for it in mods.get('new_items', []) if isinstance(it, dict)}
                    new_rows = [it for it in hidden_items.to_new_items(
                        candidates, [(c.no, c.name) for c in estimate_base.categories])
                        if it.get('hidden_key') not in existing]
                    if new_rows:
                        mods.setdefault('new_items', []).extend(new_rows)
                        set_project_state('mods', mods)
                        persist_project_mods()
                        append_project_changelog(current_pid, '図面外項目',
                                                 "見積に追加: " + " / ".join(r['name'] for r in new_rows[:10]))
                        _flash(f"{len(new_rows)}件をこの案件の見積に追加しました（見積修正タブで確認できます）。")
                    else:
                        _flash("追加する新しい項目はありません（すでに追加済みです）。", "info")
                    st.rerun()
            else:
                st.caption("反映する図面外の項目はありません（パターン未選択・統計のしきい値未満）。")

            if st.button("この読み取りで概算見積を作成（検証）", key="btn_pdf_estimate", type="primary"):
                try:
                    pdf_est, pdf_cad, pdf_warns = pdf_estimate.estimate_from_pdf_extraction(
                        data, prices_effective,
                        include_adjustment=include_adjustment, include_solar=include_solar,
                        safety_rate=safety_rate_pct / 100.0,
                        include_custom_furniture=include_custom_furniture)
                    pdf_new_items = []
                    if candidates:
                        pdf_new_items += hidden_items.to_new_items(
                            candidates, [(c.no, c.name) for c in pdf_est.categories])
                    pdf_new_items += [ni for _, _, ni in bi_items]   # 図面の造作（単価マスタの項目）
                    if pdf_new_items:
                        pdf_est = apply_modifications(
                            pdf_est, {'overrides': {}, 'deleted': set(), 'new_items': pdf_new_items})
                    set_project_state('pdf_estimate', {'file': ex_file, 'est': pdf_est, 'warnings': pdf_warns,
                                                       'candidates': candidates, 'sig': data_sig})
                    st.rerun()
                except Exception as exc:  # noqa: BLE001
                    st.error(f"見積の作成に失敗しました: {exc}")
            pe = get_project_state('pdf_estimate')
            if pe and pe.get('file') == ex_file:
                if pe.get('sig') != data_sig:
                    st.warning("読み取り結果を修正したため、下の概算は修正前の値で作ったものです。"
                               "「この読み取りで概算見積を作成（検証）」をもう一度押してください。")
                pdf_est = pe['est']
                pdf_total = int(pdf_est.total_estimate_excl_tax)
                txt_total = int(estimate.total_estimate_excl_tax)
                e1, e2, e3 = st.columns(3)
                e1.metric("PDF由来の概算（税抜）", f"{pdf_total:,}円")
                e2.metric("数量TXT由来の見積（税抜）", f"{txt_total:,}円")
                e3.metric("差（PDF−TXT）", f"{pdf_total - txt_total:+,}円",
                          f"{(pdf_total - txt_total) / txt_total * 100:+.1f}%" if txt_total else None)
                if pe.get('warnings'):
                    with st.expander(f"推定で補った数量（{len(pe['warnings'])}）", expanded=True):
                        for w in pe['warnings']:
                            st.markdown(f"- {w}")
                comp = pdf_estimate.compare_with_estimate(pdf_est, estimate)
                if comp:
                    st.markdown("##### 工事種別ごとの比較（PDF由来 vs 数量TXT由来）")
                    st.dataframe(pd.DataFrame(comp).rename(columns={
                        'name': '工事種別', 'pdf_total': 'PDF由来', 'base_total': 'TXT由来', 'diff': '差（PDF−TXT）'})
                        .style.format({'PDF由来': '{:,}', 'TXT由来': '{:,}', '差（PDF−TXT）': '{:+,}'}),
                        use_container_width=True, hide_index=True)

                # ---- 図面外項目の必要／不要フィードバック（学習） ----
                cands = pe.get('candidates') or []
                if cands:
                    st.markdown("##### 図面外の項目は必要でしたか？（判定を保存すると学習します）")
                    st.caption("「不要」のときは理由を選んでください。この家だけの事情（平屋だから・この市の条例で不要 など）なら"
                               "適用範囲を「この案件のみ」にすると、他の案件の採用確率は下がりません。")
                    judge_df = pd.DataFrame([{
                        '判定': '未判定', '不要の理由': '', '適用範囲': NOTE_SCOPE_GLOBAL,
                        '出どころ': c['source'], '工事種別': c['category'], '品名': c['name'],
                        '摘要': c['summary'], '確率': round(c['prob'], 2), '見積単価': c['estimate_price']} for c in cands])
                    edited_judge = st.data_editor(
                        judge_df, hide_index=True, use_container_width=True,
                        key=f"{pdf_key}_pdf_judge_{file_key}_{len(cands)}",
                        column_config={
                            '判定': st.column_config.SelectboxColumn('判定', options=['未判定', '必要', '不要'], width='small'),
                            '不要の理由': st.column_config.SelectboxColumn('不要の理由', options=[''] + EXCLUSION_REASONS),
                            '適用範囲': st.column_config.SelectboxColumn(
                                '適用範囲', options=[NOTE_SCOPE_GLOBAL, NOTE_SCOPE_PROJECT], width='small')},
                        disabled=['出どころ', '工事種別', '品名', '摘要', '確率', '見積単価'])
                    jc1, jc2, jc3 = st.columns([1, 1.4, 1.6])
                    if jc1.button("判定を保存して学習", key="btn_save_judgments", type="primary"):
                        rows = [(c, row) for c, (_, row) in zip(cands, edited_judge.iterrows())
                                if row.get('判定') in ('必要', '不要')]
                        missing_reason = [c['name'] for c, row in rows if row.get('判定') == '不要' and not row.get('不要の理由')]
                        if not rows:
                            st.error("「必要」か「不要」を1件以上選んでください")
                        elif missing_reason:
                            st.error("「不要」の行は理由を選んでください: " + " / ".join(missing_reason[:5]))
                        else:
                            glob = [{'key': c['key'], 'judgment': row['判定']} for c, row in rows
                                    if row.get('適用範囲') != NOTE_SCOPE_PROJECT]
                            proj = [{'key': c['key'], 'judgment': row['判定']} for c, row in rows
                                    if row.get('適用範囲') == NOTE_SCOPE_PROJECT]
                            if glob:
                                save_hidden_feedback(hidden_items.record_judgments(load_hidden_feedback(), glob))
                            if proj:
                                save_project_hidden_feedback(current_pid, hidden_items.record_judgments(
                                    load_project_hidden_feedback(current_pid), proj))
                            append_hidden_judgment_log([{
                                'key': c['key'], 'name': c['name'], 'category': c['category'],
                                'judgment': row['判定'], 'reason': row.get('不要の理由') or '',
                                'scope': 'project' if row.get('適用範囲') == NOTE_SCOPE_PROJECT else 'global',
                                'project_id': current_pid, 'property': project_full_label(st.session_state['projects'].get(current_pid, {})),
                                'at': now_jst().strftime('%Y-%m-%d %H:%M')} for c, row in rows])
                            n_need = sum(1 for _, row in rows if row['判定'] == '必要')
                            append_project_changelog(current_pid, '実績取込',
                                                     f"図面外項目の判定を学習: 必要{n_need}件 / 不要{len(rows) - n_need}件"
                                                     f"（この案件のみ {len(proj)}件）")
                            _flash(f"{len(rows)}件の判定を保存しました。次回の採用確率に反映されます。")
                            st.rerun()
                    pat_name = jc2.text_input("「必要」の項目で新しいパターンを作る（名前）", key="pdf_new_pattern_name",
                                              placeholder="例: 太陽光＋蓄電池セット")
                    if jc3.button("必要と判定した項目でパターンを作成", key="btn_pattern_from_judge"):
                        need_keys = {c['key'] for c, (_, row) in zip(cands, edited_judge.iterrows()) if row.get('判定') == '必要'}
                        if not pat_name.strip() or not need_keys:
                            st.error("パターン名と「必要」の項目が必要です")
                        else:
                            lib_p = load_hidden_patterns()
                            lib_p.append(hidden_items.pattern_from_candidates(
                                pat_name.strip(), f"{ex_file} の判定から作成",
                                [c for c in cands if c['key'] in need_keys], now_jst().strftime('%Y-%m-%d %H:%M')))
                            save_hidden_patterns(lib_p)
                            _flash(f"パターン「{pat_name.strip()}」を作成しました（{len(need_keys)}項目）。")
                            st.rerun()

        # ---- パターンの管理（図面に現れない項目のセット） ----
        with st.expander(f"パターンの管理（{len(load_hidden_patterns())}件）"):
            st.caption("口頭で聞く「この図面はこういう仕様」をセットにしておき、PDF見積のときに選ぶだけで反映できます。")
            lib_p = load_hidden_patterns()
            for i, p in enumerate(lib_p):
                pc1, pc2 = st.columns([5, 1])
                pc1.markdown(f"**{_html.escape(p.get('name', ''))}**　{_html.escape(p.get('description', ''))}　"
                             f"<span style='font-size:0.8rem;color:#4a5568;'>{len(p.get('items', []))}項目・{p.get('at', '')}</span>",
                             unsafe_allow_html=True)
                if p.get('items'):
                    pc1.dataframe(pd.DataFrame(p['items'])[['category', 'name', 'summary', 'quantity', 'unit', 'estimate_price', 'order_price']]
                                  .rename(columns={'category': '工事種別', 'name': '品名', 'summary': '摘要', 'quantity': '数量',
                                                   'unit': '単位', 'estimate_price': '見積単価', 'order_price': '原価'}),
                                  use_container_width=True, hide_index=True, height=min(60 + 35 * len(p['items']), 240))
                if pc2.button("削除", key=f"pattern_del_{i}"):
                    lib_p.pop(i)
                    save_hidden_patterns(lib_p)
                    st.rerun()
            st.markdown("**新しいパターンを作成**")
            np1, np2 = st.columns([1, 2])
            new_pat_name = np1.text_input("パターン名", key="new_pattern_name", placeholder="例: 全館空調仕様")
            new_pat_desc = np2.text_input("説明（口頭で聞く内容のメモ）", key="new_pattern_desc")
            new_pat_df = st.data_editor(
                pd.DataFrame([{'工事種別': '', '品名': '', '摘要': '', '数量': 1.0, '単位': '式', '見積単価': 0, '原価': 0}]),
                num_rows="dynamic", hide_index=True, use_container_width=True, key="new_pattern_items")
            if st.button("パターンを登録", key="btn_new_pattern"):
                items = [{'category': r.get('工事種別', ''), 'name': r.get('品名', ''), 'summary': r.get('摘要', ''),
                          'quantity': r.get('数量', 1), 'unit': r.get('単位', '式'),
                          'estimate_price': r.get('見積単価', 0), 'order_price': r.get('原価', 0)}
                         for _, r in new_pat_df.iterrows() if str(r.get('品名', '') or '').strip()]
                try:
                    lib_p.append(hidden_items.new_pattern(new_pat_name.strip(), new_pat_desc.strip(), items,
                                                          now_jst().strftime('%Y-%m-%d %H:%M')))
                    save_hidden_patterns(lib_p)
                    _flash(f"パターン「{new_pat_name.strip()}」を登録しました（{len(items)}項目）。")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

    with tab_history:
        _render_assist_panel("history", "変更履歴")
        st.markdown("#### 変更履歴")
        logs = load_project_changelog(current_pid)
        if not logs:
            st.info("この案件の変更履歴はまだありません。見積修正・設備変更・AI変更・実績取込を行うと記録されます。")
        else:
            st.markdown(f"全 **{len(logs)}** 件（新しい順）")
            df_logs = pd.DataFrame([
                {'日時': l.get('timestamp', ''), '種別': l.get('source', ''),
                 '内容': l.get('summary', ''), '詳細': l.get('detail', '')}
                for l in reversed(logs)])
            st.dataframe(df_logs, use_container_width=True, hide_index=True, height=420)
            csv_data = df_logs.to_csv(index=False).encode('utf-8-sig')
            st.download_button("変更履歴をCSVダウンロード", data=csv_data,
                               file_name=f"changelog_{current_pid}.csv", mime="text/csv")

    # ===== フィードバックタブ =====
    with tab_fb:
        _render_assist_panel("fb", "フィードバック")
        current_pid = st.session_state.get('current_project', '')
        current_pname = project_full_label(st.session_state['projects'].get(current_pid, {})) if current_pid else ''

        st.markdown("#### フィードバック・ご要望")
        st.markdown(
            '<div class="warning-box">'
            f'現在の案件: <b>{current_pname or "未選択"}</b><br>'
            'お客様や担当者からのご意見・ご要望をここから送信してください。<br>'
            '送信された内容は<b>案件ごとに</b>ファイルに保存され、開発チームが確認のうえシステムに反映します。<br>'
            '「単価が実態と違う」「出力フォーマットを変えてほしい」など、何でもお気軽にどうぞ。'
            '</div>',
            unsafe_allow_html=True,
        )
        st.markdown("")

        # 案件ごとのフィードバック読み込み
        if current_pid:
            feedbacks = load_project_feedbacks(current_pid)
        else:
            feedbacks = []

        # 送信フォーム
        with st.form("feedback_form", clear_on_submit=True):
            fb_category = st.selectbox(
                "カテゴリ",
                [
                    "単価について（実態と合わない等）",
                    "数量・計算ロジックについて",
                    "出力フォーマットについて（Excel等）",
                    "項目の追加・削除要望",
                    "ANDPAD連携について",
                    "操作性・画面について",
                    "その他",
                ],
                key="fb_category",
            )

            fb_target = st.text_input(
                "対象（任意）",
                placeholder="例: 03.木工事 > プレカット / キッチンの単価 / Excel出力",
            )

            fb_body = st.text_area(
                "内容",
                placeholder=(
                    "例:\n"
                    "・プレカットの見積単価が実際の仕入れ値より高い気がします。現在の相場は坪○○円くらいです。\n"
                    "・外壁サイディングの種類別（窯業系/金属系）に単価を分けてほしい。\n"
                    "・見積書のExcelに備考欄を追加してほしい。"
                ),
                height=150,
            )

            fb_priority = st.radio(
                "優先度",
                ["通常", "急ぎ"],
                horizontal=True,
            )

            fb_name = st.text_input(
                "送信者名（任意）",
                placeholder="例: 山田",
            )

            fb_email = st.text_input(
                "メールアドレス（任意）",
                placeholder="返信が必要な場合のみご入力ください",
            )

            fb_files = st.file_uploader(
                "添付ファイル（任意・複数可）",
                accept_multiple_files=True,
                help="見積書・図面・スクリーンショットなどを添付できます"
                     "（1ファイル10MBまで／合計20MBまで）。添付は弊社への通知メール・Slackに"
                     "実ファイルとして送られ、この画面からも後でダウンロードできます。",
            )

            submitted = st.form_submit_button("フィードバックを送信", type="primary")
            # 同じ内容が二重に登録されるのを防ぐ（フォーム送信直後の再実行対策）
            fb_signature = "|".join([
                fb_category, fb_target or "", fb_body or "", fb_priority,
                ",".join(sorted(f.name for f in (fb_files or []))),
            ])
            if submitted and fb_body and st.session_state.get('_last_fb_sig') == fb_signature:
                submitted = False
            if submitted and fb_body:
                st.session_state['_last_fb_sig'] = fb_signature
                if not current_pid:
                    st.error("案件が選択されていません。先にCADデータをアップロードしてください。")
                else:
                    property_name_for_fb = cad_data.property_name if cad_data else ''
                    uploads = [{'name': f.name, 'data': f.getvalue()}
                               for f in (fb_files or [])]

                    # 弊社のSlackチャンネルへ即時通知（メール併設定時はメールも）
                    with st.spinner("フィードバックを弊社に送信しています..."):
                        send_result = send_feedback_to_company(
                            name=fb_name or "(匿名)",
                            email=fb_email or "",
                            category=fb_category,
                            message=fb_body,
                            attachments=uploads,
                            property_name=property_name_for_fb,
                            priority=fb_priority,
                            target=fb_target,
                        )

                    fb_id = send_result.get('feedback_id', '')
                    feedbacks.append({
                        'category': fb_category,
                        'target': fb_target,
                        'body': fb_body,
                        'priority': fb_priority,
                        'name': fb_name,
                        'email': fb_email,
                        'timestamp': now_jst().strftime('%Y-%m-%d %H:%M'),
                        'property': property_name_for_fb,
                        'status': '未対応',
                        'feedback_id': fb_id,
                        'attachments': save_feedback_files(current_pid, fb_id, uploads),
                    })
                    save_project_feedbacks(current_pid, feedbacks)

                    if send_result.get("success"):
                        channels = "・".join(
                            {"slack": "Slack", "email": "メール", "local_json": "ローカル"}.get(c, c)
                            for c in send_result.get("channels_sent", [])
                        )
                        st.success(
                            f"フィードバックを送信しました（通知先: {channels}）。"
                            f" 受付ID: `{send_result['feedback_id'][:8]}` 担当者が確認後、必要に応じてご連絡いたします。"
                        )
                        st.balloons()
                    else:
                        errs = "; ".join(send_result.get("errors", [])) or "不明なエラー"
                        st.warning(
                            f"案件フォルダへの保存は完了しましたが、弊社への通知に一部失敗しました: {errs}"
                        )

        # 仕組みの説明
        st.markdown("")
        st.markdown("##### このフィードバック機能について")
        st.markdown(
            "- 送信されたフィードバックは **案件ごとにサーバー上のファイルに保存** されます（ブラウザを閉じても消えません）\n"
            "- 開発チームがフィードバックを確認し、**単価マスタの修正・計算ロジックの改善・画面変更** などをシステムに反映します\n"
            "- 対応状況はこの画面で確認できます（未対応 → 着手中 → 高井対応済み → 対応完了／差し戻し）\n"
            "- 対応完了になったものはアーカイブに移り、受付からの経緯をすべて履歴で見られます\n"
            "- 「全案件横断表示」で全案件のフィードバックをまとめて確認できます\n"
            "- フィードバック一覧はCSVでダウンロードして共有することもできます"
        )

        # 表示モード切替
        st.divider()
        fb_view_mode = st.radio(
            "表示範囲",
            ["この案件のみ", "全案件横断表示"],
            horizontal=True,
            key="fb_view_mode",
        )

        if fb_view_mode == "全案件横断表示":
            display_fbs = load_all_feedbacks(st.session_state['projects'])
            show_project_name = True
            st.markdown(f"##### 全案件のフィードバック一覧")
        else:
            display_fbs = feedbacks
            show_project_name = False
            if current_pname:
                st.markdown(f"##### 「{current_pname}」のフィードバック")

        # 送信済みフィードバック一覧
        if display_fbs:
            # ステータスフィルター
            # ステータスは 未対応 → 高井対応済み → 対応完了 / 差し戻し の3段階（2026-08-07 MTG）。
            # 問い合わせは削除せず保持し、両者の確認が済んだ（対応完了）ものはアーカイブへ移す
            active_fbs, archived_fbs = partition_feedbacks(display_fbs)
            view_options = [f"対応中（{len(active_fbs)}）", f"アーカイブ・対応完了（{len(archived_fbs)}）", "全て"]
            fb_view = st.radio("表示", view_options, horizontal=True, key="fb_archive_view")
            st.caption("流れ: 高井が取りかかったら「着手中」、修正したら「高井対応済み」（変更箇所を記入）→ "
                       "ご確認いただき問題なければ「対応完了」、問題があれば「差し戻し」（コメント必須）。"
                       "対応完了になった問い合わせはアーカイブに残り、受付からの経緯をすべて確認できます。")
            if fb_view.startswith("対応中"):
                base_fbs = active_fbs
                status_options = ["全て"] + ACTIVE_FB_STATUSES
            elif fb_view.startswith("アーカイブ"):
                base_fbs = archived_fbs
                status_options = ["全て"]
            else:
                base_fbs = display_fbs
                status_options = ["全て"] + FB_STATUSES
            fb_filter = "全て"
            if len(status_options) > 1:
                # 表示（対応中／全て）ごとに選択肢が違うので、キーも分けて状態の食い違いを防ぐ
                fb_filter = st.radio("ステータスで絞り込み", status_options, horizontal=True,
                                     key="fb_filter_active" if fb_view.startswith("対応中") else "fb_filter_all")
            filtered = base_fbs if fb_filter == "全て" else [
                fb for fb in base_fbs if normalize_fb_status(fb.get('status')) == fb_filter
            ]

            counts = {s: sum(1 for fb in display_fbs if normalize_fb_status(fb.get('status')) == s)
                      for s in FB_STATUSES}
            st.markdown(f"全 {len(display_fbs)} 件（" + " / ".join(f"{s}: {n}" for s, n in counts.items()) + "）")

            if fb_view.startswith("アーカイブ") and archived_fbs:
                # 修正履歴: どの修正をいつ出し、いつ確認が取れたかの一覧
                st.markdown("###### 修正履歴（新しい順）")
                st.dataframe(pd.DataFrame(release_log_rows(
                    archived_fbs,
                    project_name_of=lambda fb: fb.get('_proj_name') or current_pname)),
                    use_container_width=True, hide_index=True)

            fb_keys_used: set = set()
            for idx, fb in enumerate(filtered if fb_view_mode == "全案件横断表示" else list(reversed(filtered))):
                if fb_view_mode == "全案件横断表示":
                    fb_proj_id = fb.get('_proj_id', '')
                    fb_proj_name = fb.get('_proj_name', '')
                else:
                    fb_proj_id = current_pid
                    fb_proj_name = current_pname
                    # 元のインデックスを特定
                actual_idx_in_list = None
                if fb_view_mode != "全案件横断表示":
                    try:
                        actual_idx_in_list = len(feedbacks) - 1 - list(reversed(feedbacks)).index(fb)
                    except ValueError:
                        actual_idx_in_list = idx

                priority_mark = '<span style="color:#dc2626;font-weight:700;">【急ぎ】</span>' if fb.get('priority') == '急ぎ' else ""
                status = normalize_fb_status(fb.get('status'))
                status_color = fb_status_color(status)
                status_html = f'<span style="color:{status_color};font-weight:600;">[{status}]</span>'
                history_html = (
                    '<br><span style="font-size:0.8rem;color:#4a5568;">履歴: '
                    + _html.escape(fb_timeline_text(fb)) + '</span>'
                ) if (fb.get('status_history') or fb_is_archived(fb)) else ''
                proj_label = f'<span style="background:#e0f2fe;color:#0c4a6e;font-size:0.75rem;font-weight:600;padding:2px 8px;border-radius:4px;margin-right:0.4rem;">{fb_proj_name}</span>' if show_project_name and fb_proj_name else ""
                st.markdown(
                    f'<div class="feedback-card">'
                    f'<div class="fb-meta">'
                    f'{proj_label}'
                    f'<span class="fb-category">{fb.get("category", "未分類")}</span>'
                    f'{status_html} {priority_mark} '
                    f'{fb.get("timestamp", "")}'
                    f'{" / " + fb["name"] if fb.get("name") else ""}'
                    f'{" / " + fb["property"] if fb.get("property") else ""}'
                    f'</div>'
                    f'<div class="fb-body">'
                    f'{"<b>対象:</b> " + fb["target"] + "<br>" if fb.get("target") else ""}'
                    f'{fb.get("body") or fb.get("message", "")}'
                    f'{"<br><b>対応メモ（" + status + "）:</b> " + _html.escape(str(fb.get("status_note"))) if fb.get("status_note") else ""}'
                    f'{history_html}'
                    f'</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

                # 添付ファイル（保存済みならダウンロード可能）
                fb_atts = fb.get('attachments') or []
                if fb_atts:
                    att_cols = st.columns(min(len(fb_atts), 4))
                    for a_i, att in enumerate(fb_atts):
                        col = att_cols[a_i % len(att_cols)]
                        if not isinstance(att, dict):
                            col.caption(f"📎 {att}")
                            continue
                        blob = load_feedback_file(
                            fb.get('_proj_id', current_pid) if fb_view_mode == "全案件横断表示" else current_pid,
                            fb.get('feedback_id', ''), att)
                        if blob is None:
                            col.caption(f"📎 {att.get('name', '')}"
                                        f"{'（' + att['error'] + '）' if att.get('error') else '（保存なし）'}")
                        else:
                            col.download_button(
                                f"📎 {att.get('name', '')}", data=blob,
                                file_name=att.get('name', 'file'),
                                key=f"fbdl_{idx}_{a_i}_{fb.get('timestamp', '')}",
                                use_container_width=True)

                # ステータス変更・削除ボタン（案件横断表示でも操作可能）
                target_pid = fb.get('_proj_id', current_pid) if fb_view_mode == "全案件横断表示" else current_pid
                col_s, col_d = st.columns([3, 1])
                with col_s:
                    # キーは並び順ではなく問い合わせ自体から作る（1件がアーカイブへ移っても次のカードに入力が残らない）
                    fb_uid = fb.get('feedback_id') or hashlib.md5(
                        f"{fb.get('timestamp', '')}|{fb.get('category', '')}|{fb.get('body') or fb.get('message', '')}"
                        .encode('utf-8')).hexdigest()[:12]
                    st_key = f"status_fb_{hashlib.md5(str(target_pid).encode('utf-8')).hexdigest()[:8]}_{fb_uid}"
                    _n = 2
                    while st_key in fb_keys_used:          # 旧データで日時・本文・カテゴリまで同じ2件があっても止まらない
                        st_key = f"status_fb_{hashlib.md5(str(target_pid).encode('utf-8')).hexdigest()[:8]}_{fb_uid}_{_n}"
                        _n += 1
                    fb_keys_used.add(st_key)
                    next_options = [s for s in FB_STATUSES if s != status]
                    sc1, sc2 = st.columns([1, 2])
                    new_status = sc1.selectbox("変更後のステータス", next_options, key=f"{st_key}_sel")
                    status_note = sc2.text_input(
                        "コメント／変更箇所（差し戻しは必須）", key=f"{st_key}_note",
                        placeholder="高井対応済み: 変更した箇所 ／ 差し戻し: 問題点")
                    if st.button("ステータスを更新", key=st_key):
                        err = validate_fb_status_change(new_status, status_note)
                        if err:
                            st.error(err)
                        else:
                            actor = '高井' if new_status in (FB_STATUS_FIXED, FB_STATUS_WIP) else 'お客様'
                            proj_fbs = load_project_feedbacks(target_pid)
                            updated = None
                            # feedback_id（無ければ 日時・カテゴリ・本文）で同じ問い合わせを探す
                            fi = find_feedback_index(proj_fbs, fb)
                            if fi is not None:
                                proj_fbs[fi] = apply_fb_status_change(
                                    proj_fbs[fi], new_status, status_note, actor,
                                    now_jst().strftime('%Y-%m-%d %H:%M'))
                                updated = proj_fbs[fi]
                                save_project_feedbacks(target_pid, proj_fbs)
                            msg = f"ステータスを「{new_status}」に更新しました。"
                            kind = "success"
                            if updated is None:
                                msg = "この問い合わせが見つかりませんでした（他の画面で更新・削除された可能性があります）。"
                                kind = "warning"
                            if updated is not None and new_status == FB_STATUS_FIXED:
                                # 修正完了時に変更箇所を自動メール通知（2026-08-07 MTG）
                                sent, note_msg = notify_feedback_status(updated, new_status, status_note, fb_proj_name)
                                msg += " " + note_msg
                                kind = "success" if sent else "info"
                            # 更新した問い合わせの入力欄を空に戻す
                            for suffix in ("_sel", "_note"):
                                st.session_state.pop(f"{st_key}{suffix}", None)
                            _flash(msg, kind)
                            st.rerun()
                with col_d:
                    # 削除のキーも問い合わせごとに固定（並び順だと、1件消すと次の問い合わせが確認済みのまま繰り上がる）
                    confirm_del = st.checkbox("削除を確認", key=f"{st_key}_delok",
                                              help="問い合わせの記録は原則残します。誤送信など明らかな場合のみ削除してください")
                    if st.button("削除", key=f"{st_key}_del", type="secondary",
                                 disabled=not confirm_del):
                        proj_fbs = load_project_feedbacks(target_pid)
                        fi = find_feedback_index(proj_fbs, fb)
                        if fi is not None:
                            proj_fbs.pop(fi)
                            save_project_feedbacks(target_pid, proj_fbs)
                        st.session_state.pop(f"{st_key}_delok", None)
                        st.rerun()

            st.markdown("")
            col1, col2 = st.columns([1, 3])
            with col2:
                csv_fbs = display_fbs
                fb_csv_data = "日時,案件名,カテゴリ,対象,内容,優先度,送信者,物件名,ステータス,履歴\n"
                for fb in csv_fbs:
                    body_escaped = (fb.get('body') or fb.get('message', '')).replace('"', '""').replace('\n', ' ')
                    target_escaped = fb.get('target', '').replace('"', '""')
                    pname = fb.get('_proj_name', current_pname).replace('"', '""')
                    fb_csv_data += (
                        f'"{fb.get("timestamp", "")}","{pname}","{fb.get("category", "未分類")}","{target_escaped}",'
                        f'"{body_escaped}","{fb.get("priority", "通常")}","{fb.get("name", "")}",'
                        f'"{fb.get("property", "")}","{normalize_fb_status(fb.get("status"))}",'
                        f'"{fb_timeline_text(fb).replace(chr(34), chr(34) * 2)}"\n'
                    )
                st.download_button(
                    label="フィードバック一覧をCSVダウンロード",
                    data=fb_csv_data.encode('utf-8-sig'),
                    file_name="feedback.csv",
                    mime="text/csv",
                    use_container_width=True,
                )
        else:
            if current_pid:
                st.info("この案件にはまだフィードバックがありません。")
            else:
                st.info("案件が選択されていません。CADデータをアップロードして案件を作成してください。")


if __name__ == "__main__":
    main()
