"""Sentence split for English and Russian prose.

Boundary = ". ! ? ..." (a run of them) plus attached closing quotes or
brackets, then whitespace, then a sentence start (a capital letter or a digit,
after an optional dialogue dash and opening quotes). So a lowercase word after
a dialogue dash ("? - she said") keeps the sentence together. Known
abbreviations never end a sentence.

The result is only slices of the paragraph, trimmed: joining them gives the
paragraph back up to whitespace.
"""
import re

SPLITTER = "split@1"

TERMINATORS = ".!?\u2026"
CLOSERS = "\u00bb\u201d\"\u2019)]\u203a'"
OPENERS = "\u00ab\u201c\"\u2018(['\u201e\u201a\u2039"
DASHES = "\u2014\u2013-\u2015"

# Never end a sentence (lowercase, without the final period).
HARD_ABBREVIATIONS = frozenset((
    "mr", "mrs", "ms", "dr", "st", "prof", "sr", "jr", "vs", "mt", "gen", "col", "capt", "lt", "sgt",
    "e.g", "i.e", "cf", "no", "fig", "vol",
    "т.е", "т.к", "т.н", "т.о", "г", "гг", "им", "ул", "см", "напр", "ср", "рис", "стр", "тыс",
    "млн", "млрд", "проф", "акад", "св", "тов", "гр", "д-р", "пр", "обл", "руб", "коп",
))

_TOKEN_RE = re.compile(r"[^\s%s]+$" % re.escape(OPENERS))


def _is_abbreviation(text, period_index):
    """True if the "." at period_index closes an abbreviation or an initial."""
    token = _TOKEN_RE.search(text[:period_index])
    if not token:
        return False
    word = token.group(0)
    if word.lower() in HARD_ABBREVIATIONS:
        return True
    return len(word) == 1 and word.isalpha() and word.isupper()  # "J. Smith"


def _starts_sentence(text, pos):
    """Does a sentence start at the first non-space char from pos on?"""
    n = len(text)
    i = pos
    while i < n and text[i].isspace():
        i += 1
    if i >= n:
        return True
    if text[i] in DASHES:
        j = i
        while j < n and text[j] in DASHES:
            j += 1
        if j < n and text[j].isspace():
            while j < n and text[j].isspace():
                j += 1
            i = j
    while i < n and text[i] in OPENERS:
        i += 1
    if i >= n:
        return False
    return text[i].isupper() or text[i].isdigit()


def split_paragraph(paragraph):
    """Sentences of one paragraph (list of non-empty strings)."""
    text = paragraph
    n = len(text)
    cuts = []
    i = 0
    while i < n:
        if text[i] not in TERMINATORS:
            i += 1
            continue
        run_start = i
        while i < n and text[i] in TERMINATORS:
            i += 1
        run_end = i
        while i < n and text[i] in CLOSERS:
            i += 1
        if i >= n or not text[i].isspace():
            continue
        if text[run_start:run_end] == "." and i == run_end and _is_abbreviation(text, run_start):
            continue
        if _starts_sentence(text, i):
            cuts.append(i)
    out, start = [], 0
    for cut in cuts + [n]:
        piece = text[start:cut].strip()
        if piece:
            out.append(piece)
        start = cut
    return out


def split_text(paragraphs):
    """Split a list of paragraphs: [[sentence, ...], ...]."""
    return [split_paragraph(p) for p in paragraphs]


def _squash(s):
    return re.sub(r"\s+", "", s)


def joins_back(paragraph, sentences):
    """True if the sentences, joined, equal the paragraph up to whitespace."""
    return _squash("".join(sentences)) == _squash(paragraph)
