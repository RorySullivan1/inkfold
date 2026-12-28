"""
The theme's styles on the closed set of tags a raw-HTML prose field carries (#280).

The same closed-tag idea as #108's degrader: a fixed set of tags is styled,
every other tag passes through as written, and a tag that already has a
``style`` is the author's. ``h1`` and ``h2`` are refused rather than demoted,
because the section title owns those levels and a silent rewrite would hide
that from the author; accepting them later is additive, refusing them later
would not be.

In an email, classic Outlook gets its own copy of two tags its Word engine draws
wrongly: a rule, and a link whose colour is a keyword Word cannot read (#496).
"""

from __future__ import annotations

import re

import jinja2

from .exceptions import TemplateError, ValidationError

#: The tags :func:`prose` styles, in the order the styles template lists them.
STYLED_TAGS = ("h3", "h4", "ul", "ol", "li", "blockquote", "a", "hr")

#: The spacing the styles read, so each block that styles prose declares them.
PROSE_TOKENS = ("prose_gap", "prose_indent", "prose_item_gap")

#: Where each tag's declarations live, so an overlay can restyle one.
STYLES_TEMPLATE = "text/prose-styles.html"

#: The rule classic Outlook reads in place of a styled ``hr``.
MSO_RULE_TEMPLATE = "text/prose-rule-mso.html"

_TOP_HEADING = re.compile(r"<(h[12])[\s/>]", re.IGNORECASE)
_START_TAG = re.compile(
    r"<(" + "|".join(STYLED_TAGS) + r")\b((?:[^>\"']|\"[^\"]*\"|'[^']*')*)>",
    re.IGNORECASE,
)
_STYLE_ATTR = re.compile(r"\sstyle\s*=", re.IGNORECASE)
#: A quoted style's ``color`` set to a keyword Word drops for its own link blue.
_AMBIENT_COLOR = re.compile(
    r"(\sstyle\s*=\s*[\"'](?:[^\"']*;)?\s*color\s*:\s*)(?:inherit|currentcolor|unset)\b",
    re.IGNORECASE,
)
_COLOR = re.compile(r"(?:^|;)\s*color\s*:\s*([^;]+)")
_VOID_TAGS = frozenset({"hr"})


def _self_closes(attrs: str) -> bool:
    """Whether a void tag's trailing ``/`` is its slash, not the end of an unquoted value."""
    if not attrs.endswith("/"):
        return False
    before = attrs[:-1]
    return not before or before[-1] in " \t\r\n\f\"'"


def refuse_top_headings(html: str, field: str) -> None:
    """
    Raise if ``html`` holds an ``h1`` or ``h2``.

    Raises:
        ValidationError: Naming ``field`` and the tag found.
    """
    found = _TOP_HEADING.search(html)
    if found:
        raise ValidationError(
            f"{field} holds an <{found.group(1).lower()}>; the section title owns that "
            "level. Use <h3> for a subheading, or <h4> beneath it."
        )


def _outlook_copy(mso: str, html: str) -> str:
    """``mso`` for classic Outlook and ``html`` for every other client."""
    return f"<!--[if mso]>{mso}<![endif]--><!--[if !mso]><!-->{html}<!--<![endif]-->"


@jinja2.pass_context
def prose(context: jinja2.runtime.Context, html: str) -> str:
    """
    ``html`` with each styled tag that has no ``style`` given the theme's.

    An email also carries Outlook's copies, unless the author wrote conditional
    comments of their own: those do not nest.
    """
    if not _START_TAG.search(html):
        return html
    styles = _styles(context)
    outlook = context["medium"].email and "<![endif]" not in html
    link_color = _COLOR.search(styles["a"])

    def styled(match: re.Match[str]) -> str:
        tag, attrs = match.group(1), match.group(2)
        name = tag.lower()
        if _STYLE_ATTR.search(attrs):
            # A quoted "-->" would end the comment the copy sits in.
            if outlook and name == "a" and link_color and "-->" not in attrs:
                ink = link_color.group(1).strip()
                readable = _AMBIENT_COLOR.sub(lambda m: m.group(1) + ink, attrs)
                if readable != attrs:
                    return _outlook_copy(f"<{tag}{readable}>", match.group(0))
            return match.group(0)
        attrs = attrs.rstrip()
        close = ""
        if name in _VOID_TAGS and _self_closes(attrs):
            attrs, close = attrs[:-1].rstrip(), " /"
        themed = f'<{tag}{attrs} style="{styles[name]}"{close}>'
        if outlook and name == "hr":
            return _outlook_copy(_render(context, MSO_RULE_TEMPLATE).strip(), themed)
        return themed

    return _START_TAG.sub(styled, html)


def _render(context: jinja2.runtime.Context, template: str) -> str:
    """``template`` rendered with the caller's namespaces."""
    return context.environment.get_template(template).render(context.get_all())


def _styles(context: jinja2.runtime.Context) -> dict[str, str]:
    """Each styled tag's declarations, rendered with the caller's namespaces."""
    source = _render(context, STYLES_TEMPLATE)
    styles = {}
    for line in source.splitlines():
        tag, sep, declarations = line.partition(":")
        if sep and tag.strip() in STYLED_TAGS:
            styles[tag.strip()] = " ".join(declarations.split())
    missing = [tag for tag in STYLED_TAGS if tag not in styles]
    if missing:
        raise TemplateError(f"{STYLES_TEMPLATE} styles no {', '.join(missing)}")
    return styles
