import os
import threading

import pytest

from flywheel_tuner import config
from flywheel_tuner.server import make_server
from flywheel_tuner.store import Store

sync_api = pytest.importorskip("playwright.sync_api")


LOG = """window.L=[];for(const n of ['pointerdown','pointerup','pointerout','pointercancel','blur','scroll'])addEventListener(n,e=>L.push([n,Math.round(performance.now()),e.target?.dataset?.plan||e.target?.id||e.target?.tagName,Math.round(scrollY),Math.round(e.clientY||0)]),true);
document.addEventListener('DOMContentLoaded',()=>{const t=document.getElementById('toast');new MutationObserver(()=>L.push(['toast',Math.round(performance.now()),t.textContent])).observe(t,{childList:true});for(const b of document.querySelectorAll('[data-plan=holds]'))new MutationObserver(()=>L.push(['attr',Math.round(performance.now()),b.className,b.disabled])).observe(b,{attributes:true});
const Z=new Map(),o=new ResizeObserver(es=>{for(const e of es){const h=Math.round(e.contentRect.height),q=Z.get(e.target);Z.set(e.target,h);if(q!==undefined&&q!=h&&q&&h)L.push(['size',Math.round(performance.now()),e.target.tagName+'#'+e.target.id+'.'+e.target.className,q,h,e.target.textContent.slice(0,60)])}});for(const e of document.querySelectorAll('main *'))o.observe(e);new MutationObserver(ms=>{for(const m of ms)for(const n of m.addedNodes)if(n.nodeType==1){o.observe(n);for(const c of n.querySelectorAll('*'))o.observe(c)}}).observe(document.querySelector('main'),{childList:true,subtree:true})})"""


@pytest.fixture
def page():
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        page = browser.new_page()
        page.set_default_timeout(8000)
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.on("dialog", lambda d: d.accept())
        page.add_init_script(LOG)
        yield page
        print(page.evaluate("[innerWidth,innerHeight,scrollY,document.activeElement.id,document.querySelector('[data-plan=holds]').getBoundingClientRect().y,document.getElementById('toast').textContent,document.getElementById('l-speeds')?.value,L.slice(-60)]"))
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


def push(robot):
    robot.push(config.merge(config.DEFAULT, {"name": "match", "gains": {"kP": 0.002}, "feedforward": {"kV": 1.9e-4}}))


def fits(page):
    return page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def hold(page, selector):
    # The page moves for 0.34 s after a change.
    page.wait_for_timeout(500)
    page.locator(selector + ":enabled").hover()
    page.mouse.down()
    page.wait_for_timeout(900)
    page.mouse.up()


class Offline:
    url = "http://robot"
    sent = None

    def state(self, since=0):
        return {"online": False, "message": "setup error: no motor flywheel"}

    def config(self):
        return self.sent or config.DEFAULT

    def push(self, c, save=True):
        self.sent = c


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
    page.goto(s.url + "/#drive")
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
    page.get_by_text("No recordings", exact=True).wait_for()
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
