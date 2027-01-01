from django.contrib import admin
from django.contrib.sitemaps import views as sitemap_views
from django.urls import include, path

from accounts import views as accounts_views
from core import manage, views
from core.sitemaps import sitemaps
from reading import podcasts, reader

urlpatterns = [
    path("", views.home, name="home"),
    path("example/", views.example, name="example"),
    path("example/<str:tab>/", views.example, name="example-tab"),
    path("sample/<str:tab>/", views.example, {"legacy": True}, name="home-tab"),
    path("health/", views.health, name="health"),
    path("contact/", views.contact, name="contact"),
    path("admin/", admin.site.urls),
    path("five/", views.five, name="five"),
    path("five/<slug:slug>/", views.edition, name="edition"),
    path("article/<int:pk>/", views.article, name="article"),
    path("account/", include("accounts.urls")),
    path("manage/", manage.ManageEssays.as_view(), name="manage-essays"),
    path("manage/highlights/", manage.ManageHighlights.as_view(), name="manage-highlights"),
    path("manage/essay/new/", manage.AddEssay.as_view(), name="new-essay"),
    path("manage/highlight/new/", manage.EditHighlight.as_view(), name="new-highlight"),
    path("manage/highlight/<int:pk>/", manage.EditHighlight.as_view(), name="edit-highlight"),
    path("manage/highlight/<int:pk>/preview/", manage.entry_action, {"kind": "highlight", "action": "preview"}, name="preview-highlight"),
    path("manage/highlight/<int:pk>/delete/", manage.entry_action, {"kind": "highlight", "action": "delete"}, name="delete-highlight"),
    path("manage/favourites/", manage.favourites, name="manage-favourites"),
    path("manage/profile/visibility/", accounts_views.profile_visibility, name="profile-visibility"),
    path("manage/preview/", views.preview_profile, name="preview-profile"),
    path("manage/preview/highlights/", views.preview_profile, {"tab": "highlights"}, name="preview-highlights"),
    path("manage/preview/favourites/", views.preview_profile, {"tab": "favourites"}, name="preview-favourites"),
    path("manage/preview/reading/<int:pk>/", views.preview_reading, name="preview-reading"),
    path("manage/metadata/", manage.metadata, name="metadata"),
    path("manage/reader/", reader.reader, name="reader"),
    path("manage/reader/article/", reader.article, name="reader-article"),
    path("manage/reader/register/", reader.register_article, name="reader-register"),
    path("manage/reader/sync/", reader.sync_highlight, name="reader-sync"),
    path("manage/reader/remove/<int:pk>/", reader.remove_highlight, name="reader-remove"),
    path("manage/podcasts/", podcasts.player, name="podcasts"),
    path("manage/podcasts/search/", podcasts.catalog, name="podcast-catalog"),
    path("manage/podcasts/feed/", podcasts.feed, name="podcast-feed"),
    path("manage/podcasts/excerpt/", podcasts.transcript_excerpt, name="podcast-excerpt"),
    path("manage/podcasts/audio/", podcasts.episode_audio, name="podcast-audio"),
    path("manage/podcasts/save/", podcasts.save_clip, name="podcast-save"),
    path("manage/bookmarklet/", manage.bookmarklet, name="bookmarklet"),
    path("manage/capture/", views.capture, name="capture"),
    path("manage/highlight/saved/", manage.highlight_saved, name="highlight-saved"),
    path("robots.txt", views.robots, name="robots"),
    path("sitemap.xml", sitemap_views.index, {"sitemaps": sitemaps}, name="sitemap"),
    path("sitemap-<section>.xml", sitemap_views.sitemap, {"sitemaps": sitemaps}, name="django.contrib.sitemaps.views.sitemap"),
    path("<slug:username>/", views.profile, name="profile"),
    path("<slug:username>/reading/<int:pk>/", views.profile_reading, name="profile-reading"),
    path("<slug:username>/highlights/", views.profile, {"tab": "highlights"}, name="profile-highlights"),
    path("<slug:username>/favourites/", views.profile, {"tab": "favourites"}, name="profile-favourites"),
    path("<slug:username>/highlights/<uuid:identifier>/", views.highlight, name="highlight"),
    path("<slug:username>/rss/", views.ProfileFeed(), name="profile-feed"),
]

handler400 = "core.errors.bad_request"
handler403 = "core.errors.permission_denied"
handler404 = "core.errors.page_not_found"
handler500 = "core.errors.server_error"
