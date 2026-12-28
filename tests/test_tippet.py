import json
import socket
from io import StringIO
from unittest.mock import patch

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
from writing.models import Essay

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
        public = Essay.objects.create(user=self.owner, title="Featured essay", markdown_content="A published essay",
                                     status=Publication.PUBLIC)
        Essay.objects.create(user=self.owner, title="Unpublished featured draft", markdown_content="Draft")
        Essay.objects.create(user=self.other, title="Unrelated essay", markdown_content="Another essay",
                             status=Publication.PUBLIC)

        featured_source = find_source("https://example.org/featured-reading")
        Highlight.objects.create(
            user=self.owner, quotation="A featured highlight", status=Publication.PUBLIC,
            source=featured_source, source_title="Featured reading", source_author="Featured Author",
        )
        Highlight.objects.create(user=self.owner, quotation="A private featured highlight", status=Publication.PRIVATE)
        landing = self.client.get(reverse("home"))
        self.assertContains(landing, "A place for the things you underline.")
        self.assertContains(landing, "A featured highlight")
        self.assertNotContains(landing, "A private featured highlight")
        self.assertNotContains(landing, "Featured essay")

        response = self.client.get(reverse("home"), {"view": "essays"})
        self.assertContains(response, "Featured Writer")
        self.assertContains(response, "The public bio")
        self.assertContains(response, f'href="{self.owner.get_absolute_url()}"')
        self.assertNotContains(response, "My Five")
        self.assertContains(response, reverse("article", args=[featured_source.pk]))
        self.assertContains(response, "Featured reading")
        self.assertNotContains(response, "Unpublished featured draft")
        self.assertNotContains(response, "Unrelated essay")

        self.owner.is_profile_public = False
        self.owner.save()
        response = self.client.get(reverse("home"))
        self.assertNotContains(response, "landing-profile")
        self.assertNotContains(response, "Example page")
        self.assertNotContains(response, "How to Get Startup Ideas")
        self.assertNotContains(response, "Featured Writer")
        self.assertNotContains(response, "Featured essay")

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
                "email": email, "username": "untrusted-address", "display_name": display_name,
                "password1": PASSWORD, "password2": PASSWORD,
            })
            self.assertRedirects(response, reverse("login"))
            self.assertEqual(User.objects.get(email=email).username, expected)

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
    def test_essay_save_publish_rename_and_preview(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse("new-essay"), {
            "title": "A Draft", "markdown_content": "## Heading\n\nText[^1]\n\n[^1]: A note.", "status": "draft",
        })
        entry = Essay.objects.get()
        edit = reverse("edit-essay", args=[entry.pk])
        self.assertRedirects(response, edit)
        self.assertContains(self.client.get(reverse("manage-essays")), "A Draft")
        self.assertEqual(self.client.get(entry.get_absolute_url()).status_code, 404)
        self.assertContains(self.client.get(reverse("preview-essay", args=[entry.pk])), "A note.")
        url = entry.get_absolute_url()
        self.assertRedirects(self.client.post(edit, {
            "title": "Published essay", "markdown_content": "New **body**", "status": "public",
        }), edit)
        entry.refresh_from_db()
        self.assertEqual(entry.get_absolute_url(), url)
        response = Client().get(url)
        self.assertContains(response, "<strong>body</strong>", html=True)
        self.assertContains(response, "Published essay")
        self.assertContains(response, 'property="og:title"')
        self.owner.is_profile_public = False
        self.owner.save()
        self.assertEqual(Client().get(url).status_code, 404)
        reading_source = find_source("https://example.org/published-reading")
        Highlight.objects.create(
            user=self.owner, quotation="A passage worth keeping", status=Publication.PUBLIC,
            source=reading_source, source_title="Published reading", source_author="Demo Author",
        )
        self.assertContains(self.client.get(reverse("preview-profile")), "Published reading")

    def test_preview_can_toggle_profile_visibility(self):
        self.owner.is_profile_public = False
        self.owner.save()
        self.client.force_login(self.owner)
        preview = reverse("preview-profile")
        self.assertContains(self.client.get(preview), "Make page public")
        response = self.client.post(reverse("profile-visibility"), {
            "is_profile_public": "true", "next": preview,
        })
        self.assertRedirects(response, preview)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.is_profile_public)
        self.assertContains(self.client.get(preview), "Make private")
        self.assertContains(self.client.get(self.owner.get_absolute_url()), self.owner.display_name)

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
        self.assertContains(self.client.post(reverse("manage-highlights"), {"q": "Private observation"}), "First title")
        self.assertNotContains(self.client.get(reverse("profile-highlights", args=["tom"])), "Private observation")
        self.client.force_login(self.other)
        for name in ("edit-highlight", "preview-highlight", "delete-highlight"):
            self.assertEqual(self.client.get(reverse(name, args=[entry.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("delete-highlight", args=[entry.pk])).status_code, 404)
        self.assertNotContains(self.client.post(reverse("manage-highlights"), {"q": "Private observation"}), "First title")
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
        public = Essay.objects.create(user=self.owner, title="A readable thought", markdown_content="Public text", status=Publication.PUBLIC)
        draft = Essay.objects.create(user=self.owner, title="Secret essay", markdown_content="Sensitive draft")
        hidden = Essay.objects.create(user=self.other, title="Hidden essay", markdown_content="Hidden profile", status=Publication.PUBLIC)
        highlight = Highlight.objects.create(user=self.owner, quotation="Open passage", status=Publication.PUBLIC)
        Highlight.objects.create(user=self.owner, quotation="Secret passage", status=Publication.PRIVATE)
        feed = self.client.get(reverse("profile-feed", args=["tom"]))
        self.assertContains(feed, highlight.quotation)
        self.assertNotContains(feed, public.title)
        self.assertNotContains(feed, draft.title)
        self.assertNotContains(feed, "Secret passage")
        self.assertEqual(self.client.get(reverse("profile-feed", args=["jo"])).status_code, 404)
        self.assertContains(self.client.get("/sitemap.xml"), "sitemap-essays.xml")
        sitemap = self.client.get("/sitemap-essays.xml")
        self.assertContains(sitemap, public.get_absolute_url())
        self.assertNotContains(sitemap, draft.get_absolute_url())
        self.assertNotContains(sitemap, hidden.get_absolute_url())
        self.assertContains(self.client.get("/sitemap-highlights.xml"), highlight.get_absolute_url())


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
        self.assertNotContains(self.client.get(self.owner.get_absolute_url()), "My Five")
        self.assertRedirects(self.client.post(url, favourite_payload(picks, "public")), url)
        self.assertContains(self.client.get(public_url), "My personal picks")
        self.assertContains(self.client.get(self.owner.get_absolute_url()), "My Five")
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
        self.assertContains(self.client.get(reverse("bookmarklet")), "data-bookmarklet")
        self.assertContains(self.client.get(reverse("new-highlight")), "data-capture-target")
        with patch("core.manage.fetch_metadata", return_value={}):
            response = self.client.post(reverse("metadata"), {"source_url": "https://example.org/article"})
        self.assertEqual(response.json(), {})
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(self.client.get(reverse("metadata")).status_code, 405)
        self.assertEqual(self.client.post(reverse("metadata"), {"source_url": "file:///data"}).status_code, 400)
        self.assertEqual(self.client.post(reverse("new-highlight"), {"quotation": "Captured anyway"}).status_code, 302)
        self.assertEqual(Highlight.objects.get().status, "private")

    def test_metadata_mutation_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        self.assertEqual(client.post(reverse("metadata"), {"source_url": "https://example.org/article"}).status_code, 403)


class ReaderTests(WebTest):
    def test_reader_extracts_public_article_text_without_creating_server_records(self):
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
        self.assertContains(self.client.get(reverse("reader")), "Articles, highlights and notes are saved in this browser.")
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
            <script type="application/ld+json">
            {"@graph":[{"@type":"NewsArticle","author":[{"name":"Jo"},{"name":"Pia"}],"publisher":{"name":"Press"}}]}
            </script>
        """), {"title": "Main title", "author": "Jo, Pia", "publication": "Press"})
        self.assertEqual(extract_metadata("<title>Fallback</title>")["title"], "Fallback")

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


class SeedTests(TestCase):
    @override_settings(DEBUG=True)
    def test_seed_is_complete_and_repeatable(self):
        output = StringIO()
        call_command("seed_dev", stdout=output)
        call_command("seed_dev", stdout=output)
        example = User.objects.get(username="tom")
        self.assertEqual(example.essays.public().count(), 10)
        self.assertEqual(example.highlights.public().count(), 15)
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
