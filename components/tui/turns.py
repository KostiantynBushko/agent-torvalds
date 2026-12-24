"""
The turns of one run, as the pane and the artifact write them.

A run is not one question and one answer.  The agent stops, asks, the
operator answers, the agent carries on -- and until this module every
word of that exchange was thrown away: the question was shown in the
command bar, the answer was read from it, and the document never learned
that a conversation had happened.

A :class:`RunTranscript` is the record of **one run**: the operator's
request, every question the agent asked, every answer the operator gave,
in the order they happened.  It is per run and not per session -- the
document pane carries the run, and a new request is a new record
(settled by the operator on 2026-12-23: *"transcript per run not
session"*).

The answer of the agent is not a turn: it is the document the turns are
drawn above, and it streams into ``markdown_content`` while it is
written.

Two rules the record keeps:

* **a password never enters it** -- the answer of a ``password``
  question is masked, because this record is written to a file the
  operator keeps (``Ctrl+A``);
* **a default taken in silence is visible** -- the operator asked that
  *"the default answer must be written into view as well"*, so a
  question that timed out carries the answer it was given and the mark
  that it was not typed.

Usage:
    from components.tui.turns import RunTranscript

    transcript = RunTranscript()
    transcript.begin("how does the pane scroll?")
    transcript.asked("Should I install it first?", input_type="yesno",
                     default="yes")
    transcript.answered("yes", was_timeout=True)

    for turn in transcript:
        print(turn.label, turn.text)

Retriever Keywords: transcript, turns, run, hitl, question, answer,
default, masked, password, per run
"""

from __future__ import annotations

from typing import Iterator, List

#: The kind of turn the operator's own request is.
TURN_REQUEST = "request"

#: The kind of turn a question of the agent is.
TURN_QUESTION = "question"

#: The kind of turn an answer of the operator is.
TURN_ANSWER = "answer"

#: What a masked answer looks like.  It is the same in every terminal,
#: and it cannot be mistaken for the answer itself.
MASK = "••••••"

#: The names of the beats in the record.
REQUEST_LABEL = "Operator request"
QUESTION_LABEL = "Agent question"
ANSWER_LABEL = "Your answer"

#: The words a question carries for the kind of answer it wants.  ``text``
#: is the default and says nothing: a question that wants a sentence does
#: not need a note to say so.
INPUT_TYPE_WORDS = {
    "yesno": "yes/no",
    "menu": "a choice",
    "password": "a password",
}

#: The mark a question carries when it has a default answer.
DEFAULT_WORD = "default"


class Turn:
    """One beat of a run: who spoke, and what was said.

    Attributes:
        kind: One of :data:`TURN_REQUEST`, :data:`TURN_QUESTION`,
            :data:`TURN_ANSWER`.
        text: What was said.  A password is never in here: it is
            :data:`MASK` by the time the turn is built.
        input_type: For a question, the kind of answer it wants.
        default: For a question, the answer that stands if nobody
            answers; for an answer, whether that is what was given.
        was_timeout: Whether the answer was not typed -- because the
            question timed out, or because the operator answered
            nothing and the default was taken.
    """

    __slots__ = ("kind", "text", "input_type", "default", "was_timeout")

    def __init__(
        self,
        kind: str,
        text: str,
        input_type: str = "text",
        default: str = "",
        was_timeout: bool = False,
    ) -> None:
        """
        Record one beat of the run.

        Args:
            kind: One of :data:`TURN_REQUEST`, :data:`TURN_QUESTION`,
                :data:`TURN_ANSWER`.
            text: What was said.
            input_type: The kind of answer the question wants.
            default: The answer that stands when nobody answers.
            was_timeout: Whether the answer was not typed.
        """
        self.kind = kind
        self.text = text
        self.input_type = input_type
        self.default = default
        self.was_timeout = was_timeout

    @property
    def label(self) -> str:
        """The name of the beat, with the facts the operator needs.

        A question says what kind of answer it wants and what the default
        is, because both change what the operator types.  An answer that
        was not typed says so, and says that it is the default -- an
        answer taken in silence must not read as a decision.

        Returns:
            The label, in one line.
        """
        if self.kind == TURN_QUESTION:
            notes = []
            words = INPUT_TYPE_WORDS.get(self.input_type)
            if words:
                notes.append(words)
            if self.default:
                notes.append(f"{DEFAULT_WORD}: {self.default}")
            return QUESTION_LABEL + (
                " · " + " · ".join(notes) if notes else ""
            )

        if self.kind == TURN_ANSWER and self.was_timeout:
            return f"{ANSWER_LABEL} · the default was taken"

        if self.kind == TURN_REQUEST:
            return REQUEST_LABEL

        return ANSWER_LABEL

    def __repr__(self) -> str:
        """The turn as a developer reads it.

        Returns:
            The representation, with the text cut short.
        """
        text = self.text if len(self.text) <= 40 else self.text[:39] + "…"
        return f"Turn({self.kind!r}, {text!r})"


