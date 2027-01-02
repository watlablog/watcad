"""Bundled sample documents, independent working copies and first Product save."""

from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from . import partfile, productfile
from .productlinks import Catalog, Reference, external_nodes, history_key, link_key
from .saveexec import redirect_product
from .session import DocumentSession, mark_saved


ROOT = Path(__file__).resolve().parent / "assets" / "samples"


@dataclass(frozen=True)
class Sample:
    title: str
    description: str
    file: str

    @property
    def path(self):
        return ROOT / self.file

    @property
    def thumbnail(self):
        return self.path.with_suffix(".png")


PRODUCTS = (
    Sample("Cooling Fan Unit", "Seven blades and a rotating impeller",
           "fan/Cooling Fan Unit.watProduct"),
    Sample("Bolted Plate", "One plate and four instances of a single bolt",
           "basics/Assembly.watProduct"),
)
BEAM_SIMULATION = Sample("Cantilever Bending", "SS400 · 100 N and 50 N · Solved",
                         "basics/Cantilever Bending.watSim")
BEAM_PYTHON = Sample("Beam Deflection Comparison", "FEM and theory · Plot and values",
                     "basics/Beam Deflection Comparison.watSim")
BEAM_REPORT = Sample("Cantilever Beam Report", "Deflection limit · Design review",
                     "basics/Cantilever Beam Report.watSim")
STATIC_SIMULATIONS = (
    BEAM_SIMULATION,
    Sample("Kirsch Plate", "Full plate · 10 MPa tension · Solved",
           "basics/Kirsch Tension.watSim"),
    Sample("Kirsch Plate Quarter", "Finite and Exact BC · Solved",
           "basics/Kirsch Tension Quarter.watSim"),
)
INCLINED_FAN = Sample("Inclined Fan", "Kinematics · −120 rpm · Solved",
                      "fan/Inclined Fan.watSim")
SLIDER_CRANK = Sample("Slider Crank", "Kinematics · 60 rpm · Solved",
                      "motion/Slider Crank.watSim")
MECHANISMS = (INCLINED_FAN, SLIDER_CRANK)
SIMULATIONS = STATIC_SIMULATIONS + MECHANISMS
PYTHON_SCRIPTS = (BEAM_PYTHON,)
MARKDOWN = (BEAM_REPORT,)
OVERVIEW_CAMERA = Sample("Fan Overview", "Assembly · Zoom, hold and orbit 60°",
                         "fan/Fan Overview.watProduct")
FAN_CAMERA = Sample("Fan Camera Paths", "Kinematics · 0.6× and real time",
                    "fan/Fan Camera Paths.watSim")
CRANK_CAMERA = Sample("Crank Camera Path", "Kinematics · Piston travel at 0.6×",
                      "motion/Crank Camera Path.watSim")
BEAM_CAMERA = Sample("Beam Camera Paths", "Static · Setup, mesh and deflection",
                     "basics/Beam Camera Paths.watSim")
UTILITIES = (OVERVIEW_CAMERA, FAN_CAMERA, CRANK_CAMERA, BEAM_CAMERA)
PARTS = (
    Sample("Fan Bracket", "L-bracket with mounting slots", "fan/Fan Bracket.watPart"),
    Sample("Fan Frame", "Shaft and support arms", "fan/Fan Frame.watPart"),
    Sample("Impeller", "Pitched blades in a circular pattern", "fan/Impeller.watPart"),
    Sample("Socket Screw", "Recessed hex socket", "fan/Socket Screw.watPart"),
    Sample("Four-Hole Plate", "Start with Pad and Pocket", "basics/Plate.watPart"),
    Sample("Simple Bolt", "The fastener in Bolted Plate", "basics/Bolt.watPart"),
    Sample("Cantilever Beam", "SS400 · 200 × 20 × 10 mm", "basics/Cantilever Beam.watPart"),
    Sample("Kirsch Plate", "200 × 100 × 1 mm · Ø10 mm hole", "basics/KirschPlate.watPart"),
    Sample("Kirsch Plate Quarter", "Two planes of symmetry · R5 mm", "basics/KirschPlateQuarter.watPart"),
)


def bundled(path):
    return Path(path).resolve().is_relative_to(ROOT)


def _detach_history(h):
    """Keep feature IDs and model revision, but sever the original file binding."""
    session = h.session
    fresh = DocumentSession()
    h.session = replace(session, document_id=fresh.document_id, created_at=fresh.created_at,
                        path=None, stamp=None, save_revision=None,
                        source=dict(source_document_id=session.document_id,
                                    source_save_revision=session.save_revision))


def detach_simulation(doc, history):
    """Open a fresh Part/Simulation pair without changing the solved inputs."""
    if history.session.document_id != doc.source["document_id"]:
        raise ValueError("The sample does not reference this Part.")
    _detach_history(history)
    doc.path = doc.stamp = doc.document_id = doc.save_revision = None
    doc.redirect_script_source(history.session.document_id)
    doc.source.update(document_id=history.session.document_id, save_revision=None)


class SampleCatalog(Catalog):
    def __init__(self):
        super().__init__()
        self.templates = {}

    def register(self, ref):
        # A capture by Catalog.watch has no viewport. Keep the camera when a
        # component is edited and closed before its Product's first save.
        uid = ref.history.session.document_id
        if ref.view is None and uid in self.templates:
            h = ref.history
            view = self.templates[uid].view
            sketches = {s["id"] for s in h.document.sketches}
            ref.view = dict(view, active_body=h.active_body_id, hidden_bodies=sorted(h.hidden_bodies),
                            hidden_planes=sorted(h.hidden_planes), hidden_geometry=sorted(h.hidden_geometry),
                            visible_sketches=sorted(sketches.intersection(view["visible_sketches"])))
        super().register(ref)


