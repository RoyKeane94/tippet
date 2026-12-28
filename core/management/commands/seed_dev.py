import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User
from core.examples import ARTICLES, ATTRIBUTED_HIGHLIGHTS, BIOGRAPHY, HIGHLIGHTS, NAME, date
from core.models import Publication
from core.publication import prepare_edition, validate_selection
from editorial.models import EditorialContributor, EditorialEdition, EditorialSelection
from reading.models import Highlight, UserFavourite, UserFavouriteCollection
from reading.sources import find_source

CONTRIBUTORS = [
    ("Eleanor Vale", "Fictional essayist", "Eleanor is an invented contributor who writes about everyday objects and their histories.",
     "These essays helped me pay attention to the ordinary parts of a working day."),
    ("Jonah Blythe", "Fictional bookseller", "Jonah is an invented contributor who runs a second-hand bookshop in a coastal town.",
     "I chose five pieces that I would be happy to find in the back of a book someone lends me."),
    ("Mira Fenwick", "Fictional researcher", "Mira is an invented contributor whose interests include public libraries and the way people find things.",
     "The pieces I keep tend to describe a way of working that I can try for myself."),
]

EDITORIAL_NOTES = [
    ("The invitation to follow your curiosity feels especially useful on an unremarkable Tuesday.",
     "I kept thinking about all the skills we teach through their notation.",
     "There is a generosity in building something other people can take apart.",
     "I like that the questions are direct enough to write on a piece of paper.",
     "His account of how his reasons for writing changed over the years is worth revisiting."),
    ("A plainspoken argument for looking hard at whatever is in front of you.",
     "The opening is a sharp way to think about what gets lost when a subject is taught by routine.",
     "I come back to the sketches of how people organise work without a central plan.",
     "His account of choosing a problem is worth rereading whenever I am busy with small tasks.",
     "I like how clearly he recognises his own mixed motives."),
    ("The approach to noticing overlooked questions is something I can use in the archive.",
     "I think about this when someone discovers a subject through curiosity first.",
     "A useful historical account of cooperation across distance.",
     "The practical details about talking to other researchers have stayed with me.",
     "It helps me think about what I want a piece of writing to accomplish."),
]


class Command(BaseCommand):
    help = "Seed an empty development database with one sample profile and three fictional editions."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Development seed data requires DEBUG=true.")

        user, created = User.objects.get_or_create(username="tom", defaults={
            "email": "tom@example.test", "display_name": NAME, "biography": BIOGRAPHY,
            "is_profile_public": True, "email_verified": True,
        })
        if not created:
            if user.email != "tom@example.test":
                raise CommandError("The username tom already belongs to another account.")
            self.stdout.write("Development example already exists.")
            return
        password = os.getenv("TIPPET_SEED_PASSWORD")
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(update_fields=["password"])

        for saved, (title, author, publication, url, _) in enumerate(ARTICLES, 1):
            source = find_source(url)
            Highlight.objects.create(
                user=user, source=source, quotation="", source_title=title, source_author=author,
                source_publication=publication, status=Publication.PUBLIC, published_at=date(12, 27 - saved),
            )
        for saved, (_, title, author, url, _) in enumerate(ATTRIBUTED_HIGHLIGHTS, 1):
            source = find_source(url)
            Highlight.objects.create(
                user=user, source=source, quotation="", source_title=title, source_author=author,
                status=Publication.PUBLIC, published_at=date(12, 20 - saved),
            )
        for offset, (quotation, title, author, observation) in enumerate(HIGHLIGHTS):
            saved = date(12, 22 - offset)
            highlight = Highlight.objects.create(
                user=user, quotation=quotation, source_title=title, source_author=author,
                source_publication="Fictional source", observation=observation,
                status=Publication.PUBLIC, published_at=saved,
            )
            Highlight.objects.filter(pk=highlight.pk).update(created_at=saved)

        collection = UserFavouriteCollection.objects.create(user=user, status=Publication.DRAFT)
        sources = []
        for position, (title, author, publication, url, explanation) in enumerate(ARTICLES, 1):
            source = find_source(url)
            sources.append(source)
            UserFavourite.objects.create(
                collection=collection, source=source, position=position, explanation=explanation,
                source_title=title, source_author=author, source_publication=publication,
            )
        validate_selection(Publication.PUBLIC, collection.selections.count())
        collection.status = Publication.PUBLIC
        collection.save()

        for index, (name, profession, biography, introduction) in enumerate(CONTRIBUTORS):
            contributor = EditorialContributor.objects.create(
                name=name, slug=name.lower().replace(" ", "-"), profession=profession,
                biography=biography, is_example=True,
            )
            edition = EditorialEdition.objects.create(contributor=contributor, introduction=introduction)
            for offset in range(len(sources)):
                article_index = (offset + index) % len(sources)
                source = sources[article_index]
                title, author, publication, _, _ = ARTICLES[article_index]
                EditorialSelection.objects.create(
                    edition=edition, source=source, position=offset + 1, source_title=title,
                    source_author=author, source_publication=publication,
                    explanation=EDITORIAL_NOTES[index][article_index],
                )
            edition.status = Publication.PUBLIC
            edition.editorial_approval_recorded = True
            edition.publication_date = date(12, 21 - 7 * index)
            prepare_edition(edition, edition.selections.count())
            edition.save()
        self.stdout.write(self.style.SUCCESS("Seeded /tom/ and three fictional editions at /five/."))