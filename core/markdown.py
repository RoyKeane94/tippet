import markdown
import nh3

TAGS = {"p", "br", "h1", "h2", "h3", "h4", "h5", "h6", "a", "blockquote", "strong",
        "em", "ol", "ul", "li", "hr", "code", "pre", "sup", "div"}


def render_markdown(content):
    return nh3.clean(
        markdown.markdown(content, extensions=["footnotes"]), tags=TAGS,
        clean_content_tags={"script", "style", "iframe", "object"},
        attributes={"a": {"href", "title", "id"}, "li": {"id"}, "sup": {"id"}, "ol": {"start"}, "div": {"class"}},
        url_schemes={"http", "https", "mailto"},
    )
