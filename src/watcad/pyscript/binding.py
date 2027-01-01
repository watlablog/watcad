"""Editor target. Identity follows the live history, not its mutable path or file ID."""

from dataclasses import dataclass

from .records import SavedResult


def analysis_of(workspace):
    return getattr(workspace, "analysis", getattr(workspace, "simulation", None))


def activate_owner(window, workspace, owner):
    """Return from either editor to the workbench owning this page."""
    if not workspace or not window.activate_document(workspace.key):
        return False
    tab = analysis_of(workspace)
    if tab:
        if owner is tab.doc and not tab.active:
            if getattr(owner, "is_motion", False):
                workspace.enter_motion()
            else:
                tab.enter()
        elif owner is workspace.history and tab.active:
            tab.leave()
    return window.manager.active_document is owner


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
        if getattr(self.owner, "is_motion", False):
            return self.owner.path
        return getattr(self.owner, "session", self.owner).path

    @property
    def title(self):
        if self.path:
            return self.path.name
        if not hasattr(self.owner, "document"):
            name = getattr(self.owner, "source", {}).get("name", "Simulation")
            if name.lower().endswith((".watpart", ".watproduct")):
                name = name.rsplit(".", 1)[0]
            return name + ".watSim"
        doc = self.owner.document
        return doc.name + (".watProduct" if hasattr(doc, "nodes") else ".watPart")
