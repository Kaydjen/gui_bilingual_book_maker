"""Pair source and reference sentences inside one paragraph.

By count: equal sentence counts pair one to one. By hand: the live groups of a paragraph
(`manual`, see below) pair it when they cover every source and every reference sentence.
Any other paragraph is "whole": it is rated as a paragraph, not sentence by sentence.
"""

WHOLE = "whole"


def sentence_id(paragraph_no, sentence_no):
    """Id of a sentence, both numbers from 1: "p3.s2"."""
    return "p%d.s%d" % (paragraph_no, sentence_no)


def pair_paragraph(source_sentences, reference_sentences):
    """[(source, reference), ...] when the counts match and are not zero, else WHOLE."""
    if not source_sentences or len(source_sentences) != len(reference_sentences):
        return WHOLE
    return list(zip(source_sentences, reference_sentences))


def _covers(groups, n_src, n_ref):
    """True when the groups (src / ref = [first, last], 1-based inclusive) cover every sentence of both sides."""
    src, ref = set(), set()
    for g in groups:
        src.update(range(g["src"][0], g["src"][1] + 1))
        ref.update(range(g["ref"][0], g["ref"][1] + 1))
    return n_src > 0 and n_ref > 0 and src == set(range(1, n_src + 1)) and ref == set(range(1, n_ref + 1))


def _from_groups(p, src, ref, groups):
    out = []
    for g in sorted(groups, key=lambda x: x["src"][0]):
        a, b = g["src"]
        c, d = g["ref"]
        out.append({"id": sentence_id(p, a), "ids": [sentence_id(p, j) for j in range(a, b + 1)],
                    "source": " ".join(src[a - 1:b]), "reference": " ".join(ref[c - 1:d])})
    return out


def pair_text(source_split, reference_split, manual=None):
    """Pair a whole text. Both arguments: [[sentence, ...], ...] per paragraph.
    `manual` = {paragraph number: [{"src": [a, b], "ref": [c, d]}, ...]} (live groups, 1-based inclusive ranges).

    Returns one entry per paragraph (the longer side decides how many):
    {"p": i, "pairs": [{"id", "ids", "source", "reference"}, ...] | "whole"}.
    `id` is the first source sentence id of the pair, `ids` all its source sentence ids (one for a one-to-one
    pair); `source` / `reference` are the sentences of the pair joined by one space.
    """
    manual = manual or {}
    out = []
    for i in range(max(len(source_split), len(reference_split))):
        src = source_split[i] if i < len(source_split) else []
        ref = reference_split[i] if i < len(reference_split) else []
        groups = manual.get(i + 1) or []
        if groups and _covers(groups, len(src), len(ref)):
            out.append({"p": i + 1, "pairs": _from_groups(i + 1, src, ref, groups)})
            continue
        paired = pair_paragraph(src, ref)
        if paired == WHOLE:
            out.append({"p": i + 1, "pairs": WHOLE})
        else:
            out.append({"p": i + 1, "pairs": [
                {"id": sentence_id(i + 1, j + 1), "ids": [sentence_id(i + 1, j + 1)], "source": s, "reference": r}
                for j, (s, r) in enumerate(paired)]})
    return out
