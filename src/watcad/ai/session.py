"""In-memory conversations, isolated by account, mode and opaque runtime document key."""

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
    def __init__(self):
        self.chats = [Chat()]
        self.index = 0
        self.usage = UsageTracker()
        self.scope = None  # Chat mode; Model mode uses "new" or the target's runtime key.
        self._inactive = {}

    def switch(self, scope):
        if self.scope == scope:
            return
        self._inactive[self.scope] = self.chats, self.index
        self.chats, self.index = self._inactive.pop(scope, ([Chat()], 0))
        self.scope = scope

    def created(self, key):
        """Only the current New Part task follows its newly created document."""
        chat = self.current
        task = chat.turns[-1].task
        turns = [turn for turn in chat.turns if turn.task == task]
        chat.turns = [turn for turn in chat.turns if turn.task != task]
        new_chat = Chat(turns, chat.draft)
        chat.draft = ""
        self.switch(key)
        self.chats[self.index] = new_chat

    @property
    def current(self):
        return self.chats[self.index]

    def new_chat(self):
        if self.current.turns or self.current.draft:
            self.chats.append(Chat())
            self.index = len(self.chats) - 1

    def clear(self):
        self.chats[self.index] = Chat()
