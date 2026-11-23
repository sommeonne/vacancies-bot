from datetime import date, datetime, timedelta, timezone

from conftest import card
from vacancies_bot.brief import MAX_LEN, render, telegram_len


def test_render_full_brief():
    stack = card(title="QA Automation Engineer", company="All Right", level="middle", role="automation",
                 location="Remote", years=(2, 2), stack=["Playwright", "TS"], stack_match=True, salary="$2500–3200",
                 links=[("DOU", "https://jobs.dou.ua/companies/all-right/vacancies/1/"), ("Djinni", "https://djinni.co/jobs/2-x/")])
    manual = card(title="QA Engineer", company="Foo Soft", level="unclear", role="manual", location="Київ",
                  links=[("DOU", "https://jobs.dou.ua/companies/foo/vacancies/3/")])
    other = card(title="SDET", company="Upwind", role="sdet", stack=["Selenide", "Java"],
                 links=[("Djinni", "https://djinni.co/jobs/4-sdet/")])
    (msg,) = render([manual, other, stack], {"senior_lead": 2, "duplicates": 1}, [], date(2026, 11, 23))
    assert msg == (
        "🧪 QA vacancies · Mon 23 Nov · 3 new\n\n"
        "🎯 <b>Your stack (1)</b>\n\n"
        "1. <b>QA Automation Engineer</b>\n"
        "All Right · Middle · 2 yrs\n"
        "📍 Remote\n"
        "🛠 Playwright, TS\n"
        "💰 $2500–3200\n"
        '🔗 <a href="https://jobs.dou.ua/companies/all-right/vacancies/1/">DOU</a> · <a href="https://djinni.co/jobs/2-x/">Djinni</a>\n\n'
        "📝 <b>Manual QA (1)</b>\n\n"
        "2. <b>QA Engineer</b>\n"
        "Foo Soft · level unclear\n"
        "📍 Київ\n"
        '🔗 <a href="https://jobs.dou.ua/companies/foo/vacancies/3/">DOU</a>\n\n'
        "📦 <b>Other stacks (1)</b>\n\n"
        "• <b>SDET</b> — Upwind\n"
        '🛠 Selenide, Java · <a href="https://djinni.co/jobs/4-sdet/">Djinni</a>\n\n'
        "Filtered out: 2 senior/lead · 1 duplicates")


def test_render_empty_day_with_warning():
    (msg,) = render([], {}, ["Djinni: could not read feed QA (HTTP 403)"], date(2026, 11, 23))
    assert msg == ("🧪 QA vacancies · Mon 23 Nov · no new vacancies\n"
                   "⚠️ Djinni: could not read feed QA (HTTP 403)\n\n"
                   "Filtered out: none")


def test_render_escapes_html():
    (msg,) = render([card(title="Manual & AI <Automation> QA", company="A&B", role="manual", level="middle")],
                    {}, [], date(2026, 11, 23))
    assert "<b>Manual &amp; AI &lt;Automation&gt; QA</b>\nA&amp;B · Middle\n" in msg


def test_render_escapes_url():
    (msg,) = render([card(role="manual", links=[("DOU", "https://x.ua/?a=1&b=\"2\"")])], {}, [], date(2026, 11, 23))
    assert '<a href="https://x.ua/?a=1&amp;b=&quot;2&quot;">DOU</a>' in msg


def test_render_splits_long_brief_between_cards():
    cards = [card(title=f"QA Engineer {i} " + "x" * 120, company="Foo", role="manual", level="middle",
                  links=[("DOU", f"https://jobs.dou.ua/companies/foo/vacancies/{i}/")]) for i in range(60)]
    parts = render(cards, {}, [], date(2026, 11, 23))
    assert len(parts) > 1 and all(len(p) <= MAX_LEN for p in parts)
    for i in range(60):
        part = next(p for p in parts if f"QA Engineer {i} " in p)
        assert f"vacancies/{i}/" in part              # a card is never split
    assert parts[0].startswith("🧪 QA vacancies") and not parts[1].startswith("🧪")


def test_render_years_formats():
    def line(years):
        (msg,) = render([card(role="manual", years=years, company="Foo")], {}, [], date(2026, 11, 23))
        return next(l for l in msg.split("\n") if l.startswith("Foo"))

    assert line((2.0, 2.0)) == "Foo · Middle · 2 yrs"
    assert line((1, 3)) == "Foo · Middle · 1–3 yrs"
    assert line((1.5, 1.5)) == "Foo · Middle · 1.5 yrs"
    assert line((5, float("inf"))) == "Foo · Middle · 5+ yrs"
    assert line(None) == "Foo · Middle"


def test_render_skips_empty_details_and_company():
    (msg,) = render([card(role="manual", company="", level="junior")], {}, [], date(2026, 11, 23))
    assert "1. <b>QA Engineer</b>\nJunior\n🔗 <a" in msg


def test_render_card_without_company_level_or_years_has_no_empty_line():
    (msg,) = render([card(title="Middle QA", role="manual", company="")], {}, [], date(2026, 11, 23))
    assert "1. <b>Middle QA</b>\n🔗 <a" in msg


