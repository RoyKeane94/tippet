from functools import wraps
from hashlib import sha256
from tempfile import TemporaryFile

from django import forms
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_POST, require_safe

from core.models import Publication
from reading.models import Highlight
from .metadata import fetch_resource
from .podcast_feeds import load_excerpt, load_feed, search_catalog

MAX_EPISODE_MS = 3 * 60 * 60 * 1000
MINUTE_MS = 60_000
MAX_AUDIO_BYTES = 200 * 1024 * 1024
EPISODE_SALT = "podcasts.episode"


class ClipTimeForm(forms.Form):
    end_ms = forms.IntegerField(min_value=1, max_value=MAX_EPISODE_MS)


class TranscriptForm(ClipTimeForm):
    title = forms.CharField(max_length=300)
    text = forms.CharField(max_length=12_000)


def timestamp(milliseconds):
    minutes, seconds = divmod(milliseconds // 1000, 60)
    return f"{minutes}:{seconds:02d}"


def podcast_access(view):
    @login_required
    @wraps(view)
    def protected(request, *args, **kwargs):
        if not (request.user.is_active and request.user.is_superuser):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return protected


@podcast_access
@require_safe
def player(request):
    return render(request, "private/podcasts.html", {"page_title": "Podcasts", "tab": "podcasts"})


def selected_episode(request):
    try:
        episode = signing.loads(request.POST.get("episode", ""), salt=EPISODE_SALT, max_age=12 * 60 * 60)
    except signing.BadSignature:
        return None
    return episode if episode["user"] == request.user.pk else None


def invalid_episode():
    return JsonResponse({"error": "Reload the feed and choose the episode again."}, status=400)


@podcast_access
@require_POST
def catalog(request):
    query = " ".join(request.POST.get("query", "").split())
    if not 2 <= len(query) <= 200:
        return JsonResponse({"error": "Enter at least two characters to search for a show."}, status=400)

    key = "podcast-catalog:" + sha256(query.lower().encode("utf-8")).hexdigest()
    shows = cache.get(key)
    if shows is None:
        shows = search_catalog(query)
        if shows is None:
            return JsonResponse({"error": "Apple Podcasts search is unavailable. Try again shortly."}, status=502)
        cache.set(key, shows, 600)
    return JsonResponse({"shows": shows})


@podcast_access
@require_POST
def feed(request):
    url = request.POST.get("url", "").strip()
    data = load_feed(url) if url and len(url) <= 2000 else None
    if not data:
        return JsonResponse({"error": "Tippet couldn’t open this podcast RSS feed."}, status=422)

    show = data["title"]
    episodes = []
    for entry in data["episodes"]:
        token = signing.dumps({**entry, "user": request.user.pk, "show": show}, salt=EPISODE_SALT, compress=True)
        episodes.append({"title": entry["title"], "audio": entry["audio"],
                         "timed": bool(entry["transcript"]), "token": token})
    return JsonResponse({"title": show, "episodes": episodes})


@podcast_access
@require_POST
def transcript_excerpt(request):
    episode = selected_episode(request)
    if not episode:
        return invalid_episode()
    form = ClipTimeForm(request.POST)
    if not form.is_valid():
        return JsonResponse({"error": "Choose a valid playback position."}, status=400)
    end_ms = form.cleaned_data["end_ms"]
    text = load_excerpt(episode["transcript"], max(0, end_ms - MINUTE_MS), end_ms) if episode["transcript"] else ""
    return JsonResponse({"text": text})


def copy_audio(response, destination):
    mime = response.headers.get_content_type()
    if not mime.startswith("audio/") and mime != "application/octet-stream":
        raise ValueError("Expected podcast audio.")
    length = response.getheader("Content-Length")
    if length and not 0 < int(length) <= MAX_AUDIO_BYTES:
        raise ValueError("Episode is too large.")

    total = 0
    while chunk := response.read(64 * 1024):
        total += len(chunk)
        if total > MAX_AUDIO_BYTES:
            raise ValueError("Episode is too large.")
        destination.write(chunk)
    if not total or (length and total != int(length)):
        raise ValueError("Incomplete episode.")
    destination.seek(0)
    return mime


@podcast_access
@require_POST
def episode_audio(request):
    episode = selected_episode(request)
    if not episode:
        return invalid_episode()

    audio = TemporaryFile()
    try:
        resource = fetch_resource(episode["audio"], accept="audio/*, application/octet-stream",
                                  consume=lambda response: copy_audio(response, audio), timeout=30)
        if resource:
            return FileResponse(audio, content_type=resource[1], as_attachment=True, filename="episode.audio")
    except Exception:
        audio.close()
        raise
    audio.close()
    return JsonResponse({"error": "Tippet couldn’t read the episode audio. Try the downloaded file instead."}, status=422)


@podcast_access
@require_POST
def save_clip(request):
    if request.content_type != "application/x-www-form-urlencoded":
        return JsonResponse({"error": "Send transcript text only."}, status=415)

    form = TranscriptForm(request.POST)
    if not form.is_valid():
        return JsonResponse({"error": "Tippet couldn’t save this transcript."}, status=400)

    end_ms = form.cleaned_data["end_ms"]
    start_ms = max(0, end_ms - MINUTE_MS)
    time_range = f"{timestamp(start_ms)}–{timestamp(end_ms)}"
    episode = selected_episode(request) if request.POST.get("episode") else None
    if request.POST.get("episode") and not episode:
        return invalid_episode()
    episode_title = episode["title"] if episode else form.cleaned_data["title"]
    title = episode_title[:300 - len(time_range) - 3]
    highlight = Highlight.objects.create(
        user=request.user,
        quotation=form.cleaned_data["text"],
        source_title=f"{title} · {time_range}",
        source_publication=episode["show"] if episode else "",
        status=Publication.PRIVATE,
    )
    return JsonResponse({
        "text": highlight.quotation,
        "time_range": time_range,
        "url": reverse("edit-highlight", args=[highlight.pk]),
    }, status=201)
