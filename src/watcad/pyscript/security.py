"""Provenance belongs to the current editor session, never to an imported file."""

from dataclasses import dataclass, field
from hashlib import sha256
from weakref import WeakKeyDictionary

MAX_SOURCE_BYTES = 1 << 20


def _identity(binding):
    return sha256(binding.source.encode("utf-8")).digest(), binding.references


@dataclass
class RunPolicy:
    explained: bool = False
    external: bool = False
    _typed: WeakKeyDictionary = field(default_factory=WeakKeyDictionary, init=False, repr=False)

    def mark_external(self):
        # Keep this flag through edits, undo/redo, export and selection-only runs.
        self.external = True

    def new_buffer(self, *, imported=False):
        self.external = imported

    def registered(self, binding):
        # File IDs can be duplicated. Only the original open history, script
        # and exact source written here can skip the repeated Run Once prompt.
        digests = self._typed.setdefault(binding.owner, {})
        if self.external:
            digests.pop(binding.uid, None)
        else:
            digests[binding.uid] = _identity(binding)

    def load(self, binding):
        self.external = binding.uid is not None and (
            self._typed.get(binding.owner, {}).get(binding.uid) != _identity(binding))

    @property
    def needs_confirmation(self):
        return self.external or not self.explained
