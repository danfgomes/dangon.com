from html import escape
from html.parser import HTMLParser
from urllib.parse import urlparse

ALLOWED_TAGS = {
    "a",
    "b",
    "blockquote",
    "br",
    "code",
    "div",
    "em",
    "h2",
    "h3",
    "i",
    "li",
    "ol",
    "p",
    "pre",
    "s",
    "strong",
    "u",
    "ul",
}

VOID_TAGS = {"br"}

DROP_CONTENT_TAGS = {
    "embed",
    "iframe",
    "math",
    "noscript",
    "object",
    "script",
    "style",
    "svg",
}

ALLOWED_SCHEMES = {"http", "https", "mailto"}


def _is_safe_url(url: str) -> bool:
    cleaned = url.strip()
    if not cleaned:
        return False
    if cleaned.startswith("/") and not cleaned.startswith("//"):
        return True
    parsed = urlparse(cleaned)
    return parsed.scheme.lower() in ALLOWED_SCHEMES


class _PostHTMLSanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.open_tags: list[str] = []
        self.drop_depth: int = 0
        self.plain_text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()

        if tag_lower in DROP_CONTENT_TAGS:
            self.drop_depth += 1
            return

        if self.drop_depth > 0 or tag_lower not in ALLOWED_TAGS:
            return

        if tag_lower in VOID_TAGS:
            self.parts.append(f"<{tag_lower}>")
            return

        if tag_lower == "a":
            attrs_dict = {k.lower(): (v or "") for k, v in attrs}
            href = attrs_dict.get("href", "").strip()
            if not _is_safe_url(href):
                return
            safe_href = escape(href, quote=True)
            parsed = urlparse(href)
            if parsed.scheme.lower() in {"http", "https"}:
                self.parts.append(
                    f'<a href="{safe_href}" target="_blank" rel="noopener noreferrer">'
                )
            else:
                self.parts.append(f'<a href="{safe_href}">')
            self.open_tags.append("a")
            return

        self.parts.append(f"<{tag_lower}>")
        self.open_tags.append(tag_lower)

    def handle_startendtag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        tag_lower = tag.lower()
        if self.drop_depth > 0:
            return
        if tag_lower in VOID_TAGS:
            self.parts.append(f"<{tag_lower}>")

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()

        if tag_lower in DROP_CONTENT_TAGS:
            if self.drop_depth > 0:
                self.drop_depth -= 1
            return

        if (
            self.drop_depth > 0
            or tag_lower not in ALLOWED_TAGS
            or tag_lower in VOID_TAGS
        ):
            return

        if tag_lower in self.open_tags:
            while self.open_tags:
                popped = self.open_tags.pop()
                self.parts.append(f"</{popped}>")
                if popped == tag_lower:
                    break

    def handle_data(self, data: str) -> None:
        if self.drop_depth > 0:
            return
        self.plain_text_parts.append(data)
        self.parts.append(escape(data, quote=False))

    def get_sanitized_html(self) -> str:
        while self.open_tags:
            popped = self.open_tags.pop()
            self.parts.append(f"</{popped}>")
        return "".join(self.parts).strip()

    def get_plain_text(self) -> str:
        return "".join(self.plain_text_parts).strip()


def sanitize_post_html(raw_html: str) -> str:
    """Sanitize post HTML, preserving safe editorial formatting tags only."""
    parser = _PostHTMLSanitizer()
    parser.feed(raw_html)
    parser.close()
    if not parser.get_plain_text():
        return ""
    return parser.get_sanitized_html()
