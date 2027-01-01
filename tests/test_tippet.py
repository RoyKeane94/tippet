import json
import socket
from email.message import Message
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from accounts.views import verification_token
from core.email import ResendBackend
from core.markdown import render_markdown
from core.models import ContactMessage, ErrorLog, Publication
from editorial.models import EditorialContributor, EditorialEdition
from reading.metadata import extract_metadata, fetch_metadata, public_address
from reading.models import Highlight, Source, UserFavouriteCollection
from reading.sources import find_source, normalize_url
from core.bookmarklet import bookmarklet_href
from core.views import consecutive_highlight_groups

User = get_user_model()
PASSWORD = "My-decent-password-719"


@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class WebTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(
            username="Tom", email="tom@example.test", password=PASSWORD,
            display_name="Tom Barratt", is_profile_public=True,
        )
        cls.other = User.objects.create_user(
            username="jo", email="jo@example.test", password=PASSWORD, display_name="Jo",
            is_profile_public=False,
        )


class AccountTests(WebTest):
    @override_settings(REGISTRATION_OPEN=True)
    def test_signup_login_verification_and_deletion(self):
        self.assertContains(self.client.get(reverse("home")), f'href="{reverse("signup")}"')
        self.owner.is_superuser = True
        self.owner.save()
        spotlight_source = find_source("https://example.org/signup-spotlight")
        Highlight.objects.create(
            user=self.owner, quotation="A signup spotlight passage", status=Publication.PUBLIC,
            source=spotlight_source,
            source_title="Signup spotlight", source_author="Spotlight Author",
        )
        signup = self.client.get(reverse("signup"))
        self.assertContains(signup, "Start your collection")
        self.assertContains(signup, "Private by default. Yours to share.")
        self.assertContains(signup, "Free to get started.")
        self.assertContains(signup, "Create collection")
        self.assertContains(signup, "At least 8 characters.")
        self.assertContains(signup, "Keep the things you underline")
        self.assertContains(signup, "View collection")
        self.assertContains(signup, f'href="{self.owner.get_absolute_url()}"')
        self.assertNotContains(signup, f'href="{reverse("example")}"')
        self.assertNotContains(signup, "Confirm password")
        self.assertNotContains(signup, "Your password can’t be entirely numeric.")
        response = self.client.post(reverse("signup"), {
            "email": "New@Example.test", "display_name": "A Writer",
            "password1": PASSWORD,
        })
        self.assertRedirects(response, reverse("onboarding"))
        user = User.objects.get(email="new@example.test")
        self.assertEqual(user.get_absolute_url(), "/a-writer/")
        self.assertTrue(user.is_profile_public)
        self.assertFalse(user.email_verified)
        link = mail.outbox[0].body.splitlines()[-1]
        path = "/" + link.split("/", 3)[3]
        self.assertContains(self.client.get(path), "Verify email address")
        user.refresh_from_db()
        self.assertFalse(user.email_verified)
        self.assertEqual(self.client.post(path).status_code, 302)
        user.refresh_from_db()
        self.assertTrue(user.email_verified)
        self.assertFalse(verification_token.check_token(user, path.rstrip("/").rsplit("/", 1)[-1]))
        self.assertRedirects(self.client.post(reverse("login"), {"username": "NEW@example.test", "password": PASSWORD}),
                             reverse("manage-essays"))
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.assertRedirects(self.client.post(reverse("delete-account"), {"password": PASSWORD}), reverse("home"))
        self.assertFalse(User.objects.filter(pk=user.pk).exists())

    @override_settings(REGISTRATION_OPEN=True)
    def test_landing_features_only_public_writing_from_a_public_superuser(self):
        self.owner.display_name = "Featured Writer"
        self.owner.biography = "The public bio"
        self.owner.is_superuser = self.owner.is_staff = True
        self.owner.save()
        featured_source = find_source("https://example.org/featured-reading")
        Highlight.objects.create(
            user=self.owner, quotation="A featured highlight", status=Publication.PUBLIC,
            source=featured_source, source_title="Featured reading", source_author="Featured Author",
        )
        Highlight.objects.create(user=self.owner, quotation="A private featured highlight", status=Publication.PRIVATE)
        landing = self.client.get(reverse("home"))
        self.assertContains(landing, "A place for the things you underline.")
        self.assertContains(landing, "What about everything they read online?")
        self.assertContains(landing, "Keep the paragraph that made the article worth reading.")
        self.assertContains(landing, "Private by default.")
        self.assertContains(landing, "Featured reading")
        self.assertNotContains(landing, "A featured highlight")
        self.assertNotContains(landing, "A private featured highlight")
        response = self.client.get(reverse("home"), {"view": "highlights"})
        self.assertContains(response, "A featured highlight")
        self.assertContains(response, "Featured Writer")
        self.assertContains(response, "The public bio")
        self.assertContains(response, f'href="{self.owner.get_absolute_url()}"')
        self.assertNotContains(response, "My Five")
        self.assertContains(response, "Featured reading")
        self.assertContains(response, "Save to Tippet", count=1)  # Shared footer only.
        self.assertContains(response, f'<a href="{reverse("bookmarklet")}">Save to Tippet</a>', html=True)
        self.assertContains(response, "profile-header")
        self.assertContains(response, "profile-highlight-feed")
        self.assertNotContains(response, "Unpublished featured draft")
        self.assertNotContains(response, "Unrelated essay")

        self.owner.is_profile_public = False
        self.owner.save()
        response = self.client.get(reverse("home"))
        self.assertNotContains(response, "landing-profile")
        self.assertNotContains(response, "Example page")
        self.assertNotContains(response, "How to Get Startup Ideas")
        self.assertNotContains(response, "Featured Writer")
        self.client.force_login(self.owner)
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Workspace")
        self.assertNotContains(response, "Create account")

    @override_settings(REGISTRATION_OPEN=False)
    def test_closed_registration_and_password_reset(self):
        landing = self.client.get(reverse("home"))
        self.assertContains(landing, "A place for the things you underline.")
        self.assertNotContains(landing, f'href="{reverse("signup")}"')
        self.assertEqual(self.client.get(reverse("signup")).status_code, 404)
        response = self.client.post(reverse("password_reset"), {"email": self.owner.email})
        self.assertRedirects(response, reverse("password_reset_done"))
        reset_url = next(line for line in mail.outbox[0].body.splitlines() if line.startswith("http"))
        path = "/" + reset_url.split("/", 3)[3]
        confirm = self.client.get(path)
        self.assertEqual(confirm.status_code, 302)
        new_password = "A-better-password-279"
        self.assertRedirects(self.client.post(confirm.url, {
            "new_password1": new_password, "new_password2": new_password,
        }), reverse("password_reset_complete"))
        self.assertTrue(self.client.login(email=self.owner.email, password=new_password))
        self.assertRedirects(self.client.post(reverse("password_change"), {
            "old_password": new_password, "new_password1": PASSWORD, "new_password2": PASSWORD,
        }), reverse("password_change_done"))

    @override_settings(REGISTRATION_OPEN=True)
    def test_signup_generates_distinct_valid_page_addresses(self):
        self.assertNotContains(self.client.get(reverse("signup")), 'name="username"')
        for index, (display_name, expected) in enumerate((
            ("José Silva", "jose-silva"),
            ("JOSE SILVA", "jose-silva-2"),
            ("FIVE", "five-2"),
            ("Tom", "tom-2"),
            ("李", "reader"),
            ("R", "r-reader"),
            ("A" * 100, "a" * 40),
            ("A" * 100, "a" * 38 + "-2"),
        )):
            email = f"reader-{index}@example.test"
            response = self.client.post(reverse("signup"), {
                "email": email, "display_name": display_name, "password1": PASSWORD,
            })
            self.assertRedirects(response, reverse("onboarding"))
            self.assertEqual(User.objects.get(email=email.lower()).username, expected)
            self.client.post(reverse("logout"))

    def test_admin_can_create_account(self):
        self.owner.is_staff = self.owner.is_superuser = True
        self.owner.save()
        self.client.force_login(self.owner)
        response = self.client.post(reverse("admin:accounts_user_add"), {
            "email": "admincreated@example.test", "username": "invited", "display_name": "Invited",
            "password1": PASSWORD, "password2": PASSWORD,
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.get(username="invited").check_password(PASSWORD))


class PublishingTests(WebTest):
    def test_add_essay_by_url_and_profile_preview_reading_list(self):
        self.client.force_login(self.owner)
        article_url = "https://example.org/saved-article"
        response = self.client.post(reverse("new-essay"), {
            "source_url": article_url,
            "source_title": "A saved article",
            "source_author": "Saved Author",
            "action": "private",
        })
        self.assertRedirects(response, reverse("manage-essays"))
        entry = Highlight.objects.get(user=self.owner, source__canonical_url=normalize_url(article_url))
        self.assertEqual(entry.quotation, "")
        self.assertContains(self.client.get(reverse("manage-essays")), "A saved article")
        self.assertContains(self.client.get(reverse("article", args=[entry.source.pk])), "A saved article")
        duplicate = self.client.post(reverse("new-essay"), {"source_url": article_url, "action": "private"})
        self.assertContains(duplicate, "already in your collection")
        self.assertEqual(Highlight.objects.filter(user=self.owner, source=entry.source).count(), 1)
        reading_source = find_source("https://example.org/published-reading")
        Highlight.objects.create(
            user=self.owner, quotation="A passage worth keeping", status=Publication.PUBLIC,
            source=reading_source, source_title="Published reading", source_author="Demo Author",
        )
        self.assertContains(self.client.get(reverse("preview-profile")), "Published reading")

    def test_reading_page_shows_source_details_once_above_highlights(self):
        source = find_source("https://example.org/shared-reading-page")
        source.title = "Shared reading title"
        source.author = "Reading Author"
        source.save()
        for passage, note in (("First saved passage", ""), ("Second saved passage", "A note on this passage")):
            Highlight.objects.create(
                user=self.owner, source=source, status=Publication.PUBLIC,
                quotation=passage, observation=note, source_publication="Reading Journal",
            )

        public_url = reverse("profile-reading", args=[self.owner.username, source.pk])
        preview_url = reverse("preview-reading", args=[source.pk])
        self.client.force_login(self.owner)
        for url in (public_url, preview_url):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, "<h1>Shared reading title</h1>", html=True)
                self.assertContains(response, "Reading Author · Reading Journal", count=1)
                self.assertContains(response, 'class="highlight"', count=2)
                self.assertContains(response, "First saved passage")
                self.assertContains(response, "Second saved passage")
                self.assertContains(response, '<aside class="margin-note">', count=1)
                self.assertContains(response, "A note on this passage")
                self.assertNotContains(response, 'class="attribution"')

    def test_profile_privacy_lives_in_settings(self):
        self.owner.is_profile_public = False
        self.owner.save()
        self.client.force_login(self.owner)
        preview = reverse("preview-profile")
        settings_url = reverse("settings")
        preview_response = self.client.get(preview)
        self.assertNotContains(preview_response, "Make page public")
        self.assertNotContains(preview_response, "Workspace")
        self.assertContains(preview_response, "Profile is private")
        visibility_url = reverse("profile-visibility")
        response = self.client.post(
            visibility_url,
            {"is_profile_public": "true"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["is_profile_public"])
        self.assertIn(self.owner.username, data["share_url"])
        self.assertContains(self.client.get(settings_url), "Make my profile public")
        response = self.client.post(settings_url, {
            "display_name": self.owner.display_name,
            "biography": self.owner.biography,
            "website_url": "",
            "location": "",
            "social_url": "",
            "is_profile_public": "on",
        })
        self.assertRedirects(response, settings_url)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.is_profile_public)
        find_source("https://example.org/public-profile")
        Highlight.objects.create(
            user=self.owner, quotation="A public passage", status=Publication.PUBLIC,
            source=find_source("https://example.org/public-profile"),
            source_title="Public reading", source_author="Author",
        )
        self.assertContains(self.client.get(self.owner.get_absolute_url()), self.owner.display_name)
        self.assertNotContains(self.client.get(preview), "collection")
        self.assertContains(self.client.get(preview), "Public")

    def test_article_page_lists_public_savers_for_shared_url(self):
        source = find_source("https://example.org/shared-article")
        Highlight.objects.create(
            user=self.owner, quotation="One", status=Publication.PUBLIC,
            source=source, source_title="Shared article", source_author="Shared Author",
        )
        self.other.is_profile_public = True
        self.other.save()
        Highlight.objects.create(
            user=self.other, quotation="Two", status=Publication.PUBLIC,
            source=source, source_title="Shared article", source_author="Shared Author",
        )
        response = self.client.get(reverse("article", args=[source.pk]))
        self.assertContains(response, "Saved by 2 readers")
        self.assertContains(response, self.owner.display_name)
        self.assertContains(response, self.other.display_name)
        self.assertContains(response, source.canonical_url)

    def test_private_highlights_source_local_overrides_and_ownership(self):
        self.client.force_login(self.owner)
        body = {"quotation": "An isolated passage", "source_url": "https://example.org/essay?utm_source=book",
                "source_title": "First title", "source_author": "First author", "observation": "Private observation"}
        self.assertEqual(self.client.post(reverse("new-highlight"), body).status_code, 302)
        entry = Highlight.objects.get()
        self.assertEqual(entry.status, Publication.PRIVATE)
        self.assertEqual(entry.source.canonical_url, "https://example.org/essay")
        self.assertEqual(entry.source.title, "")
        self.assertContains(self.client.get(reverse("manage-highlights"), {"q": "Private observation"}), "First title")
        self.assertEqual(self.client.get(reverse("profile-highlights", args=["tom"])).status_code, 404)
        self.client.force_login(self.other)
        for name in ("edit-highlight", "preview-highlight", "delete-highlight"):
            self.assertEqual(self.client.get(reverse(name, args=[entry.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("delete-highlight", args=[entry.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("manage-highlights"), {"q": "Private observation"}), "First title")
        self.client.post(reverse("new-highlight"), {**body, "source_title": "Second title", "action": "publish"})
        self.assertEqual(Source.objects.count(), 1)
        entry.refresh_from_db()
        self.assertEqual(entry.article_title, "First title")
        self.assertEqual(self.client.get(entry.get_absolute_url()).status_code, 404)
        other = Highlight.objects.get(user=self.other)
        self.assertEqual(other.article_title, "Second title")
        self.assertEqual(self.client.get(other.get_absolute_url()).status_code, 404)
        self.assertNotContains(self.client.get(reverse("export")), "First title")
        self.assertContains(self.client.get(reverse("export")), "Second title")

    def test_rss_and_sitemap_contain_only_public_items(self):
        highlight = Highlight.objects.create(user=self.owner, quotation="Open passage", status=Publication.PUBLIC)
        Highlight.objects.create(user=self.owner, quotation="Secret passage", status=Publication.PRIVATE)
        feed = self.client.get(reverse("profile-feed", args=["tom"]))
        self.assertContains(feed, highlight.quotation)
        self.assertNotContains(feed, "Secret passage")
        self.assertEqual(self.client.get(reverse("profile-feed", args=["jo"])).status_code, 404)
        self.assertContains(self.client.get("/sitemap-highlights.xml"), highlight.get_absolute_url())
        self.assertNotContains(self.client.get("/sitemap.xml"), "sitemap-essays.xml")


def favourite_payload(urls, status):
    result = {"status": status, "introduction": "My personal picks", "form-TOTAL_FORMS": "5",
              "form-INITIAL_FORMS": "0", "form-MIN_NUM_FORMS": "0", "form-MAX_NUM_FORMS": "5"}
    result.update({f"form-{index}-url": url for index, url in enumerate(urls)})
    return result


class SelectionTests(WebTest):
    def test_favourites_publish_order_and_unpublish(self):
        self.client.force_login(self.owner)
        url = reverse("manage-favourites")
        public_url = reverse("profile-favourites", args=["tom"])
        picks = [f"https://example.org/{i}" for i in range(5)]
        response = self.client.post(url, favourite_payload(picks[:4], "public"))
        self.assertContains(response, "exactly five")
        self.assertFalse(UserFavouriteCollection.objects.exists())
        self.assertRedirects(self.client.post(url, favourite_payload(picks[:4], "private")), url)
        self.assertEqual(self.client.get(public_url).status_code, 404)
        self.assertEqual(self.client.get(self.owner.get_absolute_url()).status_code, 404)
        self.assertRedirects(self.client.post(url, favourite_payload(picks, "public")), url)
        self.assertContains(self.client.get(public_url), "My personal picks")
        self.assertRedirects(self.client.get(self.owner.get_absolute_url()), public_url)
        self.assertContains(self.client.get(public_url), "My Five")
        self.assertRedirects(self.client.post(url, favourite_payload(list(reversed(picks)), "public")), url)
        self.assertEqual(list(UserFavouriteCollection.objects.get().selections.values_list("source__canonical_url", flat=True)), list(reversed(picks)))
        self.assertRedirects(self.client.post(url, favourite_payload(picks[:3], "private")), url)
        self.assertEqual(self.client.get(public_url).status_code, 404)

    def test_admin_edition_requires_approval_complete_and_can_reorder(self):
        self.owner.is_staff = self.owner.is_superuser = True
        self.owner.save()
        self.client.force_login(self.owner)
        contributor = EditorialContributor.objects.create(
            name="Nora (fictional)", slug="nora", profession="Fictional writer", biography="Example.",
            internal_contact_email="hidden@example.test", is_example=True,
        )
        sources = [find_source(f"https://example.org/edition/{index}") for index in range(5)]
        url = reverse("admin:editorial_editorialedition_add")
        payload = {
            "contributor": contributor.pk, "status": "public", "selections-TOTAL_FORMS": "5",
            "selections-INITIAL_FORMS": "0", "selections-MAX_NUM_FORMS": "5",
        }
        for index, source in enumerate(sources):
            payload.update({f"selections-{index}-source_url": source.canonical_url, f"selections-{index}-position": index + 1,
                            f"selections-{index}-explanation": f"Reason for {index}"})
        self.assertContains(self.client.post(url, payload), "Record editorial approval")
        self.assertFalse(EditorialEdition.objects.exists())
        payload["editorial_approval_recorded"] = "on"
        last = {key: payload.pop(key) for key in list(payload) if key.startswith("selections-4-")}
        self.assertContains(self.client.post(url, payload), "exactly five")
        payload.update(last)
        response = self.client.post(url, payload)
        self.assertEqual(response.status_code, 302)
        published = EditorialEdition.objects.get()
        self.assertContains(Client().get(published.get_absolute_url()), "Reason for 0")
        self.assertNotContains(Client().get(published.get_absolute_url()), "hidden@example.test")
        preview = reverse("admin:editorial_preview", args=[published.pk])
        self.assertContains(self.client.get(preview), "Editorial preview")
        self.assertEqual(Client().get(preview).status_code, 302)
        payload["selections-INITIAL_FORMS"] = "5"
        for index, row in enumerate(published.selections.all()):
            payload[f"selections-{index}-id"] = row.pk
        change = reverse("admin:editorial_editorialedition_change", args=[published.pk])
        payload["selections-0-position"] = 2
        duplicate = self.client.post(change, payload)
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(published.selections.count(), 5)
        payload["selections-1-position"] = 1
        response = self.client.post(change, payload)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(published.selections.first().source_id, sources[1].pk)
        payload["status"] = "draft"
        self.assertEqual(self.client.post(change, payload).status_code, 302)
        self.assertEqual(Client().get(published.get_absolute_url()).status_code, 404)


class CaptureTests(WebTest):
    def test_metadata_failure_and_bookmarklet_bridge(self):
        self.assertContains(self.client.get(reverse("capture")), "data-capture-bridge")
        self.assertEqual(self.client.get(reverse("bookmarklet")).status_code, 302)
        self.assertEqual(self.client.get(reverse("new-highlight")).status_code, 302)
        self.client.force_login(self.owner)
        response = self.client.get(reverse("bookmarklet"))
        self.assertContains(response, "bookmarks bar")
        self.assertIn("javascript:", response.content.decode())
        self.assertIn(reverse("capture"), response.content.decode())
        bookmarklet_js = (Path(__file__).resolve().parents[1] / "static/js/tippet.js").read_text()
        self.assertIn("function openCapture()", bookmarklet_js)
        self.assertNotIn("openTippetCapture", bookmarklet_js)
        capture = "https://tippet.test/manage/capture/"
        self.assertIn(capture, bookmarklet_href(capture))
        self.assertIn("selectionCache", bookmarklet_href(capture))
        self.assertContains(self.client.get(reverse("new-highlight")), "data-capture-target")
        with patch("core.manage.fetch_metadata", return_value={}):
            response = self.client.post(reverse("metadata"), {"source_url": "https://example.org/article"})
        self.assertEqual(response.json(), {})
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(self.client.get(reverse("metadata")).status_code, 405)
        self.assertEqual(self.client.post(reverse("metadata"), {"source_url": "file:///data"}).status_code, 400)
        self.assertEqual(self.client.post(reverse("new-highlight"), {"quotation": "Captured anyway"}).status_code, 302)
        self.assertEqual(Highlight.objects.get().status, "private")
        body = {"quotation": "Tab closes after bookmarklet", "close_tab": "1"}
        response = self.client.post(reverse("new-highlight"), body)
        self.assertRedirects(response, reverse("highlight-saved"))
        self.assertContains(self.client.get(reverse("highlight-saved")), "data-close-tab")

    def test_metadata_mutation_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        self.assertEqual(client.post(reverse("metadata"), {"source_url": "https://example.org/article"}).status_code, 403)


class ReaderTests(WebTest):
    def test_reader_extracts_public_article_text_without_touching_the_collection(self):
        source = "https://example.org/essay"
        html = """
        <html><head><title>A public essay</title><meta name="author" content="Demo Author"></head>
        <body><nav>Cookie preferences</nav><main><article><h1>A public essay</h1>
        <p>This opening paragraph contains enough words and punctuation to identify it as the main article.</p>
        <h2>A second section</h2>
        <p>There is some <strong>emphasised text</strong> in the article. Select this passage to highlight it.</p>
        <script>untrusted_script()</script></article></main></body></html>
        """
        self.assertEqual(self.client.get(reverse("reader")).status_code, 302)
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(reverse("reader")), "save to your Tippet collection")
        self.assertEqual(self.client.get(reverse("reader-article")).status_code, 405)
        with patch("reading.reader.fetch_page", return_value=(source, html)):
            response = self.client.post(reverse("reader-article"), {"url": source})
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        data = response.json()
        self.assertEqual(data["url"], source)
        self.assertEqual(data["title"], "A public essay")
        self.assertEqual(data["byline"], "Demo Author")
        self.assertIn({"kind": "heading", "text": "A second section"}, data["blocks"])
        self.assertNotContains(response, "Cookie preferences")
        self.assertNotContains(response, "untrusted_script")
        self.assertFalse(Source.objects.exists())
        self.assertFalse(Highlight.objects.exists())

    def test_reader_register_and_sync_highlight(self):
        self.client.force_login(self.owner)
        url = "https://example.org/reader-article"
        register = self.client.post(reverse("reader-register"), {
            "url": url, "title": "A reader article", "author": "Demo Author",
        })
        self.assertEqual(register.status_code, 200)
        self.assertTrue(register.json()["created"])
        self.assertEqual(register.status_code, 200)
        repeat = self.client.post(reverse("reader-register"), {"url": url, "title": "A reader article"})
        self.assertFalse(repeat.json()["created"])
        sync = self.client.post(reverse("reader-sync"), {
            "source_url": url,
            "source_title": "A reader article",
            "quotation": "A highlighted passage",
            "observation": "A note",
        })
        self.assertEqual(sync.status_code, 200)
        highlight_id = sync.json()["id"]
        entry = Highlight.objects.get(pk=highlight_id)
        self.assertEqual(entry.quotation, "A highlighted passage")
        self.assertEqual(entry.observation, "A note")
        self.assertEqual(entry.source.canonical_url, normalize_url(url))
        self.client.post(reverse("reader-remove", args=[highlight_id]))
        self.assertFalse(Highlight.objects.filter(pk=highlight_id).exists())

    def test_reader_handles_rejected_and_unavailable_urls(self):
        self.client.force_login(self.owner)
        endpoint = reverse("reader-article")
        with patch("reading.reader.fetch_page", return_value=None) as fetch:
            self.assertEqual(self.client.post(endpoint, {"url": "file:///document.html"}).status_code, 400)
            fetch.assert_not_called()
            self.assertEqual(self.client.post(endpoint, {"url": "https://example.org/essay"}).status_code, 422)

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        self.assertEqual(client.post(endpoint, {"url": "https://example.org/essay"}).status_code, 403)


class PodcastTests(WebTest):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.owner.is_superuser = True
        cls.owner.save(update_fields=["is_superuser"])

    def test_only_superusers_can_use_the_podcast_page_and_endpoints(self):
        page = reverse("podcasts")
        endpoints = ["podcast-catalog", "podcast-feed", "podcast-excerpt", "podcast-audio", "podcast-save"]
        for is_staff in (False, True):
            with self.subTest(is_staff=is_staff):
                self.other.is_staff = is_staff
                self.other.save(update_fields=["is_staff"])
                self.client.force_login(self.other)
                self.assertNotContains(self.client.get(reverse("reader")), f'href="{page}"')
                self.assertEqual(self.client.get(page).status_code, 403)
                for endpoint in endpoints:
                    self.assertEqual(self.client.post(reverse(endpoint)).status_code, 403, endpoint)

        self.client.force_login(self.owner)
        self.assertContains(self.client.get(reverse("reader")), f'href="{page}"')
        self.assertEqual(self.client.get(page).status_code, 200)

    def test_apple_catalog_search_returns_shows_with_usable_feeds(self):
        url = reverse("podcast-catalog")
        self.assertEqual(self.client.post(url, {"query": "Example & Friends"}).status_code, 302)
        self.client.force_login(self.owner)
        shows = {"results": [
            {"kind": "podcast", "collectionName": "Example & Friends", "artistName": "Example Audio",
             "feedUrl": "https://example.org/podcast.xml"},
            {"kind": "podcast", "collectionName": "No published feed"},
            {"kind": "song", "collectionName": "Unrelated Music", "feedUrl": "https://example.org/music.xml"},
            {"kind": "podcast", "collectionName": "Unsafe link", "feedUrl": "http://127.0.0.1/feed.xml"},
        ]}
        with patch("reading.podcast_feeds.fetch_resource", return_value=(
            "https://itunes.apple.com/search", json.dumps(shows).encode(),
        )) as fetch:
            self.assertEqual(self.client.post(url, {"query": "E"}).status_code, 400)
            response = self.client.post(url, {"query": "  Example & Friends  "})
            self.assertEqual(response.json(), {"shows": [{
                "title": "Example & Friends", "publisher": "Example Audio", "feed": "https://example.org/podcast.xml",
            }]})
            address = urlsplit(fetch.call_args.args[0])
            params = parse_qs(address.query)
            self.assertEqual(address.hostname, "itunes.apple.com")
            self.assertEqual(params["term"], ["Example & Friends"])
            self.assertEqual(params["entity"], ["podcast"])

    def save_transcript(self, *, title="Episode", text="Episode transcript.", end_ms=155_000):
        return self.client.post(
            reverse("podcast-save"), urlencode({"title": title, "text": text, "end_ms": end_ms}),
            content_type="application/x-www-form-urlencoded",
        )

    def test_browser_transcript_is_saved_as_a_private_highlight(self):
        self.client.force_login(self.owner)
        page = self.client.get(reverse("podcasts"))
        self.assertContains(page, "Save last minute")
        self.assertContains(page, "podcast-transcription.js")
        response = self.save_transcript(title="A downloaded episode")
        self.assertEqual(response.status_code, 201)
        entry = self.owner.highlights.get()
        self.assertEqual(entry.quotation, "Episode transcript.")
        self.assertEqual(entry.source_title, "A downloaded episode · 1:35–2:35")
        self.assertEqual(entry.status, Publication.PRIVATE)
        self.assertEqual(response.json()["url"], reverse("edit-highlight", args=[entry.pk]))

        response = self.save_transcript(end_ms=12_000)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["time_range"], "0:00–0:12")

    def test_save_requires_login_and_rejects_audio_or_empty_text(self):
        self.assertEqual(self.save_transcript().status_code, 302)
        self.client.force_login(self.owner)
        response = self.client.post(reverse("podcast-save"), {"clip": "a file"})
        self.assertEqual(response.status_code, 415)
        self.assertEqual(self.save_transcript(text=" ").status_code, 400)
        self.assertEqual(self.save_transcript(end_ms=0).status_code, 400)
        self.assertFalse(self.owner.highlights.exists())

    def test_feed_episode_supplies_timed_text_and_saves_feed_attribution(self):
        rss = b'''<rss version="2.0" xmlns:podcast="https://podcastindex.org/namespace/1.0">
          <channel><title>Example Show</title>
            <item><title>Episode One</title><enclosure url="/episode.mp3?utm_source=feed" type="audio/mpeg"/>
              <podcast:transcript url="/episode.vtt" type="text/vtt"/></item>
            <item><title>Episode Two</title><enclosure url="https://example.org/two.mp3" type="audio/mpeg"/></item>
            <item><title>Ignored</title><enclosure url="http://127.0.0.1/server" type="audio/mpeg"/></item>
          </channel></rss>'''
        vtt = (b"WEBVTT\n\n00:01.000 --> 00:10.000\nToo early.\n\n"
               b"00:44.000 --> 01:02.000\n<v Alex>Inside the clip.\n\n"
               b"01:32.000 --> 01:37.000\nToo late.\n")
        self.client.force_login(self.owner)
        with patch("reading.podcast_feeds.fetch_resource", side_effect=[
            ("https://example.org/feed.xml", rss), ("https://example.org/episode.vtt", vtt),
        ]) as fetch:
            feed = self.client.post(reverse("podcast-feed"), {"url": "https://example.org/feed.xml"})
            self.assertEqual(feed.status_code, 200)
            first, second = feed.json()["episodes"]
            self.assertEqual(first["audio"], "https://example.org/episode.mp3?utm_source=feed")
            self.assertTrue(first["timed"])
            self.assertFalse(second["timed"])
            response = self.client.post(reverse("podcast-excerpt"), {"episode": first["token"], "end_ms": 92_000})
            self.assertEqual(response.json(), {"text": "Inside the clip."})
            self.assertEqual(fetch.call_args.args[0], "https://example.org/episode.vtt")

        response = self.client.post(reverse("podcast-save"), urlencode({
            "title": "Ignored client title", "text": "Inside the clip.", "end_ms": 92_000, "episode": first["token"],
        }), content_type="application/x-www-form-urlencoded")
        self.assertEqual(response.status_code, 201)
        entry = self.owner.highlights.get()
        self.assertEqual(entry.source_title, "Episode One · 0:32–1:32")
        self.assertEqual(entry.source_publication, "Example Show")
        self.assertEqual(entry.status, Publication.PRIVATE)

        self.other.is_superuser = True
        self.other.save(update_fields=["is_superuser"])
        self.client.force_login(self.other)
        response = self.client.post(reverse("podcast-excerpt"), {"episode": first["token"], "end_ms": 92_000})
        self.assertEqual(response.status_code, 400)

    def test_feed_audio_relay_returns_a_bounded_episode_download(self):
        self.client.force_login(self.owner)
        with patch("reading.podcasts.load_feed", return_value={"title": "Show", "episodes": [{
            "title": "Episode", "audio": "https://example.org/episode.mp3", "transcript": "",
        }]}):
            feed = self.client.post(reverse("podcast-feed"), {"url": "https://example.org/feed.xml"})
        token = feed.json()["episodes"][0]["token"]
        endpoint = reverse("podcast-audio")

        def fetch_audio(url, *, accept, consume, timeout):
            headers = Message()
            headers["Content-Type"] = "audio/mpeg"
            data = BytesIO(b"synthetic episode bytes")
            data.headers = headers
            data.getheader = headers.get
            return url, consume(data)

        with patch("reading.podcasts.fetch_resource", side_effect=fetch_audio) as fetch:
            self.assertEqual(self.client.post(endpoint, {"episode": "invalid"}).status_code, 400)
            fetch.assert_not_called()
            response = self.client.post(endpoint, {"episode": token})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "audio/mpeg")
            self.assertEqual(b"".join(response.streaming_content), b"synthetic episode bytes")
            self.assertEqual(fetch.call_args.args[0], "https://example.org/episode.mp3")


class UtilityTests(SimpleTestCase):
    def test_normalisation_is_conservative(self):
        self.assertEqual(normalize_url("https://EXAMPLE.org:443/article?ref=first&utm_source=second&tag=a&tag=b#p"),
                         "https://example.org/article?ref=first&tag=a&tag=b#p")
        self.assertNotEqual(normalize_url("http://example.org/Article"), normalize_url("https://example.org/article"))
        self.assertNotEqual(normalize_url("https://example.org/a?q=a+b"), normalize_url("https://example.org/a?q=a%20b"))
        with self.assertRaises(ValidationError):
            normalize_url("https://person:password@example.org/")

    def test_metadata_parses_og_html_and_structured_data(self):
        self.assertEqual(extract_metadata("""
            <title>Fallback title</title><meta property="og:title" content="Main title">
            <link rel="icon" href="/icons/site.png">
            <script type="application/ld+json">
            {"@graph":[{"@type":"NewsArticle","author":[{"name":"Jo"},{"name":"Pia"}],"publisher":{"name":"Press"}}]}
            </script>
        """, "https://example.org/article"), {
            "title": "Main title",
            "author": "Jo, Pia",
            "publication": "Press",
            "favicon_url": "https://example.org/icons/site.png",
        })
        fallback = extract_metadata("<title>Fallback</title>", "https://example.org/page")
        self.assertEqual(fallback["title"], "Fallback")
        self.assertEqual(fallback["favicon_url"], "https://example.org/favicon.ico")

    def test_non_public_dns_records_are_rejected_and_redirects_revalidated(self):
        records = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 80))]
        with patch("reading.metadata.socket.getaddrinfo", return_value=records):
            with self.assertRaises(ValueError):
                public_address("invalid.example", 80, 1)
        with patch("reading.metadata.read_url", side_effect=[("/other", None), OSError()]) as read:
            self.assertEqual(fetch_metadata("https://example.org/article"), {})
            self.assertEqual(read.call_args.args[0], "https://example.org/other")

    def test_markdown_footnotes_and_sanitisation(self):
        html = render_markdown("Text[^1]\n\n[^1]: Note\n\n<script>danger()</script>\n\n<a onclick='run()' href='javascript:run()'>Link</a>")
        for unsafe in ("danger()", "onclick", "javascript:"):
            self.assertNotIn(unsafe, html)
        self.assertIn('href="#fn:1"', html)
        self.assertIn("Note", html)


