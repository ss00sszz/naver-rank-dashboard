#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
네이버 통합검색 순위표 (Streamlit Community Cloud / 로컬 미리보기 공용)

- data/sleepcity.json (슬립시티), data/wolbojang.json (월보장)을 읽어
  가로=채널, 세로=키워드 교차 노출 매트릭스로 보여 줍니다.
- PC 체크기(checker.py)가 갱신한 JSON을 GitHub에 올리면
  Streamlit Cloud에서 언제 어디서든 같은 순위표를 볼 수 있어요.
- 파일 수정 시각이 바뀌면 캐시가 자동으로 새로 읽고, 30초마다 갱신됩니다.
- GitHub에 아직 안 올린 JSON도 사이드바에서 직접 올려 미리 볼 수 있어요.
"""

from __future__ import annotations

import csv
import io
import json
import inspect
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
KST = timezone(timedelta(hours=9))

MISS_TEXT = "미노출"

TARGETS = {
    "sleepcity": {"file": "sleepcity.json", "default_label": "슬립시티"},
    "wolbojang": {"file": "wolbojang.json", "default_label": "월보장"},
}

# (필터 키, 화면 표시 이름) — 슬립시티 탭에만 사용
FILTERS = [
    ("all", "전체"),
    ("one", "1개만 노출"),
    ("none", "전체 미노출"),
    ("low8", "8위 이하"),
]
FILTER_LABELS = dict(FILTERS)

SORT_OPTIONS = ["기본 순서 (최근 추가 먼저)", "키워드 가나다순"]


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


def build_matrix(keywords: list, channels: list) -> pd.DataFrame:
    """가로=채널, 세로=키워드. 값은 순위(숫자), 미노출은 NaN."""
    ch_ids, col_labels = _channel_columns(channels)
    rows = []
    index = []
    for kw in keywords:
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
        rows.append([float(rank_map[cid]) if cid in rank_map else float("nan") for cid in ch_ids])
        index.append(kw.get("keyword") or "")
    df = pd.DataFrame(
        rows,
        index=pd.Index(index, name="키워드"),
        columns=col_labels,
        dtype="float64",
    )
    return df


def format_rank_cell(value) -> str:
    if pd.isna(value):
        return MISS_TEXT
    return f"{int(value)}위"


def _cell_css(value) -> str:
    if pd.isna(value):
        return "background-color:#FFFFFF; color:#B6BCC7;"
    r = int(value)
    if r == 1:
        return "background-color:#86EFAC; color:#064E3B; font-weight:700;"
    if r <= 3:
        return "background-color:#D1FAE5; color:#065F46; font-weight:600;"
    if r <= 7:
        return "background-color:#FFFFFF; color:#1F2937; font-weight:500;"
    return "background-color:#FDE2E1; color:#B42318; font-weight:600;"


def style_matrix(df: pd.DataFrame):
    """1위 진한 초록 · 2~3위 초록 · 4~7위 기본 · 8위 이하 연빨강 · 미노출 연회색."""
    styler = df.style.format(format_rank_cell)
    if hasattr(styler, "map"):
        styler = styler.map(_cell_css)
    else:  # 오래된 pandas 호환
        styler = styler.applymap(_cell_css)
    return styler


def build_csv(keywords: list, channels: list) -> bytes:
    """표시 중인 키워드의 교차 매트릭스를 엑셀에서도 안 깨지는 CSV(UTF-8 BOM)로."""
    ch_ids, col_labels = _channel_columns(channels)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["키워드", "확인시각"] + col_labels + ["노출 채널 수"])
    for kw in keywords:
        rank_map = {}
        for h in kw.get("hits") or []:
            cid = h.get("channel_id")
            r = hit_rank(h)
            if isinstance(r, int) and (cid not in rank_map or r < rank_map[cid]):
                rank_map[cid] = r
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


def format_mtime(mtime: float) -> str:
    if not mtime:
        return "-"
    return datetime.fromtimestamp(mtime, KST).strftime("%Y-%m-%d %H:%M:%S") + " (KST)"


def short_updated(updated_at: str) -> str:
    updated_at = updated_at or ""
    return updated_at[5:] if len(updated_at) >= 16 else (updated_at or "-")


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


# ---------------------------------------------------------------------------
# 화면
# ---------------------------------------------------------------------------

def _dataframe(obj, **kwargs):
    """Streamlit 버전에 따라 width='stretch'(신버전) / use_container_width(구버전) 사용."""
    try:
        params = inspect.signature(st.dataframe).parameters
    except Exception:
        params = {}
    if "width" in params:
        return st.dataframe(obj, width="stretch", **kwargs)
    return st.dataframe(obj, use_container_width=True, **kwargs)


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
        if h.get("in_recent30") is True:
            line += " · 최근 30글"
        if isinstance(h.get("count"), int) and h["count"] > 1:
            line += f" · 매칭 글 {h['count']}개"
        st.markdown(line)


def render_tab(target_key: str, uploaded: dict | None, show_filters: bool) -> None:
    meta = TARGETS[target_key]
    prefix = target_key

    try:
        data, mtime, from_upload, up_name = load_target_data(target_key, uploaded)
    except Exception as exc:
        st.error(f"`data/{meta['file']}` 를 읽지 못했어요: {exc}")
        return

    if data is None:
        st.warning(
            f"`data/{meta['file']}` 파일을 찾을 수 없어요. GitHub 저장소의 `data` 폴더 안에 "
            f"`{meta['file']}` 이 있는지 확인해 주세요. (파일을 올리기 전이면 사이드바에서 직접 올려 볼 수도 있어요.)"
        )
        return

    name = data.get("name") or meta["default_label"]
    channels = data["channels"]
    keywords = data["keywords"]

    head_l, head_r = st.columns([4, 1.2])
    with head_l:
        st.subheader(f"{name} 순위표")
    with head_r:
        if st.button("🔄 새로고침", key=f"{prefix}_refresh"):
            st.cache_data.clear()
            st.rerun()

    if from_upload:
        st.info(f"업로드한 파일 **{up_name}** 의 내용을 표시하고 있어요. (GitHub의 `data/{meta['file']}` 대신)")
    else:
        st.caption(f"파일: `data/{meta['file']}` · 파일 수정 시각: {format_mtime(mtime)} · 채널 {len(channels)}곳")

    # ---- KPI 요약 ----
    kpi = compute_kpi(keywords)
    updated_at = data.get("updated_at") or kpi["last_checked"] or "-"
    row1 = st.columns(4)
    row1[0].metric("전체 키워드", f"{kpi['total']}개")
    row1[1].metric("노출", f"{kpi['exposed']}개")
    row1[2].metric("전체 미노출", f"{kpi['miss']}개")
    row1[3].metric("1위", f"{kpi['top1']}개")
    row2 = st.columns(3)
    row2[0].metric("1개만 노출", f"{kpi['one']}개")
    row2[1].metric("8위 이하", f"{kpi['low8']}개")
    row2[2].metric("마지막 업데이트", short_updated(updated_at), help=f"{updated_at} (KST)")

    # ---- 필터 (슬립시티 탭 전용) ----
    filter_key = "all"
    if show_filters:
        counts = filter_counts(keywords)
        options = [f"{label} ({counts[key]})" for key, label in FILTERS]
        choice = st.radio(
            "노출 상태 필터",
            options=options,
            horizontal=True,
            key=f"{prefix}_filter",
            label_visibility="collapsed",
        )
        filter_key = FILTERS[options.index(choice)][0]

    # ---- 검색 + 정렬 ----
    c1, c2 = st.columns([3, 1.4])
    with c1:
        query = st.text_input(
            "키워드 검색",
            placeholder="예: 침대, 하수구, 가구단지",
            key=f"{prefix}_search",
            label_visibility="collapsed",
        )
    with c2:
        sort_label = st.selectbox(
            "정렬",
            options=SORT_OPTIONS,
            key=f"{prefix}_sort",
            label_visibility="collapsed",
        )

    rows = filter_keywords(keywords, filter_key, query)
    rows = sort_keywords(rows, sort_label)

    count_note = f"표시 **{len(rows)}개** / 전체 {len(keywords)}개"
    if show_filters and filter_key != "all":
        count_note += f" · 필터: {FILTER_LABELS[filter_key]}"
    if (query or "").strip():
        count_note += f" · 검색어: `{query.strip()}`"
    st.caption(count_note)

    if not rows:
        st.info("조건에 맞는 키워드가 없어요. 검색어나 필터를 바꿔 보세요.")
        return

    # ---- 교차 노출 매트릭스 ----
    st.markdown("##### 교차 노출 매트릭스 (가로 = 채널, 세로 = 키워드)")
    st.caption("🟩 1위 · 🟢 1~3위 · ⬜ 4~7위 · 🟥 8위 이하 · ⚪ 미노출")
    matrix = build_matrix(rows, channels)
    height = min(35 * (len(matrix) + 1) + 6, 780)
    _dataframe(style_matrix(matrix), height=height)

    # ---- CSV 다운로드 ----
    csv_bytes = build_csv(rows, channels)
    stamp = datetime.now(KST).strftime("%Y%m%d_%H%M")
    st.download_button(
        "⬇️ CSV 다운로드 (표시 중인 키워드)",
        data=csv_bytes,
        file_name=f"{prefix}_rank_{stamp}.csv",
        mime="text/csv",
        key=f"{prefix}_csv",
    )

    # ---- 키워드 상세 (제목·링크·확인 시각) ----
    with st.expander("🔎 키워드 상세 보기 (제목·링크·확인 시각)", expanded=False):
        picked = st.selectbox(
            "키워드 선택",
            options=list(range(len(rows))),
            format_func=lambda i: f"{rows[i].get('keyword', '')} · {hits_summary(rows[i])}",
            key=f"{prefix}_detail",
        )
        render_keyword_detail(rows[picked], channels)


def main() -> None:
    st.set_page_config(page_title="네이버 통합검색 순위표", page_icon="📊", layout="wide")

    st.title("📊 네이버 통합검색 순위표")
    st.caption(
        "PC 체크기(`checker.py`)가 갱신한 `data/*.json` 을 읽어 보여 줍니다. · 30초 캐시 · "
        "GitHub에 새 파일이 올라오면 30초~1분 안에 자동 반영돼요."
    )

    with st.sidebar:
        st.subheader("🔄 데이터")
        if st.button("지금 새로고침", key="sidebar_refresh"):
            st.cache_data.clear()
            st.rerun()
        st.caption("파일 수정 시각이 바뀌면 캐시를 건너뛰고 새로 읽어요. (캐시 30초)")

        st.divider()
        st.subheader("📤 JSON 직접 올려 보기 (보조)")
        up_file = st.file_uploader(
            "data/sleepcity.json 또는 wolbojang.json",
            type=["json"],
            key="json_upload",
        )
        up_choice = "자동 판별"
        if up_file is not None:
            up_choice = st.selectbox(
                "어느 탭 데이터인가요?",
                options=["자동 판별", "슬립시티", "월보장"],
                key="up_target",
            )
        st.caption("GitHub에 올리기 전에 PC에서 만든 파일을 바로 미리 볼 때만 쓰세요. 기본은 GitHub의 `data/*.json` 을 보여 줍니다.")

    uploaded = None
    if up_file is not None:
        try:
            raw = read_uploaded_json(up_file)
            parse_dataset(raw)  # 검증
        except Exception as exc:
            st.sidebar.error(f"JSON 을 읽지 못했어요: {exc}")
        else:
            target_key = detect_upload_target(up_file.name, up_choice)
            if target_key is None:
                st.sidebar.error("파일 이름으로 탭을 알 수 없어요. 위에서 '슬립시티' 또는 '월보장'을 골라 주세요.")
            else:
                uploaded = {"target": target_key, "raw": raw, "name": up_file.name}
                st.sidebar.success(f"'{up_file.name}' → {TARGETS[target_key]['default_label']} 탭에 표시 중")

    tab_sleep, tab_wolbo = st.tabs(["슬립시티", "월보장"])
    with tab_sleep:
        render_tab("sleepcity", uploaded, show_filters=True)
    with tab_wolbo:
        render_tab("wolbojang", uploaded, show_filters=False)

    st.divider()
    st.caption(
        "· PC에서 순위 새로 받기: `run_check.bat` 실행 → 바뀐 `data/*.json` 을 GitHub에 올리기 "
        "· 자세한 절차는 `README.md` · Streamlit 미리보기: `run_dashboard_local.bat`"
    )


if __name__ == "__main__":
    main()
