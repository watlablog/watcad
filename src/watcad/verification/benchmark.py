"""Fixed experimental designs. Comparison criteria are chosen before solving."""
from dataclasses import dataclass

from .analytical import Cantilever, Kirsch

ORDERS = (1, 2)
DIVISIONS = (8, 16, 32, 48, 64, 96, 128)


@dataclass(frozen=True)
class VerificationCase:
    model: str
    series: str
    order: int
    size_mm: float
    divisions: int | None = None
    variant: str = ""

    @property
    def benchmark(self):
        return "cantilever" if self.model == "beam" else "kirsch_plate"

    @property
    def key(self):
        return f"{self.model}-{self.series}-p{self.order}-h{self.size_mm:g}" + (
            f"-n{self.divisions}" if self.divisions else "") + (f"-{self.variant}" if self.variant else "")

    @property
    def required(self):
        return self.order == 2 and (
            (self.model == "beam" and self.series == "global" and self.size_mm == 2.5) or
            (self.series == "rim" and self.divisions == 128))

    @property
    def reference(self):
        if self.model == "beam":
            return Cantilever()
        return Kirsch(**{"width": {"width": 150.}, "length": {"length": 300.},
                         "thickness": {"thickness": 2.}}.get(self.variant, {}))

    def study(self, folder):
        from .models import PLATES, beam, plate, build_plate, load_part
        if self.model == "beam":
            return beam(order=self.order, size=self.size_mm, divisions=self.divisions)
        quarter = self.model != "full"
        path = (build_plate(folder, quarter, self.reference)
                if self.variant in ("width", "length", "thickness") else PLATES[quarter])
        return plate(load_part(path), quarter, exact=self.model == "exact", order=self.order,
                     size=self.size_mm, divisions=self.divisions, ref=self.reference,
                     geometry="straight" if self.variant == "straight" else "curved",
                     poisson=0. if self.variant == "poisson" else .3)


@dataclass(frozen=True)
class Benchmark:
    name: str
    orders: tuple
    levels: int
    divisions: tuple
    full: bool

    @classmethod
    def create(cls, name, *, orders=ORDERS, levels=None, divisions=None, full=False):
        name = "kirsch_plate" if name == "kirsch" else name
        orders = tuple(orders)
        if name not in ("all", "cantilever", "kirsch_plate"):
            raise ValueError("Select cantilever, kirsch_plate or all.")
        if not orders or len(set(orders)) != len(orders) or any(type(p) is not int or p not in ORDERS for p in orders):
            raise ValueError("Select order 1, 2 or both.")
        if levels is None:
            levels = 4 if full else 2
        if type(levels) is not int or not 1 <= levels <= 10:
            raise ValueError("Use 1–10 beam levels.")
        divisions = tuple(divisions) if divisions is not None else DIVISIONS if full else (16, 32)
        if (not divisions or any(type(d) is not int or d < 8 or d % 4 for d in divisions)
                or sorted(set(divisions)) != list(divisions)):
            raise ValueError("Full rim counts must be increasing multiples of four, starting at 8 or more.")
        return cls(name, orders, levels, divisions, full)

    def cases(self):
        for order in self.orders:
            if self.name in ("all", "cantilever"):
                for i in range(1, self.levels+1):
                    yield VerificationCase("beam", "global", order, 10./i)
                if self.full:
                    for i in range(1, self.levels+1):
                        yield VerificationCase("beam", "height", order, 5., i)
            if self.name in ("all", "kirsch_plate"):
                for model in ("exact", "quarter", "full"):
                    for n in self.divisions:
                        yield VerificationCase(model, "rim", order, 4. if self.full else 8., n)
                if self.full:
                    for size in (8., 6., 4., 3.):
                        yield VerificationCase("full", "global", order, size, 32)
        if self.full and 2 in self.orders and self.name != "cantilever":
            for variant in ("base", "length", "width", "thickness", "poisson", "straight"):
                yield VerificationCase("quarter", "sensitivity", 2, 4., 64, variant)


def compute(case, directory, budget):
    """Run in the isolated interpreter that owns the mesher and the solver."""
    from ..sim.study import write_json
    from ..sim.worker import compute as solve
    study = case.study(directory)
    write_json(directory / "study.json", study.to_dict())
    from ..sim.meshing import MeshQualityError
    try:
        solve(study.part.path, directory, max_dofs=budget)
    except MeshQualityError as exc:
        write_json(directory / "rejected.json", exc.diagnostics)
        raise


if __name__ == "__main__":
    import json
    from pathlib import Path
    import sys
    directory = Path(sys.argv[1])
    compute(VerificationCase(**json.loads((directory / "case.json").read_text(encoding="utf-8"))),
            directory, int(sys.argv[2]))
