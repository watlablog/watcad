"""Inert references and one optional successful run per script, common to all documents."""
from dataclasses import dataclass
from hashlib import sha256
import zlib

from .figures import _checked_bytes
from .records import Reference, SavedResult, validate_references, validate_result

_CHUNK = 1024**2
SCHEMA = (
    "CREATE TABLE python_references (uid TEXT NOT NULL REFERENCES python_scripts(uid), "
    "position INTEGER NOT NULL, alias TEXT NOT NULL, target TEXT NOT NULL, document TEXT NOT NULL, "
    "numerical INTEGER NOT NULL CHECK(numerical IN (0,1)), PRIMARY KEY(uid,position)) STRICT, WITHOUT ROWID",
    "CREATE TABLE python_results (uid TEXT PRIMARY KEY REFERENCES python_scripts(uid), metadata TEXT NOT NULL, "
    "output TEXT NOT NULL, value_count INTEGER NOT NULL, plot_count INTEGER NOT NULL) STRICT",
    "CREATE TABLE python_values (uid TEXT NOT NULL REFERENCES python_results(uid), position INTEGER NOT NULL, "
    "name TEXT NOT NULL, value REAL NOT NULL, unit TEXT NOT NULL, PRIMARY KEY(uid,position)) STRICT, WITHOUT ROWID",
    "CREATE TABLE python_plots (uid TEXT NOT NULL REFERENCES python_results(uid), position INTEGER NOT NULL, "
    "width INTEGER NOT NULL, height INTEGER NOT NULL, digest TEXT NOT NULL, "
    "PRIMARY KEY(uid,position)) STRICT, WITHOUT ROWID",
    "CREATE TABLE python_plot_chunks (uid TEXT NOT NULL, plot INTEGER NOT NULL, position INTEGER NOT NULL, "
    "payload BLOB NOT NULL, PRIMARY KEY(uid,plot,position), FOREIGN KEY(uid,plot) "
    "REFERENCES python_plots(uid,position)) STRICT, WITHOUT ROWID",
)


@dataclass
class Budget:
    """Bound cumulative decoded data, including in large .watSim files."""
    text: int = 64 * 1024**2
    images: int = 256 * 1024**2
    rows: int = 250_000

    def strings(self, *values):
        # A document full of tiny numeric rows can exhaust RAM well before
        # its UTF-8 text reaches the byte limit.
        self.rows -= 1
        if self.rows < 0:
            raise ValueError("Too many saved Python references and result rows.")
        self.text -= sum(len(value.encode()) for value in values)
        if self.text < 0:
            raise ValueError("Python reference and result text exceeds 64 MiB per document.")

    def pixels(self, size):
        self.images -= size
        if self.images < 0:
            raise ValueError("Saved Python plots exceed 256 MiB of pixel data per document.")


def validate(entry, budget=None):
    if type(entry.keep_results) is not bool or (entry.kind == "folder" and (entry.references or entry.keep_results)):
        raise ValueError("Invalid Python script settings.")
    validate_references(entry.references)
    result = entry.result
    if result is not None:
        if not entry.keep_results:
            raise ValueError("Enable Keep Results before saving a Python result.")
        validate_result(result)
    if budget is not None:
        for ref in entry.references:
            budget.strings(ref.alias, ref.key, ref.document)
        if result is not None:
            budget.strings(result.metadata, result.output)
            for name, _, unit in result.values:
                budget.strings(name, unit)
            for _, _, data in result.plots:
                budget.pixels(len(data))


def write(db, entry):
    uid = entry.uid
    db.executemany("INSERT INTO python_references VALUES (?,?,?,?,?,?)", (
        (uid, pos, ref.alias, ref.key, ref.document, ref.numerical)
        for pos, ref in enumerate(entry.references)))
    result = entry.result
    if result is None:
        return
    db.execute("INSERT INTO python_results VALUES (?,?,?,?,?)",
               (uid, result.metadata, result.output, len(result.values), len(result.plots)))
    db.executemany("INSERT INTO python_values VALUES (?,?,?,?,?)", (
        (uid, pos, *row) for pos, row in enumerate(result.values)))
    for pos, (width, height, data) in enumerate(result.plots):
        db.execute("INSERT INTO python_plots VALUES (?,?,?,?,?)",
                   (uid, pos, width, height, sha256(data).hexdigest()))
        raw = memoryview(data)
        db.executemany("INSERT INTO python_plot_chunks VALUES (?,?,?,?)", (
            (uid, pos, i, zlib.compress(raw[start:start + _CHUNK], 1))
            for i, start in enumerate(range(0, len(raw), _CHUNK))))


def _ordered(db, table, uid, count, limit):
    if not 0 <= count <= limit:
        raise ValueError("Invalid Python script record count.")
    index = 0
    for _, pos, *fields in db.execute(f"SELECT * FROM {table} WHERE uid=? ORDER BY position", (uid,)):
        if pos != index or index >= count:
            raise ValueError("Invalid Python script record order.")
        index += 1
        yield fields
    if index != count:
        raise ValueError("Incomplete Python script data.")


def _read_pixels(db, uid, plot, size, digest):
    raw = bytearray()
    rows = db.execute("SELECT position,payload FROM python_plot_chunks WHERE uid=? AND plot=? ORDER BY position",
                      (uid, plot))
    for pos, blob in rows:
        expected = min(_CHUNK, size - len(raw))
        if expected <= 0 or pos * _CHUNK != len(raw) or len(blob) > _CHUNK + 4096:
            raise ValueError("Invalid Python plot chunk.")
        decoder = zlib.decompressobj()
        try:
            data = decoder.decompress(blob, expected + 1)
        except zlib.error as exc:
            raise ValueError("Damaged Python plot data.") from exc
        if len(data) != expected or not decoder.eof or decoder.unused_data:
            raise ValueError("Invalid compressed Python plot data.")
        raw.extend(data)
    if len(raw) != size or sha256(raw).hexdigest() != digest:
        raise ValueError("Missing or damaged Python plot data.")
    return bytes(raw)


def read(db, uid, budget, keep, ref_count, has_result):
    refs = []
    for alias, key, document, numerical in _ordered(db, "python_references", uid, ref_count, 1024):
        budget.strings(alias, key, document)
        if numerical not in (0, 1):
            raise ValueError("Invalid numerical data selection.")
        refs.append(Reference(alias, key, document, bool(numerical)))
    stored = db.execute("SELECT metadata,output,value_count,plot_count FROM python_results WHERE uid=?",
                        (uid,)).fetchone()
    if keep not in (0, 1) or has_result != int(stored is not None) or (stored and not keep):
        raise ValueError("Invalid Python script result settings.")
    result = None
    if stored:
        metadata, output, n_values, n_plots = stored
        budget.strings(metadata, output)
        values = []
        for name, value, unit in _ordered(db, "python_values", uid, n_values, 4096):
            budget.strings(name, unit)
            values.append((name, value, unit))
        plots, total = [], 0
        for width, height, digest in _ordered(db, "python_plots", uid, n_plots, 10):
            size = _checked_bytes(width, height, total, len(plots))
            budget.pixels(size)
            pixels = _read_pixels(db, uid, len(plots), size, digest)
            plots.append((width, height, pixels))
            total += size
        result = SavedResult(metadata, output, tuple(values), tuple(plots))
    return tuple(refs), bool(keep), result
