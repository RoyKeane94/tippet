from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST, require_safe
from lxml import etree, html
from readability import Document
from readability.readability import Unparseable

from .metadata import extract_metadata, fetch_page
from .sources import normalize_url

READER_MAX_BYTES = 1536 * 1024
BLOCK_TYPES = {
    "h1": "heading", "h2": "heading", "h3": "heading", "h4": "heading", "h5": "heading", "h6": "heading",
    "p": "paragraph", "li": "list-item", "blockquote": "quote", "pre": "code",
}


def extract_article(url, content):
    document = Document(content, url=url)
    root = html.fragment_fromstring(document.summary(html_partial=True), create_parent=True)
    for element in root.xpath(".//script|.//style|.//iframe|.//noscript|.//nav|.//aside|.//form|.//*[@hidden]"):
        element.drop_tree()

    blocks = []
    for element in root.iter(*BLOCK_TYPES):
        if any(parent.tag in BLOCK_TYPES for parent in element.iterancestors()):
            continue
        text = element.text_content()
        kind = BLOCK_TYPES[element.tag]
        text = text.strip() if kind == "code" else " ".join(text.split())
        if text:
            blocks.append({"kind": kind, "text": text})

    if not any(block["kind"] != "heading" for block in blocks):
        return None
    metadata = extract_metadata(content)
    title = metadata["title"] or document.short_title()[:300] or url
    if blocks[0]["kind"] == "heading" and blocks[0]["text"] == title:
        blocks.pop(0)
    return {"url": url, "title": title, "byline": metadata["author"], "blocks": blocks}


@login_required
@require_safe
def reader(request):
    return render(request, "private/reader.html", {"page_title": "Reader", "tab": "reader"})


@login_required
@require_POST
def article(request):
    try:
        url = normalize_url(request.POST.get("url", ""))
    except ValidationError:
        return JsonResponse({"error": "Enter a complete public article URL."}, status=400)

    page = fetch_page(url, max_bytes=READER_MAX_BYTES)
    if page:
        try:
            result = extract_article(*page)
        except (Unparseable, etree.LxmlError, ValueError, RecursionError):
            result = None
        if result:
            return JsonResponse(result)

    return JsonResponse({"error": "Tippet couldn’t read this page. You can still open it on the original site."}, status=422)
