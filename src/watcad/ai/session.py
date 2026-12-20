"""In-memory text only. No reference to any WATCAD document or selection."""

from dataclasses import dataclass, field

from .usage import Usage, UsageTracker

MAX_PAIRS = 6
MAX_HISTORY_CHARS = 12_000


@dataclass
class Turn:
    question: str
    answer: str = ""
    status: str = "Generating"
    usage: Usage | None = None


@dataclass
class Chat:
    turns: list[Turn] = field(default_factory=list)
    draft: str = ""

    @property
    def title(self):
        if not self.turns:
            return "New chat"
        return " ".join(self.turns[0].question.split())[:36]

    def context(self):
        """Keep a contiguous suffix of successful pairs, never split a pair."""
        messages = []
        remaining = MAX_HISTORY_CHARS
        for turn in reversed(self.turns):
            if turn.status != "Completed":
                continue
            remaining -= len(turn.question) + len(turn.answer)
            if remaining < 0 or len(messages) == 2 * MAX_PAIRS:
                break
            messages.extend(({"role": "assistant", "content": turn.answer},
                             {"role": "user", "content": turn.question}))
        messages.reverse()
        return messages


class ChatSession:
    def __init__(self):
        self.chats = [Chat()]
        self.index = 0
        self.usage = UsageTracker()

    @property
    def current(self):
        return self.chats[self.index]

    def new_chat(self):
        if self.current.turns or self.current.draft:
            self.chats.append(Chat())
            self.index = len(self.chats) - 1

    def clear(self):
        self.chats[self.index] = Chat()
