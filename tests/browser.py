"""Run with Playwright against the built release demo on an isolated runner."""

from pathlib import Path
from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True)
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.goto(next(Path("dist").glob("*-Demo.html")).resolve().as_uri())
    page.get_by_text("Storage array", exact=True).click()
    page.locator("canvas").first.wait_for()
    assert page.locator("canvas").count() == 6
    page.get_by_text("Host settings", exact=True).click()
    page.locator("#maintenance").check()
    page.locator("button[type=submit]").click()
    page.locator("dialog").wait_for(state="hidden")
    page.set_viewport_size({"width": 390, "height": 850})
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not errors, errors
    print(browser.version, "demo PASS")
    browser.close()
