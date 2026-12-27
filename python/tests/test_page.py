import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from mosso import __version__, config
from mosso.autotune import AutoTune
from mosso.server import make_server
from mosso.store import Store

if os.environ.get("CI"):
    import playwright.sync_api as sync_api
else:
    sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def page():
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        page = browser.new_page()
        page.set_default_timeout(8000)
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.on("dialog", lambda d: d.accept())
        yield page
        print("last message:", page.evaluate("document.querySelector('#toast')?.textContent"))
        browser.close()
        assert not page.errors


@pytest.fixture
def serve(tmp_path):
    servers = []

    def start(url):
        s = make_server(Store(tmp_path / "runs"), 0, url)
        servers.append(s)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        s.url = f"http://127.0.0.1:{s.server_address[1]}"
        return s

    yield start
    for s in servers:
        s.shutdown()
        s.server_close()


MATCH = {"name": "match", "gains": {"kP": 0.002}, "feedforward": {"kV": 1.9e-4}, "meta": {"evidence": "measured"}}


def push(robot):
    robot.push(config.merge(config.DEFAULT, MATCH))


def fits(page):
    return page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def hold(page, selector):
    # the page moves for 0.34 s after a change.
    page.wait_for_timeout(500)
    page.locator(selector + ":enabled").hover()
    page.mouse.down()
    page.wait_for_timeout(900)
    page.mouse.up()


class Weak:
    url = "http://robot"

    def state(self, since=0):
        return {"online": True, "mode": "idle", "message": "ready", "segment": "", "saving": False, "lastRun": "", "loopMs": 9, "next": 1, "rows": [[1, 0, 0, 0, 11.4]]}

    def config(self):
        return config.new("my-motor", 1.0, 3000, 100, free_rpm=4000)

    setup = config


def test_weak_battery_and_own_motor(page, serve):
    s = serve("http://127.0.0.1:9")
    s.app.robot = Weak()
    page.goto(s.url)
    page.get_by_text("The battery is weak").wait_for()
    page.get_by_text("The robot has an old mosso version").wait_for()
    assert page.locator("#a-go").is_disabled()
    page.click("#setup-open")
    page.locator("#setup[open]").wait_for()
    assert page.locator("#c-motor").input_value() == "my-motor"
    page.locator("label[for=c-max] + .tip button").hover()
    page.get_by_role("tooltip").filter(has_text="not in ticks per second").wait_for()
    page.select_option("#c-motor", "gobilda-5203-6000")
    assert page.locator("#c-free").input_value() == "6000" and page.locator("#c-odd").is_hidden()
    page.fill("#c-free", "2800")
    assert page.locator("#c-odd").is_visible() and page.locator("#c-warn").is_visible()
    page.select_option("#c-motor", "my-motor")
    assert page.locator("#c-warn").is_hidden()
    page.click("#c-add")
    assert page.locator("#c-warn").is_visible() and page.locator("#c-motors .seg").count() == 2


class Offline:
    url = "http://robot"
    sent = None

    def state(self, since=0):
        return {"online": False, "message": "setup error: no motor flywheel"}

    def config(self):
        return self.sent or config.DEFAULT

    setup = config

    def push(self, c, save=True):
        self.sent = c


def test_robot_without_mosso(page, serve):
    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"<html>404</html>")

        def log_message(self, *a):
            pass

    other = HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=other.serve_forever, daemon=True).start()
    page.goto(serve(f"http://127.0.0.1:{other.server_address[1]}").url)
    page.locator("#s-error").get_by_text("The robot has no mosso code").wait_for()
    page.get_by_text("install the robot project", exact=True).wait_for()
    assert page.locator("#setup-early").is_disabled()
    other.shutdown()


