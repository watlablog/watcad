"""Create, edit on a peer OS, and verify returned Parts using an installed wheel."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import platform
import re
import shutil
from tempfile import TemporaryDirectory

from watcad import _watcad_native
from watcad.document import History, PartDocument, circle, evaluate, rectangle, sample_document
from watcad.dressup import candidate
from watcad.partcodec import encode_document, verification
from watcad.partfile import load_history, save_candidate

HOSTS = {"Darwin": "macos", "Windows": "windows", "Linux": "linux"}
VIEW = {"active_body": 0, "hidden_bodies": [], "visible_sketches": [], "style": "edges",
        "position": [0, 0, 200], "focal_point": [0, 0, 0], "up": [0, 1, 0],
        "parallel_scale": 100, "rotation_center": [0, 0, 0]}

# Frozen on Apple Silicon before migration (7c5e8a5). Hash only sorted, exact
# integer topology data. A new instance intentionally changes the pattern hash.
TOPOLOGY = {
    "plate": "6474c2b9fe27e4195d7aa1cccc391e659a3e6e507c14a21ba475cd681d7452c6",
    "fillet": "7ce788330bee6437801d43220e426034b247147dea3269cb13b544880a4ff374",
    "boolean": "50ad4d781a2ac7a2f65327deb365a9473c02a87f7dcc91f0ec6fb59b0615b1cc",
    "pattern": "ce54ed8d8037160327274cdfa38949a5d8c32da155fb48f8cfba9c044edc4767",
}
EDITED_PATTERN = "3196c942876f6e5fa4bdce60fa54ebb4fa9e2633d49ab52eae155e9a8371745d"
FACE = {"plate": (3, 2), "fillet": (10, 1844012179448453868),
        "boolean": (8, 583957255679606167), "pattern": (7, 7770978104375206401)}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def block(doc, rect, height, owner=0):
    sketch = doc.add_sketch({"plane": "XY"}, [rectangle(*rect)], body_id=owner)
    return doc.add_feature("Pad", sketch["id"], length=height)


def make_part(model):
    feature, role = FACE[model]
    support = {"feature": feature, "role": role}
    doc = sample_document() if model in ("plate", "fillet") else PartDocument()
    if model == "fillet":
        before = evaluate(doc)
        top = next(f["index"] for f in before["faces"] if f["role"] == 2)
        fillet = doc.add_dress_up("EdgeFillet")
        fillet["targets"] = [candidate(before, fillet, "face", top)]
        fillet["role_map"] = evaluate(doc)["role_maps"][feature]
    elif model == "boolean":
        block(doc, (0, 0, 100, 60), 10)
        owner = doc.add_body()["id"]
        block(doc, (45, 25, 10, 10), 20, owner)
        cut = doc.add_boolean("Remove", owner)
        cut["role_map"] = evaluate(doc)["boolean_role_maps"][feature]
        doc.add_sketch(support, [circle(50, -5, 2)])
    elif model == "pattern":
        pad = block(doc, (12, -5, 8, 10), 3)
        hole = doc.add_sketch({"feature": pad["id"], "role": 2}, [circle(16, 0, 3)])
        doc.add_feature("Pocket", hole["id"], through_all=True)
        pattern = doc.add_pattern(None, {"kind": "global", "axis": "Z"}, 4,
                                  variable_pitch=True, pitches={"0": 60.})
        pattern["role_map"] = evaluate(doc)["pattern_role_maps"][feature]
        sketch = doc.add_sketch(support, [circle(7.8, 16.8, 1)])
        doc.add_feature("Pocket", sketch["id"], length=1.)
    doc.appearance["face", 0, "face", ((feature, role),)] = {"color": "#331144"}
    return History(doc, evaluate(doc))


def change(history, model, edited):
    draft = history.draft()
    if model in ("plate", "fillet"):
        draft.features[0]["length"] = 14. if edited else 10.
        if model == "fillet":
            draft.features[-1]["radius"] = 1.25 if edited else 1.
    elif model == "boolean":
        y = 23 if edited else 25
        draft.sketches[1]["entities"][0].update(rectangle(45, y, 10, 35 - y))
    else:
        draft.features[0]["length"] = 5 if edited else 3
        draft.features[2].update(instances=5 if edited else 4, pitches={"0": 70. if edited else 60.})
    history.commit(draft, evaluate(draft))


def near(actual, expected):
    require(math.dist(actual, expected) <= 1e-5, f"Expected {expected}, got {actual}")


def verify_geometry(history, model, edited):
    doc, snap = history.document, history.snapshot
    expected = EDITED_PATTERN if edited and model == "pattern" else TOPOLOGY[model]
    topology = [body["topology"] for body in verification(snap)["bodies"]]
    observed = digest(topology)
    require(observed == expected, f"{model} topology changed ({observed}, expected {expected})")
    pair = FACE[model]
    require(doc.appearance == {("face", 0, "face", (pair,)): {"color": "#331144"}},
            f"{model} lost its face appearance")

    # Check the semantics as well as the keys. Edge endpoints are ordered by
    # the cross product of adjacent normals in persistent FaceKey order.
    frame = snap["frames"][doc.sketches[-1]["id"]]
    near(frame["u"], [1, 0, 0])
    near(frame["v"], [0, 0, -1] if model == "boolean" else [0, 1, 0])
    if model in ("plate", "fillet"):
        h = 14 if edited else 10
        near(frame["o"], [0, 0, h])
        radius = (1.25 if edited else 1.) if model == "fillet" else 0.
        volume = ((58783.35223300637, 82282.45022206577)[edited] if radius else
                  (6000 - 36 * math.pi) * h)
        sides = [[3, 3100], [3, 8100]]
        ends = [[100, 0, 0], [100, 0, h - radius]]
        for i, (x, y) in enumerate(((10, 10), (10, 50), (90, 10), (90, 50))):
            rim, = (r for r in snap["boundary_refs"] if r and r["kind"] == "circle"
                    and r["faces"] == [[3, 1], [9, 2100 + 2000*i]])
            near([*rim["center"], rim["radius"]], [x, y, 0, 3])
    elif model == "boolean":
        y = 23 if edited else 25
        near(frame["o"], [0, y, 0])
        volume = 60000 - 100 * (35 - y)
        sides = [[3, 2], list(pair)]
        ends = [[55, y, 10], [45, y, 10]]
    else:
        n, angle, h = (5, 70, 5) if edited else (4, 60, 3)
        near(frame["o"], [0, 0, h])
        volume = n * h * (80 - 2.25 * math.pi) - .25 * math.pi
        sides = [[7, 6630441498292397569], list(pair)]
        c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        ends = [[x*c + 5*s, x*s - 5*c, h] for x in (20, 12)]
    edge, = (r for r in snap["edge_refs"] if r and r["faces"] == sides)
    for point, target in zip(edge["points"], ends, strict=True):
        near(point, target)
    actual = snap["bodies"][0]["metrics"]["volume"]
    require(math.isclose(volume, actual, rel_tol=1e-6), f"Expected {volume}, got {actual}")


def definition(history):
    model, appearance = encode_document(history.document)
    # SMLib enumeration order can differ across hosts. Mapping order carries
    # no semantics, but the keys, roles, and feature sequence must match.
    for feature in model["features"]:
        if "role_map" in feature:
            feature["role_map"].sort(key=lambda r: r["role"])
    return digest([model, appearance])


def identity(history):
    session = history.session
    return {"document_id": session.document_id, "model_revision": session.model_revision,
            "save_revision": session.save_revision, "sha256": session.stamp.digest,
            "definition": definition(history)}


def write_and_reopen(path, model, history, view):
    original = definition(history)
    record, stamp = save_candidate(history, path, view, history.session.stamp)
    reopened, restored = load_history(path)
    current = identity(reopened)
    require(original == current["definition"] and restored == view and reopened.session.stamp == stamp,
            f"{model} design or view changed on disk")
    require(all(current[key] == record["document"][key]
                for key in ("document_id", "save_revision", "model_revision")), "Revision mismatch")
    verify_geometry(reopened, model, history.session.stamp is not None)
    return current


def verify_edit(before, after):
    require(before["document_id"] == after["document_id"], "Overwrite changed document identity")
    for key in ("model_revision", "save_revision", "definition", "sha256"):
        require(before[key] != after[key], f"Edit did not update {key}")


def part_path(folder, origin, model):
    return folder / f"{origin} {model} 試験.watPart"


def checked_part(folder, origin, model, record):
    path = part_path(folder, origin, model)
    require(path.is_file() and not path.is_symlink(), f"Missing input {path.name}")
    with path.open("rb") as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == record["sha256"],
                f"Corrupt transfer of {path.name}")
    return path


def create(output, origin):
    result = {}
    for model in TOPOLOGY:
        path = part_path(output, origin, model)
        result[model] = write_and_reopen(path, model, make_part(model), VIEW)
    return result


def edit(folder, output, origin, files):
    result = {}
    for model in TOPOLOGY:
        path = part_path(output, origin, model)
        source = checked_part(folder, origin, model, files[model])
        shutil.copyfile(source, path)
        history, view = load_history(path)
        before = identity(history)
        require(before == files[model], f"Wrong input {path.name}")
        verify_geometry(history, model, False)
        change(history, model, True)
        current = write_and_reopen(path, model, history, view)
        verify_edit(before, current)
        result[model] = {"before": before, "after": current}
    return result


def check(folder, origin, files):
    for model in TOPOLOGY:
        before, after = files[model]["before"], files[model]["after"]
        history, _ = load_history(checked_part(folder, origin, model, after))
        require(identity(history) == after, f"Wrong returned file for {origin} {model}")
        verify_edit(before, after)
        verify_geometry(history, model, True)
        # The returned model must remain editable on its original OS.
        change(history, model, False)
        verify_geometry(history, model, False)


def manifests(folder, expected, common, inputs=None):
    found = {}
    require(folder is not None and folder.is_dir(), "Missing input directory")
    for path in folder.rglob("manifest.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        require(all(data[k] == v for k, v in common.items()) and data["stage"] == expected,
                "Mismatched run, commit, matrix or stage")
        host = data["platform"]
        platforms = set(common["platforms"])
        require(host in platforms and host not in found, "Duplicate or unknown platform")
        if inputs is not None:
            refs = [i for i in inputs if i["platform"] == host]
            require(len(refs) == 1 and refs[0]["stage"] == expected
                    and all(data.get(k) == refs[0][k] for k in ("run_attempt", "job_id")),
                    "Unexpected artifact producer")
        models = data["models"]
        expected_origins = {host} if expected == "create" else platforms - {host}
        require(set(models) == expected_origins and all(set(items) == set(TOPOLOGY)
                                                        for items in models.values()),
                "Missing or unexpected route or model")
        found[host] = path.parent, models
    require(set(found) == set(common["platforms"]), "Missing platform artifacts")
    return found


def run(stage, host, platforms, sha, run_id, source, output, provenance=None):
    require(len(set(platforms)) == len(platforms) and host in platforms
            and set(platforms) <= set(HOSTS.values()), "Invalid platform list")
    require(re.fullmatch("[0-9a-f]{40}", sha) and run_id, "Expected a full commit SHA and run ID")
    require(not output.exists() or not any(output.iterdir()), "Use an empty output directory")
    output.mkdir(parents=True, exist_ok=True)
    common = {"platforms": sorted(platforms), "sha": sha, "run_id": run_id,
              "kernel_commit": _watcad_native.kernel_commit}
    report = dict(common, stage=stage, platform=host)
    if provenance is not None:
        require(all(provenance[k] == v for k, v in report.items()), "Unexpected job context")
        common.update({k: provenance[k] for k in ("schema_version", "repository", "repository_id",
                       "workflow", "workflow_id", "workflow_blob", "mode", "verified", "kernel_patches", "abi")})
        report.update(provenance)
    name = "manifest.json"
    if stage == "create":
        models = create(output, host)
        report["models"] = {host: models}
        if len(platforms) == 1:
            with TemporaryDirectory() as tmp:
                files = edit(output, Path(tmp), host, models)
                check(Path(tmp), host, files)
    else:
        require(len(platforms) >= 2, "Peer verification needs two or more platforms")
        print("WATCAD_CI_PHASE=artifact", flush=True)
        previous = manifests(source, "create" if stage == "edit" else "edit", common, report.get("inputs"))
        print("WATCAD_CI_PHASE=test", flush=True)
        peers = {peer: pair for peer, pair in previous.items() if peer != host}
        if stage == "edit":
            report["models"] = {peer: edit(folder, output, peer, models[peer])
                                for peer, (folder, models) in peers.items()}
        else:
            name = "compatibility-summary.json"
            passed = []
            for peer, (folder, models) in peers.items():
                check(folder, host, models[host])
                passed.extend({"origin": host, "editor": peer, "model": key} for key in TOPOLOGY)
            report.update(count=len(passed), passed=passed)
    (output / name).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"{stage} on {host} passed for {', '.join(sorted(platforms))}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("create", "edit", "check"))
    parser.add_argument("--platform", required=True, choices=HOSTS.values())
    parser.add_argument("--platforms", required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--provenance", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    require(HOSTS.get(platform.system()) == args.platform, "Incorrect runner OS")
    expected = {"arm64", "aarch64"} if args.platform == "macos" else {"amd64", "x86_64"}
    require(platform.machine().lower() in expected, "Incorrect runner architecture")
    provenance = json.loads(args.provenance.read_text(encoding="utf-8")) if args.provenance else None
    run(args.stage, args.platform, args.platforms.split(","), args.sha, args.run_id, args.input, args.output,
        provenance)


if __name__ == "__main__":
    main()
