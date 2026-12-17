"""End-to-end tests that drive the web interface in a headless browser.

These need Playwright and its Chromium build:

    pip install -r requirements.txt
    playwright install --with-deps chromium

They are skipped when Playwright is not installed.
"""

import asyncio
import shutil
import socket
import subprocess
import time
import uuid
from pathlib import Path

import pytest

pytest.importorskip("playwright")

from playwright.async_api import async_playwright, expect  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BINARY = ROOT / "tailon"
TIMEOUT = 10_000

# sockjs-client registers an "unload" handler, which current Chromium reports as a
# permissions policy violation. It comes from the library and is harmless.
IGNORED_CONSOLE_ERRORS = ("Permissions policy violation: unload is not allowed",)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for_port(port, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise RuntimeError(f"tailon did not start listening on port {port}")


def gawk_sandbox_supported():
    awk = shutil.which("awk")
    if not awk:
        return False
    res = subprocess.run([awk, "--sandbox", "BEGIN{}"], capture_output=True)
    return res.returncode == 0


class Tailon:
    def __init__(self, logdir, relative_root="/"):
        self.logdir = logdir
        self.relative_root = relative_root
        self.port = free_port()
        self.proc = None

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}{self.relative_root}"

    def start(self):
        cmd = [
            str(BINARY),
            "--bind", f"127.0.0.1:{self.port}",
            "--relative-root", self.relative_root,
            f"alias=app.log,{self.logdir}/app.log",
            f"alias=other.log,{self.logdir}/other.log",
        ]
        self.proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_for_port(self.port)

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(timeout=5)


def append(path, *lines):
    with open(path, "a") as fh:
        for line in lines:
            fh.write(line + "\n")


@pytest.fixture
def logdir(tmp_path):
    append(tmp_path / "app.log", *(f"startup line {i}" for i in range(20)))
    append(tmp_path / "other.log", "other file line")
    return tmp_path


@pytest.fixture(params=["/", "/tailon/"], ids=["root", "subpath"])
def tailon(request, logdir):
    if not BINARY.exists():
        pytest.skip(f"{BINARY} not built")
    server = Tailon(logdir, request.param)
    server.start()
    yield server
    server.stop()


@pytest.fixture
async def page():
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        page = await browser.new_page()
        page.console_errors = []

        def on_console(msg):
            if msg.type == "error" and not msg.text.startswith(IGNORED_CONSOLE_ERRORS):
                page.console_errors.append(msg.text)

        page.on("console", on_console)
        page.on("pageerror", lambda exc: page.console_errors.append(str(exc)))
        yield page
        await browser.close()


def log_view(page):
    return page.locator(".log-view")


async def open_page(page, tailon):
    await page.goto(tailon.url)
    await expect(log_view(page)).to_contain_text("startup line 19", timeout=TIMEOUT)


async def choose(page, select_id, option):
    await page.locator(f"#{select_id} .multiselect").click()
    await page.locator(f"#{select_id} .multiselect__option", has_text=option).first.click()


async def run_script(page, script):
    box = page.locator("input[name=script]")
    await box.fill(script)
    await box.press("Enter")


async def test_page_loads(page, tailon):
    await open_page(page, tailon)
    await expect(page.locator("#toolbar")).to_be_visible()
    assert page.console_errors == []


async def test_file_list(page, tailon):
    await open_page(page, tailon)
    await page.locator("#file-select .multiselect").click()
    options = page.locator("#file-select .multiselect__option")
    await expect(options.filter(has_text="app.log").first).to_be_visible(timeout=TIMEOUT)
    await expect(options.filter(has_text="other.log").first).to_be_visible(timeout=TIMEOUT)


async def test_tail_follows_new_lines(page, tailon):
    await open_page(page, tailon)
    marker = f"live-{uuid.uuid4().hex}"
    append(tailon.logdir / "app.log", marker)
    await expect(log_view(page)).to_contain_text(marker, timeout=TIMEOUT)


async def test_switch_file(page, tailon):
    await open_page(page, tailon)
    await choose(page, "file-select", "other.log")
    await expect(log_view(page)).to_contain_text("other file line", timeout=TIMEOUT)
    await expect(log_view(page)).not_to_contain_text("startup line")


async def test_grep(page, tailon):
    await open_page(page, tailon)
    await choose(page, "command-select", "grep")
    await run_script(page, "line 1[0-9]")
    await expect(log_view(page)).to_contain_text("startup line 19", timeout=TIMEOUT)
    await expect(log_view(page)).not_to_contain_text("startup line 9")

    append(tailon.logdir / "app.log", "line 15 again", "no match here")
    await expect(log_view(page)).to_contain_text("line 15 again", timeout=TIMEOUT)
    await expect(log_view(page)).not_to_contain_text("no match here")


async def test_sed(page, tailon):
    await open_page(page, tailon)
    await choose(page, "command-select", "sed")
    await run_script(page, "s/startup/rewritten/")
    await expect(log_view(page)).to_contain_text("rewritten line 19", timeout=TIMEOUT)
    await expect(log_view(page)).not_to_contain_text("startup line")


@pytest.mark.skipif(not gawk_sandbox_supported(), reason="the default awk command needs gawk (--sandbox)")
async def test_awk(page, tailon):
    await open_page(page, tailon)
    await choose(page, "command-select", "awk")
    await run_script(page, '{ print "awk:" $3; fflush() }')
    await expect(log_view(page)).to_contain_text("awk:19", timeout=TIMEOUT)
    await expect(log_view(page)).not_to_contain_text("startup line")


async def test_reconnect_after_restart(page, tailon):
    await open_page(page, tailon)

    tailon.stop()
    await asyncio.sleep(1)
    tailon.start()

    # The page reconnects on its own and keeps following the selected file.
    marker = f"after-restart-{uuid.uuid4().hex}"
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        append(tailon.logdir / "app.log", marker)
        if marker in await log_view(page).inner_text():
            break
        await asyncio.sleep(1)
    await expect(log_view(page)).to_contain_text(marker, timeout=1000)
