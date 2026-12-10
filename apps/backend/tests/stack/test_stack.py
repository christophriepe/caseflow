"""End-to-end: real browser -> web app (apps/web) -> backend (this app). See conftest.py.

Also writes tests/fixtures/ed-surgery-sample.json: the ed-surgery case exactly as the web app
built it and the backend stored it, the sample input for the FHIR extractor. Regenerated on every
run, so it follows form changes; only the case id, time and author are fixed, so that git shows
real changes only.
"""

import json
import re
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import Page, expect

from .support import DESKTOP, PHONE, Stack, login
from .filler import BY_DEFINITION, answered_link_ids, dump, enabled_answered, fill_visible, items_by_link_id

pytestmark = pytest.mark.stack

FORMS_DIR = Path(__file__).resolve().parents[4] / "packages" / "form-definitions" / "questionnaires"
SAMPLE = Path(__file__).resolve().parents[1] / "fixtures" / "ed-surgery-sample.json"
SAMPLE_FIXED = {
    "id": "5a1e0c2b-7d3f-4e8a-9b61-2f4c8d0e5a17",
    "authored": "2026-12-10T08:45:00+01:00",
    "author": {"identifier": {"value": "Doctor"}, "display": "Doctor"},
}
STATUS_SYSTEM = "https://caseflow.example/CodeSystem/case-status"
TRANSFER_EXT = "https://caseflow.example/StructureDefinition/his-transferred"
FAMILY = BY_DEFINITION["Patient.name.family"]


def form_ids() -> list[str]:
    """Every form in packages/form-definitions/questionnaires (what the backend loads)."""
    return sorted({json.loads(p.read_text(encoding="utf-8"))["id"] for p in FORMS_DIR.rglob("*.json")})


def tag(qr: dict) -> str | None:
    return next((t["code"] for t in qr.get("meta", {}).get("tag", []) if t["system"] == STATUS_SYSTEM), None)


# ---------- helpers that drive the app ----------

def start_case(page: Page, form: dict) -> None:
    page.click(".new-case")
    page.locator(".template", has=page.locator("strong", has_text=re.compile(f"^{re.escape(form['title'])}$"))).click()
    expect(page.locator(".wizard")).to_be_visible()


def fill_wizard(page: Page, form: dict, family: str = FAMILY) -> set[str]:
    """Answers every step of the open wizard. Returns the answered (still enabled) linkIds."""
    items = items_by_link_id(form)
    overrides = {"Patient.name.family": family}
    filled: set[str] = set()
    steps = [i for i in form["item"] if i["type"] == "group"]
    for i in range(len(steps)):
        expect(page.locator(".step-heading")).to_contain_text(f"{i + 1}")
        fill_visible(page, ".step-pane:not([hidden])", items, filled, overrides)
        if i < len(steps) - 1:
            page.click(".wizard-foot .btn-primary")
    return enabled_answered(page, ".wizard-body", filled)


def send_from_wizard(page: Page) -> None:
    clear_toasts(page)
    page.click(".wizard-foot .btn-primary")  # last step: "send" -> review dialog
    page.click(".modal-actions .btn-primary")


def clear_toasts(page: Page) -> None:
    """Removes the messages still on screen, so the next check sees only new ones."""
    page.evaluate("document.querySelectorAll('#toasts .toast').forEach((t) => t.remove())")


def expect_toast(page: Page, kind: str) -> None:
    """A message of this kind (ok, warn, error) appears; shows its text if another one does."""
    toast = page.locator("#toasts .toast").first
    toast.wait_for()
    assert f"toast-{kind}" in toast.get_attribute("class"), f"expected a {kind} message, got: {toast.inner_text()}"


def newest_case(stack: Stack, form: dict) -> dict:
    canonical = f"{form['url']}|{form['version']}"
    entries = stack.api.get("/api/cases", params={"questionnaire": canonical}).json().get("entry", [])
    assert entries, f"no case of {canonical} on the server"
    return entries[0]["resource"]  # newest first


def send_case_via_app(new_page, stack: Stack, form_id: str, family: str = FAMILY) -> tuple[dict, set[str]]:
    """Fills and sends one case of the form on the phone. Returns (stored case, answered linkIds)."""
    form = stack.form(form_id)
    page = new_page(PHONE)
    login(page, stack)
    start_case(page, form)
    answered = fill_wizard(page, form, family)
    send_from_wizard(page)
    expect_toast(page, "ok")
    expect(page.locator(".draft-card")).to_have_count(0)  # deleted from the phone once the server has it
    expect(page.locator(".list-section .card:not(.draft-card)").first).to_be_visible()  # shown under "Sent"
    return newest_case(stack, form), answered


