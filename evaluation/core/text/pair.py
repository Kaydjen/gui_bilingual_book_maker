"""Pair source and reference sentences inside one paragraph, by count.

Paragraphs whose sentence counts differ (or that exist on one side only) are
"whole": they are rated as a paragraph, not sentence by sentence.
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


def pair_text(source_split, reference_split):
    """Pair a whole text. Both arguments: [[sentence, ...], ...] per paragraph.

    Returns one entry per paragraph (the longer side decides how many):
    {"p": i, "pairs": [{"id": "p1.s1", "source": ..., "reference": ...}, ...] | "whole"}.
    """
    out = []
    for i in range(max(len(source_split), len(reference_split))):
        src = source_split[i] if i < len(source_split) else []
        ref = reference_split[i] if i < len(reference_split) else []
        paired = pair_paragraph(src, ref)
        if paired == WHOLE:
            out.append({"p": i + 1, "pairs": WHOLE})
        else:
            out.append({"p": i + 1, "pairs": [
                {"id": sentence_id(i + 1, j + 1), "source": s, "reference": r}
                for j, (s, r) in enumerate(paired)]})
    return out