class ContactAndErrorTests(WebTest):
    def test_contact_page_in_footer_and_saves_message(self):
        self.assertContains(self.client.get(reverse("home")), 'href="/contact/"')
        response = self.client.get(reverse("contact"))
        self.assertContains(response, "Contact us")
        response = self.client.post(reverse("contact"), {
            "name": "Pat Reader", "email": "pat@example.test", "subject": "Hello", "message": "A question.",
        })
        self.assertRedirects(response, reverse("contact"))
        message = ContactMessage.objects.get()
        self.assertEqual(message.email, "pat@example.test")
        self.assertIsNone(message.user_id)

    @override_settings(DEBUG=False)
    def test_custom_404_is_logged(self):
        response = self.client.get("/no-such-page/")
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "Page not found", status_code=404)
        self.assertEqual(ErrorLog.objects.filter(status_code=404).count(), 1)


class ExampleTests(WebTest):
    def test_example_essays_render_by_year_and_can_be_filtered_by_author(self):
        url = reverse("example")
        response = self.client.get(url)
        self.assertContains(response, '<h2 class="profile-year-label">2025</h2>', html=True)
        self.assertContains(response, "How to Get Startup Ideas")
        self.assertContains(response, "My approach to running a link blog")

        response = self.client.get(url, {"author": "Paul Graham"})
        self.assertContains(response, "How to Get Startup Ideas")
        self.assertNotContains(response, "My approach to running a link blog")