def test_tuned_page_shows_the_warnings(page, serve):
    s = serve("http://127.0.0.1:9")
    s.app.robot = Weak()
    d = s.app.store.root / "r1"
    d.mkdir(parents=True)
    robust = {"median": {"overshoot": 0.01, "steady_error": 0.01}, "fail_share": 0.4, "score": 1.0}
    (d / "result.json").write_text(json.dumps({"id": "r1", "config": config.DEFAULT, "data": [], "model": {"confidence": "low"}, "chosen": "a", "measured": None,
                                               "shooting": [], "candidates": {"a": {"robust": robust}}, "warnings": ["the motor cannot hold 5900 RPM"]}))
    s.app.auto = AutoTune(s.app.store, s.app.robot)
    page.goto(s.url)
    page.locator("#run-title:visible").wait_for()
    s.app.auto.status.update(done=True, result="r1")
    page.locator("#t-done").get_by_text("The motor cannot hold 5900 RPM").wait_for()


def test_error_is_above_an_open_window(page, serve):
    s = serve("http://127.0.0.1:9")
    s.app.robot = Tuned()
    page.goto(s.url)
    page.click("#setup-open")
    page.fill("#c-motors input", "")
    page.click("#c-send")
    page.get_by_text("enter a motor name").wait_for()
    page.wait_for_timeout(600)
    assert page.locator("#toast").evaluate("""e => {
        e.style.pointerEvents = 'auto';
        const b = e.getBoundingClientRect();
        return document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2) == e;
    }""")


def test_speed_loss_is_checked_in_percent(page, serve):
    s = serve("http://127.0.0.1:9")
    page.goto(s.url + "/#recordings")
    page.evaluate("document.querySelector('#tune-from').showModal()")
    page.locator("#tune-from summary").click()
    page.fill("#t-drop", "60")
    page.click("#t-go")
    page.get_by_text("not more than 50 %").wait_for()
    assert page.locator("#tune-from[open]").count() == 1


def test_long_speed_limit_is_rounded(page, serve):
    s = serve("http://127.0.0.1:9")
    s.app.robot = Weak()
    s.app.robot.config = s.app.robot.setup = lambda: {**config.new("gobilda-5203-6000", 1.1), "limits": {"maxRpm": 5280.000000000001, "maxPower": 1.0}}
    page.goto(s.url)
    page.locator("#b-max", has_text="5280 RPM").wait_for()
    page.click("#setup-open")
    page.locator("#setup[open]").wait_for()
    assert page.locator("#c-max").input_value() == "5280"


class Turning(Weak):
    def state(self, since=0):
        return {**super().state(), "mode": "run", "segment": "shoot 1/2", "next": since + 1, "rows": [[since, 2500, 2500, 0.5, 12.8]]}


class Tuned(Weak):
    def __init__(self):
        self.mode, self.sent = "idle", []

    def state(self, since=0):
        return {**super().state(), "version": __version__, "mode": self.mode, "rows": [[since, 0, 0, 0, 12.8]]}

    def config(self):
        return config.merge(config.DEFAULT, MATCH)

    setup = config

    def command(self, cmd, **k):
        self.sent.append(cmd)
        if cmd == "start":
            self.mode = "run"


def test_page_does_not_keep_a_different_device_alive(page, serve):
    s = serve("http://127.0.0.1:9")
    r = s.app.robot = Tuned()
    page.goto(s.url + "/#drive")
    hold(page, "[data-plan=validate]")
    page.wait_for_timeout(2500)
    r.sent.clear()
    page.wait_for_timeout(500)
    assert "beat" in r.sent
    r.mode = "idle"
    page.wait_for_timeout(500)
    r.sent.clear()
    r.mode = "spin"
    page.wait_for_timeout(500)
    assert not r.sent


def test_no_target_line_in_a_power_test(page, serve):
    s = serve("http://127.0.0.1:9")
    s.app.robot = Turning()
    s.app.robot.state = lambda since=0: {**Turning.state(s.app.robot, since), "rows": [[since, 0, 900, 0.3, 12.8]]}
    page.goto(s.url + "/#drive")
    page.wait_for_function("vel.data[0].length > 2")
    assert page.evaluate("vel.data[1].every(v => v === null) && vel.data[2].at(-1) == 900")


