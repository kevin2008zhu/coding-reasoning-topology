"""Text -> sequence of word sets (one set per sentence), following Kapulkin & Kershaw.

What the paper specifies (arXiv:2611.03739v1):
  * a text is read one sentence at a time; each sentence is a *set* of words;
  * a fixed list of common words (Ranks NL default English stopwords + "can", Appendix B.1)
    is removed;
  * words are used verbatim (no lemmatisation/stemming).

What the paper does NOT specify, and the upstream repository does not contain code for:
  the sentence splitter, the word tokenizer, lower-casing, apostrophe handling, numbers,
  and the handling of sentences left empty. ``PreprocessConfig`` makes each of those choices
  explicit. ``RECONSTRUCTED_CONFIG`` is our best *approximate* reconstruction: on the authors'
  published Experiment-3 traces it reproduces raw total persistence with median absolute
  relative error ~2.3% and Spearman rho ~0.995, but NOT exactly (exact match on ~1% of traces).
  See docs/topology_validation.md. It is provisional until the authors' preprocessing script
  is obtained; every record stores the full config so results can be recomputed.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, replace
from typing import Callable

# Appendix B.1 of arXiv:2611.03739v1, verbatim (printed with U+2019 apostrophes).
_STOPWORDS_PRINTED = (
    "a, about, above, after, again, against, all, am, an, and, any, are, aren’t, as, at, be, "
    "because, been, before, being, below, between, both, but, by, can, can’t, cannot, could, "
    "couldn’t, did, didn’t, do, does, doesn’t, doing, don’t, down, during, each, few, for, from, "
    "further, had, hadn’t, has, hasn’t, have, haven’t, having, he, he’d, he’ll, he’s, her, here, "
    "here’s, hers, herself, him, himself, his, how, how’s, i, i’d, i’ll, i’m, i’ve, if, in, into, "
    "is, isn’t, it, it’s, its, itself, let’s, me, more, most, mustn’t, my, myself, no, nor, not, "
    "of, off, on, once, only, or, other, ought, our, ours, ourselves, out, over, own, same, "
    "shan’t, she, she’d, she’ll, she’s, should, shouldn’t, so, some, such, than, that, that’s, "
    "the, their, theirs, them, themselves, then, there, there’s, these, they, they’d, they’ll, "
    "they’re, they’ve, this, those, through, to, too, under, until, up, very, was, wasn’t, we, "
    "we’d, we’ll, we’re, we’ve, were, weren’t, what, what’s, when, when’s, where, where’s, which, "
    "while, who, who’s, whom, why, why’s, with, won’t, would, wouldn’t, you, you’d, you’ll, "
    "you’re, you’ve, your, yours, yourself, yourselves"
)
STOPWORDS_CURLY: frozenset[str] = frozenset(w.strip() for w in _STOPWORDS_PRINTED.split(","))
STOPWORDS_STRAIGHT: frozenset[str] = frozenset(w.replace("’", "'") for w in STOPWORDS_CURLY)
assert len(STOPWORDS_CURLY) == 175, len(STOPWORDS_CURLY)

SENTENCE_SPLITTERS: dict[str, Callable[[str], list[str]]] = {
    # split after . ! ? when followed by whitespace (keeps "3.14", "e.g.x" together)
    "punct_ws": lambda t: re.split(r"(?<=[.!?])\s+", t),
    # split at every run of . ! ?
    "punct": lambda t: re.split(r"[.!?]+", t),
    # split at runs of . ! ? or newlines
    "punct_nl": lambda t: re.split(r"[.!?]+|\n+", t),
    # split after . ! ? followed by whitespace, or at newlines
    "punct_ws_nl": lambda t: re.split(r"(?<=[.!?])\s+|\n+", t),
    # split after . ! ? (+ closing quotes/brackets) followed by whitespace
    "punct_close_ws": lambda t: re.split(r"(?<=[.!?])[\"'”’)\]]*\s+", t),
    # split after . ! ? followed by whitespace, or at blank lines (paragraph breaks)
    "punct_ws_para": lambda t: re.split(r"(?<=[.!?])\s+|\n\s*\n+", t),
}

WORD_TOKENIZERS: dict[str, Callable[[str], list[str]]] = {
    "alpha_apos": lambda s: re.findall(r"[a-z]+(?:['’][a-z]+)*", s),
    "alpha": lambda s: re.findall(r"[a-z]+", s),
    "word": lambda s: re.findall(r"\w+", s),
    "word_apos": lambda s: re.findall(r"\w+(?:['’]\w+)*", s),
    "alnum_apos": lambda s: re.findall(r"[a-z0-9]+(?:['’][a-z0-9]+)*", s),
    "ws_strip": lambda s: [w for w in (x.strip(".,;:!?\"'“”‘’()[]{}<>*`$\\_-") for x in s.split()) if w],
    "ws": lambda s: s.split(),
}


@dataclass(frozen=True)
class PreprocessConfig:
    sentence_splitter: str = "punct_ws_nl"
    word_tokenizer: str = "alnum_apos"
    lowercase: bool = True
    # "none": leave apostrophes; "to_straight": ’ -> ' before tokenising; "to_curly": ' -> ’
    apostrophes: str = "to_straight"
    # which spelling(s) of the stopword list to remove: "curly", "straight", "both"
    stopwords: str = "both"
    # "keep": a sentence with no remaining words is an empty step;
    # "drop_after_stop": drop sentences with no words left after stopword removal;
    # "drop_no_tokens": drop sentences with no tokens before stopword removal
    empty_sentences: str = "drop_after_stop"
    strip_text: bool = True

    def as_dict(self) -> dict:
        return asdict(self)


# Configuration used for all primary analyses. See docs/topology_validation.md for how it
# was chosen; update this constant only together with that document and a new config_id.
RECONSTRUCTED_CONFIG = PreprocessConfig()
DEFAULT_CONFIG = RECONSTRUCTED_CONFIG


def config_id(cfg: PreprocessConfig) -> str:
    """Short stable identifier of a preprocessing configuration (for caching/records)."""
    import hashlib, json
    return "pp-" + hashlib.sha256(json.dumps(cfg.as_dict(), sort_keys=True).encode()).hexdigest()[:10]


def _stopword_set(cfg: PreprocessConfig) -> frozenset[str]:
    if cfg.stopwords == "curly":
        return STOPWORDS_CURLY
    if cfg.stopwords == "straight":
        return STOPWORDS_STRAIGHT
    if cfg.stopwords == "both":
        return STOPWORDS_CURLY | STOPWORDS_STRAIGHT
    raise ValueError(cfg.stopwords)


def split_sentences(text: str, cfg: PreprocessConfig = DEFAULT_CONFIG) -> list[str]:
    if cfg.strip_text:
        text = text.strip()
    if not text:
        return []
    return [s for s in SENTENCE_SPLITTERS[cfg.sentence_splitter](text)]


def sentence_tokens(sentence: str, cfg: PreprocessConfig = DEFAULT_CONFIG) -> list[str]:
    s = sentence.lower() if cfg.lowercase else sentence
    if cfg.apostrophes == "to_straight":
        s = s.replace("’", "'")
    elif cfg.apostrophes == "to_curly":
        s = s.replace("'", "’")
    elif cfg.apostrophes != "none":
        raise ValueError(cfg.apostrophes)
    return WORD_TOKENIZERS[cfg.word_tokenizer](s)


def text_to_sets(text: str, cfg: PreprocessConfig = DEFAULT_CONFIG,
                 max_sentences: int | None = None) -> list[frozenset[str]]:
    """Return the filtration as a list of word sets, one per (retained) sentence.

    Truncation to ``max_sentences`` is applied after empty-sentence handling, i.e. it counts
    the sentences that become filtration steps.
    """
    stop = _stopword_set(cfg)
    out: list[frozenset[str]] = []
    for sent in split_sentences(text, cfg):
        toks = sentence_tokens(sent, cfg)
        if cfg.empty_sentences == "drop_no_tokens" and not toks:
            continue
        words = frozenset(w for w in toks if w not in stop)
        if cfg.empty_sentences == "drop_after_stop" and not words:
            continue
        if cfg.empty_sentences not in ("keep", "drop_after_stop", "drop_no_tokens"):
            raise ValueError(cfg.empty_sentences)
        out.append(words)
        if max_sentences is not None and len(out) >= max_sentences:
            break
    return out


def text_stats(text: str, cfg: PreprocessConfig = DEFAULT_CONFIG) -> dict:
    """Length/vocabulary covariates computed with the same tokenisation (no truncation)."""
    sets = text_to_sets(text, cfg)
    toks = [t for s in split_sentences(text, cfg) for t in sentence_tokens(s, cfg)]
    vocab = set().union(*sets) if sets else set()
    return {
        "char_count": len(text),
        "token_count_words": len(toks),
        "sentence_count": len(sets),
        "unique_content_words": len(vocab),
        "mean_set_size": (sum(len(s) for s in sets) / len(sets)) if sets else None,
    }


__all__ = [
    "PreprocessConfig", "DEFAULT_CONFIG", "RECONSTRUCTED_CONFIG", "config_id", "STOPWORDS_CURLY", "STOPWORDS_STRAIGHT",
    "split_sentences", "sentence_tokens", "text_to_sets", "text_stats", "replace",
]
