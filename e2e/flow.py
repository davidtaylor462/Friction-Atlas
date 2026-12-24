"""Browser check of the main user flow. Needs Chrome, plus Supabase, Redis, the web app, the API
started with ANTHROPIC_API_KEY=stub (never used to call anything) and e2e/stub_worker.py.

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
    project_url = page.url
    page.get_by_role("link", name=re.compile("Data sources")).click()
    expect(page.get_by_text("No data yet.")).to_be_visible()
    upload = page.locator("form").filter(has=page.get_by_role("button", name="Upload"))

    def send(name, data, kind="experiences"):
        upload.get_by_label("This file contains").select_option(kind)
        upload.get_by_label("File (up to 10 MB)").set_input_files(
            {"name": name, "mimeType": "application/octet-stream", "buffer": data})
        upload.get_by_role("checkbox").check()
        upload.get_by_role("button", name="Upload").click()

    send("feedback.csv", b"text,submitter_id,phone\nJane Doe (jane@example.org) says the form is unclear,u1,1\n"
         b"The queue took two hours,u2,2\n")
    expect(page.get_by_text("Ready \u00b7 2 records")).to_be_visible(timeout=30000)
    print("CSV processed by the real worker")
    send("notes.csv", b"a,b\n1,2\n")
    expect(page.get_by_text("No text column found")).to_be_visible(timeout=30000)
    send("policy.txt", b"Bring identification.\n\nAppeals take 30 days.", "document")
    expect(page.get_by_text("Ready \u00b7 2 records")).to_have_count(2, timeout=30000)
    manual = page.locator("form").filter(has=page.get_by_role("button", name="Add experience"))
    manual.get_by_label("What happened").fill("Nobody answered at 415-555-0132")
    manual.get_by_role("checkbox").check()
    manual.get_by_role("button", name="Add experience").click()
    expect(page.get_by_text("Manual entry")).to_be_visible()
    page.screenshot(path=f"{shots}/data.png", full_page=True)

    page.get_by_role("link", name="feedback.csv").click()
    expect(page.get_by_text("[NAME] ([EMAIL]) says the form is unclear")).to_be_visible()
    expect(page.get_by_text("Columns discarded: phone")).to_be_visible()
    assert "jane@example.org" not in page.content()
    page.get_by_role("button", name="Show original").first.click()
    expect(page.get_by_text("Jane Doe (jane@example.org) says")).to_be_visible()
    page.screenshot(path=f"{shots}/records.png", full_page=True)
    page.set_viewport_size({"width": 375, "height": 740})
    print("records page mobile overflow px:",
          page.evaluate("document.documentElement.scrollWidth - window.innerWidth"))
    page.set_viewport_size({"width": 1280, "height": 800})
    print("redaction, discarded columns, original view, bad file and manual entry ok")

    page.goto(project_url)
    page.get_by_role("link", name=re.compile("Data sources")).click()
    rows = "".join(f"The requirements were wrong for request {n},p{n},Permits\n" for n in range(6))
    send("requirements.csv", ("text,submitter_id,service\n" + rows).encode())
    expect(page.get_by_text("Ready \u00b7 6 records")).to_be_visible(timeout=30000)
    page.goto(project_url)
    page.get_by_role("link", name=re.compile("Friction patterns")).click()
    expect(page.get_by_text("No patterns yet.")).to_be_visible()
    expect(page.get_by_text("sent to Anthropic")).to_be_visible()
    page.get_by_role("button", name="Run analysis").click()
    expect(page.get_by_text("Last analysis finished")).to_be_visible(timeout=120000)
    pattern_link = page.get_by_role("link", name="Problem: requirements")
    expect(pattern_link).to_be_visible()
    page.get_by_label("Search patterns").fill("zzz")
    expect(page.get_by_text("No pattern matches.")).to_be_visible()
    page.get_by_label("Search patterns").fill("requirement")
    page.screenshot(path=f"{shots}/friction.png", full_page=True)
    pattern_link.click()
    expect(page.get_by_role("heading", name="Supporting experiences")).to_be_visible()
    expect(page.get_by_text("Recurring", exact=True)).to_be_visible()
    expect(page.get_by_role("link", name="requirements.csv")).to_have_count(6)
    expect(page.get_by_text("Not assessed").first).to_be_visible()
    pattern_url = page.url
    page.screenshot(path=f"{shots}/pattern.png", full_page=True)
    page.get_by_role("button", name="Investigate causes").click()
    expect(page).to_have_url(re.compile("/investigations/"))
    expect(page.get_by_text("Awaiting human review")).to_be_visible(timeout=60000)
    expect(page.get_by_role("heading", name="Possible causes (hypotheses)")).to_be_visible()
    expect(page.get_by_text("Not counted: The quote was not found")).to_be_visible()
    expect(page.get_by_text("No person has reviewed it")).to_be_visible()
    investigation_url = page.url
    page.screenshot(path=f"{shots}/investigation.png", full_page=True)
    page.set_viewport_size({"width": 375, "height": 740})
    print("investigation page mobile overflow px:",
          page.evaluate("document.documentElement.scrollWidth - window.innerWidth"))
    page.set_viewport_size({"width": 1280, "height": 800})
    page.get_by_role("link", name="Back to the pattern").click()
    expect(page.get_by_role("link", name=re.compile("Awaiting human review"))).to_be_visible()
    print("investigation ran in the worker; unsupported quote flagged")
    page.set_viewport_size({"width": 375, "height": 740})
    print("pattern page mobile overflow px:",
          page.evaluate("document.documentElement.scrollWidth - window.innerWidth"))
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(investigation_url)
    rejects = page.get_by_role("button", name="Reject", exact=True)
    expect(rejects).to_have_count(4)  # problem, finding and two causes
    expect(page.get_by_role("button", name="Approve AI wording")).to_have_count(3)
    expect(page.get_by_role("button", name="Approve for reporting")).to_be_disabled()
    for n in range(2):
        page.get_by_role("button", name="Approve AI wording").nth(n).click()
        expect(page.get_by_text("Approved by Ada Example")).to_have_count(n + 1)
    page.get_by_role("button", name="Reword").nth(2).click()
    page.get_by_label("Your wording").fill("Guidance may differ between offices")
    page.get_by_role("button", name="Save wording").click()
    expect(page.get_by_text("Reworded by Ada Example")).to_be_visible()
    rejects.nth(3).click()
    expect(page.get_by_text("Rejected by Ada Example")).to_be_visible()
    page.get_by_role("button", name="Approve for reporting").click()
    expect(page.get_by_text("Report version 1 is ready.")).to_be_visible()
    page.screenshot(path=f"{shots}/approved.png", full_page=True)
    page.set_viewport_size({"width": 375, "height": 740})
    print("reviewed investigation mobile overflow px:",
          page.evaluate("document.documentElement.scrollWidth - window.innerWidth"))
    page.set_viewport_size({"width": 1280, "height": 800})

    page.get_by_role("link", name="Reports", exact=True).click()
    expect(page.get_by_role("heading", name="Reports")).to_be_visible()
    expect(page.get_by_text("version 1 · approved by Ada Example")).to_be_visible()
    for kind, start in (("PDF", b"%PDF-"), ("HTML", b"<!doctype html>")):
        with page.expect_download() as download:
            page.get_by_role("button", name=f"Download {kind}").click()
        path = f"{shots}/report.{kind.lower()}"
        download.value.save_as(path)
        with open(path, "rb") as file:
            assert file.read().startswith(start), kind
    report_html = open(f"{shots}/report.html", encoding="utf-8").read()
    assert "Guidance may differ between offices" in report_html
    assert "there are not enough staff" not in report_html
    print("reviewed, approved and exported as PDF and HTML")

    page.goto(f"{BASE}/dashboard")
    expect(page.get_by_text("Approved findings")).to_be_visible()
    expect(page.get_by_text("Highest priority problems")).to_be_visible()
    page.screenshot(path=f"{shots}/dashboard.png", full_page=True)
    print("analysis ran in the worker; pattern, sources, search and dashboard ok")

    page.goto(project_url)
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
    expected = len(problems)
    page.goto(pattern_url)
    expect(page.get_by_text("That pattern does not exist")).to_be_visible()
    page.goto(investigation_url)
    expect(page.get_by_text("That investigation does not exist")).to_be_visible()
    del problems[expected:]  # the browser logs the expected 404s
    page.goto(f"{BASE}/projects")
    expect(page.get_by_text("No projects yet.")).to_be_visible()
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
