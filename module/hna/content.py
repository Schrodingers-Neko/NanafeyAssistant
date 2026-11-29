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

from .servers import CN, Server

# The CN beta's standalone launcher and game ids (from the launcher's own requests, 2026-11-28).

TIMEOUT = 10
# Tests turn this off (tests/conftest.py) so nothing reaches the real API unless a test passes its own get.
NETWORK_ENABLED = True
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_VIDEO_BYTES = 64 * 1024 * 1024
# Refresh at most this often; the official launcher's content changes a few times a week.
REFRESH_SECONDS = 30 * 60
CACHE_FORMAT = 3  # 2: social links; 3: per server and language, fallback flag.

# HoYoPlay post types, in the order Home shows them as tabs.
POST_TYPES = ("POST_TYPE_ACTIVITY", "POST_TYPE_ANNOUNCE", "POST_TYPE_INFO")
_IMAGE_SIGNATURES = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a")
_WEBM_SIGNATURE = b"\x1a\x45\xdf\xa3"  # EBML header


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
class SocialLink:
    title: str
    link: str


@dataclass(frozen=True)
class Social:
    """One social-media entry: an icon with one or more links, and an optional highlighted note."""
    icon: str
    links: tuple[SocialLink, ...]
    note: str = ""
    highlight: bool = False


@dataclass(frozen=True)
class HomeContent:
    background: str = ""   # Still image.
    theme: str = ""        # Decorative overlay HoYoPlay draws on top of the background.
    video: str = ""        # Video background (not played yet; see PLAN.md spike S6).
    banners: tuple[Banner, ...] = ()
    posts: tuple[Post, ...] = ()
    fetched_at: float = 0.0
    socials: tuple[Social, ...] = ()
    # News and banners came from the CN server because the chosen one has none yet (global before launch).
    fallback: bool = False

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


def _get(get, server: Server, endpoint, params, proxies):
    try:
        response = get(f"{server.hyp_api}/{endpoint}", params=params, timeout=TIMEOUT, proxies=proxies)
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


def parse(basic_info, game_content, *, game_id=CN.game_id, now=None) -> HomeContent:
    """Build HomeContent from getAllGameBasicInfo and getGameContent payloads, skipping malformed parts."""
    background = theme = video = ""
    for game in basic_info.get("game_info_list") or ():
        if not isinstance(game, dict) or (game.get("game") or {}).get("id") != game_id:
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
    socials = []
    for item in content.get("social_media_list") or ():
        if not isinstance(item, dict):
            continue
        icon = _image_url(item.get("icon"))
        links = tuple(SocialLink(entry["title"].strip(), _url(entry.get("link")))
                      for entry in item.get("links") or ()
                      if isinstance(entry, dict) and isinstance(entry.get("title"), str)
                      and entry["title"].strip() and _url(entry.get("link")))
        if icon and links:
            note = item.get("red_dot_content") if isinstance(item.get("red_dot_content"), str) else ""
            socials.append(Social(icon, links, note.strip(), item.get("enable_red_dot") is True))
    return HomeContent(background, theme, video, tuple(banners), tuple(posts),
                       time.time() if now is None else now, tuple(socials))


def fetch(server: Server = CN, language="zh-cn", *, get=None, proxies=None) -> HomeContent:
    """Ask the server's HoYoPlay for the current content in language. Raises ContentError."""
    if get is None:
        if not NETWORK_ENABLED:
            raise ContentError("网络访问已关闭")
        import requests
        get = requests.get
    query = {"launcher_id": server.launcher_id, "language": language, "game_id": server.game_id}
    basic = _get(get, server, "getAllGameBasicInfo", query, proxies)
    content = _get(get, server, "getGameContent", query, proxies)
    return parse(basic, content, game_id=server.game_id)


# ── Disk cache ───────────────────────────────────────────────────────────────

def cache_dir():
    from utils import paths
    return os.path.join(paths.cache_dir(), "home")


def _content_path(folder, server: Server, language):
    """One cached copy per server and language; images are shared (most URLs are the same)."""
    return os.path.join(folder, f"content-{server.id}-{language}.json")


def save(content: HomeContent, folder=None, *, server: Server = CN, language="zh-cn"):
    folder = folder or cache_dir()
    os.makedirs(folder, exist_ok=True)
    data = {"format": CACHE_FORMAT, **asdict(content)}
    target = _content_path(folder, server, language)
    temporary = target + ".tmp"
    with open(temporary, "w", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False)
    os.replace(temporary, target)


def load(folder=None, *, server: Server = CN, language="zh-cn") -> HomeContent | None:
    """The cached content for server and language, or None when there is none or it can't be read."""
    try:
        with open(_content_path(folder or cache_dir(), server, language), "r", encoding="utf-8") as stream:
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
            socials=tuple(
                Social(_url(s["icon"]), tuple(SocialLink(l["title"], _url(l["link"])) for l in s["links"]
                                              if _url(l.get("link"))),
                       s.get("note", ""), s.get("highlight") is True)
                for s in data.get("socials", ()) if _url(s.get("icon"))),
            fallback=data.get("fallback") is True,
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def stale(content: HomeContent | None, now=None) -> bool:
    now = time.time() if now is None else now
    return content is None or now - content.fetched_at >= REFRESH_SECONDS or content.fetched_at > now


