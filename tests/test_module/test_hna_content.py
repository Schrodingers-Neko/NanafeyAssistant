from unittest.mock import Mock

import pytest

from module.hna import content, servers

GAME = {"id": servers.CN.game_id, "biz": "abc_cn"}
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32


def basic_info(background="https://cdn.example/bg.webp"):
    return {"game_info_list": [
        {"game": {"id": "other"}, "backgrounds": [{"background": {"url": "https://cdn.example/wrong.png"}}]},
        {"game": GAME, "backgrounds": [{
            "background": {"url": background}, "theme": {"url": "https://cdn.example/theme.webp"},
            "video": {"url": "https://cdn.example/bg.webm"}, "type": "BACKGROUND_TYPE_VIDEO"}]},
    ]}


def game_content():
    return {"content": {"game": GAME, "banners": [
        {"image": {"url": "https://cdn.example/b1.png", "link": "https://www.miyoushe.com/hna/article/1"}},
        {"image": {"url": "javascript:alert(1)", "link": "https://x"}},
        {"image": None},
    ], "posts": [
        {"type": "POST_TYPE_INFO", "title": " 「幸福测试」启动器常见问题说明 ", "link": "https://www.miyoushe.com/hna/article/2",
         "date": "11/23"},
        {"type": "POST_TYPE_ACTIVITY", "title": "活动", "link": "file:///C:/evil", "date": "11/25"},
        {"type": "POST_TYPE_UNKNOWN", "title": "skip"},
        {"type": "POST_TYPE_ANNOUNCE", "title": ""},
    ], "social_media_list": [
        {"icon": {"url": "https://cdn.example/help.png"}, "enable_red_dot": True, "red_dot_content": " 测试反馈 ",
         "links": [{"title": "幸福测试小助手", "link": "https://help.example/"}, {"title": "坏链接", "link": "file:///x"}]},
        {"icon": {"url": "https://cdn.example/none.png"}, "links": []},
    ]}}


def response(data, status=200):
    return Mock(status_code=status, json=Mock(return_value=data))


def api(basic=None, details=None):
    """requests.get stand-in for the two API calls."""
    def get(url, params=None, **kwargs):
        server = servers.GLOBAL if "hoyoverse" in url else servers.CN
        assert params["launcher_id"] == server.launcher_id and params["game_id"] == server.game_id
        if url.endswith("getAllGameBasicInfo"):
            return response({"retcode": 0, "data": basic or basic_info()})
        return response({"retcode": 0, "data": details or game_content()})
    return Mock(side_effect=get)


def test_parse_keeps_only_this_game_and_safe_links():
    home = content.parse(basic_info(), game_content(), now=5)
    assert home.background == "https://cdn.example/bg.webp" and home.theme.endswith("theme.webp")
    assert home.banners == (content.Banner("https://cdn.example/b1.png", "https://www.miyoushe.com/hna/article/1"),)
    assert [post.title for post in home.posts] == ["「幸福测试」启动器常见问题说明", "活动"]
    assert home.posts_of("POST_TYPE_ACTIVITY")[0].link == ""  # file:// is never opened.
    assert home.fetched_at == 5 and not home.empty
    assert home.socials == (content.Social("https://cdn.example/help.png",
                                           (content.SocialLink("幸福测试小助手", "https://help.example/"),),
                                           "测试反馈", True),)


def test_fetch_reports_api_failures():
    get = Mock(return_value=response({"retcode": -1, "message": "bad"}))
    with pytest.raises(content.ContentError, match="retcode -1"):
        content.fetch(get=get)
    with pytest.raises(content.ContentError):
        content.fetch(get=Mock(side_effect=OSError("offline")))


def test_cache_round_trip_and_staleness(tmp_path):
    home = content.parse(basic_info(), game_content(), now=1000)
    content.save(home, str(tmp_path))
    assert content.load(str(tmp_path)) == home
    assert content.stale(home, now=1000 + content.REFRESH_SECONDS)
    assert not content.stale(home, now=1001)
    assert content.stale(home, now=10)  # A clock that went backwards refreshes.
    (tmp_path / "content-cn-zh-cn.json").write_text("{broken", encoding="utf-8")
    assert content.load(str(tmp_path)) is None


def image_get(payload=PNG, status=200):
    reply = Mock(status_code=status)
    reply.__enter__ = Mock(return_value=reply)
    reply.__exit__ = Mock(return_value=False)
    reply.iter_content = Mock(return_value=[payload])
    return Mock(return_value=reply)