class RunTranscript:
    """The record of **one run**: the request, the exchanges, in order.

    The record is per run and not per session: :meth:`begin` is what a
    new request calls, and it throws the previous run away.  That is the
    operator's choice of 2026-12-23, and it keeps the pane, the record
    and the artifact saying the same thing.
    """

    def __init__(self) -> None:
        """An empty record, with no run behind it."""
        self.turns: List[Turn] = []
        self._awaiting_answer = False
        self._pending_input_type = "text"

    def begin(self, query: str) -> None:
        """Start the record of a new run.

        Args:
            query: The request of the operator.  A run that asked nothing
                -- an empty line -- starts an empty record.
        """
        self.turns = []
        self._awaiting_answer = False
        self._pending_input_type = "text"
        if query and query.strip():
            self.turns.append(Turn(TURN_REQUEST, query.strip()))

    def asked(
        self,
        question: str,
        input_type: str = "text",
        default: str = "",
    ) -> None:
        """Record a question of the agent, and that an answer is due.

        Args:
            question: What the operator is asked.  Nothing is recorded for
                an empty question: the agent that asks nothing asks for
                nothing.
            input_type: The kind of answer the question wants.
            default: The answer that stands when nobody answers.
        """
        text = (question or "").strip()
        if not text:
            return

        self._pending_input_type = input_type or "text"
        self._awaiting_answer = True
        self.turns.append(
            Turn(
                TURN_QUESTION,
                text,
                input_type=self._pending_input_type,
                default=(default or "").strip(),
            )
        )

    def answered(
        self,
        text: str,
        was_timeout: bool = False,
        default: str = "",
    ) -> None:
        """Record the answer of the operator to the question that is due.

        A password is masked here and never stored: the record is written
        to a file the operator keeps.

        Args:
            text: What the operator answered, or the default that stands
                in his absence.
            was_timeout: Whether the answer was not typed.
            default: The default of the question, when the caller knows
                it and the question did not.
        """
        if not self._awaiting_answer:
            # An answer to nothing is not a beat of the run: some other
            # caller's return path has reached us.
            return

        answer = (text or "").strip()
        if self._pending_input_type == "password" and answer:
            answer = MASK

        self._awaiting_answer = False
        self.turns.append(Turn(TURN_ANSWER, answer, was_timeout=bool(was_timeout)))

    def clear(self) -> None:
        """Throw the record away, as a cleared pane does."""
        self.turns = []
        self._awaiting_answer = False
        self._pending_input_type = "text"

    def has_turns(self) -> bool:
        """Whether the run has anything to show.

        Returns:
            Whether the record holds a turn.
        """
        return bool(self.turns)

    @property
    def request(self) -> str:
        """The words of the operator that started the run.

        The request is the first beat of the record.  The pane and the
        artifact both read it from here rather than from a copy of the
        query kept beside the record: one source, and a file that
        cannot disagree with the screen.

        Returns:
            The request, or empty when the run asked nothing.
        """
        for turn in self.turns:
            if turn.kind == TURN_REQUEST:
                return turn.text
        return ""

    def questions(self) -> List[Turn]:
        """The questions of the run, in the order they were asked.

        Returns:
            The question turns.
        """
        return [turn for turn in self.turns if turn.kind == TURN_QUESTION]

    def __len__(self) -> int:
        """The number of turns in the record.

        Returns:
            The number of turns.
        """
        return len(self.turns)

    def __iter__(self) -> Iterator[Turn]:
        """The turns, in the order they happened.

        Returns:
            An iterator over the turns.
        """
        return iter(self.turns)