def test_render_omits_level_when_the_title_names_it():
    named = card(title="Junior/Middle AQA", company="Sombra", role="automation", level="mixed",
                 stack=["Playwright", "Python"], stack_match=True, years=(1, 3))
    plain = card(title="QA Engineer", company="Foo", role="manual", level="middle")
    (msg,) = render([named, plain], {}, [], date(2026, 11, 23))
    assert "<b>Junior/Middle AQA</b>\nSombra · 1–3 yrs\n" in msg
    assert "<b>QA Engineer</b>\nFoo · Middle\n" in msg


def test_render_puts_your_stack_tools_first_and_shows_five():
    c = card(role="automation", stack=["Playwright", "Cypress", "Selenium", "WebdriverIO", "Appium", "TS", "Java"],
             stack_match=True)
    (msg,) = render([c], {}, [], date(2026, 11, 23))
    assert "🛠 Playwright, TS, Cypress, Selenium, WebdriverIO\n" in msg


def test_render_unstated_other_stack():
    other = card(role="automation", stack=[], company="Z")
    (msg,) = render([other], {}, [], date(2026, 11, 23))
    assert "• <b>QA Engineer</b> — Z\n🛠 stack not stated · <a" in msg


def test_render_preview_title():
    (msg,) = render([], {}, [], date(2026, 11, 23), title="QA vacancies (preview)")
    assert msg.startswith("🧪 QA vacancies (preview) · Mon 23 Nov · no new vacancies")


def test_render_orders_newest_first_within_section():
    tz = timezone(timedelta(hours=2))
    old = card(title="Old", role="manual", published=datetime(2026, 11, 20, tzinfo=tz))
    new = card(title="New", role="manual", published=datetime(2026, 11, 22, tzinfo=tz))
    (msg,) = render([old, new], {}, [], date(2026, 11, 23))
    assert msg.index("1. <b>New</b>") < msg.index("2. <b>Old</b>")


def test_render_footer_order_and_english_dates():
    counts = {"trainee": 1, "reposts": 4, "junior_manual": 3, "over_4_years": 2, "senior_lead": 5, "duplicates": 6, "x": 0}
    (msg,) = render([], counts, [], date(2026, 11, 23))
    assert msg.endswith("Filtered out: 5 senior/lead · 3 junior manual · 2 over 4 yrs · 1 trainee/intern · 6 duplicates · 4 reposts")
    assert msg.startswith("🧪 QA vacancies · Mon 23 Nov")


def test_render_other_stack_items_are_separated_by_a_blank_line():
    a = card(title="A", role="sdet", stack=["Java"])
    b = card(title="B", role="automation", stack=["C#"])
    (msg,) = render([a, b], {}, [], date(2026, 11, 23))
    lines = msg.split("\n")
    i = lines.index("📦 <b>Other stacks (2)</b>")
    assert lines[i + 1] == ""
    assert lines[i + 2].startswith("• ") and lines[i + 3].startswith("🛠 ")
    assert lines[i + 4] == ""
    assert lines[i + 5].startswith("• ") and lines[i + 6].startswith("🛠 ")


def test_render_other_stack_section_splits_between_lines():
    cards = [card(title=f"SDET {i} " + "x" * 150, role="sdet", stack=["Java"],
                  links=[("DOU", f"https://jobs.dou.ua/companies/foo/vacancies/{i}/")]) for i in range(60)]
    parts = render(cards, {}, [], date(2026, 11, 23))
    assert len(parts) > 1 and all(len(p) <= MAX_LEN for p in parts)
    for i in range(60):
        part = next(p for p in parts if f"SDET {i} " in p)
        assert f"vacancies/{i}/" in part


def test_render_truncates_huge_fields():
    big = card(title="T" * 5000, company="C" * 5000, role="manual", stack=["S" * 5000])
    other = card(title="O" * 5000, role="sdet", stack=["S" * 5000])
    parts = render([big, other], {}, ["W" * 5000], date(2026, 11, 23))
    assert all(len(p) <= MAX_LEN for p in parts)
    assert "T" * 199 + "…" in parts[0] and "W" * 299 + "…" in parts[0]


def test_render_truncates_before_escaping():
    (msg,) = render([card(title="&" * 300, role="manual")], {}, [], date(2026, 11, 23))
    assert "&amp;" * 199 + "…</b>" in msg


def test_telegram_len_counts_parsed_text_in_utf16():
    assert telegram_len("<b>a&amp;b</b>") == 3
    assert telegram_len('<a href="https://x.ua/?a=1&amp;b=2">DOU</a>') == 3
    assert telegram_len("🧪") == 2


def test_render_escape_heavy_card_stays_within_limit():
    amp = "&" * 200
    heavy = card(title=amp, company=amp, location=amp, salary=amp, stack=[amp], role="manual",
                 links=[("DOU", "https://x.ua/?q=" + "&" * 3000)])
    other = card(title="<" * 300, company="<" * 300, role="sdet", stack=["<" * 300])
    parts = render([heavy, other], {}, ["&" * 400], date(2026, 11, 23))
    assert all(telegram_len(p) <= MAX_LEN for p in parts)


def test_render_caps_warnings_at_eight():
    warnings = [f"{i:02d} " + "w" * 297 for i in range(20)]
    (msg,) = render([], {}, warnings, date(2026, 11, 23))
    lines = msg.split("\n")
    assert sum(line.startswith("⚠️ ") for line in lines) == 9
    assert "⚠️ and 12 more warning(s)" in lines
    assert lines.index("⚠️ and 12 more warning(s)") == 9
    assert "⚠️ 07 " in msg and "⚠️ 08 " not in msg