def test_images_are_checked_cached_and_pruned(tmp_path):
    folder = str(tmp_path)
    path = content.download_image("https://cdn.example/a.png", get=image_get(), folder=folder)
    assert open(path, "rb").read() == PNG
    again = Mock()
    assert content.download_image("https://cdn.example/a.png", get=again, folder=folder) == path
    again.assert_not_called()

    with pytest.raises(content.ContentError, match="不是图片"):
        content.download_image("https://cdn.example/page.png", get=image_get(b"<html>"), folder=folder)
    with pytest.raises(content.ContentError):
        content.download_image("file:///C:/x.png", folder=folder)
    assert not list((tmp_path / "images").glob("*.part"))

    content.prune_images([], folder)
    assert not (tmp_path / "images").exists() or not list((tmp_path / "images").iterdir())


def test_refresh_keeps_last_good_copy_when_offline(tmp_path, monkeypatch):
    folder = str(tmp_path)
    monkeypatch.setattr(content, "download_image", lambda url, **kwargs: f"/cache/{url[-6:]}")
    first = content.refresh(get=api(), folder=folder)
    assert first.fresh and not first.error and first.content.banners
    assert set(first.images) >= {first.content.background, first.content.banners[0].image}

    offline = Mock(side_effect=OSError("offline"))
    second = content.refresh(force=True, get=offline, folder=folder)
    assert not second.fresh and "offline" in second.error
    assert second.content.posts == first.content.posts

    assert content.refresh(force=True, get=offline, folder=str(tmp_path / "empty")).content is None


def test_fresh_cache_is_not_refetched(tmp_path, monkeypatch):
    monkeypatch.setattr(content, "download_image", lambda url, **kwargs: "/cache/x")
    content.refresh(get=api(), folder=str(tmp_path))
    get = Mock()
    assert content.refresh(get=get, folder=str(tmp_path)).content is not None
    get.assert_not_called()


WEBM = b"\x1a\x45\xdf\xa3" + b"\0" * 32


def test_video_is_checked_and_only_fetched_when_asked(tmp_path, monkeypatch):
    folder = str(tmp_path)
    path = content.download_video("https://cdn.example/bg.webm", get=image_get(WEBM), folder=folder)
    assert path.endswith(".webm") and open(path, "rb").read() == WEBM
    with pytest.raises(content.ContentError, match="不是视频"):
        content.download_video("https://cdn.example/other.webm", get=image_get(PNG), folder=folder)

    monkeypatch.setattr(content, "download_image", lambda url, **kwargs: "/cache/img")
    videos = []
    monkeypatch.setattr(content, "download_video", lambda url, **kwargs: videos.append(url) or "/cache/bg.webm")
    assert content.refresh(get=api(), folder=str(tmp_path / "a")).video_path == ""
    assert videos == []
    assert content.refresh(force=True, video=True, get=api(), folder=str(tmp_path / "a")).video_path == "/cache/bg.webm"
    assert videos == ["https://cdn.example/bg.webm"]


def test_cache_is_kept_per_server_and_language(tmp_path):
    home = content.parse(basic_info(), game_content(), now=1000)
    content.save(home, str(tmp_path), server=servers.CN, language="en-us")
    assert content.load(str(tmp_path), server=servers.CN, language="en-us") == home
    assert content.load(str(tmp_path), server=servers.CN, language="zh-cn") is None
    assert content.load(str(tmp_path), server=servers.GLOBAL, language="en-us") is None


def test_global_without_news_falls_back_to_cn_news_but_keeps_its_art(tmp_path, monkeypatch):
    monkeypatch.setattr(content, "download_image", lambda url, **kwargs: "/cache/x")
    global_game = {"id": servers.GLOBAL.game_id, "biz": "abc_global"}
    global_basic = {"game_info_list": [{"game": global_game, "backgrounds": [
        {"background": {"url": "https://cdn.example/global-bg.webp"}}]}]}
    calls = []

    def get(url, params=None, **kwargs):
        calls.append((url.split("/")[2], params["language"]))
        if "hoyoverse" in url:
            data = global_basic if url.endswith("getAllGameBasicInfo") else {"content": {"game": global_game}}
        else:
            data = basic_info() if url.endswith("getAllGameBasicInfo") else game_content()
        return response({"retcode": 0, "data": data})

    result = content.refresh(server=servers.GLOBAL, language="ja-jp", get=get, folder=str(tmp_path))
    home = result.content
    assert home.fallback and home.background == "https://cdn.example/global-bg.webp"
    assert home.banners and home.posts  # From CN, in the same language.
    assert {language for _, language in calls} == {"ja-jp"}
    assert content.load(str(tmp_path), server=servers.GLOBAL, language="ja-jp").fallback
