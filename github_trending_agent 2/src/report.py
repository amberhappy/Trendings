import html
import base64
import socket
import threading
import mimetypes
import json
import re
import shutil
import hashlib
import os
import time
from urllib.parse import urljoin
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from .config import (
    REPORT_DIR, GITHUB_TOKEN, GITHUB_PROXY, AVATAR_TIMEOUT,
    AVATAR_RETRIES, AVATAR_WORKERS, GITHUB_AVATAR_IPS,
)

AVATAR_DIR = REPORT_DIR / "assets" / "avatars_v2"
AVATAR_HOST = "avatars.githubusercontent.com"
_AVATAR_DNS_LOCK = threading.RLock()

IMAGE_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; GitHubTrendingAgent/1.0)", "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"}
API_HEADERS = {"User-Agent": "GitHubTrendingAgent/1.0", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}


def _safe_image_name(value):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", value or "unknown")
    digest = hashlib.sha1((value or "unknown").encode("utf-8")).hexdigest()[:8]
    return f"{safe[:70]}_{digest}"


AVATAR_DEBUG = []


def _proxy_settings():
    """Return explicit Requests proxy kwargs and a safe diagnostic label."""
    if GITHUB_PROXY:
        return {
            "proxies": {"http": GITHUB_PROXY, "https": GITHUB_PROXY},
        }, "GITHUB_PROXY"
    env_proxy = any(os.environ.get(key) for key in (
        "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
        "ALL_PROXY", "all_proxy",
    ))
    return {}, "environment" if env_proxy else "direct_or_clash_tun"


def _get_with_retry(url, headers, debug_entry, timeout=None):
    """GET with bounded retries; all retries preserve TLS verification."""
    proxy_kwargs, proxy_mode = _proxy_settings()
    debug_entry["proxy_mode"] = proxy_mode
    debug_entry["request_attempts"] = 0
    last_error = None
    max_attempts = AVATAR_RETRIES + 1
    retry_statuses = {429, 500, 502, 503, 504}

    for attempt in range(1, max_attempts + 1):
        debug_entry["request_attempts"] = attempt
        try:
            response = requests.get(
                url,
                headers=headers,
                timeout=timeout or (10, AVATAR_TIMEOUT),
                allow_redirects=True,
                **proxy_kwargs,
            )
            if response.status_code in retry_statuses and attempt < max_attempts:
                debug_entry.setdefault("retry_statuses", []).append(response.status_code)
                time.sleep(min(1.5 * attempt, 4))
                continue
            return response
        except requests.RequestException as exc:
            last_error = exc
            debug_entry.setdefault("retry_errors", []).append(
                {"type": type(exc).__name__, "message": str(exc)}
            )
            # A certificate hostname mismatch will not be fixed by repeating
            # the same proxy request. Avatar downloads get a separate
            # IP-pinned, still TLS-verified fallback below.
            if isinstance(exc, requests.exceptions.SSLError):
                break
            if attempt < max_attempts:
                time.sleep(min(1.5 * attempt, 4))

    if last_error:
        raise last_error
    raise RuntimeError(f"Request failed without a response: {url}")