class SeedTests(TestCase):
    @override_settings(DEBUG=True)
    def test_seed_is_complete_and_repeatable(self):
        output = StringIO()
        call_command("seed_dev", stdout=output)
        call_command("seed_dev", stdout=output)
        example = User.objects.get(username="tom")
        self.assertGreaterEqual(example.highlights.public().exclude(source__isnull=True).count(), 7)
        self.assertEqual(example.highlights.public().count(), 22)
        self.assertEqual(example.favourites.selections.count(), 5)
        self.assertEqual(EditorialEdition.objects.public().filter(contributor__is_example=True).count(), 3)
        self.assertFalse(example.has_usable_password())


class DeliveryTests(SimpleTestCase):
    @override_settings(RESEND_API_KEY="test-key")
    def test_resend_sends_transactional_text_over_https(self):
        message = mail.EmailMessage("Verify your Tippet email", "Test message", "tippet@example.test", ["reader@example.test"])
        with patch("core.email.http.client.HTTPSConnection") as connection:
            response = connection.return_value.getresponse.return_value.__enter__.return_value
            response.status = 202
            self.assertEqual(ResendBackend().send_messages([message]), 1)
            connection.assert_called_once_with("api.resend.com", timeout=10)
            sent = connection.return_value.request.call_args
            self.assertEqual(sent.args, ("POST", "/emails"))
            self.assertEqual(sent.kwargs["headers"]["Authorization"], "Bearer test-key")
            self.assertEqual(json.loads(sent.kwargs["body"])["text"], "Test message")


class HighlightGroupingTests(SimpleTestCase):
    def test_consecutive_highlight_groups_join_same_article_only_when_adjacent(self):
        entries = [
            {"source": {"canonical_url": "https://example.org/a"}, "article_title": "A"},
            {"source": {"canonical_url": "https://example.org/a"}, "article_title": "A"},
            {"source": {"canonical_url": "https://example.org/b"}, "article_title": "B"},
            {"source": {"canonical_url": "https://example.org/a"}, "article_title": "A"},
        ]
        groups = consecutive_highlight_groups(entries)
        self.assertEqual(len(groups), 3)
        self.assertEqual(len(groups[0]), 2)
        self.assertEqual(len(groups[1]), 1)
        self.assertEqual(len(groups[2]), 1)
