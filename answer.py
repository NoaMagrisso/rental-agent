"""The agent's answer to one turn, as data, and its one rendering as plain text.

The agent returns an Answer. It does not print. The terminal prints as_text(answer), and the run
log keeps the same text; a UI can render the same Answer in its own way without a change to the
agent (Noa, 2026-12-11).

Everything here is plain data: strings, numbers, lists and dicts, so dataclasses.asdict gives JSON.
Every string a renter reads was built in code, except Card.from_text: that one sentence is the
model's, and it is here only after the number check passed (explain.py). Card.attention is code
too: a note for this renter, from what they told about themselves and a field of the listing.

Stage e2 (Noa, 2026-12-12): an answer can hold a question to the renter (Answer.question, with its
kind), alone or next to the cards, and a card can say that a requirement was relaxed for this answer
(Card.relaxed). Both are built in code.

This file knows nothing about listings, the search or a model.
"""

from dataclasses import dataclass, field
from typing import Optional

# Renter-facing Hebrew: the labels of the parts of a card in the text rendering.
# Written by Claude Code; Noa edits them.
WHY_LABEL = "למה היא ברשימה"
OPEN_LABEL = "מה נשאר פתוח"
RELAXED_LABEL = "דרישה שהוגמשה"
ATTENTION_LABEL = "לתשומת לב"
FROM_TEXT_LABEL = "מהטקסט של המודעה"

INDENT = "   "


@dataclass
class Card:
    """One listing as the renter is shown it."""

    listing_id: str
    lines: list[str]  # what the listing says: the place, the size, the costs, the terms (explain.card_lines)
    meets: list[str] = field(default_factory=list)  # why it is in the list: the requirements it meets, said in code
    open: list[str] = field(default_factory=list)  # the requirements it leaves open, and why, said in code
    # The requirements the agent relaxed for this answer only, each with what this listing says about it
    # (explain.relaxed_lines). Empty when nothing was relaxed.
    relaxed: list[str] = field(default_factory=list)
    # Notes for this renter, said in code: something the renter told about themselves meets a term of the
    # listing (explain.attention_lines). A note only: the listing was found and ranked without it.
    attention: list[str] = field(default_factory=list)
    from_text: Optional[str] = None  # the model's one sentence about what only the listing's text says; None = none shown


@dataclass
class Answer:
    """What one turn gives back. `outcome` is the same word the run log holds."""

    outcome: str
    summary: Optional[str] = None  # one line above the cards: how many listings were found and how many are shown
    cards: list[Card] = field(default_factory=list)  # in the order of the search
    notes: list[str] = field(default_factory=list)  # sentences for the renter, built in code: nothing found, a cap, no sentence from the model
    # What a UI may show and the terminal does not (decision 9 of step 3.2, the build log):
    understood: Optional[dict] = None  # {"criteria": the search criteria, "about_renter": the profile}; None = nothing was searched
    pool: Optional[int] = None  # the active listings the search started from
    funnel: list[dict] = field(default_factory=list)  # how much each hard requirement cut (search.FunnelRow as a dict)
    # A question the agent asks the renter, built in code (questions.py). With outcome "asked" it is the
    # whole answer and the conversation waits for the reply; next to cards it is the narrowing question.
    question: Optional[str] = None
    question_kind: Optional[str] = None  # one of the kinds of questions.py; None when there is no question
    # The features that were relaxed for this answer only (relax.RELAXABLE names). The request is not changed.
    relaxed: list[str] = field(default_factory=list)
    # One line for each requirement that the renter's answer to a question removed (removed.py). Not the agent's
    # relaxation: that one is in `relaxed`. The terminal shows these lines first, above everything else.
    removed: list[str] = field(default_factory=list)


def _card_text(rank: int, card: Card) -> str:
    first, *rest = card.lines
    block = [f"{rank}. {first}"] + [f"{INDENT}{line}" for line in rest]
    for label, lines in ((WHY_LABEL, card.meets), (OPEN_LABEL, card.open), (RELAXED_LABEL, card.relaxed)):
        if lines:
            block.append(f"{INDENT}{label}:")
            block += [f"{INDENT}- {line}" for line in lines]
    block += [f"{INDENT}{ATTENTION_LABEL}: {line}" for line in card.attention]
    if card.from_text:
        block.append(f"{INDENT}{FROM_TEXT_LABEL}: {card.from_text}")
    return "\n".join(block)


def as_text(answer: Answer) -> str:
    """The answer as the terminal shows it: the lines of what the renter's answer removed, the summary, the cards,
    the notes, and a question if there is one.

    What was understood and the funnel are not printed: they are in the answer for a UI, and in the run log.
    """
    parts = ["\n".join(answer.removed)] if answer.removed else []
    parts += [answer.summary] if answer.summary else []
    parts += [_card_text(rank, card) for rank, card in enumerate(answer.cards, start=1)]
    parts += answer.notes
    if answer.question:
        parts.append(answer.question)
    return "\n\n".join(parts) + "\n"
