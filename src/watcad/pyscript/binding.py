"""Editor target. Identity follows the live history, not its mutable path or file ID."""

from dataclasses import dataclass

from .records import SavedResult


@dataclass
class Binding:
    owner: object
    uid: str | None
    parent: tuple
    name: str
    description: str = ""
    folder_name: str | None = None
    revision: int = 0
    source: str = ""
    location: str = ""
    editable: bool = True
    references: tuple = ()
    keep_results: bool = False
    result: SavedResult | None = None

    @property
    def path(self):
        return getattr(self.owner, "session", self.owner).path

    @property
    def title(self):
        if self.path:
            return self.path.name
        if not hasattr(self.owner, "document"):
            name = getattr(self.owner, "source", {}).get("name", "Simulation")
            return (name[:-8] if name.lower().endswith(".watpart") else name) + ".watSim"
        doc = self.owner.document
        return doc.name + (".watProduct" if hasattr(doc, "nodes") else ".watPart")