def _get_avatar_with_pinned_ip(url, headers, debug_entry):
    """Fetch an avatar directly using a known GitHub CDN IP but the original
    hostname for HTTP Host, TLS SNI and certificate verification.

    This is deliberately limited to avatars.githubusercontent.com. It does
    not disable certificate checks and it does not change the URL hostname.
    """
    from urllib.parse import urlsplit

    hostname = (urlsplit(url).hostname or "").lower().rstrip(".")
    if hostname != AVATAR_HOST:
        raise ValueError(f"Pinned-IP fallback is only allowed for {AVATAR_HOST}")

    last_error = None
    for ip in GITHUB_AVATAR_IPS:
        attempt_info = {
            "ip": ip,
            "tls_verification": True,
            "proxy_mode": "direct_pinned_ip",
        }
        debug_entry.setdefault("pinned_ip_attempts", []).append(attempt_info)
        session = requests.Session()
        # Do not inherit HTTP(S)_PROXY variables: this fallback must connect
        # directly to the IP supplied below rather than ask the proxy to
        # resolve the hostname again.
        session.trust_env = False
        try:
            with _AVATAR_DNS_LOCK:
                original_getaddrinfo = socket.getaddrinfo

                def pinned_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
                    if isinstance(host, bytes):
                        requested = host.decode("ascii", errors="ignore")
                    else:
                        requested = str(host)
                    if requested.lower().rstrip(".") == AVATAR_HOST:
                        # Return IPv4 socket records for the chosen CDN IP.
                        return original_getaddrinfo(
                            ip, port, socket.AF_INET, type, proto, flags
                        )
                    return original_getaddrinfo(host, port, family, type, proto, flags)

                socket.getaddrinfo = pinned_getaddrinfo
                try:
                    response = session.get(
                        url,
                        headers=headers,
                        timeout=(10, AVATAR_TIMEOUT),
                        allow_redirects=True,
                        verify=True,
                    )
                finally:
                    socket.getaddrinfo = original_getaddrinfo

            attempt_info["http_status"] = response.status_code
            attempt_info["content_type"] = response.headers.get("content-type", "")
            attempt_info["final_url"] = response.url
            content_type = (response.headers.get("content-type") or "").split(";", 1)[0].lower()
            if response.status_code < 400 and content_type.startswith("image/") and len(response.content) >= 100:
                debug_entry["fallback_ip_used"] = ip
                debug_entry["fallback_tls_verified"] = True
                return response
            attempt_info["error"] = (
                f"HTTP {response.status_code}" if response.status_code >= 400
                else "Response was not a valid-sized image payload"
            )
        except requests.RequestException as exc:
            last_error = exc
            attempt_info["error_type"] = type(exc).__name__
            attempt_info["error"] = str(exc)
        finally:
            session.close()

    if last_error:
        raise last_error
    raise requests.RequestException("All configured GitHub avatar IPs returned an unsuccessful response")


def _is_valid_image(path):
    if not path or not path.exists() or path.stat().st_size < 100:
        return False
    try:
        from PIL import Image
        with Image.open(path) as im:
            im.verify()
        return True
    except Exception:
        return False


def _save_image_response(response, name, debug):
    content_type = (response.headers.get("content-type") or "").split(";", 1)[0].lower()
    debug.update({
        "http_status": response.status_code,
        "content_type": content_type,
        "bytes": len(response.content),
        "final_url": response.url,
    })
    if not content_type.startswith("image/") or len(response.content) < 100:
        debug["result"] = "rejected_not_image_or_too_small"
        return None

    extension = mimetypes.guess_extension(content_type) or ".img"
    if extension == ".jpe":
        extension = ".jpg"
    AVATAR_DIR.mkdir(parents=True, exist_ok=True)
    target = AVATAR_DIR / f"{_safe_image_name(name)}{extension}"
    target.write_bytes(response.content)
    if _is_valid_image(target):
        debug["image_format"] = extension
        debug["result"] = "saved"
        debug["local_file"] = target.name
        return target

    debug["result"] = "invalid_image_bytes"
    target.unlink(missing_ok=True)
    return None


def _request_image(url, name, stage, owner_debug):
    entry = {"stage": stage, "url": url}
    owner_debug["attempts"].append(entry)
    try:
        response = _get_with_retry(url, IMAGE_HEADERS, entry)
        response.raise_for_status()
        return _save_image_response(response, name, entry)
    except requests.RequestException as exc:
        entry["result"] = "request_error"
        entry["error"] = str(exc)
        if getattr(exc, "response", None) is not None:
            entry["http_status"] = exc.response.status_code

        # The current failure reported by this user is a TLS hostname mismatch
        # for GitHub's avatar CDN. Retry that one host with a known CDN IP while
        # preserving the real hostname and normal certificate validation.
        from urllib.parse import urlsplit
        hostname = (urlsplit(url).hostname or "").lower().rstrip(".")
        if hostname == AVATAR_HOST and isinstance(exc, requests.exceptions.SSLError):
            fallback = {
                "stage": f"{stage}_pinned_ip_fallback",
                "url": url,
                "proxy_mode": "direct_pinned_ip_tls_verified",
            }
            owner_debug["attempts"].append(fallback)
            try:
                response = _get_avatar_with_pinned_ip(url, IMAGE_HEADERS, fallback)
                response.raise_for_status()
                image_path = _save_image_response(response, name, fallback)
                if image_path:
                    fallback["result"] = "downloaded_with_pinned_ip"
                    return image_path
            except requests.RequestException as fallback_exc:
                fallback["result"] = "pinned_ip_request_error"
                fallback["error"] = str(fallback_exc)
        return None


