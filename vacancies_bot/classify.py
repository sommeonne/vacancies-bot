import re

from vacancies_bot.models import Classified, Level, Reject, Role, Vacancy

_LEVEL_WORDS: dict[str, tuple[str, ...]] = {
    "trainee": ("trainee", "intern", "internship", "стажер", "стажист"),
    "junior": ("junior", "джуніор", "молодший"),
    "middle": ("middle", "mid-level", "mid", "мідл"),
    "senior": (
        "senior", "сеньйор", "старший", "lead", "лід", "провідний", "ведучий",
        "головний", "head", "principal", "staff", "architect", "manager", "менеджер",
        "director", "директор", "керівник", "сеньор",
    ),
}


def _words(words: tuple[str, ...]) -> str:
    # longest first, so "mid-level" wins over "mid"
    alternatives = "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))
    return rf"(?<!\w)(?:{alternatives})(?!\w)"


_LEVEL_PATTERNS = {name: re.compile(_words(words), re.IGNORECASE) for name, words in _LEVEL_WORDS.items()}
LEVEL_PATTERN = re.compile(
    _words(tuple(w for words in _LEVEL_WORDS.values() for w in words)), re.IGNORECASE
)

STACK_ORDER: list[str] = [
    "Playwright", "Cypress", "Selenium", "Selenide", "WebdriverIO", "Appium", "pytest",
    "JUnit", "TestNG", "REST-assured", "Postman", "k6",
    "TS", "JS", "Python", "Java", "C#", "Kotlin", "Go",
]

_STACK_PATTERNS: dict[str, re.Pattern[str]] = {
    "Playwright": re.compile(r"(?<!\w)playwright(?!\w)", re.I),
    "Cypress": re.compile(r"(?<!\w)cypress(?!\w)", re.I),
    "Selenium": re.compile(r"(?<!\w)selenium(?!\w)", re.I),
    "Selenide": re.compile(r"(?<!\w)selenide(?!\w)", re.I),
    "WebdriverIO": re.compile(r"(?<!\w)webdriver\.?io(?!\w)", re.I),
    "Appium": re.compile(r"(?<!\w)appium(?!\w)", re.I),
    "pytest": re.compile(r"(?<!\w)pytest(?!\w)", re.I),
    "JUnit": re.compile(r"(?<!\w)junit\d?(?!\w)", re.I),
    "TestNG": re.compile(r"(?<!\w)testng(?!\w)", re.I),
    "REST-assured": re.compile(r"(?<!\w)rest[- ]?assured(?!\w)", re.I),
    "Postman": re.compile(r"(?<!\w)postman(?!\w)", re.I),
    "k6": re.compile(r"(?<!\w)k6(?!\w)", re.I),
    "TS": re.compile(r"(?<!\w)TS(?!\w)|(?i:(?<!\w)typescript(?!\w))"),
    "JS": re.compile(r"(?<!\w)JS(?!\w)|(?i:(?<!\w)javascript(?!\w))"),
    "Python": re.compile(r"(?<!\w)python(?!\w)", re.I),
    "Java": re.compile(r"(?<!\w)java(?!\w)", re.I),
    "C#": re.compile(r"(?<!\w)c#|(?<!\w)\.net(?!\w)", re.I),
    "Kotlin": re.compile(r"(?<!\w)kotlin(?!\w)", re.I),
    "Go": re.compile(r"(?<!\w)golang(?!\w)", re.I),
}

_SDET = re.compile(r"(?<!\w)(?:sdet|engineer in test)(?!\w)", re.I)
_AUTOMATION = re.compile(r"(?<!\w)(?:aqa|automation|automated|автоматиз\w*)(?!\w)", re.I)


def detect_stack(text: str) -> list[str]:
    return [name for name in STACK_ORDER if _STACK_PATTERNS[name].search(text)]


def is_stack_match(stack: list[str]) -> bool:
    if "pytest" in stack:
        return True
    return "Playwright" in stack and any(lang in stack for lang in ("TS", "JS", "Python"))


def detect_role(title: str, category: str | None) -> Role:
    if _SDET.search(title):
        return Role.SDET
    if _AUTOMATION.search(title) or category == "QA Automation":
        return Role.AUTOMATION
    return Role.MANUAL


def title_levels(title: str) -> set[str]:
    return {name for name, pattern in _LEVEL_PATTERNS.items() if pattern.search(title)}


def _level(levels: set[str], years: tuple[float, float] | None) -> Level:
    if "middle" in levels:
        return Level.MIXED if levels & {"junior", "senior"} else Level.MIDDLE
    if "junior" in levels:
        return Level.JUNIOR
    if years is None:
        return Level.UNCLEAR
    return Level.JUNIOR if years[1] <= 1 else Level.MIDDLE


def classify(v: Vacancy) -> Classified:
    levels = title_levels(v.title)
    stack = detect_stack(f"{v.title} {v.description}")
    match = is_stack_match(stack)
    role = detect_role(v.title, v.category)
    if match and role is Role.MANUAL:
        role = Role.AUTOMATION
    level = _level(levels, v.years)

    reject: Reject | None = None
    if "trainee" in levels:
        reject = Reject.TRAINEE
    elif "senior" in levels and "middle" not in levels:
        reject = Reject.SENIOR_LEAD
    elif v.years is not None and v.years[0] >= 5:
        reject = Reject.OVER_4_YEARS
    elif level is Level.JUNIOR and role is Role.MANUAL:
        reject = Reject.JUNIOR_MANUAL
    return Classified(v, role, level, stack, match, reject)