# ---------- server and login ----------

def test_app_shell_public_api_protected(stack: Stack):
    for path in ("/", "/src/main.js", "/styles/app.css"):
        assert httpx.get(stack.url + path).status_code == 200, path
    r = httpx.get(stack.url + "/api/cases")
    assert r.status_code == 401 and "www-authenticate" in r.headers
    r = httpx.get(stack.url + "/api/cases", headers={"X-Requested-With": "XMLHttpRequest"})
    assert r.status_code == 401 and "www-authenticate" not in r.headers  # no browser popup for the app
    assert stack.api.get("/api/cases").status_code == 200


def test_login(new_page, stack: Stack):
    page = new_page(PHONE)
    page.on("dialog", lambda d: pytest.fail(f"unexpected browser dialog: {d.message}"))
    login(page, stack, password="wrong-password")
    expect(page.locator(".login-form .field-warn")).to_be_visible()
    expect(page.locator(".user-chip")).to_have_count(0)
    login(page, stack)
    expect(page.locator(".new-case")).to_be_visible()


def test_new_case_offers_every_form(new_page, stack: Stack):
    page = new_page(PHONE)
    login(page, stack)
    page.click(".new-case")
    shown = page.locator(".template strong").all_inner_texts()
    assert shown == [q["title"] for q in stack.forms()]
    assert {q["id"] for q in stack.forms()} == set(form_ids())


# ---------- every form, filled on the phone and sent ----------

@pytest.mark.parametrize("form_id", form_ids())
def test_fill_and_send_every_form(new_page, stack: Stack, form_id: str):
    stored, answered = send_case_via_app(new_page, stack, form_id)
    form = stack.form(form_id)
    assert stored["questionnaire"] == f"{form['url']}|{form['version']}"
    assert stored["status"] == "completed"
    assert stored["author"]["identifier"]["value"] == stack.user
    assert tag(stored) == "received"
    # Everything answered in the app arrived, and nothing else
    assert answered_link_ids(stored) == answered
    # dateTime answers carry seconds and the browser's time zone offset
    for item in json.dumps(stored).split('"valueDateTime": ')[1:]:
        assert re.match(r'"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d"', item), item[:40]

    if form_id == "ed-surgery":
        sample = {k: v for k, v in stored.items() if k != "meta"} | SAMPLE_FIXED
        SAMPLE.parent.mkdir(exist_ok=True)
        SAMPLE.write_text(dump(sample), encoding="utf-8")


# ---------- drafts on the phone ----------

def test_draft_autosave_reload_offline_and_send(new_page, stack: Stack):
    form = stack.form("ed-surgery")
    page = new_page(PHONE)
    login(page, stack)
    start_case(page, form)
    answered = fill_wizard(page, form)
    expect(page.locator(".save-state")).not_to_have_text("")
    page.click(".wizard-head .back-link")
    expect(page.locator(".draft-card")).to_have_count(1)
    expect(page.locator(".draft-card")).to_contain_text(FAMILY)

    # The password is not kept: reload -> sign in again -> the draft is still on the device
    page.reload()
    login(page, stack)
    expect(page.locator(".draft-card")).to_have_count(1)

    # Offline: sending fails, the draft stays, the header shows "offline"
    page.context.set_offline(True)
    clear_toasts(page)
    page.locator(".draft-card .card-actions .btn-primary").click()
    expect_toast(page, "warn")
    expect(page.locator(".net.off")).to_be_visible()
    expect(page.locator(".draft-card")).to_have_count(1)

    # Back online: send from the card
    page.context.set_offline(False)
    expect(page.locator(".net.off")).to_have_count(0)
    clear_toasts(page)
    page.locator(".draft-card .card-actions .btn-primary").click()
    expect_toast(page, "ok")
    expect(page.locator(".draft-card")).to_have_count(0)
    assert answered_link_ids(newest_case(stack, form)) == answered


def test_discard_draft(new_page, stack: Stack):
    page = new_page(PHONE)
    login(page, stack)
    start_case(page, stack.form("ed-surgery"))
    page.click(".wizard-head .back-link")
    expect(page.locator(".draft-card")).to_have_count(1)
    page.locator(".draft-card .card-actions .btn-ghost").click()
    page.click(".modal-actions .btn-danger")
    expect(page.locator(".draft-card")).to_have_count(0)