def _owner_avatar_path(owner):
    """Fetch and validate a GitHub user/org avatar, returning (path, diagnostics)."""
    debug = {
        "owner": owner,
        "attempts": [],
        "result": "unavailable",
        "proxy_mode": _proxy_settings()[1],
    }
    AVATAR_DIR.mkdir(parents=True, exist_ok=True)
    owner_prefix = _safe_image_name(owner)
    cached = sorted(AVATAR_DIR.glob(owner_prefix + ".*"))
    for candidate in cached:
        if _is_valid_image(candidate):
            debug.update({
                "result": "cache_hit",
                "local_file": candidate.name,
                "bytes": candidate.stat().st_size,
            })
            return candidate, debug
        candidate.unlink(missing_ok=True)

    # GitHub's convenient avatar endpoint usually redirects to avatars.githubusercontent.com.
    image = _request_image(
        f"https://github.com/{owner}.png?size=256",
        owner,
        "github_avatar_redirect",
        debug,
    )
    if image:
        debug["result"] = "downloaded"
        return image, debug

    headers = dict(API_HEADERS)
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    api_url = f"https://api.github.com/users/{owner}"
    api_info = {
        "stage": "github_user_api",
        "url": api_url,
        "proxy_mode": _proxy_settings()[1],
    }
    debug["attempts"].append(api_info)
    try:
        response = _get_with_retry(api_url, headers, api_info)
        api_info["http_status"] = response.status_code
        api_info["rate_limit_remaining"] = response.headers.get("X-RateLimit-Remaining")
        response.raise_for_status()
        avatar_url = response.json().get("avatar_url")
        api_info["avatar_url_found"] = bool(avatar_url)
        if avatar_url:
            api_info["avatar_url"] = avatar_url
            image = _request_image(avatar_url, owner, "api_avatar_url", debug)
            if image:
                debug["result"] = "downloaded"
                return image, debug
    except (requests.RequestException, ValueError, AttributeError) as exc:
        api_info["error"] = str(exc)

    profile_url = f"https://github.com/{owner}"
    profile_info = {
        "stage": "github_profile_html",
        "url": profile_url,
        "proxy_mode": _proxy_settings()[1],
    }
    debug["attempts"].append(profile_info)
    try:
        profile = _get_with_retry(
            profile_url,
            {**IMAGE_HEADERS, "Accept": "text/html"},
            profile_info,
        )
        profile_info.update({
            "http_status": profile.status_code,
            "content_type": profile.headers.get("content-type"),
        })
        profile.raise_for_status()
        soup = BeautifulSoup(profile.text, "html.parser")
        image_url = None
        for selector in (
            'img.avatar-user',
            'meta[property="og:image"]',
            'meta[name="twitter:image"]',
        ):
            node = soup.select_one(selector)
            if node:
                image_url = node.get("src") or node.get("content")
                if image_url:
                    image_url = urljoin(profile_url, image_url)
                    profile_info["image_selector"] = selector
                    break
        profile_info["image_url_found"] = bool(image_url)
        if image_url:
            profile_info["image_url"] = image_url
            image = _request_image(image_url, owner, "profile_image", debug)
            if image:
                debug["result"] = "downloaded"
                return image, debug
    except (requests.RequestException, ValueError, AttributeError) as exc:
        profile_info["error"] = str(exc)

    return None, debug


def check_owner_avatar(owner):
    """Public helper used by the --check-avatar diagnostic command."""
    return _owner_avatar_path(owner)


def esc(value):
    return html.escape(str(value if value is not None else ""), quote=True)