def test_speed_shows_one_time_on_drive(page, serve):
    s = serve("http://127.0.0.1:9")
    s.app.robot = Turning()
    page.goto(s.url + "/#drive")
    page.locator("#dial b", has_text="2500").wait_for()
    page.locator(".meter").wait_for(state="hidden")
    page.locator("#gains").scroll_into_view_if_needed()
    page.locator(".meter").wait_for()
    page.goto(s.url + "/#library")
    page.locator(".meter").wait_for()


def test_short_window_shows_the_speed_and_next_speed(page, serve):
    s = serve("http://127.0.0.1:9")
    s.app.robot = Turning()
    page.set_viewport_size({"width": 1366, "height": 400})
    page.goto(s.url + "/#drive")
    page.wait_for_function("vel.data[0].length > 2")
    page.wait_for_timeout(300)
    assert page.locator(".meter").is_visible()
    page.set_viewport_size({"width": 1366, "height": 650})
    page.locator(".meter").wait_for(state="hidden")
    end = "e => e.getBoundingClientRect().bottom <= document.querySelector('.bar').getBoundingClientRect().top"
    assert page.locator("#l-stats").evaluate(end)
    s.app.auto = AutoTune(s.app.store, s.app.robot)
    s.app.auto.status.update(step="shoot", detail="shoot 1/2")
    page.goto(s.url + "/#tune")
    page.locator("#a-next").wait_for()
    page.wait_for_timeout(500)
    assert page.locator("#a-next").evaluate(end) and page.locator("#run-chart").evaluate(end)


def test_shooting_title_while_the_wheel_turns(page, serve):
    s = serve("http://127.0.0.1:1")
    s.app.robot = Turning()
    s.app.auto = AutoTune(s.app.store, s.app.robot)
    s.app.auto.status.update(step="shoot", wait={"kind": "shoot", "text": "Load balls."})
    page.goto(s.url)
    page.get_by_role("heading", name="wait, the flywheel still turns").wait_for()
    s.app.auto.status.update(wait=None)
    page.get_by_role("heading", name="shooting test").wait_for()


def test_escape_stops_auto_tune_while_the_motor_is_off(page, serve):
    s = serve("http://127.0.0.1:1")
    s.app.robot = Weak()
    s.app.robot.command = lambda **k: None
    s.app.auto = AutoTune(s.app.store, s.app.robot)
    s.app.auto.status.update(step="validate on the robot", detail="the motor starts in 4 s")
    page.goto(s.url)
    page.get_by_text("The motor starts in 4 s").wait_for()
    page.keyboard.press("Escape")
    page.get_by_text("Stop sent").wait_for()
    assert s.app.auto._stop


def test_escape_after_the_connection_drops(page, serve):
    s = serve("http://127.0.0.1:9")
    page.goto(s.url + "/#drive")
    page.wait_for_function("document.querySelector('#b-title').textContent == 'robot is not connected'")
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    assert page.locator("#toast").text_content() == ""
    page.evaluate("feed.sent = performance.now()")
    page.keyboard.press("Escape")
    page.get_by_text("Press STOP on the Driver Station").wait_for()


def test_bar_does_not_flicker_when_the_program_stops(page, serve):
    s = serve("http://127.0.0.1:9")
    page.goto(s.url + "/#drive")
    page.route("**/api/**", lambda r: r.abort())
    text = "start it again: mosso serve"
    page.get_by_text(text, exact=True).wait_for()
    page.evaluate("new MutationObserver(() => (window.seen ??= []).push($('b-text').textContent)).observe($('b-text'), {childList: true})")
    page.wait_for_timeout(2000)
    assert set(page.evaluate("window.seen || []")) <= {text}
    assert page.locator("#b-text").text_content() == text


