"""Notu düz metin ve Markdown olarak dışa aktarma."""
import re
from html.parser import HTMLParser

from .textutil import html_to_text


class _Markdown(HTMLParser):
    INLINE = {"strong": "**", "b": "**", "em": "*", "i": "*", "s": "~~", "code": "`"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.number = 0
        self.link = None
        self.code_divs = []  # açık div'lerin türü

    def _newline(self, count=1):
        text = "".join(self.out)
        if text:
            missing = count - (len(text) - len(text.rstrip("\n")))
            if missing > 0:
                self.out.append("\n" * missing)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in self.INLINE:
            self.out.append(self.INLINE[tag])
        elif tag in ("h1", "h2", "h3"):
            self._newline(2)
            self.out.append("#" * int(tag[1]) + " ")
        elif tag in ("ol", "ul"):
            self._newline(2)
            self.number = 0
        elif tag == "li":
            self._newline()
            kind = attrs.get("data-list") or "bullet"
            if kind == "ordered":
                self.number += 1
                self.out.append("%d. " % self.number)
            else:
                self.out.append({"checked": "- [x] ", "unchecked": "- [ ] "}.get(kind, "- "))
        elif tag == "blockquote":
            self._newline(2)
            self.out.append("> ")
        elif tag == "pre":
            self._newline(2)
            self.out.append("```\n")
        elif tag == "div":
            classes = attrs.get("class", "")
            kind = "box" if "ql-code-block-container" in classes else "line" if "ql-code-block" in classes else ""
            if kind == "box":
                self._newline(2)
                self.out.append("```\n")
            self.code_divs.append(kind)
        elif tag == "a":
            self.link = attrs.get("href")
            self.out.append("[")
        elif tag == "br":
            self.out.append("\n")
        elif tag == "p":
            self._newline(2)

    def handle_endtag(self, tag):
        if tag in self.INLINE:
            self.out.append(self.INLINE[tag])
        elif tag == "a":
            self.out.append("](%s)" % (self.link or ""))
            self.link = None
        elif tag == "pre":
            self._newline()
            self.out.append("```")
            self._newline(2)
        elif tag == "div":
            kind = self.code_divs.pop() if self.code_divs else ""
            if kind == "box":
                self._newline()
                self.out.append("```")
                self._newline(2)
            elif kind == "line":
                self._newline()
        elif tag in ("p", "h1", "h2", "h3", "ol", "ul", "blockquote"):
            self._newline(2)

    def handle_data(self, data):
        self.out.append(data.replace("\xa0", " "))


def html_to_markdown(html):
    parser = _Markdown()
    parser.feed(html or "")
    parser.close()
    return re.sub(r"\n{3,}", "\n\n", "".join(parser.out)).strip()


def _checklist(note, line):
    items = list(note.checklist_items.all())
    if not items:
        return ""
    rows = [line(item) + (" (son tarih: %s)" % item.due_date.strftime("%d.%m.%Y") if item.due_date else "")
            for item in items]
    return "\n".join(rows)


def as_markdown(note):
    parts = ["# " + note.display_title, html_to_markdown(note.content)]
    checklist = _checklist(note, lambda item: "- [%s] %s" % ("x" if item.is_done else " ", item.text))
    if checklist:
        parts.append("## Kontrol listesi\n\n" + checklist)
    return "\n\n".join(part for part in parts if part) + "\n"


def as_text(note):
    parts = [note.display_title, html_to_text(note.content)]
    checklist = _checklist(note, lambda item: "[%s] %s" % ("x" if item.is_done else " ", item.text))
    if checklist:
        parts.append("Kontrol listesi\n" + checklist)
    return "\n\n".join(part for part in parts if part) + "\n"