def cache_avatars(payload):
    """Download each unique owner once and assign its avatar to every matching period row."""
    global AVATAR_DEBUG
    all_repos = []
    for period in ("daily", "weekly"):
        all_repos.extend(payload.get(period, {}).get("repos", []))
    owner_names = sorted({
        (repo.get("full_name") or "").split("/", 1)[0]
        for repo in all_repos if "/" in (repo.get("full_name") or "")
    })
    owner_paths, owner_debug = {}, {}
    print(f"[avatar-debug] repositories={len(all_repos)} unique_owners={len(owner_names)} token_configured={bool(GITHUB_TOKEN)} proxy_mode={_proxy_settings()[1]}")
    with ThreadPoolExecutor(max_workers=AVATAR_WORKERS) as pool:
        futures = {pool.submit(_owner_avatar_path, owner): owner for owner in owner_names}
        for future in as_completed(futures):
            owner = futures[future]
            try:
                path, diagnostic = future.result()
                owner_paths[owner], owner_debug[owner] = path, diagnostic
            except Exception as exc:
                owner_paths[owner] = None
                owner_debug[owner] = {"owner": owner, "result": "unexpected_exception", "error": str(exc), "attempts": []}
    for repo in all_repos:
        full_name = repo.get("full_name") or ""
        owner = full_name.split("/", 1)[0] if "/" in full_name else ""
        path = owner_paths.get(owner)
        repo["avatar_local"] = (Path("assets") / "avatars_v2" / path.name).as_posix() if path else ""
        repo["avatar_owner"] = owner
        repo["avatar_status"] = owner_debug.get(owner, {}).get("result", "unknown")
    AVATAR_DEBUG = [owner_debug[name] for name in owner_names]
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    debug_path = REPORT_DIR / "avatar_debug.json"
    debug_path.write_text(json.dumps(AVATAR_DEBUG, ensure_ascii=False, indent=2), encoding="utf-8")
    success = sum(1 for item in AVATAR_DEBUG if item.get("result") in {"downloaded", "cache_hit"})
    print(f"[avatar-debug] success={success}/{len(owner_names)} fallback={len(owner_names)-success}; details={debug_path}")
    for item in AVATAR_DEBUG:
        if item.get("result") not in {"downloaded", "cache_hit"}:
            print(f"[avatar-debug] FAILED owner={item['owner']} attempts={json.dumps(item.get('attempts', []), ensure_ascii=False)}")


def movement_info(repo, changes):
    item = changes.get(repo.get("full_name"))
    if not item:
        return "—", "neutral"
    status = item.get("status")
    if status == "NEW":
        return "新上榜", "new"
    if status == "UP":
        return f"↑{abs(item.get('rank_change') or 0)}", "up"
    if status == "DOWN":
        return f"↓{abs(item.get('rank_change') or 0)}", "down"
    if status == "STABLE":
        return "→", "stable"
    return "—", "neutral"


def fmt_number(value):
    return f"{int(value):,}" if isinstance(value, (int, float)) else "—"


def _repo_values(repo, changes):
    full_name = repo.get("full_name") or "unknown/repository"
    desc = repo.get("description") or "No description provided."
    movement, movement_class = movement_info(repo, changes)
    return {
        "rank": int(repo.get("rank") or 0),
        "name": full_name.split("/", 1)[-1],
        "full_name": full_name,
        "url": repo.get("url") or f"https://github.com/{full_name}",
        "avatar": repo.get("avatar_local") or "",
        "desc": desc,
        "language": repo.get("language") or "未标注",
        "total": fmt_number(repo.get("stars_total")),
        "period": fmt_number(repo.get("stars_period")),
        "movement": movement,
        "movement_class": movement_class,
    }


def _avatar_markup(item):
    initial = next((char for char in item["name"] if char.isalnum()), "?").upper()
    palette_index = int(hashlib.sha1(item["full_name"].encode("utf-8")).hexdigest()[:2], 16) % 6
    fallback = (f'<span class="project-avatar avatar-initial tone-{palette_index} avatar-fallback" '
                f'aria-label="{esc(item["full_name"])} avatar unavailable">{esc(initial)}</span>')
    if item["avatar"]:
        avatar_file = REPORT_DIR / item["avatar"]
        if avatar_file.exists() and avatar_file.stat().st_size > 100:
            image_bytes = avatar_file.read_bytes()
            image_mime = mimetypes.guess_type(avatar_file.name)[0] or "image/png"
            image_data = base64.b64encode(image_bytes).decode("ascii")
            data_url = f"data:{image_mime};base64,{image_data}"
            return (f'<span class="avatar-box" data-owner="{esc(item["full_name"].split("/",1)[0])}" '
                    f'data-avatar-state="embedded"><img class="project-avatar" src="{data_url}" '
                    f'alt="{esc(item["full_name"])} owner avatar" loading="eager" '
                    f'onload="avatarImageLoaded(this)" onerror="avatarImageFailed(this)">' 
                    f'<span class="project-avatar avatar-initial tone-{palette_index} avatar-fallback" hidden>{esc(initial)}</span></span>')
    return fallback