def test_sign_out_deletes_drafts(new_page, stack: Stack):
    page = new_page(PHONE)
    login(page, stack)
    start_case(page, stack.form("ed-surgery"))
    page.click(".wizard-head .back-link")
    expect(page.locator(".draft-card")).to_have_count(1)
    page.locator(".app-header .btn-ghost:not(.lang-btn)").click()  # sign out -> warning about the draft
    page.click(".modal-actions .btn-danger")
    expect(page.locator("#login-user")).to_be_visible()
    login(page, stack)
    expect(page.locator(".new-case")).to_be_visible()
    expect(page.locator(".draft-card")).to_have_count(0)


def test_rejected_login_returns_to_login_screen(new_page, stack: Stack):
    page = new_page(DESKTOP)
    login(page, stack)
    expect(page.locator(".dashboard")).to_be_visible()
    # e.g. the password was changed on the server
    page.route("**/api/**", lambda route: route.fulfill(
        status=401, content_type="application/fhir+json",
        body=json.dumps({"resourceType": "OperationOutcome", "issue": [{"severity": "error", "code": "login"}]})))
    clear_toasts(page)
    page.click(".main-nav a[href='#shift']")
    expect(page.locator("#login-user")).to_be_visible()
    expect_toast(page, "warn")


def test_language_switch(new_page, stack: Stack):
    page = new_page(PHONE)
    login(page, stack)
    expect(page.locator(".main-nav a[href='#shift']")).to_have_text("Meine Schicht")
    page.click(".app-header .lang-btn")
    expect(page.locator(".main-nav a[href='#shift']")).to_have_text("My Shift")


# ---------- desktop dashboard ----------

def test_dashboard(new_page, stack: Stack):
    family = "Dashboardtest"  # unique, so search finds exactly this case
    stored, _ = send_case_via_app(new_page, stack, "ed-surgery", family)
    case_id = stored["id"]
    page = new_page(DESKTOP)
    login(page, stack)
    rows = page.locator(".case-table tbody tr")
    expect(rows.first).to_be_visible()

    # Search
    page.fill(".dash-toolbar .search", "no-such-patient-xyz")
    expect(page.locator(".dash-list .empty")).to_be_visible()
    page.fill(".dash-toolbar .search", family)
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text(stack.user)  # "created by"
    rows.first.click()
    expect(page.locator(".detail-head")).to_contain_text(family)

    # Case tab: edit and save -> new version, status amended, bookkeeping kept
    note = page.locator(".desk-form .field.type-text textarea").last
    note.fill("Geändert im Dashboard")
    clear_toasts(page)
    page.click(".sticky-actions .btn-primary")
    expect_toast(page, "ok")
    saved = stack.api.get(f"/api/cases/{case_id}").json()
    assert int(saved["meta"]["versionId"]) > int(stored["meta"]["versionId"])
    assert saved["status"] == "amended"
    assert tag(saved) == "received"
    assert saved["author"] == stored["author"]
    assert "Geändert im Dashboard" in json.dumps(saved, ensure_ascii=False)

    tabs = page.locator(".tabs button")
    # Free text: not in the backend yet, the app shows its message
    tabs.nth(1).click()
    expect(page.locator(".tab-body .banner")).to_contain_text("not implemented")

    # FHIR: the stored QuestionnaireResponse, copy and download
    tabs.nth(2).click()
    expect(page.locator(".tab-body .json")).to_contain_text(case_id)
    with page.expect_download() as dl:
        page.locator(".tab-actions .btn").nth(1).click()
    assert dl.value.suggested_filename == f"case-{case_id[:8]}.fhir.json"
    assert json.loads(Path(dl.value.path()).read_text(encoding="utf-8"))["id"] == case_id

    # Mark as transferred -> locked, deletion date, "in HIS" filter
    page.click(".detail-head .btn-primary")
    page.click(".modal-actions .btn-primary")
    expect(page.locator(".detail-head .retention")).to_be_visible()
    transferred = stack.api.get(f"/api/cases/{case_id}").json()
    assert tag(transferred) == "transferred"
    assert any(e["url"] == TRANSFER_EXT for e in transferred.get("extension", []))
    tabs.nth(0).click()
    expect(page.locator(".tab-body .banner")).to_be_visible()  # locked
    expect(page.locator(".desk-form input:not([disabled]), .desk-form textarea:not([disabled])")).to_have_count(0)
    expect(page.locator(".sticky-actions")).to_have_count(0)
    seg = page.locator(".dash-toolbar .seg button")
    seg.nth(0).click()  # open
    expect(rows).to_have_count(0)
    seg.nth(1).click()  # in HIS
    expect(rows).to_have_count(1)
