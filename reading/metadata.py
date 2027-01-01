"""Read a bounded HTML prefix over a connection pinned to a validated IP."""
import http.client
import ipaddress
import json
import socket
import ssl
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from html import unescape
from html.parser import HTMLParser
from threading import BoundedSemaphore, Timer
from time import monotonic
from urllib.parse import quote, urljoin, urlsplit

from django.core.exceptions import ValidationError

from .sources import normalize_url

MAX_BYTES = 192 * 1024
DNS_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="metadata-dns")
DNS_SLOTS = BoundedSemaphore(4)
GLOBAL_UNICAST = ipaddress.ip_network('2000::/3')


def public_address(host, port, timeout):
    if not DNS_SLOTS.acquire(blocking=False):
        raise OSError("DNS busy")
    try:
        future = DNS_POOL.submit(socket.getaddrinfo, host, port, type=socket.SOCK_STREAM)
    except RuntimeError:
        DNS_SLOTS.release()
        raise
    future.add_done_callback(lambda _: DNS_SLOTS.release())
    answers = future.result(timeout=timeout)
    addresses = [ipaddress.ip_address(answer[4][0]) for answer in answers]
    if not addresses or any(
        not ip.is_global or ip.is_multicast or ip.is_reserved
        or (ip.version == 6 and (ip not in GLOBAL_UNICAST or ip.sixtofour or ip.teredo or ip.scope_id))
        for ip in addresses
    ):
        raise ValueError("Source must resolve to a public address")
    return str(addresses[0])


class HeadParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta = {}
        self.title = []
        self.documents = []
        self.icons = []
        self.buffer = None
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta":
            key = (attrs.get("property") or attrs.get("name") or "").lower()
            content = attrs.get("content")
            if key and content:
                self.meta.setdefault(key, content)
        elif tag == "title":
            self.in_title = True
        elif tag == "link" and attrs.get("href"):
            rel = attrs.get("rel") or ""
            rel_text = rel.lower() if isinstance(rel, str) else " ".join(rel).lower()
            if "icon" in rel_text:
                self.icons.append((attrs["href"], rel_text))
        elif tag == "script" and attrs.get("type") == "application/ld+json":
            self.buffer = []

    def handle_data(self, data):
        if self.in_title:
            self.title.append(data)
        if self.buffer is not None:
            self.buffer.append(data)

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        elif tag == "script" and self.buffer is not None:
            try:
                self.documents.append(json.loads("".join(self.buffer)))
            except (ValueError, RecursionError):
                pass
            self.buffer = None


def article_objects(node, depth=0):
    if depth > 8:
        return
    if isinstance(node, list):
        for item in node:
            yield from article_objects(item, depth + 1)
    if isinstance(node, dict):
        types = node.get("@type", [])
        if isinstance(types, str):
            types = [types]
        if isinstance(types, list) and any(
            str(kind).endswith(("Article", "BlogPosting", "Essay")) for kind in types
        ):
            yield node
        yield from article_objects(node.get("@graph"), depth + 1)


def names(value):
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return value.get("name") if isinstance(value.get("name"), str) else ""
    if isinstance(value, list):
        return ", ".join(filter(None, map(names, value[:10])))
    return ""


def favicon_url(parser, page_url):
    if not page_url:
        return ""
    if parser.icons:
        def rank(item):
            rel = item[1]
            if "apple-touch-icon" in rel:
                return 0
            if rel.strip() == "icon":
                return 1
            return 2

        href = sorted(parser.icons, key=rank)[0][0]
        return urljoin(page_url, href)
    parts = urlsplit(page_url)
    return f"{parts.scheme}://{parts.netloc}/favicon.ico"


def extract_metadata(html, page_url=None):
    parser = HeadParser()
    parser.feed(html)
    article = next((item for doc in parser.documents for item in article_objects(doc)), {})
    fields = {
        "title": (parser.meta.get("og:title") or names(article.get("headline")) or "".join(parser.title), 300),
        "author": (parser.meta.get("author") or names(article.get("author")), 200),
        "publication": (parser.meta.get("og:site_name") or names(article.get("publisher")), 200),
    }
    metadata = {key: " ".join(unescape(value).split())[:limit] for key, (value, limit) in fields.items()}
    metadata["favicon_url"] = favicon_url(parser, page_url)[:2000]
    return metadata


def shutdown(connection):
    try:
        connection.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def read_url(url, deadline, max_bytes=MAX_BYTES, *, accept="text/html", consume=None):
    parts = urlsplit(normalize_url(url))._replace(query=urlsplit(url).query)
    tls = parts.scheme == "https"
    port = 443 if tls else 80
    if parts.port is not None and parts.port != port:
        raise ValueError("Only standard web ports are supported")
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError
    address = public_address(parts.hostname, port, min(1.2, remaining))
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError
    with socket.create_connection((address, port), timeout=min(1.3, remaining)) as raw:
        if tls:
            with ssl.create_default_context().wrap_socket(raw, server_hostname=parts.hostname) as secure:
                return read_response(secure, parts, port, deadline, max_bytes, accept, consume)
        return read_response(raw, parts, port, deadline, max_bytes, accept, consume)


def read_response(sock, parts, port, deadline, max_bytes, accept, consume):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError
    sock.settimeout(min(1.3, remaining))
    timer = Timer(remaining, shutdown, args=(sock,))
    timer.daemon = True
    timer.start()
    connection = http.client.HTTPConnection(parts.hostname, port)
    connection.sock = sock
    try:
        path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~")
        if parts.query:
            path += "?" + quote(parts.query, safe="/?%:@!$&'()*+,;=-._~")
        connection.request("GET", path, headers={"User-Agent": "Tippet/1.0", "Accept": accept})
        with connection.getresponse() as response:
            if response.status in {301, 302, 303, 307, 308}:
                return response.getheader("Location"), None
            if not 200 <= response.status < 300:
                return None, None
            if response.getheader("Content-Encoding", "identity").lower() != "identity":
                return None, None
            if consume is not None:
                return None, consume(response)
            if response.headers.get_content_type() not in {"text/html", "application/xhtml+xml"}:
                return None, None
            charset = response.headers.get_content_charset("utf-8")
            return None, response.read(max_bytes).decode(charset, errors="replace")
    finally:
        timer.cancel()
        connection.close()


def fetch_page(url, *, max_bytes=MAX_BYTES):
    return fetch_public(url, lambda address, deadline: read_url(address, deadline, max_bytes))


def fetch_resource(url, *, accept, consume, timeout=8):
    def read(address, deadline):
        return read_url(address, deadline, accept=accept, consume=consume)

    return fetch_public(url, read, timeout=timeout, preserve_query=True)


def fetch_public(url, reader, *, timeout=4, preserve_query=False):
    deadline = monotonic() + timeout
    try:
        for _ in range(4):
            original_query = urlsplit(url).query if preserve_query else ""
            url = normalize_url(url)
            if preserve_query:
                url = urlsplit(url)._replace(query=original_query).geturl()
            redirect, content = reader(url, deadline)
            if content is not None:
                return url, content
            if not redirect:
                break
            url = urljoin(url, redirect)
    except (OSError, ValueError, LookupError, http.client.HTTPException, ValidationError):
        pass
    return None


def fetch_metadata(url):
    page = fetch_page(url)
    if page:
        try:
            return extract_metadata(page[1], page[0])
        except RecursionError:
            pass
    return {}