def render_project_row(item):
    movement_label = item["movement"]
    movement_class = item["movement_class"]
    return (
        f'<article class="project-row">'
        f'<div class="rank-cell"><span class="rank-number">{item["rank"]:02d}</span>'
        f'<span class="movement {esc(movement_class)}">{esc(movement_label)}</span></div>'
        f'{_avatar_markup(item)}'
        f'<div class="project-info"><a class="project-name" href="{esc(item["url"])}" '
        f'target="_blank" rel="noopener noreferrer">{esc(item["name"])}</a>'
        f'<p class="project-description">{esc(item["desc"])}</p></div>'
        f'<div class="project-stats"><div class="period-stars"><span>本期新增</span>'
        f'<strong>+{item["period"]}</strong></div><div class="total-stars">'
        f'<span>总 Star</span><strong>{item["total"]}</strong></div></div>'
        f'</article>'
    )


def trend_line(section):
    counts = section.get("summary", {}).get("counts", {})
    up, new, down = counts.get("UP", 0), counts.get("NEW", 0), counts.get("DOWN", 0)
    return f"本期有 {up} 个项目排名上升、{new} 个项目新上榜、{down} 个项目排名下降。"


def render_poster(period_key, period_label, repos, changes, start, end, report_date, section):
    # Page by sorted position, not by filtering rank values. This guarantees
    # that the second poster always starts with the 11th repository at row 1,
    # even if incoming rank values are strings, duplicated, or have gaps.
    ordered_repos = sorted(repos, key=lambda item: int(item.get("rank") or 9999))
    selected = ordered_repos[start - 1:end]
    change_map = {
        item.get("full_name"): item
        for item in changes
        if item.get("status") != "OUT"
    }
    items = [_repo_values(repo, change_map) for repo in selected]
    if items:
        body = '<div class="project-list">' + "".join(
            render_project_row(item) for item in items
        ) + '</div>'
    else:
        body = '<div class="empty">本期暂无榜单数据</div>'

    return (
        f'<section class="poster-wrap"><div class="poster-tools">'
        f'<span>{period_label} · TOP {start:02d}–{end:02d}</span>'
        f'<button type="button" onclick="exportPosterPng(\'{period_key}-{start}\', this)">导出 PNG</button>'
        f'<button type="button" onclick="printPoster(\'{period_key}-{start}\')">打印 / PDF</button></div>'
        f'<div class="poster" id="{period_key}-{start}" data-period="{period_key}">'
        f'<div class="topline"><b>GITHUB TRENDING <span>{period_label.upper()}</span></b>'
        f'<time>{esc(report_date)}</time></div>'
        f'<header class="poster-heading"><div><p>OPEN SOURCE · WHAT DEVELOPERS ARE BUILDING</p>'
        f'<h1>GitHub 热门项目榜</h1></div><strong>TOP {start:02d}—{end:02d}</strong></header>'
        f'<div class="list-heading"><span>排名 / 变化</span><span>项目</span>'
        f'<span>STAR 数据</span></div>'
        f'{body}'
        f'<footer class="poster-footer"><span>GITHUB TRENDING</span>'
        f'<strong>{esc(trend_line(section))}</strong>'
        f'<small>数据来源：GitHub Trending · Description 保留项目原始英文介绍</small></footer>'
        f'</div></section>'
    )


def render_period(period_key, period_label, report_date, section):
    repos, changes = section.get("repos", []), section.get("changes", [])
    return (
        render_poster(period_key, period_label, repos, changes, 1, 10, report_date, section)
        + render_poster(period_key, period_label, repos, changes, 11, 20, report_date, section)
    )


