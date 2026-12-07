"""Plants noise in a listing text: typos and abbreviations, with every change recorded.

Plain code, no model calls. It runs after the model wrote the text, with its own rng, so the
answer sheet can say exactly what changed and where (step 1.2d). The model never adds noise:
then nobody could say what it changed.

What is never touched, in this first version:
- a word that touches a digit, so numbers stay exactly as written;
- a protected word (cost words, negation, inclusion), alone or after up to two prefix letters;
- a word shorter than the minimum length.
Typos go only into words made of letters alone; a word with a geresh or gershayim (ר"ג) is left
as it is. A typo never touches the last letter, so no final letter is moved or created.
"""

import random
import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal, Optional

from pydantic import BaseModel

NON_FINAL_LETTERS = "אבגדהוזחטיכלמנסעפצקרשת"
MAX_PREFIX_LETTERS = 2

# A word: Hebrew letters, possibly with a geresh or gershayim inside or at the end (חד', ש"ח).
_WORD = re.compile("[א-ת]+(?:['\"׳״][א-ת]*)*")
_LETTERS_ONLY = re.compile("[א-ת]+")

Kind = Literal["substitute", "delete", "double", "abbreviation"]
TYPO_KINDS: tuple[Kind, ...] = ("substitute", "delete", "double")


class NoiseChange(BaseModel):
    """One change: the whole word before and after, and where the new word starts in the noisy text."""

    kind: Kind
    original: str
    result: str
    position: int


@dataclass(frozen=True)
class NoiseParams:
    typo_rate: Fraction  # per eligible word
    abbreviation_rate: Fraction  # per occurrence of a listed word
    min_word_length: int
    abbreviations: dict[str, str]  # exact word -> its short form
    protected: frozenset[str]  # words without a prefix
    prefixes: frozenset[str]  # single prefix letters


def add_noise(text: str, rng: random.Random, params: NoiseParams) -> tuple[str, list[NoiseChange]]:
    """The noisy text and the list of changes, in text order. At most one change per word."""
    pieces: list[str] = []
    changes: list[NoiseChange] = []
    length = 0  # length of the noisy text built so far
    last = 0
    for match in _WORD.finditer(text):
        between = text[last : match.start()]
        pieces.append(between)
        length += len(between)

        word = match.group()
        new, kind = _noise_word(word, _touches_digit(text, match.start(), match.end()), rng, params)
        if kind is not None:
            changes.append(NoiseChange(kind=kind, original=word, result=new, position=length))
        pieces.append(new)
        length += len(new)
        last = match.end()
    pieces.append(text[last:])
    return "".join(pieces), changes


def _noise_word(
    word: str, touches_digit: bool, rng: random.Random, params: NoiseParams
) -> tuple[str, Optional[Kind]]:
    if touches_digit:
        return word, None
    if word in params.abbreviations and rng.random() < params.abbreviation_rate:
        return params.abbreviations[word], "abbreviation"
    if _is_protected(word, params) or not _typo_eligible(word, params):
        return word, None
    if rng.random() < params.typo_rate:
        return _typo(word, rng)
    return word, None


def _typo(word: str, rng: random.Random) -> tuple[str, Kind]:
    kind = rng.choice(TYPO_KINDS)
    i = rng.randrange(len(word) - 1)  # never the last letter
    if kind == "substitute":
        letter = rng.choice([c for c in NON_FINAL_LETTERS if c != word[i]])
        return word[:i] + letter + word[i + 1 :], kind
    if kind == "delete":
        return word[:i] + word[i + 1 :], kind
    return word[: i + 1] + word[i:], kind  # double


def _is_protected(word: str, params: NoiseParams) -> bool:
    for cut in range(MAX_PREFIX_LETTERS + 1):
        if not all(letter in params.prefixes for letter in word[:cut]):
            return False
        if word[cut:] in params.protected:
            return True
    return False


def _typo_eligible(word: str, params: NoiseParams) -> bool:
    return len(word) >= params.min_word_length and _LETTERS_ONLY.fullmatch(word) is not None


def _touches_digit(text: str, start: int, end: int) -> bool:
    before = text[start - 1] if start > 0 else ""
    after = text[end] if end < len(text) else ""
    return before.isdigit() or after.isdigit()
