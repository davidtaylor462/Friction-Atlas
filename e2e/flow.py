"""Browser check of the main user flow. Needs Chrome, plus Supabase, the API and the web app running.

    uv run --no-project --with playwright python e2e/flow.py /tmp/shots
"""

import re
import sys
import uuid

from playwright.sync_api import sync_playwright, expect

BASE, shots = "http://localhost:3000", sys.argv[1] if len(sys.argv) > 1 else "e2e/screenshots"
email = f"{uuid.uuid4().hex[:8]}@example.test"
problems = []

with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome")
    page = browser.new_context(viewport={"width": 1280, "height": 800}).new_page()
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.on("console", lambda m: m.type == "error" and problems.append(m.text))

    page.goto(f"{BASE}/dashboard")
    expect(page).to_have_url(re.compile("/login"))
    print("signed-out visitor redirected to login")

    page.get_by_role("link", name="Register your organization").click()
    page.get_by_label("Your name").fill("Ada Example")
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password").fill("correct-horse-battery")
    page.get_by_label("Organization name").fill("City of Example")
    page.get_by_role("button", name="Create account").click()
    expect(page).to_have_url(re.compile("/dashboard"))
    expect(page.get_by_text("City of Example")).to_be_visible()
    expect(page.get_by_text("Organization created")).to_be_visible()
    print("registered")

    page.get_by_role("link", name="Projects", exact=True).click()
    expect(page.get_by_text("No projects yet.")).to_be_visible()
    page.get_by_label("Name").fill("City Permit Services")
    page.get_by_label("Description (optional)").fill("Permit application experiences")
    page.get_by_role("button", name="Create project").click()
    page.get_by_role("link", name=re.compile("City Permit Services")).click()
    expect(page.get_by_role("heading", name="City Permit Services")).to_be_visible()
    page.get_by_role("button", name="Archive project").click()
    expect(page.get_by_role("button", name="Restore project")).to_be_visible()
    print("created, opened and archived a project")

    page.goto(f"{BASE}/dashboard")
    expect(page.get_by_text("Project updated")).to_be_visible()
    page.screenshot(path=f"{shots}/desktop.png")

    page.set_viewport_size({"width": 375, "height": 740})
    page.reload()
    expect(page.get_by_text("Project updated")).to_be_visible()
    overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    print("mobile horizontal overflow px:", overflow)
    page.screenshot(path=f"{shots}/mobile.png")

    page.get_by_role("button", name="Sign out").click()
    expect(page).to_have_url(re.compile("/login"))
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password").fill("wrong-password")
    page.get_by_role("button", name="Sign in").click()
    expect(page.locator("form [role=alert]")).to_contain_text("Invalid login credentials")
    page.get_by_label("Password").fill("correct-horse-battery")
    page.get_by_role("button", name="Sign in").click()
    expect(page).to_have_url(re.compile("/dashboard"))
    print("signed out, rejected bad password, signed in again")

    page.get_by_role("button", name="Sign out").click()
    page.get_by_role("link", name="Register your organization").click()
    page.get_by_label("Your name").fill("Bo Other")
    page.get_by_label("Email").fill("b-" + email)
    page.get_by_label("Password").fill("correct-horse-battery")
    page.get_by_label("Organization name").fill("Other Town")
    page.get_by_role("button", name="Create account").click()
    expect(page.get_by_text("Other Town")).to_be_visible()
    assert "City of Example" not in page.content()
    page.get_by_role("link", name="Projects", exact=True).click()
    expect(page.get_by_text("No projects yet.")).to_be_visible()
    assert "City Permit Services" not in page.content()
    assert page.evaluate("[...document.querySelectorAll('[id]')].map(e => e.id).filter((v,i,a) => a.indexOf(v) !== i)") == []
    print("second user sees nothing of the first; no duplicate ids")

    # A second tab signs in as the first user without signing out; this tab must follow.
    other = page.context.new_page()
    other.goto(f"{BASE}/login")
    other.get_by_label("Email").fill(email)
    other.get_by_label("Password").fill("correct-horse-battery")
    other.get_by_role("button", name="Sign in").click()
    expect(other.get_by_text("City of Example")).to_be_visible()
    page.bring_to_front()
    expect(page.get_by_text("City of Example")).to_be_visible(timeout=10000)
    assert "Other Town" not in page.content()
    other.close()
    print("an open tab follows a change of user")

    expected_errors = list(problems)
    page.route("http://localhost:8000/**", lambda route: route.abort())
    page.goto(f"{BASE}/projects")
    expect(page.get_by_text("Cannot reach the server")).to_be_visible()
    print("API outage shows a readable error")
    print("console errors before the outage test:", expected_errors)
    browser.close()
