from dataclasses import dataclass
from datetime import datetime, timezone

NAME = "Tom Barratt"
BIOGRAPHY = "I work in private equity in London. In my spare time I build small software projects and go fly fishing."

ARTICLES = [
    ("How to Do Great Work", "Paul Graham", "paulgraham.com", "https://www.paulgraham.com/greatwork.html", "I come back to the parts about noticing gaps and following the questions that keep returning."),
    ("A Mathematician’s Lament", "Paul Lockhart", "MAA", "https://old.maa.org/sites/default/files/pdf/devlin/LockhartsLament.pdf", "A vivid account of what happens when we teach the record of an activity without letting anyone try the activity."),
    ("The Cathedral and the Bazaar", "Eric S. Raymond", "catb.org", "http://www.catb.org/~esr/writings/cathedral-bazaar/", "A useful account of how small, distributed contributions become something coherent."),
    ("You and Your Research", "Richard Hamming", "Bell Communications Research", "https://gwern.net/doc/science/1986-hamming", "The question about the most important problems in your field deserves an afternoon."),
    ("Why I Write", "George Orwell", "Gangrel", "https://www.orwellfoundation.com/the-orwell-foundation/orwell/essays-and-other-works/why-i-write/", "An unusually candid account of what drives a writer to keep working."),
]

# Invented excerpts and publications for the illustrative highlight collection.
HIGHLIGHTS = [
    ("A notebook gives an idea somewhere to wait without asking you to finish it.", "The uses of a spare page", "Eleanor Vale", "I like this way of thinking about notes that never turn into anything."),
    ("A familiar route is still capable of surprising you if you walk it at a different hour.", "Before the shops open", "Jonah Blythe", "A good reason to leave the house twenty minutes earlier."),
    ("The work of remembering begins when you choose what to write down.", "An index of ordinary things", "Mira Fenwick", "This makes the act of highlighting feel a little more deliberate."),
    ("An old tool keeps the shape of the hand that used it.", "Repairs", "Eleanor Vale", ""),
    ("Good questions travel easily between rooms.", "After the meeting", "Jonah Blythe", "A question worth bringing to the next conversation."),
    ("Keep the instruction near the place where somebody will need it.", "A small manual", "Mira Fenwick", ""),
    ("Most journeys are made at the speed of the slowest conversation.", "The afternoon train", "Eleanor Vale", ""),
    ("Once the ledger balances, you can turn your attention to what the ledger does not know.", "At the end of the month", "Jonah Blythe", ""),
    ("The first person to arrive always has a different account of the room.", "The empty hall", "Mira Fenwick", ""),
    ("Write down the name of the person who showed you how to do it.", "An apprenticeship", "Eleanor Vale", ""),
    ("The weather belongs in the story if it changed what you decided.", "A field journal", "Jonah Blythe", ""),
    ("It takes a second walk to learn where the first one took you.", "Routes worth taking", "Mira Fenwick", ""),
    ("The last line of a letter can be the reason it was sent.", "Correspondence", "Eleanor Vale", ""),
    ("A useful shelf arranges books around the way you look for them.", "The back room", "Jonah Blythe", ""),
    ("Some days the best record of the work is the pencil worn down by it.", "The stationer’s window", "Mira Fenwick", ""),
]


ATTRIBUTED_HIGHLIGHTS = [
    ("The way to get startup ideas is not to try to think of startup ideas.",
     "How to Get Startup Ideas", "Paul Graham", "https://paulgraham.com/startupideas.html",
     "I had three tabs open looking for a way to save this paragraph alongside my own notes. I think I’ve just proved his point."),
    ("The value is in writing frequently and having something to show for it over time…",
     "My approach to running a link blog", "Simon Willison", "https://simonwillison.net/2024/Dec/22/link-blog/", ""),
]


@dataclass
class ExampleProfile:
    display_name: str = NAME
    biography: str = BIOGRAPHY


def date(month, day):
    return datetime(2025, month, day, 12, tzinfo=timezone.utc)


def example_items(tab):
    if tab == "highlights":
        linked = [
            {"quotation": quote, "article_title": title, "article_author": author,
             "source": {"canonical_url": url}, "observation": note, "created_at": date(12, 26 - i)}
            for i, (quote, title, author, url, note) in enumerate(ATTRIBUTED_HIGHLIGHTS)
        ]
        fictional = [
            {"quotation": quote, "article_title": title, "article_author": author,
             "article_publication": "Fictional source", "observation": note, "created_at": date(12, 22 - i)}
            for i, (quote, title, author, note) in enumerate(HIGHLIGHTS)
        ]
        return linked + fictional
    if tab == "favourites":
        return [{"article_title": title, "article_author": author, "article_publication": publication,
                 "source": {"canonical_url": url}, "explanation": note}
                for title, author, publication, url, note in ARTICLES]
    seen = set()
    items = []
    for index, (quote, title, author, url, note) in enumerate(ATTRIBUTED_HIGHLIGHTS):
        if url in seen:
            continue
        seen.add(url)
        items.append({
            "article_title": title, "article_author": author,
            "source": {"canonical_url": url, "example": True},
            "published_at": date(12, 26 - index),
        })
    return items
