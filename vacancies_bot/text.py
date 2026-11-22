import html
import re


def html_to_text(fragment: str) -> str:
    """Strip tags, unescape entities, collapse whitespace."""
    no_tags = re.sub(r"<[^>]*>", " ", fragment)
    return re.sub(r"\s+", " ", html.unescape(no_tags)).strip()
