import importlib.util
import re
from pathlib import Path

import pytest

from beancount_mcp.ui import i18n

PAGES = [
    "/ui/", "/ui/ledgers/wide/overview", "/ui/ledgers/wide/history", "/ui/ledgers/wide/accounts", "/ui/ledgers/wide/goals",
    "/ui/ledgers/wide/budgets", "/ui/ledgers/wide/reports", "/ui/ledgers/wide/analytics", "/ui/ledgers/wide/forecast",
    "/ui/ledgers/wide/debt", "/ui/ledgers/wide/investments", "/ui/ledgers/wide/tax", "/ui/ledgers/wide/recurring",
    "/ui/ledgers/wide/receipts", "/ui/ledgers/wide/imports", "/ui/ledgers/wide/pools", "/ui/ledgers/wide/accounts/Assets:Bank:Yuan",
]


def csrf_of(page: str) -> str:
    return re.search(r'name="csrf" content="([0-9a-f]+)"', page).group(1)


def has_chinese(text: str) -> bool:
    return re.search(r"[一-鿿]", text) is not None


def test_pages_are_english_by_default_and_follow_the_browser(client, wide_ledger):
    assert '<html lang="en">' in client.get("/ui/").text
    chinese = client.get("/ui/", headers={"Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}).text
    assert '<html lang="zh-Hans">' in chinese and "审批收件箱" in chinese
    assert '<html lang="en">' in client.get("/ui/", headers={"Accept-Language": "fr-FR,fr;q=0.9"}).text
    assert '<html lang="en">' in client.get("/ui/", headers={"Accept-Language": "zh-TW,zh-HK;q=0.9"}).text  # Traditional Chinese is not offered


def test_the_cookie_beats_the_browser_and_the_switcher_sets_it(client, wide_ledger):
    done = client.post("/ui/language", data={"language": "zh_Hans", "next": "/ui/ledgers/wide/budgets"}, follow_redirects=False)
    assert done.status_code == 303 and done.headers["location"] == "/ui/ledgers/wide/budgets"
    assert "ui_lang=zh_Hans" in done.headers["set-cookie"] and "Path=/ui" in done.headers["set-cookie"]
    assert "预算" in client.get("/ui/ledgers/wide/budgets", headers={"Accept-Language": "en"}).text
    client.post("/ui/language", data={"language": "en", "next": "/ui/"})
    assert '<html lang="en">' in client.get("/ui/", headers={"Accept-Language": "zh"}).text


def test_the_switcher_ignores_an_unknown_language_and_an_outside_address(client, wide_ledger):
    done = client.post("/ui/language", data={"language": "xx", "next": "https://evil.example/"}, follow_redirects=False)
    assert done.headers["location"] == "/ui/" and "set-cookie" not in done.headers
    assert client.post("/ui/language", data={"language": "en"}, headers={"Origin": "https://evil.example"}).status_code == 403


@pytest.mark.parametrize("path", PAGES)
def test_every_page_renders_in_chinese(client, wide_ledger, path):
    client.cookies.set(i18n.COOKIE, "zh_Hans", path="/ui")
    page = client.get(path)
    assert page.status_code == 200 and '<html lang="zh-Hans">' in page.text and has_chinese(page.text)


def test_flash_messages_and_proposal_text_are_translated_but_ledger_content_is_not(client, wide_ledger):
    client.cookies.set(i18n.COOKIE, "zh_Hans", path="/ui")
    token = csrf_of(client.get("/ui/").text)
    done = client.post("/ui/ledgers/wide/preferences", data={"csrf": token, "text": "Pay with Checking"}, follow_redirects=True)
    assert "规则已保存" in done.text and "Pay with Checking" in done.text
    client.post("/agent/setup", headers={"X-Actor": "agent", "X-Client-Id": "mcp"}, json={"ledger": "wide", "item": "preference", "id": "salary", "value": {"text": "Salary goes into Checking"}})
    inbox = client.get("/ui/").text
    assert "设置长期规则 salary" in inbox and "Salary goes into Checking" in inbox


def test_a_recurring_item_reads_as_a_sentence_in_both_languages(client, wide_ledger):
    from beancount_mcp.ui.labels import cadence

    token = i18n.use("zh_Hans")
    try:
        assert cadence("month", 1) == "每月" and cadence("week", 2) == "每 2 周"
    finally:
        i18n.reset(token)
    assert cadence("month", 1) == "every month" and cadence("week", 2) == "every 2 weeks"


def test_the_catalogue_is_compiled_and_complete():
    spec = importlib.util.spec_from_file_location("i18n_script", Path(__file__).parents[2] / "scripts" / "i18n.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    assert script.check() == 0


def test_only_the_menu_section_in_use_is_open(client, wide_ledger):
    def open_groups(path):
        return re.findall(r'<details class="nav-group" (open)?>\s*<summary>(\w+)', client.get(path).text)

    groups = {name: bool(flag) for flag, name in open_groups("/ui/ledgers/wide/budgets")}
    assert groups == {"Books": False, "Planning": True, "Analysis": False}
    groups = {name: bool(flag) for flag, name in open_groups("/ui/ledgers/wide/accounts/Assets:Bank:Yuan")}
    assert groups == {"Books": True, "Planning": False, "Analysis": False}
    assert not any(flag for flag, _ in open_groups("/ui/ledgers/wide/overview"))


def test_text_the_services_write_is_translated_here_and_stays_english_for_agents(client, wide_ledger):
    from beancount_mcp.messages import keyed, say

    text = say("%(n)s transaction(s) are flagged as pending", n=3)
    assert text == "3 transaction(s) are flagged as pending" and keyed(text) is not None
    token = i18n.use("zh_Hans")
    try:
        assert i18n.translate(text) == "有 3 笔交易被标记为待定"
        assert i18n.translate("3 transaction(s) in a ledger the services never wrote") == "3 transaction(s) in a ledger the services never wrote"
    finally:
        i18n.reset(token)
    # the API and the agent surface carry the English text, with no key or marker added
    for path in ("/ledgers/wide/checks", "/ledgers/wide/tax/summary?year=2026-27", "/ledgers/wide/tax/settings"):
        response = client.get(path, headers={"Accept-Language": "zh-CN"})
        assert response.status_code == 200 and not has_chinese(response.text), path
    page = client.get("/ui/ledgers/wide/tax", headers={"Accept-Language": "zh-CN"}).text
    assert "收入账户：工作的薪酬。" in page and "Income account: pay from a job." not in page

