import pytest
from starlette.testclient import TestClient

from reader import db, devices
from reader.web import create_app

NOW = 1_800_000_000.0
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1"
KINDLE = "Mozilla/5.0 (X11; Linux armv7l) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/75.0 Safari/537.36 Kindle/5.20"


@pytest.fixture
def client(con):
    with TestClient(create_app(db.connect), follow_redirects=False) as c:
        yield c


def test_code_format(con):
    code = devices.new_code(con, NOW)
    assert len(code) == 6 and code.isdigit()
    stored = con.execute("select code_hash from login_code").fetchone()[0]
    assert code not in stored


def test_s90_login(con):
    token = devices.login(con, devices.new_code(con, NOW), IPHONE, NOW + 599)
    device = devices.device_by_token(con, token)
    assert (device["name"], device["kind"]) == ("iPhone", "phone")
    assert token not in device["token_hash"]


@pytest.mark.parametrize("agent, name, kind", [
    (IPHONE, "iPhone", "phone"), (KINDLE, "Kindle", "kindle"),
    ("Mozilla/5.0 (X11; Linux armv7l) AppleWebKit/537.36 Chrome/75.0 Safari/537.36", "Kindle", "kindle"),
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Safari/605.1.15", "Mac", "computer"),
    ("Mozilla/5.0 (Linux; Android 16; Pixel 9) Mobile Safari/537.36", "Android", "phone"),
    ("", "Компьютер", "computer")])
def test_device_kind(agent, name, kind):
    assert devices.describe(agent) == (name, kind)


def test_s91_wrong_code(con):
    code = devices.new_code(con, NOW)
    wrong = f"{(int(code) + 1) % 1_000_000:06d}"
    with pytest.raises(devices.BadCode, match="^Код не подошёл. Проверьте его на Mac mini.$"):
        devices.login(con, wrong, IPHONE, NOW)
    assert devices.login(con, code, IPHONE, NOW)


OLD = "^Код устарел. Получите новый на Mac mini и введите его.$"


def test_s91_expired_code(con):
    code = devices.new_code(con, NOW)
    with pytest.raises(devices.BadCode, match=OLD):
        devices.login(con, code, IPHONE, NOW + 601)


def test_code_dies_after_five_attempts(con):
    code = devices.new_code(con, NOW)
    for _ in range(5):
        with pytest.raises(devices.BadCode):
            devices.login(con, "x", IPHONE, NOW)
    with pytest.raises(devices.BadCode, match=OLD):
        devices.login(con, code, IPHONE, NOW)


def test_code_works_once_and_new_code_replaces_old(con):
    first, second = devices.new_code(con, NOW), devices.new_code(con, NOW)
    if first != second:
        with pytest.raises(devices.BadCode):
            devices.login(con, first, IPHONE, NOW)
    devices.login(con, second, IPHONE, NOW)
    with pytest.raises(devices.BadCode, match=OLD):
        devices.login(con, second, IPHONE, NOW)


def test_s90_login_sets_cookie(con, client):
    import time
    r = client.post("/login", data={"code": devices.new_code(con, time.time())}, headers={"user-agent": IPHONE})
    assert (r.status_code, r.headers["location"]) == (303, "/")
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and f"max-age={400 * 86400}" in cookie
    assert client.get("/").status_code == 200


def test_s91_login_page_names_reason(client):
    r = client.post("/login", data={"code": "123456"})
    assert r.status_code == 400
    assert "Код устарел. Получите новый на Mac mini и введите его." in r.text


def test_kindle_can_be_chosen_by_hand(con, client):
    import time
    client.post("/login", data={"code": devices.new_code(con, time.time()), "kindle": "1"}, headers={"user-agent": "?"})
    assert con.execute("select kind, name from device").fetchone()[:] == ("kindle", "Kindle")


def test_every_route_needs_login(client):
    for route in client.app.routes:
        if route.path in ("/login", "/static", "/ping"):
            continue
        path = route.path.replace("{book:int}", "1").replace("{n:int}", "1").replace("{id:int}", "1")
        for method in route.methods - {"HEAD"}:
            r = client.request(method, path)
            assert (r.status_code, r.headers.get("location")) == (303, "/login"), (method, path)


@pytest.fixture
def phone(con, client):
    client.cookies.set("reader_device", devices.login(con, devices.new_code(con, NOW), IPHONE, NOW))
    return client


def test_s96_removed_device_must_login(con, phone):
    other = devices.login(con, devices.new_code(con, NOW), KINDLE, NOW)
    row = devices.device_by_token(con, other)
    page = phone.get(f"/devices/{row['id']}/delete").text
    assert "Отключить Kindle?" in page and "Для нового входа понадобится код с Mac mini." in page
    assert phone.post(f"/devices/{row['id']}/delete").headers["location"] == "/devices"
    assert devices.device_by_token(con, other) is None
    text = phone.get("/devices").text
    assert "Это устройство" in text and "Kindle" not in text


def test_post_from_other_origin_is_refused(con, phone):
    device = con.execute("select id from device").fetchone()[0]
    r = phone.post(f"/devices/{device}/delete", headers={"origin": "http://testserver:8770"})
    assert r.status_code == 403
    assert con.execute("select count(*) from device").fetchone()[0] == 1
    assert phone.post(f"/devices/{device}/delete", headers={"origin": "http://testserver"}).status_code == 303