def detach(path, loaded, failed):
    """Consume a fresh worker result. Each source Part gets one new identity."""
    history, view, catalog, _ = _detach(path, loaded, failed)
    return history, view, catalog


def _detach(path, loaded, failed):
    if failed:
        raise ValueError(next(iter(failed.values())))
    root = loaded.pop(str(path))
    catalog = None
    routes = {}
    h = root.history
    if path.suffix.lower() == ".watproduct":
        catalog = SampleCatalog()
        for node in external_nodes(h.document):
            ref = loaded.get(node["path"])
            if (node["kind"] != "Part" or not ref or not bundled(node["path"])
                    or history_key(ref.history) != link_key(node)
                    or ref.history.session.model_revision != node["revision"]):
                raise ValueError("Invalid sample reference for " + node["name"])
        for ref in loaded.values():
            _detach_history(ref.history)
            ref.stamp = None
            catalog.templates[ref.history.session.document_id] = ref
            catalog.register(ref)
        links = {link_key(n): history_key(loaded[n["path"]].history) for n in external_nodes(h.document)}
        routes = redirect_product(h.document, links)
        h.initial = h.draft()
    _detach_history(h)
    return h, root.view, catalog, routes


def detach_motion(doc, path, loaded, failed):
    """Copy a solved Product and its studies using the same verified mapping as Save As."""
    from .sim.mechanism.product import ProductSource

    if failed:
        raise ValueError(next(iter(failed.values())))
    root = loaded.get(str(path))
    if (not bundled(path) or not root or root.history.session.document_id != doc.source["document_id"]
            or root.history.session.model_revision != doc.source["model_revision"]):
        raise ValueError("The sample must reference the original bundled Product and revision.")

    def source(h, catalog):
        uid = h.session.document_id
        return ProductSource(h.document, catalog.resolve(h.document, uid), uid)

    # Snapshot the original placements before detach changes the Product and
    # Part IDs. Repeated instances of a Part must retain distinct bindings.
    original = root.editable()
    previous = Catalog()
    previous.accept(loaded, failed)
    before = source(original, previous)
    history, view, catalog, routes = _detach(path, loaded, failed)
    copy = doc.staged(original, history, source(history, catalog), before, None, occurrences=routes)
    copy.document_id = str(uuid4())
    copy.path = copy.stamp = copy.save_revision = None
    copy.mark_saved()
    return copy, history, view, catalog


class SampleBundle:
    """Stage, reopen and verify a whole assembly before publishing its folder."""

    def __init__(self, destination, product, sources):
        self.folder = Path(destination)
        self.path = self.folder / (self.folder.name + ".watProduct")
        self.product = product
        self.sources = sources
        self.parts = {}
        self._temp = None

    def _check_folder(self):
        if bundled(self.folder) or self.folder.name in ("", ".", ".."):
            raise ValueError("Choose a new folder outside the bundled samples.")
        if self.folder.exists() or self.folder.is_symlink():
            raise ValueError(f"“{self.folder.name}” already exists. Choose a new folder name.")

    def stage(self):
        self._check_folder()
        self._temp = TemporaryDirectory(prefix=".watcad-", dir=self.folder.parent)
        try:
            # Keep the same depth as the destination. This preserves relative
            # links to files the user inserted from outside the sample.
            self.staging = Path(self._temp.name)
            directory = self.staging / "Parts"
            directory.mkdir()
            staging_links = {}
            for key, ref in self.sources.items():
                name = ref.history.document.name
                if not name or Path(name).name != name or name in (".", ".."):
                    raise ValueError("Invalid sample Part name.")
                path = directory / (name + ".watPart")
                record, stamp = partfile.save_candidate(ref.history, path, ref.view, None)
                self.parts[key] = (self.folder / "Parts" / path.name, record, stamp)
                staging_links[key] = (record["document"]["document_id"], str(path))
            staged = self.product.editable()
            staged.document.name = self.folder.name
            redirect_product(staged.document, staging_links)
            path = self.staging / self.path.name
            self.record, self.stamp = productfile.save_candidate(staged, path, self.product.view)
            return path
        except Exception:
            self.cleanup()
            raise

    def publish(self, loaded, failed):
        try:
            if failed:
                raise ValueError(next(iter(failed.values())))
            candidate = loaded[str(self.staging / self.path.name)].history
            catalog = Catalog()
            catalog.accept(loaded, failed)
            result = catalog.resolve(candidate.document, candidate.session.document_id)
            if result.errors:
                raise ValueError(next(iter(result.errors.values())))
            self._check_folder()
            self.staging.rename(self.folder)
        finally:
            self.cleanup()

    def cleanup(self):
        if self._temp:
            self._temp.cleanup()
            self._temp = None

    def bind(self, history, catalog):
        """Only called after publication. Preserve the binding across Undo."""
        paths = {}
        for key, (path, record, stamp) in self.parts.items():
            source = self.sources[key]
            mark_saved(source.history, path, record, stamp)
            catalog.register(Reference.capture(source.history, source.view))
            paths[key] = history_key(source.history)
            if not key[1]:
                catalog.saved_paths[key[0]] = str(path)
        # Update can precede Save. Keep earlier applied generations available
        # under the new link so Undo still displays their earlier geometry.
        for (key, revision), ref in list(catalog.versions.items()):
            if key in paths:
                catalog.versions.setdefault((paths[key], revision), ref)
        redirect_product(history.document, paths)
        for doc, _, _ in history.undo_stack + history.redo_stack:
            catalog.normalize(doc)
            redirect_product(doc, paths)
        productfile.mark_saved(history, self.path, self.record, self.stamp)
