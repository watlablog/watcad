"""Incremental SSE framing for the Responses endpoint."""

from collections.abc import Iterator
import json
import re


class EventStream:
    """Buffer bytes until a full UTF-8 line arrives, including across CRLF splits."""

    def __init__(self):
        self._line = bytearray()
        self._after_cr = False
        self._first = True
        self._data = []
        self._size = 0

    def feed(self, chunk: bytes) -> Iterator[dict]:
        start = 0
        for end in re.finditer(rb"[\r\n]", chunk):
            # CRLF is one line break even when it spans two readyRead signals.
            skip = self._after_cr and end.start() == start and end[0] == b"\n"
            self._after_cr = end[0] == b"\r"
            self._append(chunk[start:end.start()])
            start = end.end()
            if skip:
                continue
            line = self._line.decode("utf-8")
            self._line.clear()
            if self._first:
                line = line.removeprefix("\ufeff")
                self._first = False
            if not line:
                self._size = 0
                if self._data:
                    payload = "\n".join(self._data)
                    self._data.clear()
                    if payload and payload != "[DONE]":
                        event = json.loads(payload)
                        if not isinstance(event, dict) or not isinstance(event.get("type"), str):
                            raise ValueError("Invalid event")
                        yield event
            elif line.startswith("data:"):
                self._data.append(line[5:].removeprefix(" "))
        if start < len(chunk):
            self._after_cr = False
            self._append(chunk[start:])

    def _append(self, part):
        self._size += len(part)
        if self._size > 16 * 1024 * 1024:
            raise ValueError("Oversized event")
        self._line.extend(part)