def test_wrong_motor_name_can_be_corrected(page, serve):
    s = serve("http://127.0.0.1:9")
    s.app.robot = Offline()
    page.goto(s.url)
    page.get_by_text("Setup error: no motor flywheel").first.wait_for()
    page.click("#setup-early:enabled")
    page.fill("#c-motors input", "shooter")
    page.click("#c-send")
    page.get_by_text("Setup sent").wait_for()
    assert s.app.robot.sent["hardware"]["motors"] == ["shooter"]


def test_drive_does_not_move_when_the_robot_answers(page, serve, robot):
    push(robot)
    wait = []
    page.route("**/api/robot/state*", lambda r: r.continue_() if wait is None else wait.append(r))
    page.goto(serve(robot.url).url + "/#drive")
    page.locator("#spin").wait_for()
    assert page.locator("#p-drive button[data-hold]:enabled").count() == 0
    height = page.locator("#p-drive").bounding_box()["height"]
    held, wait = wait, None
    for r in held:
        r.continue_()
    page.locator("[data-plan=holds]:enabled").wait_for()
    assert page.locator("#p-drive").bounding_box()["height"] == pytest.approx(height, abs=1)


@pytest.mark.parametrize("theme,width", [("dark", 1280), ("light", 390)])
def test_drive_and_library(page, serve, robot, theme, width):
    push(robot)
    s = serve(robot.url)
    page.set_viewport_size({"width": width, "height": 800})
    page.emulate_media(color_scheme=theme)
    for hash in ("tune", "drive", "library", "recordings"):
        page.goto(f"{s.url}/#{hash}")
        page.locator("main>section:visible h1:visible").wait_for()
        assert fits(page), hash
    page.goto(s.url + "/#tune")
    page.locator("#facts .tip").first.wait_for()
    # an animation holds the tips in the card.
    page.add_style_tag(content="#p-tune>div{transform:translateX(0)!important;animation:none!important}")
    assert fits(page)
    page.goto(s.url + "/#drive")
    page.locator("#dial").focus()
    page.keyboard.press("Shift+ArrowUp")
    assert page.locator("#dial").get_attribute("aria-valuenow") == "2505"
    page.locator("#gains summary").click()
    page.fill("#g-gains-kP", "0.003")
    page.click("#g-send:enabled")
    page.get_by_text("Gains sent").wait_for()
    assert robot.config()["meta"] == {} and robot.config()["gains"]["kP"] == 0.003
    page.click("#g-undo")
    page.get_by_text("The robot uses match").wait_for()
    assert robot.config() == config.merge(config.DEFAULT, MATCH)
    page.fill("#l-speeds", "abc")
    hold(page, "[data-plan=holds]")
    page.get_by_text("Enter speeds as numbers").wait_for()
    assert robot.state()["mode"] == "idle"
    page.fill("#l-speeds", "")
    hold(page, "[data-plan=characterize]")
    page.get_by_text("Test active").wait_for()
    page.click("#stop")
    page.locator("[data-plan=characterize]:enabled").wait_for()
    page.get_by_text("Stop sent").wait_for()
    page.goto(s.url + "/#recordings")
    page.click("#d-pull")
    page.locator("#d-list a").first.click()
    page.click("#v-del")
    page.get_by_text("no recordings", exact=True).wait_for()
    assert not s.app.store.raw_files()


@pytest.mark.parametrize("theme,width", [("light", 1280), ("dark", 390)])
def test_robot_page(page, robot, theme, width):
    push(robot)
    page.set_viewport_size({"width": width, "height": 800})
    page.emulate_media(color_scheme=theme)
    page.goto(robot.url + "/flywheel")
    page.get_by_text("Robot ready").wait_for()
    assert fits(page)
    hold(page, "[data-plan=characterize]")
    page.get_by_text("Test active").wait_for()
    page.keyboard.press("Escape")
    page.get_by_text("Stop sent").wait_for()
