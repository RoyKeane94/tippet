import json
from pathlib import Path

from django.conf import settings


def bookmarklet_source():
    text = (Path(settings.BASE_DIR) / "static/js/tippet.js").read_text()
    marker = "function tippetBookmarklet(endpoint)"
    start = text.index(marker)
    brace = text.index("{", start)
    depth = 0
    for index in range(brace, len(text)):
        char = text[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    raise ValueError("Could not parse bookmarklet source")


def bookmarklet_href(capture_url: str) -> str:
    return f"javascript:({bookmarklet_source()})({json.dumps(capture_url)});void 0"