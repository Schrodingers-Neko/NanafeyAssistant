"""Home page content from HoYoPlay: background art, banners, news posts.

Nexus Anima's own launcher is a HoYoPlay launcher, and its public, unauthenticated API serves the same
content the official launcher shows (PLAN.md, spike S1). Everything is cached on disk so Home still has
something to show offline; a failed refresh keeps the last good copy. No Qt here: the GUI loads images.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import asdict, dataclass, field
from urllib.parse import urlsplit

API = "https://hyp-api.mihoyo.com/hyp/hyp-connect/api"
# The CN beta's standalone launcher and game ids (from the launcher's own requests, 2026-11-28).
LAUNCHER_ID = "43JGi7muvL"
GAME_ID = "b1Sa67ugM6"
LANGUAGE = "zh-cn"  # The beta is CN-only and its launcher serves zh-cn content.

TIMEOUT = 10
# Tests turn this off (tests/conftest.py) so nothing reaches the real API unless a test passes its own get.
NETWORK_ENABLED = True
MAX_IMAGE_BYTES = 20 * 1024 * 1024
# Refresh at most this often; the official launcher's content changes a few times a week.
REFRESH_SECONDS = 30 * 60
CACHE_FORMAT = 1

# HoYoPlay post types, in the order Home shows them as tabs.
POST_TYPES = ("POST_TYPE_ACTIVITY", "POST_TYPE_ANNOUNCE", "POST_TYPE_INFO")
_IMAGE_SIGNATURES = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a")


class ContentError(RuntimeError):
    """The content couldn't be fetched or understood."""


@dataclass(frozen=True)
class Banner:
    image: str
    link: str = ""


@dataclass(frozen=True)
class Post:
    type: str
    title: str
    link: str = ""
    date: str = ""


@dataclass(frozen=True)
class HomeContent:
    background: str = ""   # Still image.
    theme: str = ""        # Decorative overlay HoYoPlay draws on top of the background.
    video: str = ""        # Video background (not played yet; see PLAN.md spike S6).
    banners: tuple[Banner, ...] = ()
    posts: tuple[Post, ...] = ()
    fetched_at: float = 0.0

    def posts_of(self, kind):
        return tuple(post for post in self.posts if post.type == kind)

    @property
    def empty(self):
        return not (self.background or self.banners or self.posts)


def _url(value):
    """Only absolute http(s) links are kept: they are opened in the browser or downloaded."""
    if not isinstance(value, str):
        return ""
    value = value.strip()
    parts = urlsplit(value)
    return value if parts.scheme in ("http", "https") and parts.netloc else ""


def _image_url(node):
    return _url(node.get("url")) if isinstance(node, dict) else ""


def _get(get, endpoint, params, proxies):
    try:
        response = get(f"{API}/{endpoint}", params=params, timeout=TIMEOUT, proxies=proxies)
        data = response.json()
    except Exception as error:
        raise ContentError(f"{endpoint}: {error}") from error
    if getattr(response, "status_code", 200) != 200 or not isinstance(data, dict) or data.get("retcode") != 0:
        code = data.get("retcode") if isinstance(data, dict) else None
        raise ContentError(f"{endpoint}: HTTP {getattr(response, 'status_code', '?')}, retcode {code}")
    payload = data.get("data")
    if not isinstance(payload, dict):
        raise ContentError(f"{endpoint}: no data")
    return payload


def parse(basic_info, game_content, *, now=None) -> HomeContent:
    """Build HomeContent from getAllGameBasicInfo and getGameContent payloads, skipping malformed parts."""
    background = theme = video = ""
    for game in basic_info.get("game_info_list") or ():
        if not isinstance(game, dict) or (game.get("game") or {}).get("id") != GAME_ID:
            continue
        for item in game.get("backgrounds") or ():
            if isinstance(item, dict):
                background = _image_url(item.get("background"))
                theme = _image_url(item.get("theme"))
                video = _image_url(item.get("video"))
                if background:
                    break
    content = game_content.get("content") if isinstance(game_content.get("content"), dict) else {}
    banners = []
    for item in content.get("banners") or ():
        image = item.get("image") if isinstance(item, dict) else None
        url = _image_url(image)
        if url:
            banners.append(Banner(url, _url(image.get("link"))))
    posts = []
    for item in content.get("posts") or ():
        if not isinstance(item, dict):
            continue
        title = item.get("title")
        if isinstance(title, str) and title.strip() and item.get("type") in POST_TYPES:
            date = item.get("date") if isinstance(item.get("date"), str) else ""
            posts.append(Post(item["type"], title.strip(), _url(item.get("link")), date))
    return HomeContent(background, theme, video, tuple(banners), tuple(posts),
                       time.time() if now is None else now)


def fetch(*, get=None, proxies=None) -> HomeContent:
    """Ask HoYoPlay for the current content. Raises ContentError."""
    if get is None:
        if not NETWORK_ENABLED:
            raise ContentError("网络访问已关闭")
        import requests
        get = requests.get
    query = {"launcher_id": LAUNCHER_ID, "language": LANGUAGE}
    basic = _get(get, "getAllGameBasicInfo", {**query, "game_id": GAME_ID}, proxies)
    content = _get(get, "getGameContent", {**query, "game_id": GAME_ID}, proxies)
    return parse(basic, content)


