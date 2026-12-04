"""The browser captcha page (module.hoyo.captcha): parsing, answering, and a real round trip on 127.0.0.1."""
import base64
import json
import threading
import urllib.error
import urllib.request

import pytest

from module.hoyo import captcha

V3 = json.dumps({"session_id": "s1", "mmt_type": 1,
                 "data": json.dumps({"success": 1, "gt": "gt1", "challenge": "ch1", "new_captcha": 1})})
V4 = json.dumps({"session_id": "s2", "mmt_type": 2, "data": {"captcha_id": "cid", "risk_type": "slide"}})


def test_the_aigis_header_is_read_for_both_geetest_versions():
    v3 = captcha.parse_aigis(V3)
    assert (v3.version, v3.session_id, v3.gt, v3.challenge, v3.success) == (3, "s1", "gt1", "ch1", True)
    v4 = captcha.parse_aigis(V4, oversea=True)
    assert (v4.version, v4.gt, v4.risk_type, v4.oversea) == (4, "cid", "slide", True)
    for broken in ("", "not json", json.dumps({"session_id": "x"}), json.dumps({"data": {"gt": "g"}})):
        assert captcha.parse_aigis(broken) is None


def test_the_answer_carries_the_session_and_the_result():
    v3 = captcha.parse_aigis(V3)
    header = captcha.aigis_answer(v3, {"geetest_challenge": "ch1", "geetest_validate": "val"})
    session, encoded = header.split(";", 1)
    assert session == "s1" and json.loads(base64.b64decode(encoded)) == {
        "geetest_challenge": "ch1", "geetest_validate": "val", "geetest_seccode": "val|jordan"}


def test_the_page_names_the_right_script_and_server():
    v3 = captcha.page_html(captcha.parse_aigis(V3))
    assert captcha.GEETEST_V3 in v3 and '"gt": "gt1"' in v3 and captcha.API_SERVER_CN in v3
    v4 = captcha.page_html(captcha.parse_aigis(V4, oversea=True), language="en_US")
    assert captcha.GEETEST_V4 in v4 and captcha.API_SERVER_V4_OVERSEA in v4 and "Please complete" in v4


def _post(url, value):
    request = urllib.request.Request(url, json.dumps(value).encode(), {"Content-Type": "application/json"})
    return urllib.request.urlopen(request, timeout=5).read()


def test_a_round_trip_through_the_local_page():
    page = captcha.CaptchaPage(captcha.parse_aigis(V3))
    assert page.url.startswith("http://127.0.0.1:")
    assert b"initGeetest" in urllib.request.urlopen(page.url, timeout=5).read()
    with pytest.raises(urllib.error.HTTPError):  # Only the page's own path answers.
        urllib.request.urlopen(page.url.rsplit("/", 2)[0] + "/other/", timeout=5)
    result = {}
    waiter = threading.Thread(target=lambda: result.update(value=page.wait(timeout=5)))
    waiter.start()
    _post(page.url + "result", {"geetest_challenge": "ch1", "geetest_validate": "val", "geetest_seccode": "s"})
    waiter.join(5)
    assert result["value"]["geetest_validate"] == "val" and page.outcome == "solved"
    with pytest.raises(OSError):  # Closed after the answer.
        urllib.request.urlopen(page.url, timeout=2)


def test_a_failed_or_cancelled_captcha_gives_nothing():
    page = captcha.CaptchaPage(captcha.parse_aigis(V3))
    threading.Timer(0.2, lambda: _post(page.url + "result", {"error": 1})).start()
    assert page.wait(timeout=5) is None and page.outcome == "error"
    page = captcha.CaptchaPage(captcha.parse_aigis(V3))
    threading.Timer(0.2, lambda: _post(page.url + "result", {"geetest_challenge": "ch1"})).start()
    assert page.wait(timeout=5) is None and page.outcome == "unsolved"
    page = captcha.CaptchaPage(captcha.parse_aigis(V4))
    assert page.wait(cancelled=lambda: True, timeout=5) is None and page.outcome == "cancelled"
    page = captcha.CaptchaPage(captcha.parse_aigis(V4))
    assert page.wait(timeout=0, step=0.01) is None and page.outcome == "timeout"
