from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from editorial.models import EditorialEdition
from reading.models import Highlight, UserFavouriteCollection
from writing.models import Essay
from .views import public_profiles


class PublicSitemap(Sitemap):
    def __init__(self, entries):
        self.entries = entries

    def items(self):
        return self.entries()


class Routes(Sitemap):
    def items(self):
        return ("home", "five")

    def location(self, item):
        return reverse(item)


class FavouritesSitemap(PublicSitemap):
    def location(self, item):
        return reverse("profile-favourites", args=[item.user.username])


class HighlightsIndexSitemap(PublicSitemap):
    def location(self, item):
        return reverse("profile-highlights", args=[item.username])


sitemaps = {
    "pages": Routes,
    "profiles": PublicSitemap(lambda: public_profiles().order_by("pk")),
    "reading": HighlightsIndexSitemap(lambda: public_profiles().order_by("pk")),
    "favourites": FavouritesSitemap(lambda: UserFavouriteCollection.public().select_related("user").order_by("pk")),
    "essays": PublicSitemap(lambda: Essay.objects.public().select_related("user")),
    "highlights": PublicSitemap(lambda: Highlight.objects.public().select_related("user")),
    "editions": PublicSitemap(lambda: EditorialEdition.objects.public().select_related("contributor").order_by("-publication_date", "-pk")),
}