# ── Disk cache ───────────────────────────────────────────────────────────────

def cache_dir():
    from utils import paths
    return os.path.join(paths.cache_dir(), "home")


def _content_path(folder):
    return os.path.join(folder, "content.json")


def save(content: HomeContent, folder=None):
    folder = folder or cache_dir()
    os.makedirs(folder, exist_ok=True)
    data = {"format": CACHE_FORMAT, **asdict(content)}
    target = _content_path(folder)
    temporary = target + ".tmp"
    with open(temporary, "w", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False)
    os.replace(temporary, target)


def load(folder=None) -> HomeContent | None:
    """The cached content, or None when there is none or it can't be read."""
    try:
        with open(_content_path(folder or cache_dir()), "r", encoding="utf-8") as stream:
            data = json.load(stream)
        if data.get("format") != CACHE_FORMAT:
            return None
        return HomeContent(
            background=_url(data.get("background")), theme=_url(data.get("theme")), video=_url(data.get("video")),
            banners=tuple(Banner(_url(b["image"]), _url(b.get("link"))) for b in data.get("banners", ())
                          if _url(b.get("image"))),
            posts=tuple(Post(p["type"], p["title"], _url(p.get("link")), p.get("date", ""))
                        for p in data.get("posts", ()) if p.get("type") in POST_TYPES and p.get("title")),
            fetched_at=float(data.get("fetched_at") or 0.0),
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def stale(content: HomeContent | None, now=None) -> bool:
    now = time.time() if now is None else now
    return content is None or now - content.fetched_at >= REFRESH_SECONDS or content.fetched_at > now


def image_path(url, folder=None):
    """Where the image for url is cached (whether or not it exists yet)."""
    suffix = os.path.splitext(urlsplit(url).path)[1].lower()
    if suffix not in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
        suffix = ".img"
    name = hashlib.sha256(url.encode("utf-8")).hexdigest()[:32] + suffix
    return os.path.join(folder or cache_dir(), "images", name)


def _looks_like_image(head):
    return head.startswith(_IMAGE_SIGNATURES) or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")


def download_image(url, *, get=None, proxies=None, folder=None) -> str:
    """Cache the image at url and return its path (reusing a cached copy). Raises ContentError."""
    if not _url(url):
        raise ContentError(f"不是有效的图片地址：{url!r}")
    target = image_path(url, folder)
    if os.path.isfile(target) and os.path.getsize(target) > 0:
        return target
    if get is None:
        if not NETWORK_ENABLED:
            raise ContentError("网络访问已关闭")
        import requests
        get = requests.get
    os.makedirs(os.path.dirname(target), exist_ok=True)
    temporary = target + ".part"
    try:
        with get(url, timeout=TIMEOUT, proxies=proxies, stream=True) as response:
            if getattr(response, "status_code", 200) != 200:
                raise ContentError(f"HTTP {response.status_code}")
            size = 0
            with open(temporary, "wb") as stream:
                for chunk in response.iter_content(64 * 1024):
                    size += len(chunk)
                    if size > MAX_IMAGE_BYTES:
                        raise ContentError("图片过大")
                    stream.write(chunk)
        with open(temporary, "rb") as stream:
            if not _looks_like_image(stream.read(16)):
                raise ContentError("下载的内容不是图片")
        os.replace(temporary, target)
    except ContentError:
        _remove(temporary)
        raise
    except Exception as error:
        _remove(temporary)
        raise ContentError(str(error)) from error
    return target


def prune_images(keep_urls, folder=None):
    """Delete cached images no longer referenced by the content, so the cache can't grow forever."""
    folder = os.path.join(folder or cache_dir(), "images")
    keep = {os.path.basename(image_path(url)) for url in keep_urls if url}
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for name in names:
        if name not in keep:
            _remove(os.path.join(folder, name))


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


@dataclass
class Refresh:
    """Result of refresh(): the content to show and whether it's fresh."""
    content: HomeContent | None
    fresh: bool = False
    error: str = ""
    images: dict = field(default_factory=dict)  # url -> cached path


def refresh(*, force=False, get=None, proxies=None, folder=None) -> Refresh:
    """Load the cache, fetch new content if it's stale (or forced), cache the images. Never raises."""
    cached = load(folder)
    content, fresh, error = cached, False, ""
    if force or stale(cached):
        try:
            content = fetch(get=get, proxies=proxies)
            fresh = True
        except ContentError as failure:
            error = str(failure)
    if content is None:
        return Refresh(None, False, error or "没有可用的内容")
    images = {}
    for url in (content.background, content.theme, *(banner.image for banner in content.banners)):
        if not url or url in images:
            continue
        try:
            images[url] = download_image(url, get=get, proxies=proxies, folder=folder)
        except ContentError as failure:
            error = error or f"图片下载失败：{failure}"
    if fresh:
        try:
            save(content, folder)
            prune_images(images, folder)
        except OSError as failure:
            error = error or f"无法写入缓存：{failure}"
    return Refresh(content, fresh, error, images)
