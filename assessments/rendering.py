import markdown
import nh3
from django.utils.safestring import mark_safe

ALLOWED_TAGS = {
    "p", "br", "hr", "strong", "em", "code", "pre", "blockquote", "ul", "ol", "li",
    "h1", "h2", "h3", "h4", "h5", "h6", "table", "thead", "tbody", "tr", "th", "td", "sub", "sup", "a",
}


def render_markdown(text):
    """Markdown to HTML, then sanitized with an allowlist so problem text cannot inject scripts."""
    html = markdown.markdown(text or "", extensions=["fenced_code", "tables"])
    # Bandit B308 B703 accepted: the HTML is nh3's allowlist-sanitized output, not raw input.
    return mark_safe(nh3.clean(  # nosec B308 B703
html, tags=ALLOWED_TAGS, attributes={"a": {"href", "title"}},
                               url_schemes={"http", "https", "mailto"}, link_rel="noopener noreferrer nofollow"))
