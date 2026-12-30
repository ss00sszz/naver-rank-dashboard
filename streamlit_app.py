#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
네이버 통합검색 순위표 (Streamlit Community Cloud / 로컬 미리보기 공용)
UI: 시안 A · 클린 라이트 (오프화이트 #F6F7FB + 인디고 #3B5BDB + 흰 카드 16px)

- data/sleepcity.json (슬립시티), data/wolbojang.json (월보장)을 읽어
  가로=채널, 세로=키워드 교차 노출 매트릭스로 보여 줍니다.
- PC 체크기(checker.py)가 갱신한 JSON을 GitHub에 올리면
  Streamlit Cloud에서 언제 어디서든 같은 순위표를 볼 수 있어요.
- 파일 수정 시각이 바뀌면 캐시가 자동으로 새로 읽고, 30초 캐시입니다.
- GitHub에 아직 안 올린 JSON도 아래 'JSON 직접 올려 보기'에서 올려 미리 볼 수 있어요.
"""

from __future__ import annotations

import csv
import html
import inspect
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import streamlit as st

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
KST = timezone(timedelta(hours=9))

MISS_TEXT = "미노출"

TARGETS = {
    "sleepcity": {"file": "sleepcity.json", "default_label": "슬립시티"},
    "wolbojang": {"file": "wolbojang.json", "default_label": "월보장"},
}
TAB_OPTIONS = ["sleepcity", "wolbojang"]
TAB_LABELS = {"sleepcity": "슬립시티", "wolbojang": "월보장"}

# (필터 키, 화면 표시 이름) — 슬립시티 탭에만 사용
FILTERS = [
    ("all", "전체"),
    ("one", "1개만 노출"),
    ("none", "전체 미노출"),
    ("low8", "8위 이하"),
]
FILTER_LABELS = dict(FILTERS)

SORT_OPTIONS = ["기본 순서 (최근 추가 먼저)", "키워드 가나다순"]
SEARCH_PLACEHOLDER = "키워드 검색 (예: 침대, 하수구, 가구단지)"

# Streamlit 버전 호환용 시그니처 확인
_SEG_SIG = (
    inspect.signature(st.segmented_control).parameters
    if hasattr(st, "segmented_control")
    else {}
)
_BTN_ICON = "icon" in inspect.signature(st.button).parameters
_DL_ICON = "icon" in inspect.signature(st.download_button).parameters
_TI_ICON = "icon" in inspect.signature(st.text_input).parameters
_COLS_SIG = inspect.signature(st.columns).parameters
_CONTAINER_KEY = "key" in inspect.signature(st.container).parameters


# ---------------------------------------------------------------------------
# 데이터 열기 / 정규화 (UI 와 무관한 순수 함수)
# ---------------------------------------------------------------------------

@st.cache_data(ttl=30, show_spinner=False)
def load_json_cached(path_str: str, mtime: float) -> dict:
    """파일 경로 + 수정 시각을 키로 30초 캐시. 파일이 바뀌면 mtime 이 달라져 바로 새로 읽음."""
    with open(path_str, "r", encoding="utf-8") as f:
        return json.load(f)


def hit_rank(hit: dict):
    """체커는 rank, 예전 미니앱 호환 데이터는 best_rank 를 씁니다."""
    return hit.get("rank", hit.get("best_rank"))


def channel_type(ch: dict) -> str:
    return (ch.get("type") or ch.get("kind") or "blog").lower()


def parse_dataset(raw) -> dict:
    """JSON 원본을 검사하고 빠진 값을 채워 돌려준다. 형식이 틀리면 ValueError."""
    if not isinstance(raw, dict):
        raise ValueError("JSON 맨 위가 {...} 객체여야 해요.")
    channels = raw.get("channels")
    keywords = raw.get("keywords")
    if not isinstance(channels, list) or not isinstance(keywords, list):
        raise ValueError("channels 와 keywords 가 배열이어야 해요. (data/sleepcity.json 형식 확인)")

    clean_channels = []
    seen_ids = set()
    for c in channels:
        if not isinstance(c, dict) or "id" not in c:
            raise ValueError("channels 항목에 id 가 없는 게 있어요.")
        if c["id"] in seen_ids:
            raise ValueError(f"채널 id 가 중복돼요: {c['id']}")
        seen_ids.add(c["id"])
        clean_channels.append(c)

    clean_keywords = []
    for k in keywords:
        if not isinstance(k, dict) or not k.get("keyword"):
            raise ValueError("keywords 항목에 keyword 가 없는 게 있어요.")
        hits = []
        for h in k.get("hits") or []:
            if isinstance(h, dict) and hit_rank(h) is not None:
                hits.append(h)
        item = dict(k)
        item["hits"] = hits
        clean_keywords.append(item)

    updated = raw.get("updated_at") or ""
    if not updated:
        times = [k.get("checked_at") or "" for k in clean_keywords]
        updated = max(times) if times else ""

    return {
        "name": raw.get("name") or "",
        "updated_at": updated,
        "channels": clean_channels,
        "keywords": clean_keywords,
    }


def matches_filter(kw: dict, filter_key: str) -> bool:
    hits = kw.get("hits") or []
    if filter_key == "one":
        return len(hits) == 1
    if filter_key == "none":
        return len(hits) == 0
    if filter_key == "low8":
        return any(isinstance(hit_rank(h), int) and hit_rank(h) >= 8 for h in hits)
    return True


def filter_keywords(keywords: list, filter_key: str = "all", query: str = "") -> list:
    q = (query or "").strip().lower()
    out = []
    for kw in keywords:
        if not matches_filter(kw, filter_key):
            continue
        if q and q not in (kw.get("keyword") or "").lower():
            continue
        out.append(kw)
    return out


def sort_keywords(keywords: list, sort_label: str) -> list:
    if sort_label == SORT_OPTIONS[1]:
        return sorted(keywords, key=lambda k: (k.get("keyword") or "").casefold())
    return list(keywords)


def compute_kpi(keywords: list) -> dict:
    total = len(keywords)
    exposed = 0
    top1 = 0
    one = 0
    low8 = 0
    last_checked = ""
    for kw in keywords:
        hits = kw.get("hits") or []
        if hits:
            exposed += 1
        if len(hits) == 1:
            one += 1
        ranks = [hit_rank(h) for h in hits if isinstance(hit_rank(h), int)]
        if any(r == 1 for r in ranks):
            top1 += 1
        if any(r >= 8 for r in ranks):
            low8 += 1
        checked = kw.get("checked_at") or ""
        if checked > last_checked:
            last_checked = checked
    return {
        "total": total,
        "exposed": exposed,
        "miss": total - exposed,
        "top1": top1,
        "one": one,
        "low8": low8,
        "last_checked": last_checked,
    }


def filter_counts(keywords: list) -> dict:
    return {
        "all": len(keywords),
        "one": sum(1 for k in keywords if matches_filter(k, "one")),
        "none": sum(1 for k in keywords if matches_filter(k, "none")),
        "low8": sum(1 for k in keywords if matches_filter(k, "low8")),
    }


def _channel_columns(channels: list) -> tuple:
    """(채널 id 리스트, 화면용 열 이름 리스트). 이름이 겹치면 뒤에 번호를 붙임."""
    ids = []
    labels = []
    used = {}
    for ch in channels:
        cid = ch.get("id")
        label = (ch.get("label") or ch.get("slug") or f"#{cid}").strip()
        if label in used:
            used[label] += 1
            label = f"{label} ({used[label]})"
        else:
            used[label] = 1
        ids.append(cid)
        labels.append(label)
    return ids, labels


def _channel_rank_map(kw: dict) -> dict:
    """키워드 하나의 {채널 id: 최고 순위(숫자)}. 같은 채널에 여러 글이 걸리면 가장 높은 순위."""
    rank_map = {}
    for h in kw.get("hits") or []:
        cid = h.get("channel_id")
        r = hit_rank(h)
        if not isinstance(r, int):
            continue
        if cid in rank_map:
            rank_map[cid] = min(rank_map[cid], r)
        else:
            rank_map[cid] = r
    return rank_map


def rank_class(rank: int) -> str:
    """순위 배지 등급: 1위 / 2~3위 / 4~7위 / 8위 이하."""
    if rank <= 1:
        return "r1"
    if rank <= 3:
        return "r23"
    if rank <= 7:
        return "r47"
    return "r8"


def build_csv(keywords: list, channels: list) -> bytes:
    """표시 중인 키워드의 교차 매트릭스를 엑셀에서도 안 깨지는 CSV(UTF-8 BOM)로."""
    ch_ids, col_labels = _channel_columns(channels)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["키워드", "확인시각"] + col_labels + ["노출 채널 수"])
    for kw in keywords:
        rank_map = _channel_rank_map(kw)
        row = [kw.get("keyword") or "", kw.get("checked_at") or ""]
        row += [str(rank_map[cid]) if cid in rank_map else "" for cid in ch_ids]
        row.append(str(len(rank_map)))
        writer.writerow(row)
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def hits_summary(kw: dict) -> str:
    hits = kw.get("hits") or []
    if not hits:
        return "미노출"
    ranks = [hit_rank(h) for h in hits if isinstance(hit_rank(h), int)]
    return "노출 {}개 ({})".format(len(hits), ", ".join(f"{r}위" for r in ranks))


def format_checked(updated_at: str) -> str:
    """'2026-12-29 23:23' 형태(YYYY-MM-DD HH:MM)로."""
    s = (updated_at or "").strip().replace("T", " ")
    if len(s) >= 16:
        s = s[:16]
    return s or "-"


def detect_upload_target(filename: str, choice: str):
    """업로드 파일이 어느 탭 데이터인지 판단. 모르면 None."""
    if choice == "슬립시티":
        return "sleepcity"
    if choice == "월보장":
        return "wolbojang"
    low = (filename or "").lower()
    if "wolbo" in low:
        return "wolbojang"
    if "sleep" in low or "슬립" in (filename or ""):
        return "sleepcity"
    return None


def read_uploaded_json(uploaded_file) -> dict:
    raw_bytes = uploaded_file.getvalue()
    text = raw_bytes.decode("utf-8-sig")
    return json.loads(text)


def _markdown_link_text(text: str) -> str:
    return (text or "").replace("[", "(").replace("]", ")").replace("\n", " ").strip()


# ---------------------------------------------------------------------------
# 데이터 로딩 (로컬 파일 또는 업로드 파일)
# ---------------------------------------------------------------------------

def load_target_data(target_key: str, uploaded: dict | None):
    """반환: (data dict 또는 None, mtime 또는 None, from_upload bool, 업로드 파일명)."""
    meta = TARGETS[target_key]
    if uploaded and uploaded.get("target") == target_key:
        return parse_dataset(uploaded["raw"]), None, True, uploaded.get("name") or ""
    path = DATA_DIR / meta["file"]
    if not path.exists():
        return None, None, False, ""
    mtime = path.stat().st_mtime
    raw = load_json_cached(str(path), mtime)
    return parse_dataset(raw), mtime, False, ""


def load_state(target_key: str, uploaded: dict | None) -> dict:
    meta = TARGETS[target_key]
    try:
        data, mtime, from_upload, up_name = load_target_data(target_key, uploaded)
    except Exception as exc:
        return {
            "data": None,
            "mtime": None,
            "from_upload": False,
            "up_name": "",
            "error": f"`data/{meta['file']}` 를 읽지 못했어요: {exc}",
        }
    return {
        "data": data,
        "mtime": mtime,
        "from_upload": from_upload,
        "up_name": up_name,
        "error": None,
    }


def resolve_uploaded():
    """session_state 의 업로드 위젯 값으로 (uploaded dict | None, 오류 메시지 | None)."""
    up_file = st.session_state.get("json_upload")
    if up_file is None:
        return None, None
    choice = st.session_state.get("up_target", "자동 판별") or "자동 판별"
    try:
        raw = read_uploaded_json(up_file)
        parse_dataset(raw)
    except Exception as exc:
        return None, f"JSON 을 읽지 못했어요: {exc}"
    target_key = detect_upload_target(up_file.name, choice)
    if target_key is None:
        return None, "파일 이름으로 탭을 알 수 없어요. 아래에서 '슬립시티' 또는 '월보장'을 골라 주세요."
    return {"target": target_key, "raw": raw, "name": up_file.name}, None


def resolve_active_tab() -> str:
    val = st.session_state.get("main_tab", TAB_OPTIONS[0])
    return val if val in TAB_OPTIONS else TAB_OPTIONS[0]


def _state_filter_key(active: str):
    if active != "sleepcity":
        return "all"
    val = st.session_state.get("sleepcity_filter", "all")
    return val if val in FILTER_LABELS else "all"


def _state_query(active: str) -> str:
    return st.session_state.get(f"{active}_search", "") or ""


def _state_sort(active: str) -> str:
    val = st.session_state.get(f"{active}_sort", SORT_OPTIONS[0])
    return val if val in SORT_OPTIONS else SORT_OPTIONS[0]


# ---------------------------------------------------------------------------
# HTML 조각 (시안 A)
# ---------------------------------------------------------------------------

def esc(text) -> str:
    return html.escape(str(text), quote=True)


def brand_html(name: str, n_channels) -> str:
    sub = f"{name} 순위표"
    if n_channels is not None:
        sub += f" · 채널 {n_channels}곳"
    return (
        '<div class="nrk-brand">'
        '<div class="nrk-logo"><i style="height:7px"></i><i style="height:12px"></i><i style="height:17px"></i></div>'
        "<div>"
        '<div class="nrk-title">네이버 통합검색 순위표</div>'
        f'<div class="nrk-sub">{esc(sub)}</div>'
        "</div>"
        "</div>"
    )


def meta_html(updated_at: str) -> str:
    return (
        '<div class="nrk-meta"><span class="nrk-dot"></span>마지막 체크 '
        f'<b class="num">{esc(format_checked(updated_at))}</b></div>'
    )


def kpi_html(kpi: dict) -> str:
    total = kpi["total"]

    def pct(n: int) -> str:
        return f"{n / total * 100:.1f}%" if total else "0.0%"

    cards = [
        ("", "#64748B", "전체 키워드", str(total), "등록 키워드"),
        (" hi", "#3B5BDB", "노출", str(kpi["exposed"]), f"노출률 {pct(kpi['exposed'])}"),
        ("", "#0B8F5C", "1위", str(kpi["top1"]), f"전체의 {pct(kpi['top1'])}"),
        ("", "#0EA5E9", "1개만 노출", str(kpi["one"]), f"전체의 {pct(kpi['one'])}"),
        ("", "#94A3B8", "전체 미노출", str(kpi["miss"]), f"전체의 {pct(kpi['miss'])}"),
        ("", "#E5484D", "8위 이하", str(kpi["low8"]), f"전체의 {pct(kpi['low8'])}"),
    ]
    parts = ['<div class="nrk-kpis">']
    for extra_cls, dot, title, value, sub in cards:
        parts.append(
            f'<div class="nrk-kpi{extra_cls}">'
            f'<div class="nrk-kt"><span class="nrk-kdot" style="background:{dot}"></span>{esc(title)}</div>'
            f'<div class="nrk-kv num">{esc(value)}</div>'
            f'<div class="nrk-ks num">{esc(sub)}</div>'
            "</div>"
        )
    parts.append("</div>")
    return "".join(parts)


LEGEND_HTML = (
    '<div class="nrk-legend">'
    '<div class="nrk-lg"><span class="nrk-sw r1 num">1</span>1위</div>'
    '<div class="nrk-lg"><span class="nrk-sw r23 num">2</span>2~3위</div>'
    '<div class="nrk-lg"><span class="nrk-sw r47 num">4</span>4~7위</div>'
    '<div class="nrk-lg"><span class="nrk-sw r8 num">8</span>8위 이하</div>'
    '<div class="nrk-lg"><span class="nrk-sw ms">–</span>미노출</div>'
    "</div>"
)


def _badge(r: int) -> str:
    return f'<span class="nrk-badge {rank_class(r)} num">{int(r)}</span>'


def matrix_card_html(rows: list, total_count: int, channels: list, file_label: str) -> str:
    """교차 노출 매트릭스 카드 전체(H TML) — 헤더+범례 / 표 / 푸터."""
    ch_ids, col_labels = _channel_columns(channels)
    out = ['<div class="nrk-card">']
    out.append(
        '<div class="nrk-chead">'
        '<span class="nrk-ctitle">교차 노출 매트릭스</span>'
        '<span class="nrk-csub">가로 = 채널 · 세로 = 키워드</span>'
        + LEGEND_HTML
        + "</div>"
    )
    if not rows:
        out.append('<div class="nrk-empty">조건에 맞는 키워드가 없어요. 검색어나 필터를 바꿔 보세요.</div>')
    else:
        out.append('<div class="nrk-scroll"><table class="nrk-table"><thead><tr>')
        out.append('<th class="nrk-kwcol">키워드</th>')
        for ch, label in zip(channels, col_labels):
            kind = channel_type(ch)
            is_cafe = kind == "cafe"
            type_txt = "카페" if is_cafe else "블로그"
            type_cls = "cafe" if is_cafe else "blog"
            out.append(
                f'<th class="nrk-ch"><div class="nrk-chname" title="{esc(label)}">{esc(label)}</div>'
                f'<div class="nrk-chtype {type_cls}">{type_txt}</div></th>'
            )
        out.append("</tr></thead><tbody>")
        for kw in rows:
            kw_text = kw.get("keyword") or ""
            rank_map = _channel_rank_map(kw)
            out.append('<tr><td class="nrk-kw">')
            out.append(f'<span class="nrk-kwname" title="{esc(kw_text)}">{esc(kw_text)}</span></td>')
            for cid in ch_ids:
                r = rank_map.get(cid)
                if r is None:
                    out.append('<td class="nrk-c"><span class="nrk-dash">–</span></td>')
                else:
                    out.append(f'<td class="nrk-c">{_badge(r)}</td>')
            out.append("</tr>")
        out.append("</tbody></table></div>")
    out.append(
        f'<div class="nrk-cfoot"><span>표시 <b>{len(rows)}개</b> / 전체 {total_count}개 · 30초 캐시</span>'
        f'<span class="nrk-r">파일: {esc(file_label)}</span></div>'
    )
    out.append("</div>")
    return "".join(out)


def banner_html(message_html: str, kind: str = "") -> str:
    return f'<div class="nrk-banner {kind}">{message_html}</div>'


FOOTNOTE_HTML = (
    '<div class="nrk-footnote">PC에서 순위 새로 받기: <code>run_check.bat</code> 실행 → 바뀐 '
    '<code>data/*.json</code> 을 GitHub에 올리기 · 자세한 절차는 <code>README.md</code> · '
    "Streamlit 미리보기: <code>run_dashboard_local.bat</code></div>"
)


# ---------------------------------------------------------------------------
# 시안 A · 클린 라이트 CSS
# ---------------------------------------------------------------------------

APP_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;600;700;800&display=swap');

/* ---------- Streamlit 기본 크롬/여백 정리 ---------- */
[data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stAppDeployButton"],
[data-testid="stMainMenu"], [data-testid="stStatusWidget"], [data-testid="stDecoration"],
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stSkipToContent"],
#MainMenu, footer { display: none !important; }
html, body { background: #F6F7FB !important; }
.stApp, [data-testid="stAppViewContainer"] { background: #F6F7FB !important; color: #1B2333; }
.stApp, .stApp *:not([data-testid="stIconMaterial"]) { font-family: 'Noto Sans KR', 'Pretendard', -apple-system, BlinkMacSystemFont, 'Apple SD Gothic Neo', 'Malgun Gothic', 'Segoe UI', sans-serif !important; }
[data-testid="stMain"] { background: #F6F7FB !important; }
[data-testid="stMainBlockContainer"], .block-container { max-width: 100% !important; padding: 0 28px 28px 28px !important; }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] { gap: 14px !important; }
[data-testid="stMarkdownContainer"] { margin-bottom: 0 !important; }
.num { font-variant-numeric: tabular-nums; }

/* ---------- 상단 슬림 헤더 ---------- */
.st-key-nrk_topbar {
  background: #FFFFFF !important;
  border-bottom: 1px solid #E9ECF3;
  margin: 0 -28px !important;
  padding: 0 28px !important;
  min-height: 62px;
  gap: 0 !important;
  justify-content: center;
}
.st-key-nrk_topbar > [data-testid="stLayoutWrapper"] { width: 100%; }
.st-key-nrk_topbar [data-testid="stHorizontalBlock"] { align-items: center !important; gap: 14px !important; flex-wrap: nowrap !important; width: 100%; }
.st-key-nrk_topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { width: auto !important; }
.st-key-nrk_topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(1) { flex: 0 0 auto !important; min-width: 0 !important; }
.st-key-nrk_topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(2) { flex: 0 0 auto !important; }
.st-key-nrk_topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(3) { flex: 1 1 auto !important; min-width: 0 !important; }
.st-key-nrk_topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(4) { flex: 0 0 auto !important; }
.st-key-nrk_topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(5) { flex: 0 0 auto !important; }

.nrk-brand { display: flex; align-items: center; gap: 11px; }
.nrk-logo {
  width: 34px; height: 34px; border-radius: 10px; flex: none;
  background: linear-gradient(135deg, #3B5BDB, #5C7CFA);
  display: flex; align-items: flex-end; justify-content: center; gap: 3px; padding-bottom: 9px;
  box-shadow: 0 4px 10px rgba(59,91,219,.28);
}
.nrk-logo i { display: block; width: 4px; border-radius: 2px; background: #fff; }
.nrk-title { font-size: 16.5px; font-weight: 800; letter-spacing: -.4px; color: #111827; line-height: 1.15; white-space: nowrap; }
.nrk-sub { font-size: 11px; color: #8A94A6; margin-top: 3px; letter-spacing: -.1px; white-space: nowrap; }

.nrk-meta { display: flex; align-items: center; justify-content: flex-end; gap: 7px; font-size: 12px; color: #8A94A6; white-space: nowrap; }
.nrk-meta b { color: #464F60; font-weight: 700; }
.nrk-dot { width: 7px; height: 7px; border-radius: 50%; background: #12B76A; box-shadow: 0 0 0 3px rgba(18,183,106,.14); flex: none; }

/* 세그먼트 탭 (슬립시티 / 월보장) */
.st-key-main_tab { width: 100%; }
.st-key-main_tab [data-testid="stButtonGroup"] { display: inline-block; width: auto; }
.st-key-main_tab [role="radiogroup"] {
  display: inline-flex !important; align-items: center; background: #EEF1F8 !important;
  border-radius: 12px !important; padding: 4px !important; gap: 2px !important; margin: 0 !important;
}
.st-key-main_tab button[data-variant="segmented_control"] {
  background: transparent !important; border: none !important; border-radius: 9px !important;
  padding: 7px 18px !important; min-height: 30px !important; height: auto !important;
  box-shadow: none !important; color: #6B7689 !important; gap: 0 !important;
}
.st-key-main_tab button[data-variant="segmented_control"] > div { gap: 0 !important; }
.st-key-main_tab button[data-variant="segmented_control"] p {
  font-size: 13px !important; font-weight: 700 !important; color: inherit !important; line-height: 1.1 !important; margin: 0 !important; white-space: nowrap;
}
.st-key-main_tab button[data-variant="segmented_control"][data-selected="true"],
.st-key-main_tab button[data-variant="segmented_control"][aria-checked="true"] {
  background: #FFFFFF !important; color: #3B5BDB !important;
  box-shadow: 0 1px 3px rgba(16,24,40,.10), 0 1px 1px rgba(16,24,40,.04) !important;
}

/* 헤더 버튼 (새로고침 / CSV 다운로드) */
.st-key-sleepcity_refresh button, .st-key-wolbojang_refresh button,
.st-key-sleepcity_csv button, .st-key-wolbojang_csv button {
  height: 36px !important; min-height: 36px !important; padding: 0 14px !important;
  border-radius: 10px !important; font-size: 12.5px !important; font-weight: 700 !important;
  box-shadow: 0 1px 2px rgba(16,24,40,.04) !important; white-space: nowrap;
  display: inline-flex !important; align-items: center;
}
.st-key-sleepcity_refresh button, .st-key-wolbojang_refresh button {
  background: #FFFFFF !important; border: 1px solid #E3E7EF !important; color: #3F4757 !important;
}
.st-key-sleepcity_refresh button:hover, .st-key-wolbojang_refresh button:hover {
  border-color: #C9D2E3 !important; color: #1B2333 !important; background: #FAFBFE !important;
}
.st-key-sleepcity_csv button, .st-key-wolbojang_csv button {
  background: #EEF2FF !important; border: 1px solid #DCE3FF !important; color: #3B5BDB !important;
}
.st-key-sleepcity_csv button:hover, .st-key-wolbojang_csv button:hover {
  background: #E3E9FF !important; border-color: #C7D2FE !important; color: #2F4BC4 !important;
}
.st-key-sleepcity_refresh button p, .st-key-wolbojang_refresh button p,
.st-key-sleepcity_csv button p, .st-key-wolbojang_csv button p {
  font-size: 12.5px !important; font-weight: 700 !important; color: inherit !important; margin: 0 !important; white-space: nowrap;
}
.st-key-sleepcity_refresh button [data-testid="stIconMaterial"], .st-key-wolbojang_refresh button [data-testid="stIconMaterial"],
.st-key-sleepcity_csv button [data-testid="stIconMaterial"], .st-key-wolbojang_csv button [data-testid="stIconMaterial"] {
  font-size: 16px !important; color: inherit !important;
}
.nrk-btn-off {
  height: 36px; padding: 0 14px; border-radius: 10px; font-size: 12.5px; font-weight: 700;
  display: inline-flex; align-items: center; background: #EEF2FF; border: 1px solid #DCE3FF;
  color: #A5B4FC; white-space: nowrap;
}

/* ---------- KPI 카드 6개 ---------- */
.nrk-kpis { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 13px; }
.nrk-kpi {
  background: #FFFFFF; border-radius: 16px; padding: 14px 16px 12px; border: 1px solid #EDF0F6;
  box-shadow: 0 1px 2px rgba(16,24,40,.03), 0 6px 16px rgba(16,24,40,.045);
  position: relative; overflow: hidden; min-height: 98px;
}
.nrk-kt { font-size: 12px; font-weight: 700; color: #687386; display: flex; align-items: center; gap: 6px; }
.nrk-kdot { width: 6px; height: 6px; border-radius: 50%; flex: none; }
.nrk-kv { font-size: 30px; font-weight: 800; letter-spacing: -.8px; color: #101828; line-height: 1.12; margin-top: 7px; }
.nrk-ks { font-size: 11px; color: #98A2B3; margin-top: 3px; font-weight: 500; }
.nrk-kpi.hi { background: linear-gradient(160deg, #F4F6FF 0%, #FFFFFF 60%); border-color: #D9E1FF; }
.nrk-kpi.hi .nrk-kv { color: #3B5BDB; }
.nrk-kpi.hi::after {
  content: ''; position: absolute; right: -18px; top: -18px; width: 70px; height: 70px; border-radius: 50%;
  background: radial-gradient(circle, rgba(59,91,219,.13), rgba(59,91,219,0) 70%);
}

/* ---------- 툴바: 필터 칩 + 검색 + 정렬 ---------- */
.st-key-nrk_toolbar_sleepcity, .st-key-nrk_toolbar_wolbojang {
  background: #FFFFFF !important; border-radius: 16px; border: 1px solid #EDF0F6;
  box-shadow: 0 1px 2px rgba(16,24,40,.03), 0 6px 16px rgba(16,24,40,.04);
  padding: 9px 12px 9px 14px !important; min-height: 54px; gap: 0 !important; justify-content: center;
}
.st-key-nrk_toolbar_sleepcity > [data-testid="stLayoutWrapper"],
.st-key-nrk_toolbar_wolbojang > [data-testid="stLayoutWrapper"] { width: 100%; }
.st-key-nrk_toolbar_sleepcity [data-testid="stHorizontalBlock"],
.st-key-nrk_toolbar_wolbojang [data-testid="stHorizontalBlock"] { align-items: center !important; gap: 8px !important; width: 100%; }
.st-key-nrk_toolbar_sleepcity [data-testid="stHorizontalBlock"] > [data-testid="stColumn"],
.st-key-nrk_toolbar_wolbojang [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { width: auto !important; min-width: 0 !important; }
.st-key-nrk_toolbar_sleepcity [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(1),
.st-key-nrk_toolbar_wolbojang [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(1) { flex: 1 1 auto !important; min-width: 0 !important; }
.st-key-nrk_toolbar_sleepcity [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(2),
.st-key-nrk_toolbar_wolbojang [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(2) { flex: 0 0 328px !important; }
.st-key-nrk_toolbar_sleepcity [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(3),
.st-key-nrk_toolbar_wolbojang [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(3) { flex: 0 0 212px !important; }

/* 필터 칩 (슬립시티 전용) */
.st-key-sleepcity_filter [role="radiogroup"] {
  display: flex !important; flex-wrap: wrap !important; gap: 8px !important;
  padding: 0 !important; margin: 0 !important; background: transparent !important;
}
.st-key-sleepcity_filter button[data-variant="segmented_control"] {
  height: 32px !important; min-height: 32px !important; padding: 0 13px !important; border-radius: 999px !important;
  border: 1px solid #E5E9F0 !important; background: #FFFFFF !important; color: #4B5567 !important;
  box-shadow: none !important; gap: 6px !important;
}
.st-key-sleepcity_filter button[data-variant="segmented_control"] p {
  font-size: 12.5px !important; font-weight: 600 !important; color: inherit !important; margin: 0 !important; white-space: nowrap;
}
.st-key-sleepcity_filter button[data-variant="segmented_control"][data-selected="true"],
.st-key-sleepcity_filter button[data-variant="segmented_control"][aria-checked="true"] {
  background: #3B5BDB !important; border-color: #3B5BDB !important; color: #FFFFFF !important;
  box-shadow: 0 4px 10px rgba(59,91,219,.25) !important;
}

/* 검색창 */
.st-key-sleepcity_search [data-testid="stTextInputRootElement"],
.st-key-wolbojang_search [data-testid="stTextInputRootElement"] {
  background: #F5F6FA !important; border: 1px solid #E9ECF3 !important; border-radius: 11px !important;
  height: 36px !important; min-height: 36px !important; padding: 0 10px 0 10px !important;
  display: flex !important; align-items: center !important; box-shadow: none !important;
}
.st-key-sleepcity_search [data-testid="stTextInputRootElement"]:focus-within,
.st-key-wolbojang_search [data-testid="stTextInputRootElement"]:focus-within {
  border-color: #C7D2FE !important; box-shadow: 0 0 0 3px rgba(59,91,219,.12) !important;
}
.st-key-sleepcity_search [data-testid="stTextInputRootElement"] > div,
.st-key-wolbojang_search [data-testid="stTextInputRootElement"] > div { padding: 0 !important; margin: 0 !important; background: transparent !important; }
.st-key-sleepcity_search [data-testid="stTextInputIcon"],
.st-key-wolbojang_search [data-testid="stTextInputIcon"] { color: #9AA4B5 !important; font-size: 18px !important; }
.st-key-sleepcity_search input, .st-key-wolbojang_search input {
  font-size: 12.5px !important; color: #1B2333 !important; padding: 0 4px !important; height: 34px !important;
  background: transparent !important; border: none !important;
}
.st-key-sleepcity_search input::placeholder, .st-key-wolbojang_search input::placeholder { color: #9AA4B5 !important; }

/* 정렬 */
.st-key-sleepcity_sort [data-testid="stSelectbox"] div[role="group"],
.st-key-wolbojang_sort [data-testid="stSelectbox"] div[role="group"] {
  background: #FFFFFF !important; border: 1px solid #E3E7EF !important; border-radius: 11px !important;
  height: 36px !important; min-height: 36px !important; padding: 0 2px 0 0 !important;
  box-shadow: 0 1px 2px rgba(16,24,40,.04) !important;
}
.st-key-sleepcity_sort [data-testid="stSelectbox"] input,
.st-key-wolbojang_sort [data-testid="stSelectbox"] input {
  font-size: 12.5px !important; font-weight: 600 !important; color: #4B5567 !important;
  padding: 0 4px 0 10px !important; height: 34px !important; background: transparent !important;
}

/* ---------- 매트릭스 카드 ---------- */
.nrk-card {
  background: #FFFFFF; border-radius: 16px; border: 1px solid #EDF0F6;
  box-shadow: 0 1px 2px rgba(16,24,40,.03), 0 8px 24px rgba(16,24,40,.05);
  padding: 15px 18px 10px;
}
.nrk-chead { display: flex; align-items: center; min-height: 26px; margin-bottom: 7px; flex-wrap: wrap; gap: 0; }
.nrk-ctitle { font-size: 14.5px; font-weight: 800; letter-spacing: -.3px; color: #111827; line-height: 1.2; }
.nrk-csub { font-size: 11.5px; color: #98A2B3; margin-left: 9px; font-weight: 500; }
.nrk-legend { margin-left: auto; display: flex; align-items: center; gap: 14px; font-size: 11px; color: #7B8698; font-weight: 600; }
.nrk-lg { display: flex; align-items: center; gap: 5px; white-space: nowrap; }
.nrk-sw { width: 22px; height: 16px; border-radius: 5px; display: inline-flex; align-items: center; justify-content: center; font-size: 9.5px; font-weight: 800; }
.nrk-sw.r1 { background: #0B8F5C; color: #fff; }
.nrk-sw.r23 { background: #D7F5E4; color: #0E7A4F; }
.nrk-sw.r47 { background: #EDF1F7; color: #475569; }
.nrk-sw.r8 { background: #FFE3DE; color: #C93B24; }
.nrk-sw.ms { color: #B6BFCC; font-size: 12px; }

.nrk-scroll {
  max-height: clamp(320px, calc(100vh - 366px), 760px);
  overflow: auto; border-top: 1px solid #EDF0F5;
}
table.nrk-table {
  width: 100% !important; min-width: 1080px; border-collapse: separate !important; border-spacing: 0 !important;
  table-layout: fixed; margin: 0 !important; font-size: 13px; background: transparent !important;
}
.nrk-table thead th, .nrk-table tbody td, .nrk-table tr {
  border: none !important; background-image: none !important; box-shadow: none;
}
.nrk-table thead th {
  position: sticky; top: 0; z-index: 3; background: #FFFFFF !important; height: 44px;
  font-weight: 700; vertical-align: middle; padding: 6px 4px !important;
  border-bottom: 1px solid #EDF0F5 !important;
}
.nrk-table th.nrk-kwcol {
  width: 172px; min-width: 172px; max-width: 172px; text-align: left; padding-left: 14px !important;
  font-size: 11.5px !important; color: #8A94A6 !important; font-weight: 700 !important; left: 0; z-index: 4;
  background: #FFFFFF !important;
}
.nrk-chname { font-size: 12.5px; font-weight: 700; color: #2B3445; letter-spacing: -.2px; line-height: 1.25; word-break: keep-all; }
.nrk-chtype { font-size: 10px; font-weight: 600; margin-top: 3px; letter-spacing: .2px; line-height: 1.2; }
.nrk-chtype.cafe { color: #E8590C; }
.nrk-chtype.blog { color: #0E9F6E; }

.nrk-table tbody tr { height: 35px !important; }
.nrk-table tbody td {
  border-bottom: 1px solid #F2F4F8 !important; text-align: center !important; vertical-align: middle !important;
  padding: 0 !important; height: 35px; line-height: 1.2;
}
.nrk-table tbody tr:last-child td { border-bottom: none !important; }
.nrk-table td.nrk-kw {
  text-align: left !important; padding: 0 6px 0 17px !important; position: sticky; left: 0; z-index: 1; background: #FFFFFF;
  width: 172px; max-width: 172px;
}
.nrk-kwname { display: block; font-size: 13px; font-weight: 700; color: #1F2937; letter-spacing: -.2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.nrk-table tbody tr:hover td { background: #F4F6FF !important; }
.nrk-table tbody tr:hover td.nrk-kw { box-shadow: inset 3px 0 0 #3B5BDB; }
.nrk-table tbody tr:hover td.nrk-kw .nrk-kwname { color: #3B5BDB; }

.nrk-badge {
  display: inline-flex; align-items: center; justify-content: center; width: 42px; height: 25px;
  border-radius: 8px; font-size: 12.5px; font-weight: 700; letter-spacing: -.1px;
}
.nrk-badge.r1 { background: #0B8F5C; color: #ffffff; box-shadow: 0 2px 6px rgba(11,143,92,.32); }
.nrk-badge.r23 { background: #D7F5E4; color: #0E7A4F; }
.nrk-badge.r47 { background: #EDF1F7; color: #475569; }
.nrk-badge.r8 { background: #FFE3DE; color: #C93B24; }
.nrk-dash { color: #C3CAD6; font-size: 13px; font-weight: 700; }
.nrk-empty { padding: 64px 20px; text-align: center; color: #8A94A6; font-size: 13px; font-weight: 600; }

.nrk-cfoot { display: flex; align-items: center; min-height: 22px; margin-top: 4px; font-size: 11px; color: #98A2B3; }
.nrk-cfoot b { color: #4B5567; font-weight: 700; }
.nrk-cfoot .nrk-r { margin-left: auto; }

/* ---------- 안내 배너 / 하단 문구 ---------- */
.nrk-banner {
  background: #EEF2FF; border: 1px solid #DCE3FF; color: #3B5BDB; border-radius: 12px;
  padding: 10px 14px; font-size: 12.5px; font-weight: 600; line-height: 1.5;
}
.nrk-banner.warn { background: #FFF8EB; border-color: #FFE1A6; color: #B54708; }
.nrk-banner code { font-size: 11.5px; background: rgba(59,91,219,.08); border-radius: 5px; padding: 1px 5px; }
.nrk-footnote { font-size: 11.5px; color: #98A2B3; line-height: 1.7; padding: 2px 2px 8px; }
.nrk-footnote code { background: #EEF1F8; border-radius: 5px; padding: 1px 5px; color: #4B5567; font-size: 11px; }

/* ---------- 접을 수 있는 영역 (상세 / JSON 업로드) ---------- */
[data-testid="stExpander"] details {
  border: 1px solid #E9ECF3 !important; border-radius: 14px !important; background: #FFFFFF !important;
  box-shadow: 0 1px 2px rgba(16,24,40,.03) !important; overflow: hidden;
}
[data-testid="stExpander"] summary { padding: 10px 14px !important; min-height: 44px; display: flex; align-items: center; }
[data-testid="stExpander"] summary:hover { background: #FAFBFE !important; }
[data-testid="stExpander"] summary [data-testid="stIconMaterial"] { font-size: 20px !important; color: #8A94A6 !important; }
[data-testid="stExpander"] summary p { font-size: 13px !important; font-weight: 700 !important; color: #2B3445 !important; margin: 0 !important; }
[data-testid="stExpander"] [data-testid="stExpanderDetails"] { padding: 6px 16px 14px !important; border-top: 1px solid #F2F4F8; }
[data-testid="stExpanderDetails"] li { font-size: 12.5px; color: #3F4757; margin-bottom: 4px; }
[data-testid="stExpanderDetails"] p { font-size: 12.5px; }

/* ---------- 중간 폭 / 작은 화면 ---------- */
@media (max-width: 1200px) and (min-width: 981px) {
  .st-key-nrk_toolbar_sleepcity [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(2),
  .st-key-nrk_toolbar_wolbojang [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(2) { flex: 0 0 300px !important; }
  .st-key-nrk_toolbar_sleepcity [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(3),
  .st-key-nrk_toolbar_wolbojang [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(3) { flex: 0 0 200px !important; }
}
@media (max-width: 980px) {
  .st-key-nrk_topbar { padding: 8px 28px !important; }
  .st-key-nrk_topbar [data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; row-gap: 8px !important; }
  .st-key-nrk_topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(3) { flex: 1 1 100% !important; order: 3; }
  .st-key-nrk_topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(3) .nrk-meta { justify-content: flex-start; }
  .st-key-nrk_topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(4) { order: 5; }
  .st-key-nrk_topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(5) { order: 6; }
}
@media (max-width: 1100px) {
  .nrk-kpis { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
@media (max-width: 760px) {
  [data-testid="stMainBlockContainer"], .block-container { padding: 0 14px 24px 14px !important; }
  .st-key-nrk_topbar { margin: 0 -14px !important; padding: 8px 14px !important; }
  .st-key-nrk_topbar [data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; row-gap: 8px !important; }
  .st-key-nrk_topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { flex: 0 0 auto !important; min-width: 0 !important; }
  .st-key-nrk_topbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(3) { flex: 1 1 100% !important; }
  .nrk-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .nrk-kv { font-size: 24px; }
  .st-key-nrk_toolbar_sleepcity [data-testid="stHorizontalBlock"],
  .st-key-nrk_toolbar_wolbojang [data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; }
  .st-key-nrk_toolbar_sleepcity [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(2),
  .st-key-nrk_toolbar_wolbojang [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(2) { flex: 1 1 100% !important; }
  .st-key-nrk_toolbar_sleepcity [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(3),
  .st-key-nrk_toolbar_wolbojang [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(3) { flex: 1 1 100% !important; }
  .nrk-legend { margin-left: 0; margin-top: 6px; flex-wrap: wrap; row-gap: 4px; }
}
</style>
"""


# ---------------------------------------------------------------------------
# Streamlit 위젯 래퍼 (버전 호환)
# ---------------------------------------------------------------------------

def _container(key: str):
    if _CONTAINER_KEY:
        return st.container(key=key)
    return st.container()


def _columns(spec, gap: str = "small", vertical_alignment: str = "center"):
    kwargs = {"gap": gap}
    if "vertical_alignment" in _COLS_SIG:
        kwargs["vertical_alignment"] = vertical_alignment
    return st.columns(spec, **kwargs)


def _segmented(key: str, label: str, options: list, default, format_func):
    """둥근 pill 세그먼트 컨트롤. (Streamlit 1.40+ segmented_control, 구버전은 radio 대체)"""
    if _SEG_SIG:
        kwargs = dict(
            label=label,
            options=options,
            default=default,
            format_func=format_func,
            key=key,
            label_visibility="collapsed",
        )
        if "required" in _SEG_SIG:
            kwargs["required"] = True
        return st.segmented_control(**kwargs)
    idx = list(options).index(default) if default in list(options) else 0
    return st.radio(
        label, options, index=idx, format_func=format_func, horizontal=True,
        key=key, label_visibility="collapsed",
    )


def _button(label: str, key: str, icon: str | None = None, **kwargs):
    if icon and _BTN_ICON:
        return st.button(label, key=key, icon=icon, **kwargs)
    return st.button(label, key=key, **kwargs)


def _download_button(label: str, key: str, icon: str | None = None, **kwargs):
    if icon and _DL_ICON:
        return st.download_button(label, key=key, icon=icon, **kwargs)
    return st.download_button(label, key=key, **kwargs)


def _text_input(label: str, key: str, icon: str | None = None, **kwargs):
    if icon and _TI_ICON:
        return st.text_input(label, key=key, icon=icon, **kwargs)
    return st.text_input(label, key=key, **kwargs)


# ---------------------------------------------------------------------------
# 화면 조각
# ---------------------------------------------------------------------------

def render_keyword_detail(kw: dict, channels: list) -> None:
    ch_by_id = {c.get("id"): c for c in channels}
    sub = f"**{kw.get('keyword')}** · 확인 시각 `{kw.get('checked_at') or '-'}`"
    if isinstance(kw.get("total"), int):
        sub += f" · 통합검색 결과 {kw['total']}건"
    st.markdown(sub)

    hits = kw.get("hits") or []
    if not hits:
        st.caption("등록된 채널 중 노출된 곳이 없어요.")
        return

    for h in hits:
        ch = ch_by_id.get(h.get("channel_id"), {})
        label = h.get("label") or ch.get("label") or f"#{h.get('channel_id')}"
        kind = (h.get("kind") or channel_type(ch) or "blog").lower()
        kind_txt = "카페" if kind == "cafe" else "블로그"
        slug = h.get("slug") or ch.get("slug") or ""
        rank = hit_rank(h)
        title = _markdown_link_text(h.get("title") or "")
        url = (h.get("url") or "").strip()

        line = f"- **{rank}위** · {label} ({kind_txt} · {slug})"
        if title and url:
            line += f" · [{title}]({url})"
        elif title:
            line += f" · {title}"
        elif url:
            line += f" · [글 열기]({url})"
        else:
            line += " · _제목·링크는 다음 PC 체크 때 채워져요_"
        if isinstance(h.get("count"), int) and h["count"] > 1:
            line += f" · 매칭 글 {h['count']}개"
        st.markdown(line)


def render_detail_expander(rows: list, channels: list, prefix: str) -> None:
    with st.expander("🔎 키워드 상세 보기 (제목·링크·확인 시각)", expanded=False):
        detail_key = f"{prefix}_detail"
        stored = st.session_state.get(detail_key)
        if isinstance(stored, int) and not (0 <= stored < len(rows)):
            st.session_state.pop(detail_key, None)
        picked = st.selectbox(
            "키워드 선택",
            options=list(range(len(rows))),
            format_func=lambda i: f"{rows[i].get('keyword', '')} · {hits_summary(rows[i])}",
            key=detail_key,
        )
        render_keyword_detail(rows[picked], channels)


def render_tab_body(target_key: str, state: dict) -> None:
    meta = TARGETS[target_key]
    prefix = target_key
    data = state["data"]

    if state.get("error"):
        st.markdown(banner_html(esc(state["error"]), "warn"), unsafe_allow_html=True)
        return

    if data is None:
        st.markdown(
            banner_html(
                f"<code>data/{esc(meta['file'])}</code> 파일을 찾을 수 없어요. GitHub 저장소의 <code>data</code> 폴더 안에 "
                f"<code>{esc(meta['file'])}</code> 이 있는지 확인해 주세요. "
                "(파일을 올리기 전이면 아래 'JSON 직접 올려 보기'에서 직접 올려 볼 수도 있어요.)",
                "warn",
            ),
            unsafe_allow_html=True,
        )
        return

    if state.get("from_upload"):
        st.markdown(
            banner_html(
                f"업로드한 파일 <b>{esc(state.get('up_name') or '')}</b> 의 내용을 표시하고 있어요. "
                f"(GitHub의 <code>data/{esc(meta['file'])}</code> 대신)"
            ),
            unsafe_allow_html=True,
        )

    channels = data["channels"]
    keywords = data["keywords"]
    kpi = compute_kpi(keywords)

    # ---- KPI 카드 6개 ----
    st.markdown(kpi_html(kpi), unsafe_allow_html=True)

    # ---- 툴바: (슬립시티만) 필터 칩 + 검색 + 정렬 ----
    show_filters = target_key == "sleepcity"
    with _container(f"nrk_toolbar_{target_key}"):
        if show_filters:
            cols = _columns([5.0, 1.5, 1.1], gap="small", vertical_alignment="center")
        else:
            cols = _columns([1.0, 1.5, 1.1], gap="small", vertical_alignment="center")

        filter_key = "all"
        with cols[0]:
            if show_filters:
                counts = filter_counts(keywords)
                opts = [key for key, _ in FILTERS]
                picked_filter = _segmented(
                    f"{prefix}_filter", "노출 상태 필터", opts, "all",
                    lambda k: f"{FILTER_LABELS.get(k, k)} {counts.get(k, 0)}",
                )
                filter_key = picked_filter if picked_filter in FILTER_LABELS else "all"

        with cols[1]:
            query = _text_input(
                "키워드 검색", f"{prefix}_search", icon=":material/search:",
                placeholder=SEARCH_PLACEHOLDER, label_visibility="collapsed",
            )

        with cols[2]:
            sort_label = st.selectbox(
                "정렬", options=SORT_OPTIONS, key=f"{prefix}_sort", label_visibility="collapsed",
            )

    rows = filter_keywords(keywords, filter_key, query or "")
    rows = sort_keywords(rows, sort_label if sort_label in SORT_OPTIONS else SORT_OPTIONS[0])

    # ---- 교차 노출 매트릭스 (커스텀 HTML 배지 테이블) ----
    file_label = f"업로드: {state.get('up_name')}" if state.get("from_upload") else f"data/{meta['file']}"
    st.markdown(
        matrix_card_html(rows, len(keywords), channels, file_label),
        unsafe_allow_html=True,
    )

    # ---- 키워드 상세 (제목·링크·확인 시각) ----
    if rows:
        render_detail_expander(rows, channels, prefix)


def render_upload_expander(uploaded, upload_error) -> None:
    with st.expander("📤 JSON 직접 올려 보기 (보조)", expanded=False):
        up_file = st.file_uploader(
            "data/sleepcity.json 또는 wolbojang.json",
            type=["json"],
            key="json_upload",
        )
        if up_file is not None:
            st.selectbox(
                "어느 탭 데이터인가요?",
                options=["자동 판별", "슬립시티", "월보장"],
                key="up_target",
            )
        st.caption(
            "GitHub에 올리기 전에 PC에서 만든 파일을 바로 미리 볼 때만 쓰세요. "
            "기본은 GitHub의 `data/*.json` 을 보여 줍니다."
        )
        if upload_error:
            st.error(upload_error)
        elif uploaded:
            st.success(f"'{uploaded['name']}' → {TARGETS[uploaded['target']]['default_label']} 탭에 표시 중")


def render_topbar(active: str, state: dict, csv_bytes, stamp: str) -> None:
    data = state["data"]
    if data is not None:
        name = data.get("name") or TARGETS[active]["default_label"]
        n_channels = len(data["channels"])
        kpi = compute_kpi(data["keywords"])
        updated = data.get("updated_at") or kpi["last_checked"] or ""
    else:
        name = TARGETS[active]["default_label"]
        n_channels = None
        updated = ""

    with _container("nrk_topbar"):
        cols = _columns([3.0, 1.6, 4.4, 1.15, 1.45], gap="small", vertical_alignment="center")
        with cols[0]:
            st.markdown(brand_html(name, n_channels), unsafe_allow_html=True)
        with cols[1]:
            _segmented(
                "main_tab", "순위표 탭", TAB_OPTIONS, active,
                lambda k: TAB_LABELS.get(k, k),
            )
        with cols[2]:
            st.markdown(meta_html(updated), unsafe_allow_html=True)
        with cols[3]:
            if _button("새로고침", f"{active}_refresh", icon=":material/refresh:"):
                st.cache_data.clear()
                st.rerun()
        with cols[4]:
            if csv_bytes is not None:
                _download_button(
                    "CSV 다운로드", f"{active}_csv", icon=":material/download:",
                    data=csv_bytes,
                    file_name=f"{active}_rank_{stamp}.csv",
                    mime="text/csv",
                )
            else:
                st.markdown('<div class="nrk-btn-off">CSV 다운로드</div>', unsafe_allow_html=True)


def main() -> None:
    st.set_page_config(
        page_title="네이버 통합검색 순위표", page_icon="📊", layout="wide",
        initial_sidebar_state="collapsed",
    )
    st.markdown(APP_CSS, unsafe_allow_html=True)

    uploaded, upload_error = resolve_uploaded()
    active = resolve_active_tab()
    states = {key: load_state(key, uploaded) for key in TAB_OPTIONS}
    act = states[active]

    # 헤더 CSV 버튼도 지금 화면에 보이는 행 기준으로 내려받도록, 위젯 상태를 먼저 읽어 계산
    csv_bytes = None
    if act["data"] is not None:
        keywords = act["data"]["keywords"]
        channels = act["data"]["channels"]
        rows_for_csv = sort_keywords(
            filter_keywords(keywords, _state_filter_key(active), _state_query(active)),
            _state_sort(active),
        )
        csv_bytes = build_csv(rows_for_csv, channels)

    stamp = datetime.now(KST).strftime("%Y%m%d_%H%M")
    render_topbar(active, act, csv_bytes, stamp)

    render_tab_body(active, act)
    render_upload_expander(uploaded, upload_error)
    st.markdown(FOOTNOTE_HTML, unsafe_allow_html=True)


if __name__ == "__main__":
    main()