def image_path(url, folder=None):
    """Where the image for url is cached (whether or not it exists yet)."""
    suffix = os.path.splitext(urlsplit(url).path)[1].lower()
    if suffix not in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".webm"):
        suffix = ".img"
    name = hashlib.sha256(url.encode("utf-8")).hexdigest()[:32] + suffix
    return os.path.join(folder or cache_dir(), "images", name)


def _looks_like_image(head):
    return head.startswith(_IMAGE_SIGNATURES) or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")


def _download(url, *, max_bytes, looks_right, what, get=None, proxies=None, folder=None) -> str:
    """Cache the file at url and return its path (reusing a cached copy). Raises ContentError."""
    if not _url(url):
        raise ContentError(f"不是有效的{what}地址：{url!r}")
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
                    if size > max_bytes:
                        raise ContentError(f"{what}过大")
                    stream.write(chunk)
        with open(temporary, "rb") as stream:
            if not looks_right(stream.read(16)):
                raise ContentError(f"下载的内容不是{what}")
        os.replace(temporary, target)
    except ContentError:
        _remove(temporary)
        raise
    except Exception as error:
        _remove(temporary)
        raise ContentError(str(error)) from error
    return target


def download_image(url, *, get=None, proxies=None, folder=None) -> str:
    return _download(url, max_bytes=MAX_IMAGE_BYTES, looks_right=_looks_like_image, what="图片",
                     get=get, proxies=proxies, folder=folder)


def download_video(url, *, get=None, proxies=None, folder=None) -> str:
    """The video background (a WebM file, about 4 MB today); only fetched when the user turns it on."""
    return _download(url, max_bytes=MAX_VIDEO_BYTES, looks_right=lambda head: head.startswith(_WEBM_SIGNATURE),
                     what="视频", get=get, proxies=proxies, folder=folder)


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
    video_path: str = ""


def _without_news(content):
    return not (content.banners or content.posts or content.socials)


def _fetch_with_fallback(server, language, get, proxies):
    """The server's content; when it has no news yet (global before launch), news, banners and social
    links come from CN in the same language while the server's own art is kept."""
    content = fetch(server, language, get=get, proxies=proxies)
    if server is CN or not _without_news(content):
        return content
    try:
        cn = fetch(CN, language, get=get, proxies=proxies)
    except ContentError:
        return content
    if _without_news(cn):
        return content
    art = content if content.background else cn
    return HomeContent(art.background, art.theme, art.video, cn.banners, cn.posts, content.fetched_at,
                       cn.socials, fallback=True)


def _all_cached_urls(folder, video):
    """Every image (and, when wanted, video) a cached copy refers to, so pruning keeps other languages'."""
    urls = set()
    try:
        names = os.listdir(folder)
    except OSError:
        return urls
    for name in names:
        if not (name.startswith("content-") and name.endswith(".json")):
            continue
        try:
            with open(os.path.join(folder, name), "r", encoding="utf-8") as stream:
                data = json.load(stream)
            urls.update(filter(None, (data.get("background"), data.get("theme"))))
            urls.update(banner.get("image") for banner in data.get("banners", ()))
            urls.update(social.get("icon") for social in data.get("socials", ()))
            if video:
                urls.add(data.get("video"))
        except (OSError, ValueError, AttributeError, TypeError):
            continue
    urls.discard(None)
    return urls


def refresh(*, server: Server = CN, language="zh-cn", force=False, video=False, get=None, proxies=None,
            folder=None) -> Refresh:
    """Load the cache for server and language, fetch new content if it's stale (or forced), cache the
    images (and the video background when video is True). Never raises."""
    cached = load(folder, server=server, language=language)
    content, fresh, error = cached, False, ""
    if force or stale(cached):
        try:
            content = _fetch_with_fallback(server, language, get, proxies)
            fresh = True
        except ContentError as failure:
            error = str(failure)
    if content is None:
        return Refresh(None, False, error or "没有可用的内容")
    images = {}
    for url in (content.background, content.theme, *(banner.image for banner in content.banners),
                *(social.icon for social in content.socials)):
        if not url or url in images:
            continue
        try:
            images[url] = download_image(url, get=get, proxies=proxies, folder=folder)
        except ContentError as failure:
            error = error or f"图片下载失败：{failure}"
    video_path = ""
    if video and content.video:
        try:
            video_path = download_video(content.video, get=get, proxies=proxies, folder=folder)
        except ContentError as failure:
            error = error or f"视频下载失败：{failure}"
    if fresh:
        try:
            root = folder or cache_dir()
            save(content, root, server=server, language=language)
            _remove(os.path.join(root, "content.json"))  # The single cache file before CACHE_FORMAT 3.
            prune_images([*images, content.video if video_path else "", *_all_cached_urls(root, video)], root)
        except OSError as failure:
            error = error or f"无法写入缓存：{failure}"
    return Refresh(content, fresh, error, images, video_path)
