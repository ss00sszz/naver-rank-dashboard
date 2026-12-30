#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
네이버 통합검색 순위체크 - PC 로컬 체크기 (소라님 PC IP 전용)

- data/sleepcity.json, data/wolbojang.json 을 읽어 키워드별 모바일 통합검색 순위를
  순차 1개씩, 2.5초 간격으로 확인하고 결과를 JSON에 저장합니다.
- 연속 3회 실패하면 즉시 자동 중단하고, 그때까지 성공한 부분은 이미 저장돼 있습니다.
- --push 옵션(또는 config.json 의 auto_git_push: true)이면 data/*.json 만
  git add / git commit / git push 합니다. (강제 푸시는 절대 하지 않습니다.)

사용 예:
  python checker.py --target all
  python checker.py --target sleepcity --interval 2.5
  python checker.py --target wolbojang --no-sync
  python checker.py --target all --push
  python checker.py --dry-run

종료 코드:
  0 = 정상 완료
  1 = 설정/데이터 파일 오류
  2 = 연속 실패로 자동 중단 (성공한 부분은 저장됨)
  3 = 체크는 끝났지만 GitHub 자동 푸시 실패/생략
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    import requests
except ImportError:  # pragma: no cover
    print("[오류] requests 패키지가 없어요. run_check.bat 을 먼저 실행하면 자동으로 설치됩니다.")
    print("       직접 설치하려면:  python -m pip install -r requirements.txt")
    sys.exit(1)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
LOG_DIR = BASE_DIR / "logs"
KST = timezone(timedelta(hours=9))

MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
)

TARGET_FILES = {
    "sleepcity": ("슬립시티", "sleepcity.json"),
    "wolbojang": ("월보장", "wolbojang.json"),
}

DEFAULT_CONFIG = {
    "target": "all",
    "interval": 2.5,
    "max_consecutive_failures": 3,
    "sync_channels": True,
    "sync_interval": 1.0,
    "max_integrated_items": 40,
    "max_recent_posts": 30,
    "auto_git_push": False,
}

REQUEST_TIMEOUT_SEC = 8


# ---------------------------------------------------------------------------
# 공통 유틸
# ---------------------------------------------------------------------------

def now_kst() -> str:
    return datetime.now(KST).strftime("%Y-%m-%d %H:%M")


def hit_rank(hit: dict):
    return hit.get("rank", hit.get("best_rank"))


def describe_error(exc: Exception) -> str:
    if isinstance(exc, requests.Timeout):
        return "응답 시간 초과"
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        code = exc.response.status_code
        extra = " · 네이버 일시 차단 가능" if code in (403, 429, 502, 503) else ""
        return f"HTTP {code}{extra}"
    if isinstance(exc, requests.ConnectionError):
        return "네트워크 연결 실패 · 인터넷 연결을 확인해 주세요"
    if isinstance(exc, requests.RequestException):
        return f"요청 오류 ({exc.__class__.__name__})"
    return f"{exc.__class__.__name__}: {exc}"


class Tee:
    """콘솔 출력을 로그 파일에도 그대로 씁니다 (--log)."""

    def __init__(self, stream, file_obj):
        self.stream = stream
        self.file_obj = file_obj

    def write(self, text):
        self.stream.write(text)
        try:
            self.file_obj.write(text)
        except Exception:
            pass
        return len(text)

    def flush(self):
        self.stream.flush()
        try:
            self.file_obj.flush()
        except Exception:
            pass


def load_config(path: Path) -> dict:
    cfg = dict(DEFAULT_CONFIG)
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for key in cfg:
                    if key in raw:
                        cfg[key] = raw[key]
        except Exception as exc:
            print(f"[경고] config.json 을 읽지 못해서 기본 설정을 사용해요 ({exc})")
    return cfg


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data: dict) -> None:
    """중간에 꺼져도 파일이 깨지지 않도록 임시 파일에 쓴 뒤 바꿔치기."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# 데이터 점검 / 통계 (네트워크 없음)
# ---------------------------------------------------------------------------

def validate_data(data, target_key: str) -> list:
    errors = []
    if not isinstance(data, dict):
        return ["JSON 맨 위가 {...} 객체가 아니에요."]
    if not data.get("name"):
        errors.append("name 값이 없어요.")
    channels = data.get("channels")
    keywords = data.get("keywords")
    if not isinstance(channels, list) or not channels:
        errors.append("channels 가 비어 있거나 배열이 아니에요.")
        channels = channels if isinstance(channels, list) else []
    if not isinstance(keywords, list) or not keywords:
        errors.append("keywords 가 비어 있거나 배열이 아니에요.")
        keywords = keywords if isinstance(keywords, list) else []

    ch_ids = set()
    ch_sigs = set()
    for ch in channels:
        if not isinstance(ch, dict):
            errors.append("channels 안에 객체가 아닌 항목이 있어요.")
            continue
        label = ch.get("label") or ch.get("slug") or "?"
        if "id" not in ch:
            errors.append(f"채널 '{label}' 에 id 가 없어요.")
        cid = ch.get("id")
        if cid in ch_ids:
            errors.append(f"채널 id 중복: {cid}")
        ch_ids.add(cid)
        ctype = (ch.get("type") or ch.get("kind") or "").lower()
        slug = (ch.get("slug") or "").lower()
        if ctype not in ("blog", "cafe"):
            errors.append(f"채널 '{label}' 의 type 이 blog/cafe 가 아니에요: {ctype!r}")
        if not slug:
            errors.append(f"채널 '{label}' 에 slug 가 없어요.")
        sig = (ctype, slug)
        if sig in ch_sigs:
            errors.append(f"같은 채널이 두 번 있어요: {ctype}/{slug}")
        ch_sigs.add(sig)

    words = set()
    for kw in keywords:
        if not isinstance(kw, dict):
            errors.append("keywords 안에 객체가 아닌 항목이 있어요.")
            continue
        word = kw.get("keyword")
        if not word:
            errors.append(f"keyword 가 비어 있어요 (id={kw.get('id')})")
        elif word in words:
            errors.append(f"키워드 중복: {word}")
        words.add(word)
        hits = kw.get("hits")
        if not isinstance(hits, list):
            errors.append(f"'{word}' 의 hits 가 배열이 아니에요.")
            continue
        for h in hits:
            if not isinstance(h, dict):
                errors.append(f"'{word}' 의 hits 안에 객체가 아닌 항목이 있어요.")
                continue
            if h.get("channel_id") not in ch_ids:
                errors.append(f"'{word}' 의 hit channel_id={h.get('channel_id')} 가 채널 목록에 없어요.")
            if not isinstance(hit_rank(h), int):
                errors.append(f"'{word}' 의 hit rank 가 정수가 아니에요: {hit_rank(h)!r}")
    return errors


def compute_stats(data: dict) -> dict:
    keywords = [k for k in data.get("keywords", []) if isinstance(k, dict)]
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
        "updated_at": data.get("updated_at") or last_checked,
    }


# ---------------------------------------------------------------------------
# 네이버 요청 (미니앱 app.py 의 검증된 파싱 로직 그대로 사용)
# ---------------------------------------------------------------------------

def clean_text(raw_html: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", raw_html or "")
    txt = html.unescape(txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def fetch_recent_blog_posts(slug: str, limit: int = 30) -> list:
    """네이버 블로그 RSS에서 최근 글 최대 30개 수집."""
    url = f"https://rss.blog.naver.com/{slug}.xml"
    headers = {"User-Agent": MOBILE_UA}
    resp = requests.get(url, headers=headers, timeout=REQUEST_TIMEOUT_SEC)
    resp.raise_for_status()
    text = resp.text

    items = []
    for m in re.finditer(r"<item>(.*?)</item>", text, re.S | re.I):
        block = m.group(1)
        m_title = re.search(r"<title>(?:<!\[CDATA\[(.*?)\]\]>|(.*?))</title>", block, re.S | re.I)
        m_link = re.search(r"<link>(?:<!\[CDATA\[(.*?)\]\]>|(.*?))</link>", block, re.S | re.I)
        m_date = re.search(r"<pubDate>(.*?)</pubDate>", block, re.S | re.I)
        title = clean_text((m_title.group(1) or m_title.group(2)) if m_title else "")
        link = ((m_link.group(1) or m_link.group(2)) if m_link else "").strip()
        pub_date = m_date.group(1).strip() if m_date else ""
        m_pid = re.search(r"/(\d{6,})", link)
        if not m_pid:
            continue
        pid = m_pid.group(1)
        canon = f"https://m.blog.naver.com/{slug}/{pid}"
        items.append({"post_id": pid, "title": title[:100], "url": canon, "pub_date": pub_date[:25]})
        if len(items) >= limit:
            break
    return items


def fetch_recent_cafe_posts(slug: str, limit: int = 30) -> list:
    """네이버 모바일 카페 페이지에서 최근 글 최대 30개 수집 (공개 카페 기준)."""
    headers = {
        "User-Agent": MOBILE_UA,
        "Accept-Language": "ko-KR,ko;q=0.9",
        "Referer": "https://m.naver.com/",
    }
    url = f"https://m.cafe.naver.com/{slug}"
    resp = requests.get(url, headers=headers, timeout=REQUEST_TIMEOUT_SEC)
    resp.raise_for_status()
    page = resp.text

    seen = {}
    order = []
    pat = re.compile(
        rf'<a[^>]+href="(?:https://(?:m\.)?cafe\.naver\.com)?/{re.escape(slug)}/(\d+)[^"]*"[^>]*>(.*?)</a>',
        re.S | re.I,
    )
    for m in pat.finditer(page):
        pid = m.group(1)
        txt = clean_text(m.group(2))
        if pid not in seen:
            seen[pid] = {
                "post_id": pid,
                "url": f"https://cafe.naver.com/{slug}/{pid}",
                "texts": [],
            }
            order.append(pid)
        if txt and len(txt) >= 3 and not txt.isdigit():
            seen[pid]["texts"].append(txt)

    meta_pat = re.compile(
        r"^(?:\d+:\d+|\d+\s*(?:초|분|시간|일|주|개월|달|년)\s*전|\d{4}\.\d{2}\.\d{2}\.?|어제|방금)$"
    )
    items = []
    for pid in order[:limit]:
        d = seen[pid]
        cands = [t for t in d["texts"] if len(t) >= 3 and not meta_pat.match(t.strip())]
        title = cands[0] if cands else (d["texts"][0] if d["texts"] else f"{slug}/{pid}")
        items.append({"post_id": pid, "title": title[:100], "url": d["url"], "pub_date": ""})
    return items


def fetch_integrated_results(keyword: str, max_items: int = 40) -> list:
    """모바일 통합검색 결과에서 블로그·카페 글을 순서대로 추출.

    - 묶음 카드(urB_coR.*) 안에서 같은 cr_rank_legacy 를 가진 하위 글 링크는
      한 카드로 묶어 1개 순위로 셉니다. (스틸 블로그 3위가 14위로 나오던 버그 수정분)
    - 제목 자리의 '4주 전', '5일 전', '1:23' 같은 메타 텍스트는 제외합니다.
    """
    q = urllib.parse.quote(keyword)
    url = f"https://m.search.naver.com/search.naver?query={q}"
    headers = {
        "User-Agent": MOBILE_UA,
        "Accept-Language": "ko-KR,ko;q=0.9",
        "Referer": "https://m.naver.com/",
    }
    resp = requests.get(url, headers=headers, timeout=REQUEST_TIMEOUT_SEC)
    resp.raise_for_status()
    page = resp.text

    pat = re.compile(
        r'<a([^>]+href="(https://(?:m\.)?(blog|cafe)\.naver\.com/([a-zA-Z0-9_-]+)/(\d+)[^"]*)"[^>]*)>(.*?)</a>',
        re.S | re.I,
    )

    seen = {}
    bundle_seen = set()
    order = []
    for m in pat.finditer(page):
        attrs = m.group(1)
        kind = m.group(3).lower()
        slug = m.group(4)
        pid = m.group(5)
        inner = m.group(6)
        slug_low = slug.lower()
        key = f"{kind}:{slug_low}/{pid}"

        area_m = re.search(r'data-nlog-area="([^"]+)"', attrs)
        cr_m = re.search(r"cr_rank_legacy&quot;:&quot;(\d+)&quot;", attrs)
        area = area_m.group(1) if area_m else ""
        cr = cr_m.group(1) if cr_m else ""
        is_bundle_sublink = area.startswith("urB_coR.") and cr != ""
        bundle_key = (area.split(".")[0], cr, kind, slug_low) if is_bundle_sublink else None

        txt = clean_text(inner)
        if key not in seen:
            if bundle_key and bundle_key in bundle_seen:
                continue
            if bundle_key:
                bundle_seen.add(bundle_key)
            canon = (
                f"https://m.blog.naver.com/{slug}/{pid}"
                if kind == "blog"
                else f"https://cafe.naver.com/{slug}/{pid}"
            )
            seen[key] = {
                "type": kind,
                "slug": slug,
                "slug_low": slug_low,
                "post_id": pid,
                "url": canon,
                "texts": [],
            }
            order.append(key)
        if txt and len(txt) >= 2 and not txt.isdigit():
            seen[key]["texts"].append(txt)

    meta_pat = re.compile(
        r"^(?:\d+:\d+|\d+\s*(?:초|분|시간|일|주|개월|달|년)\s*전|\d{4}\.\d{2}\.\d{2}\.?|어제|방금)$"
    )
    results = []
    for idx, key in enumerate(order[:max_items], 1):
        d = seen[key]
        candidates = [t for t in d["texts"] if len(t) >= 3 and not meta_pat.match(t.strip())]
        title = candidates[0] if candidates else (d["texts"][0] if d["texts"] else f"{d['slug']}/{d['post_id']}")
        results.append(
            {
                "rank": idx,
                "type": d["type"],
                "slug": d["slug"],
                "slug_low": d["slug_low"],
                "post_id": d["post_id"],
                "title": title[:90],
                "url": d["url"],
            }
        )
    return results


# ---------------------------------------------------------------------------
# 채널 최근 글 / 매칭
# ---------------------------------------------------------------------------

def channel_type(ch: dict) -> str:
    return (ch.get("type") or ch.get("kind") or "blog").lower()


def sync_recent_posts(data: dict, interval: float, max_recent: int) -> tuple:
    """채널별 최근 글 최대 30개를 모아 recent_map 을 돌려줍니다.

    recent_map[channel_id] = {post_id, ...} (실패하면 None).
    실패해도 키워드 체크는 계속 진행합니다 (in_recent30 표시만 비워짐).
    """
    recent_map = {}
    ok = 0
    fail = 0
    channels = data.get("channels", [])
    for i, ch in enumerate(channels):
        if i > 0 and interval > 0:
            time.sleep(interval)
        ctype = channel_type(ch)
        slug = ch.get("slug") or ""
        label = ch.get("label") or slug
        cid = ch.get("id")
        try:
            if ctype == "blog":
                posts = fetch_recent_blog_posts(slug, max_recent)
            else:
                posts = fetch_recent_cafe_posts(slug, max_recent)
        except Exception as exc:
            fail += 1
            recent_map[cid] = None
            print(f"  [채널 최근글] {label} ({ctype}/{slug}) 실패: {describe_error(exc)}")
            continue
        ok += 1
        recent_map[cid] = {p["post_id"] for p in posts}
        ch["recent_count"] = len(posts)
        print(f"  [채널 최근글] {label} ({ctype}/{slug}) -> {len(posts)}개")
    return recent_map, ok, fail


def match_channels(data: dict, results: list, recent_map: dict) -> list:
    """등록된 채널 목록과 통합검색 결과를 교차 매칭해 hits 배열을 만듭니다."""
    hits = []
    for ch in data.get("channels", []):
        cid = ch.get("id")
        ctype = channel_type(ch)
        cslug = (ch.get("slug") or "").lower()
        label = ch.get("label") or ch.get("slug") or f"#{cid}"
        recent_pids = recent_map.get(cid) or set()
        found = []
        for r in results:
            if r["type"] == ctype and r["slug_low"] == cslug:
                found.append(
                    {
                        "rank": r["rank"],
                        "post_id": r["post_id"],
                        "title": r["title"],
                        "url": r["url"],
                        "in_recent30": (r["post_id"] in recent_pids) if recent_pids else None,
                    }
                )
        if not found:
            continue
        found.sort(key=lambda x: x["rank"])
        best = found[0]
        hits.append(
            {
                "channel_id": cid,
                "label": label,
                "kind": ctype,
                "slug": ch.get("slug") or "",
                "rank": best["rank"],
                "title": best["title"],
                "url": best["url"],
                "post_id": best["post_id"],
                "in_recent30": best["in_recent30"],
                "count": len(found),
                "posts": found[:5],
            }
        )
    hits.sort(key=lambda h: h["rank"])
    return hits


# ---------------------------------------------------------------------------
# 체크 실행
# ---------------------------------------------------------------------------

def run_target(target_key: str, args, cfg: dict) -> dict:
    name, filename = TARGET_FILES[target_key]
    path = DATA_DIR / filename
    summary = {
        "key": target_key,
        "name": name,
        "file": filename,
        "total": 0,
        "processed": 0,
        "succeeded": 0,
        "failed": 0,
        "aborted": False,
        "error": "",
        "last_error": "",
    }

    print(f"\n=== {name} ({filename}) ===")
    if not path.exists():
        summary["error"] = f"파일이 없어요: {path}"
        print(f"[오류] data/{filename} 파일을 찾을 수 없어요. data 폴더에 파일이 있는지 확인해 주세요.")
        return summary

    try:
        data = load_json(path)
    except Exception as exc:
        summary["error"] = f"JSON 읽기 실패: {exc}"
        print(f"[오류] data/{filename} 을 읽지 못했어요: {exc}")
        return summary

    errors = validate_data(data, target_key)
    if errors:
        summary["error"] = f"데이터 구조 오류 {len(errors)}건"
        print(f"[오류] data/{filename} 구조에 문제가 있어요:")
        for e in errors[:15]:
            print(f"  - {e}")
        if len(errors) > 15:
            print(f"  ... 외 {len(errors) - 15}건")
        return summary

    channels = data["channels"]
    keywords = data["keywords"]

    # 1) 채널 최근 글 수집 (--no-sync 면 건너뜀)
    recent_map = {}
    if not args.no_sync and cfg.get("sync_channels", True):
        print(f"[준비] 채널 {len(channels)}곳 최근 글 확인 (간격 {cfg['sync_interval']}초)...")
        recent_map, ok_cnt, fail_cnt = sync_recent_posts(
            data, float(cfg.get("sync_interval", 1.0)), int(cfg.get("max_recent_posts", 30))
        )
        print(f"[준비] 최근 글 수집 완료: 성공 {ok_cnt}곳 / 실패 {fail_cnt}곳")
    else:
        print("[준비] 채널 최근 글 수집 건너뜀 (--no-sync)")

    # 2) 키워드 순차 체크
    todo = keywords[: args.limit] if args.limit else keywords
    total = len(todo)
    summary["total"] = total
    interval = max(0.0, float(cfg.get("interval", 2.5)))
    max_fail = max(1, int(cfg.get("max_consecutive_failures", 3)))
    max_items = int(cfg.get("max_integrated_items", 40))

    print(f"[시작] 키워드 {total}개 · 간격 {interval}초 · 연속 {max_fail}회 실패 시 자동 중단")
    consecutive = 0
    last_ok_at = ""
    started = time.monotonic()

    for i, kw in enumerate(todo, 1):
        if i > 1 and interval > 0:
            time.sleep(interval)
        word = kw.get("keyword", "")
        try:
            results = fetch_integrated_results(word, max_items=max_items)
        except Exception as exc:
            summary["failed"] += 1
            summary["processed"] += 1
            consecutive += 1
            msg = describe_error(exc)
            summary["last_error"] = msg
            print(f"[{i}/{total}] {word} -> 실패 (연속 {consecutive}/{max_fail}) : {msg}")
            if consecutive >= max_fail:
                summary["aborted"] = True
                print()
                print(f"[자동 중단] 연속 {max_fail}회 실패해서 멈췄어요. 마지막 오류: {msg}")
                print("  네이버가 잠시 차단(403/502)했을 수 있어요. 30분~1시간 뒤에 다시 실행해 주세요.")
                print(f"  지금까지 성공한 {summary['succeeded']}개는 이미 저장돼 있어요.")
                break
            continue

        consecutive = 0
        hits = match_channels(data, results, recent_map)
        checked_at = now_kst()
        kw["checked_at"] = checked_at
        kw["total"] = len(results)
        kw["hits"] = hits

        data["updated_at"] = checked_at
        save_json(path, data)  # 성공할 때마다 즉시 저장 (중간에 꺼져도 보존)

        summary["processed"] += 1
        summary["succeeded"] += 1
        last_ok_at = checked_at

        if hits:
            ranks = ", ".join(f"{hit_rank(h)}위" for h in hits)
            print(f"[{i}/{total}] {word} -> 노출 {len(hits)}개 ({ranks})")
        else:
            print(f"[{i}/{total}] {word} -> 미노출 (검색결과 {len(results)}건)")

    if last_ok_at:
        data["updated_at"] = last_ok_at
    # 채널 recent_count 변동분도 저장
    try:
        save_json(path, data)
    except Exception as exc:
        print(f"[경고] data/{filename} 저장 중 문제: {exc}")

    elapsed = time.monotonic() - started
    print(
        f"[{name}] 결과: 성공 {summary['succeeded']} / 실패 {summary['failed']} / "
        f"처리 {summary['processed']}/{total} · {elapsed:.1f}초"
        + (" · 연속 실패로 중단됨" if summary["aborted"] else "")
    )
    return summary


# ---------------------------------------------------------------------------
# GitHub 자동 푸시 (강제 푸시 금지)
# ---------------------------------------------------------------------------

def _run_git(args: list) -> subprocess.CompletedProcess:
    print("  $ git " + " ".join(args))
    return subprocess.run(
        ["git"] + args,
        cwd=str(BASE_DIR),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _print_git_output(proc: subprocess.CompletedProcess) -> None:
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    if out:
        for line in out.splitlines()[-8:]:
            print("    " + line)
    if err:
        for line in err.splitlines()[-8:]:
            print("    " + line)


def git_push(run_time: str) -> str:
    """data/*.json 만 add/commit/push. 반환: 'ok' | 'nothing' | 'not_repo' | 'failed'."""
    print("\n[Git] data/*.json 을 GitHub에 올려 봅니다 (강제 푸시는 하지 않아요).")

    if shutil.which("git") is None:
        print("  [안내] git 명령을 찾을 수 없어요. Git for Windows를 설치해 주세요: https://git-scm.com/download/win")
        print("  [안내] 또는 README 3단계 '방법 A'처럼 GitHub 웹에서 data/sleepcity.json, data/wolbojang.json 두 파일만 업로드해도 돼요.")
        return "failed"

    if not (BASE_DIR / ".git").exists():
        print("  [안내] 이 폴더가 git 저장소가 아니라서 자동 푸시를 건너뛰었어요.")
        print("  [안내] README 3단계 '방법 A': GitHub 웹에서 data/sleepcity.json, data/wolbojang.json 두 파일만 올리면 돼요.")
        print("  [안내] 자동 푸시를 쓰려면 README 3단계 '방법 B'의 한 번 설정을 먼저 해 주세요.")
        return "not_repo"

    targets = [f"data/{TARGET_FILES[k][1]}" for k in ("sleepcity", "wolbojang")]
    targets = [t for t in targets if (BASE_DIR / t).exists()]

    proc = _run_git(["add", "--"] + targets)
    if proc.returncode != 0:
        _print_git_output(proc)
        print("  [실패] git add 에 실패했어요.")
        return "failed"

    proc = _run_git(["status", "--porcelain", "--"] + targets)
    if proc.returncode == 0 and not (proc.stdout or "").strip():
        print("  [안내] data/*.json 에 바뀐 내용이 없어 커밋·푸시를 건너뛰었어요.")
        return "nothing"

    message = f"Update rank check {run_time}"
    proc = _run_git(["commit", "-m", message])
    if proc.returncode != 0:
        _print_git_output(proc)
        print("  [실패] git commit 에 실패했어요.")
        print("  [안내] 처음 한 번은 커밋 작성자 이름·이메일 설정이 필요할 수 있어요:")
        print('         git config --global user.name "이름"')
        print('         git config --global user.email "이메일"')
        return "failed"

    proc = _run_git(["push"])
    if proc.returncode != 0:
        _print_git_output(proc)
        print("  [실패] git push 에 실패했어요. (강제 푸시는 하지 않았어요)")
        print("  [안내] ① 원격 주소 확인: git remote -v")
        print("  [안내] ② 처음 푸시라면: git push -u origin main")
        print("  [안내] ③ 원격에 다른 변경이 있으면: git pull --rebase origin main 후 다시 실행")
        print("  [안내] ④ 급하면 README 3단계 '방법 A'로 GitHub 웹에서 두 JSON 파일만 올려도 돼요.")
        return "failed"

    _print_git_output(proc)
    print("  [완료] GitHub에 올렸어요. Streamlit 순위표는 30초~1분 뒤 자동으로 반영돼요.")
    return "ok"


# ---------------------------------------------------------------------------
# dry-run
# ---------------------------------------------------------------------------

def dry_run(cfg: dict) -> int:
    print("===== dry-run: 네트워크 요청 없이 파일 구조·통계만 점검 =====")
    print(
        f"설정: 대상={cfg.get('target')} · 간격={cfg.get('interval')}초 · "
        f"연속 실패 한도={cfg.get('max_consecutive_failures')}회 · "
        f"채널 최근글 동기화={'켜짐' if cfg.get('sync_channels') else '꺼짐'} · "
        f"자동 푸시={'켜짐' if cfg.get('auto_git_push') else '꺼짐'}"
    )
    print(f"데이터 폴더: {DATA_DIR}")
    print(f"git 저장소: {'예' if (BASE_DIR / '.git').exists() else '아니오'}")
    has_error = False

    for key in ("sleepcity", "wolbojang"):
        name, filename = TARGET_FILES[key]
        path = DATA_DIR / filename
        print(f"\n--- {name} ({filename}) ---")
        if not path.exists():
            print(f"[오류] 파일 없음: {path}")
            has_error = True
            continue
        try:
            data = load_json(path)
        except Exception as exc:
            print(f"[오류] JSON 읽기 실패: {exc}")
            has_error = True
            continue
        errors = validate_data(data, key)
        if errors:
            has_error = True
            print(f"[오류] 구조 문제 {len(errors)}건:")
            for e in errors[:15]:
                print(f"  - {e}")
        stats = compute_stats(data)
        print(f"name: {data.get('name')}")
        print(f"채널: {len(data.get('channels', []))}곳")
        for ch in data.get("channels", []):
            ctype = channel_type(ch)
            print(f"  - #{ch.get('id')} {ch.get('label')} [{ctype}] {ch.get('slug')}")
        print(f"키워드: {stats['total']}개")
        print(f"  노출: {stats['exposed']} · 전체 미노출: {stats['miss']} · 1위: {stats['top1']}")
        print(f"  1개만 노출: {stats['one']} · 8위 이하: {stats['low8']}")
        print(f"  updated_at: {stats['updated_at']} · 마지막 checked_at: {stats['last_checked']}")
        print("  샘플(앞 5개):")
        for kw in data.get("keywords", [])[:5]:
            ranks = [hit_rank(h) for h in kw.get("hits", [])]
            if ranks:
                detail = "노출 {}개 ({})".format(len(ranks), ", ".join(f"{r}위" for r in ranks))
            else:
                detail = "미노출"
            print(f"    [#{kw.get('id')}] {kw.get('keyword')} ({kw.get('checked_at') or '-'}) -> {detail}")
        print(f"  구조 검사: {'통과' if not errors else '실패'}")

    print("\n===== dry-run 결과:", "오류 있음 =====" if has_error else "정상 (문제 없음) =====")
    return 1 if has_error else 0


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="네이버 통합검색 순위체크 - PC 로컬 체크기 (순차 2.5초 간격 · 연속 3회 실패 시 자동 중단)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "예시:\n"
            "  python checker.py --target all\n"
            "  python checker.py --target sleepcity\n"
            "  python checker.py --target wolbojang --no-sync\n"
            "  python checker.py --target all --push\n"
            "  python checker.py --dry-run\n"
        ),
    )
    p.add_argument("--target", choices=["all", "sleepcity", "wolbojang"], default=None,
                   help="체크 대상 (기본: config.json 또는 all)")
    p.add_argument("--interval", type=float, default=None,
                   help="요청 간 간격(초) (기본 2.5)")
    p.add_argument("--max-failures", type=int, default=None,
                   help="연속 실패 시 자동 중단 횟수 (기본 3)")
    p.add_argument("--no-sync", action="store_true",
                   help="채널 최근 글(블로그 RSS/카페 페이지) 수집을 건너뜀")
    p.add_argument("--push", action="store_true",
                   help="체크 후 data/*.json 을 git add/commit/push (강제 푸시 안 함)")
    p.add_argument("--no-push", action="store_true",
                   help="config.json 의 auto_git_push 가 켜져 있어도 이번엔 푸시하지 않음")
    p.add_argument("--dry-run", action="store_true",
                   help="네트워크 없이 파일 구조·통계만 점검")
    p.add_argument("--limit", type=int, default=None,
                   help="앞에서 N개 키워드만 체크 (시험용)")
    p.add_argument("--config", default=str(BASE_DIR / "config.json"),
                   help="설정 파일 경로 (기본: checker.py 옆 config.json)")
    p.add_argument("--log", action="store_true",
                   help="logs/ 폴더에 실행 로그 파일도 저장")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)

    log_handle = None
    if args.log:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        log_path = LOG_DIR / f"check_{datetime.now(KST):%Y%m%d_%H%M%S}.log"
        log_handle = open(log_path, "a", encoding="utf-8")
        sys.stdout = Tee(sys.stdout, log_handle)

    try:
        cfg = load_config(Path(args.config))
        if args.interval is not None:
            cfg["interval"] = args.interval
        if args.max_failures is not None:
            cfg["max_consecutive_failures"] = args.max_failures
        if args.no_sync:
            cfg["sync_channels"] = False
        if args.push:
            cfg["auto_git_push"] = True
        if args.no_push:
            cfg["auto_git_push"] = False

        print("네이버 통합검색 순위체크 (PC 로컬 체크기)")
        print(f"시각: {now_kst()} (KST) · 실행 폴더: {BASE_DIR}")

        if args.dry_run:
            return dry_run(cfg)

        target = args.target or cfg.get("target") or "all"
        if target not in ("all", "sleepcity", "wolbojang"):
            print(f"[오류] target 값이 올바르지 않아요: {target!r} (all / sleepcity / wolbojang)")
            return 1
        interval = float(cfg.get("interval", 2.5))
        max_fail = int(cfg.get("max_consecutive_failures", 3))
        if interval < 0:
            print("[오류] --interval 은 0 이상이어야 해요.")
            return 1
        if interval < 1.0:
            print(f"[주의] 간격이 {interval}초로 짧아요. 네이버 차단을 피하려면 2.5초 이상을 권해요.")
        if max_fail < 1:
            print("[오류] --max-failures 는 1 이상이어야 해요.")
            return 1
        if args.limit is not None and args.limit < 1:
            print("[오류] --limit 은 1 이상이어야 해요.")
            return 1
        cfg["interval"] = interval
        cfg["max_consecutive_failures"] = max_fail

        targets = ["sleepcity", "wolbojang"] if target == "all" else [target]
        results = []
        for key in targets:
            results.append(run_target(key, args, cfg))

        # 요약
        print("\n===== 요약 =====")
        for r in results:
            if r["error"]:
                print(f"- {r['name']}: 오류 · {r['error']}")
            else:
                aborted_txt = " · 연속 실패로 중단" if r["aborted"] else ""
                print(
                    f"- {r['name']}: 성공 {r['succeeded']} / 실패 {r['failed']} "
                    f"(처리 {r['processed']}/{r['total']}){aborted_txt}"
                )
                if r["last_error"]:
                    print(f"    마지막 오류: {r['last_error']}")

        exit_code = 0
        if any(r["aborted"] for r in results):
            exit_code = 2
        elif any(r["error"] for r in results):
            exit_code = 1

        if cfg.get("auto_git_push"):
            push_status = git_push(now_kst())
            if push_status == "failed" and exit_code == 0:
                exit_code = 3
        else:
            print("\n[안내] GitHub 자동 푸시는 꺼져 있어요. (--push 를 붙이거나 config.json auto_git_push: true)")
            print("       체크만으로는 이 PC의 data/*.json 만 바뀝니다. GitHub에 올려야 Streamlit에 보여요.")

        return exit_code
    finally:
        if log_handle is not None:
            try:
                sys.stdout.flush()
            except Exception:
                pass


if __name__ == "__main__":
    sys.exit(main())
