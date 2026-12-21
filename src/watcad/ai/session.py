"""In-memory conversations shared across tabs, isolated by account and mode."""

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
    task: int = 0
    prompt: str = ""
    code: str = ""
    diagnostic: str = ""
    summary: str = ""
    clarification: bool = False
    file_action: bool = False
    target: str = ""
    actions: list[str] = field(default_factory=list)
    # These may only be sent by an explicit follow-up, never as chat history.
    result: str = ""
    with_result: bool = False
    proposal: dict | None = None


@dataclass
class Chat:
    turns: list[Turn] = field(default_factory=list)
    draft: str = ""
    repair_target: tuple | None = field(default=None, repr=False)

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
            if turn.status != "Completed" or turn.file_action:
                continue
            answer = turn.summary or turn.answer
            question = turn.prompt if turn.code else turn.question
            remaining -= len(question) + len(answer)
            if remaining < 0 or len(messages) == 2 * MAX_PAIRS:
                break
            messages.extend(({"role": "assistant", "content": answer},
                             {"role": "user", "content": question}))
        messages.reverse()
        return messages


class ChatSession:
    def __init__(self, scope=None):
        self.chats = [Chat()]
        self.index = 0
        self.usage = UsageTracker()
        self.scope = scope  # None for Chat, otherwise the default Model target.
        self._other = [Chat()], 0

    def switch(self, scope):
        if (self.scope is None) != (scope is None):
            (self.chats, self.index), self._other = self._other, (self.chats, self.index)
        self.scope = scope

    @property
    def current(self):
        return self.chats[self.index]

    def new_chat(self):
        if self.current.turns or self.current.draft:
            self.chats.append(Chat())
            self.index = len(self.chats) - 1

    def clear(self):
        self.chats[self.index] = Chat()
