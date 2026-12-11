"""Request builder of experiment E0, versioned by name.

The name of the builder that made a request is stored on its "sent" line; a rerun of such a request
needs the same builder, so an unknown name is refused instead of guessed.
"""
import re

from ...store.hashing import sha256_text

BUILDER = "e0-builder@1"

_ID = re.compile(r"^p(\d+)\.s(\d+)$")


class UnknownBuilder(ValueError):
    """A stored request names a builder this code does not have."""


def sentence_key(sentence_id):
    m = _ID.match(sentence_id)
    if not m:
        raise ValueError("bad sentence id %r" % (sentence_id,))
    return int(m.group(1)), int(m.group(2))


def build(prompt_text, passage, split):
    """(system, user, sha_passage) for one passage.

    `passage["sentences"]` are source sentence ids ("p<i>.s<j>"); `split["source"]` is the split of the
    text version the passage points to. The user message holds those sentences in text order, joined by
    one space inside a paragraph, paragraphs by one empty line.
    """
    source = split["source"]
    by_paragraph = {}
    for sid in sorted(passage["sentences"], key=sentence_key):
        p, s = sentence_key(sid)
        try:
            sentence = source[p - 1][s - 1]
        except IndexError:
            raise ValueError("sentence %s is not in the text" % sid) from None
        by_paragraph.setdefault(p, []).append(sentence)
    user = "\n\n".join(" ".join(by_paragraph[p]) for p in sorted(by_paragraph))
    return prompt_text, user, sha256_text(user)


BUILDERS = {BUILDER: build}


def get_builder(name):
    try:
        return BUILDERS[name]
    except KeyError:
        raise UnknownBuilder("unknown request builder %r (known: %s)" % (name, ", ".join(sorted(BUILDERS)))) from None
