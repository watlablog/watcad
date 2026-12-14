import json

from PIL import Image

from watcad import cli, geometry


def test_complete_report_is_self_contained_and_has_nine_images(tmp_path):
    report, passed = cli.verify(tmp_path / "results")
    assert passed
    content = report.read_text()
    assert content.count('src="data:image/png;base64,') == 9
    assert '<script' not in content
    assert '全3ケース合格' in content
    records = json.loads(report.with_name("measurements.json").read_text())
    assert records["passed"]
    assert [case["hole_count"] for case in records["cases"]] == [0, 1, 4]
    for image in report.parent.glob("*.png"):
        with Image.open(image) as png:
            assert png.size == (1600, 960)
    assert len(list(report.parent.glob("*.smb"))) == 3
    assert len(list(report.parent.glob("*-mesh.npz"))) == 3


def test_native_failure_is_reported_and_command_fails(tmp_path, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("synthetic native operation failed")

    monkeypatch.setattr(geometry, "evaluate_case", fail)
    assert cli.main(["verify", "--output", str(tmp_path / "failed")]) == 1
    report = next((tmp_path / "failed").glob("*/report.html"))
    assert '不合格のケースがあります' in report.read_text()
    records = json.loads(report.with_name("measurements.json").read_text())
    assert not records["passed"]
    assert all(not case["passed"] for case in records["cases"])


def test_nonfinite_native_measurements_produce_valid_failure_json(tmp_path, monkeypatch):
    monkeypatch.setattr(geometry, "evaluate_case", lambda *args: {"volume": float("nan")})
    assert cli.main(["verify", "--output", str(tmp_path / "nonfinite")]) == 1
    record = next((tmp_path / "nonfinite").glob("*/measurements.json"))
    assert not json.loads(record.read_text())["passed"]
    assert 'NaN' not in record.read_text()
