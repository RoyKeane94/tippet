import json
import re
from html import unescape
from ipaddress import ip_address
from urllib.parse import urlencode, urljoin, urlsplit

from django.core.exceptions import ValidationError
from lxml import etree

from .metadata import fetch_resource
from .sources import normalize_url

MAX_FEED_BYTES = 8 * 1024 * 1024
MAX_TRANSCRIPT_BYTES = 4 * 1024 * 1024
MAX_CATALOG_BYTES = 2 * 1024 * 1024
TRANSCRIPT_TAG = "{https://podcastindex.org/namespace/1.0}transcript"
TIMED_TYPES = {"text/vtt", "application/x-subrip"}
CUE_TIME = r"(?:\d{1,4}:)?[0-5]\d:[0-5]\d[.,]\d{3}"
CUE_LINE = re.compile(rf"^({CUE_TIME})\s+-->\s+({CUE_TIME})(?:\s.*)?$")


def link(base, value):
    if not value:
        return ""
    try:
        url = urljoin(base, value.strip())
        parts = urlsplit(url)
        normalized = urlsplit(normalize_url(url))
        host = normalized.hostname
        if not host or ("." not in host and ":" not in host) or host.rstrip(".").endswith(".localhost"):
            return ""
        try:
            address = ip_address(host)
            if not address.is_global or address.is_multicast or address.is_reserved:
                return ""
        except ValueError:
            pass
        if len(url.encode("utf-8")) > 2000:
            return ""
        return normalized._replace(query=parts.query, fragment="").geturl()
    except (ValidationError, ValueError):
        return ""


def read_feed(body, feed_url):
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    root = etree.fromstring(body, parser)
    channel = root.find("channel") if root.tag == "rss" and not root.getroottree().docinfo.doctype else None
    if channel is None:
        return None

    episodes = []
    for item in channel.iterfind("item"):
        for enclosure in item.iterfind("enclosure"):
            mime = enclosure.get("type", "").lower().split(";", 1)[0].strip()
            if mime.startswith("audio/") or mime in {"", "application/octet-stream"}:
                audio = link(feed_url, enclosure.get("url"))
                if audio:
                    break
        else:
            continue
        timed_transcript = next((
            url for tag in item.iterfind(TRANSCRIPT_TAG)
            if tag.get("type", "").lower().split(";", 1)[0].strip() in TIMED_TYPES
            and (url := link(feed_url, tag.get("url")))
        ), "")
        episodes.append({
            "title": " ".join((item.findtext("title") or "").split())[:300] or "Untitled episode",
            "audio": audio,
            "transcript": timed_transcript,
        })
    if not episodes:
        return None
    return {
        "title": " ".join((channel.findtext("title") or "").split())[:200] or "Podcast episodes",
        "episodes": episodes,
    }


def bounded_body(response, limit):
    body = response.read(limit + 1)
    if len(body) > limit:
        raise ValueError("File is too large.")
    return body


def search_catalog(query):
    params = urlencode({"term": query, "media": "podcast", "entity": "podcast", "country": "GB", "limit": 100})
    base = "https://itunes.apple.com/search"
    resource = fetch_resource(
        f"{base}?{params}", accept="application/json",
        consume=lambda response: bounded_body(response, MAX_CATALOG_BYTES),
    )
    if not resource:
        return None
    try:
        data = json.loads(resource[1])
    except (ValueError, RecursionError):
        return None
    results = data.get("results") if isinstance(data, dict) else None
    if not isinstance(results, list):
        return None

    shows = []
    feeds = set()
    for result in results:
        if not isinstance(result, dict) or result.get("kind") != "podcast":
            continue
        title = result.get("collectionName") or result.get("trackName")
        feed_url = result.get("feedUrl")
        if not isinstance(title, str) or not title.strip() or not isinstance(feed_url, str):
            continue
        feed_url = link("", feed_url)
        if not feed_url or feed_url in feeds:
            continue
        feeds.add(feed_url)
        publisher = result.get("artistName")
        shows.append({"title": title.strip()[:300], "publisher": publisher.strip()[:200] if isinstance(publisher, str) else "",
                      "feed": feed_url})
    return shows


def load_feed(url):
    resource = fetch_resource(
        url, accept="application/rss+xml, application/xml, text/xml, */*;q=0.1",
        consume=lambda response: bounded_body(response, MAX_FEED_BYTES),
    )
    if resource:
        try:
            return read_feed(resource[1], resource[0])
        except etree.XMLSyntaxError:
            pass
    return None


def cue_milliseconds(timestamp):
    whole, fraction = re.split(r"[.,]", timestamp)
    seconds = 0
    for unit in whole.split(":"):
        seconds = seconds * 60 + int(unit)
    return seconds * 1000 + int(fraction)


def excerpt(body, start_ms, end_ms):
    text = body.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    passages = []
    for block in re.split(r"\n[ \t]*\n", text):
        lines = block.splitlines()
        for index, line in enumerate(lines[:2]):
            timing = CUE_LINE.fullmatch(line.strip())
            if not timing:
                continue
            begin, finish = map(cue_milliseconds, timing.groups())
            if begin < end_ms and finish > start_ms and begin < finish:
                cue = " ".join(unescape(re.sub(r"<[^>]*>", "", " ".join(lines[index + 1:]))).split())
                if cue and (not passages or passages[-1] != cue):
                    passages.append(cue)
            break
    return " ".join(passages)[:12_000]


def load_excerpt(url, start_ms, end_ms):
    resource = fetch_resource(
        url, accept="text/vtt, application/x-subrip, text/plain, */*;q=0.1",
        consume=lambda response: bounded_body(response, MAX_TRANSCRIPT_BYTES),
    )
    return excerpt(resource[1], start_ms, end_ms) if resource else ""
