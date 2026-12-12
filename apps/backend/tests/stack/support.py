"""Shared helpers for the stack tests (see conftest.py)."""

from dataclasses import dataclass

import httpx
from playwright.sync_api import Page, expect

from app.questionnaires import version_key

# Browser settings for every page: German UI (the forms' base language, so the UI shows the
# same titles as the Questionnaires) and a fixed time zone (dateTime answers carry the offset).
CONTEXT = {"locale": "de-DE", "timezone_id": "Europe/Berlin"}
PHONE = {"width": 390, "height": 844}
DESKTOP = {"width": 1400, "height": 900}


@dataclass
class Stack:
    url: str
    user: str
    password: str
    api: httpx.Client  # logged-in client for /api

    def forms(self) -> list[dict]:
        """The newest version of each form on the server, as the web app offers them."""
        newest: dict[str, dict] = {}
        for e in self.api.get("/api/questionnaires").json().get("entry", []):
            q = e["resource"]
            if q["url"] not in newest or version_key(q["version"]) > version_key(newest[q["url"]]["version"]):
                newest[q["url"]] = q
        return sorted(newest.values(), key=lambda q: q["title"])

    def form(self, form_id: str) -> dict:
        return next(q for q in self.forms() if q["id"] == form_id)


def login(page: Page, stack: Stack, password: str | None = None) -> None:
    page.fill("#login-user", stack.user)
    page.fill("#login-pw", password or stack.password)
    page.click("button[type=submit]")
    if password is None:
        expect(page.locator(".user-chip")).to_contain_text(stack.user)