def render_html(report_date, payload, ai_text=None):
    daily, weekly = payload.get("daily", {}), payload.get("weekly", {})
    generated = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")
    template_dir = Path(__file__).resolve().parents[1] / "templates"
    document = (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>GitHub 热门项目榜 · {esc(report_date)}</title>'
        '<link rel="stylesheet" href="assets/ranking.css">'
        '<script src="https://cdnjs.cloudflare.com/ajax/libs/html2canvas/1.4.1/html2canvas.min.js" onerror="this.onerror=null;this.src=\'https://cdn.jsdelivr.net/npm/html2canvas@1.4.1/dist/html2canvas.min.js\'"></script></head><body><main class="page">'
        f'<header class="site-head"><div><h2>GitHub Trending 项目榜</h2><p>Daily & Weekly · All Languages · Original English descriptions</p></div><span>生成时间：{esc(generated)}</span></header>'
        '<nav class="period-tabs"><button class="active" data-period="daily" onclick="selectPeriod(\'daily\')">今日榜单</button>'
        '<button data-period="weekly" onclick="selectPeriod(\'weekly\')">本周榜单</button></nav>'
        f'<div id="period-daily" class="period-content active">{render_period("daily", "日榜", report_date, daily)}</div>'
        f'<div id="period-weekly" class="period-content">{render_period("weekly", "周榜", report_date, weekly)}</div>'
        '<p class="note">Descriptions are kept in their original English. Edit this HTML directly to translate descriptions into Chinese. GitHub owner avatars are embedded in this HTML; open the Avatar diagnostics panel below if images do not load.</p>'
        '<details class="debug-panel"><summary>头像 / PNG 导出调试信息</summary><p><a href="avatar_debug.json" target="_blank">打开 Python 端头像请求日志（avatar_debug.json）</a></p><pre id="debug-output">页面加载后自动检测头像和海报尺寸。</pre></details>'
        '</main><script src="assets/ranking.js"></script></body></html>'
    )
    # BeautifulSoup 已包含在项目依赖中。将生成的 HTML 自动美化为多行缩进，方便手动编辑。
    return BeautifulSoup(document, "html.parser").prettify(formatter="html")


def format_row(item):
    cur = item["current"]
    status = item["status"]
    if status == "NEW": move = "NEW"
    elif status == "OUT": move = f"OUT（此前 #{item['previous_rank']}）"
    elif status == "STABLE": move = f"—（#{item['rank']}）"
    else:
        arrow = "↑" if status == "UP" else "↓"
        move = f"{arrow}{abs(item['rank_change'])}（#{item['previous_rank']} → #{item['rank']}）"
    stars = cur.get("stars_period")
    desc = cur.get("description") or "No description provided."
    return f"| [{item['full_name']}]({cur['url']}) | {move} | {cur.get('language') or '-'} | {stars if stars is not None else '-'} | {desc} |"


def render_section(title, section):
    changes = section.get("changes", [])
    lines = [f"## {title}", ""]
    if not changes: lines += [section.get("note", "暂无历史数据可比较。"), ""]
    lines += ["| 项目 | 排名变化 | 语言 | 本周期新增 Star | Original English Description |", "|---|---:|---|---:|---|"]
    lines += [format_row(item) for item in changes if item.get("status") != "OUT"]
    lines += ["", "*若页面未提供或解析不到则显示为 -，不代表数值为零。", ""]
    return "\n".join(lines)


def write_report(report_date, payload, ai_text=None):
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    cache_avatars(payload)
    # 将 CSS / JS 复制到报告资源目录；头像图片直接以 Base64 嵌入 HTML，不依赖浏览器访问 GitHub CDN。
    template_dir = Path(__file__).resolve().parents[1] / "templates"
    report_assets = REPORT_DIR / "assets"
    report_assets.mkdir(parents=True, exist_ok=True)
    shutil.copy2(template_dir / "ranking.css", report_assets / "ranking.css")
    shutil.copy2(template_dir / "ranking.js", report_assets / "ranking.js")
    # Keep the avatar diagnostic report beside the generated HTML for troubleshooting.
    parts = [f"# GitHub 热门项目榜 - {report_date}", "", f"> 生成时间：{datetime.now().astimezone().isoformat(timespec='seconds')}", "", "> Project descriptions are kept in the original English returned by GitHub.", "", "## 数据口径", "", "- 来源：GitHub Trending，全语言。", "- 日榜：与数据库中最近一次更早的 daily 快照比较。", "- 周榜：与至少 7 天前最近一次 weekly 快照比较。", "- OUT 仅表示跌出本次榜单，不代表项目停止维护。", ""]
    for key, title in (("daily", "日榜"), ("weekly", "周榜")):
        section = payload.get(key, {})
        counts = section.get("summary", {}).get("counts", {})
        parts += [f"## {title}概览", ""]
        parts.append(" / ".join(f"{k}: {v}" for k, v in counts.items()) if counts else "暂无历史对比数据")
        parts += ["", render_section(title, section)]
    md_path = REPORT_DIR / f"{report_date}_github_trending.md"
    json_path = REPORT_DIR / f"{report_date}_github_trending.json"
    html_path = REPORT_DIR / f"{report_date}_github_trending.html"
    md_path.write_text("\n".join(parts), encoding="utf-8")
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    html_path.write_text(render_html(report_date, payload), encoding="utf-8")
    return md_path, json_path, html_path
