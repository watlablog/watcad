#!/usr/bin/env bash
# Called only on disposable release runners. Test the installed package outside the checkout.
set -euo pipefail
base="$RUNNER_TEMP/release"
repo="$GITHUB_WORKSPACE"
tools="$repo/tools/ci"
stage="$GITHUB_JOB"
python_bin="$(command -v python)"
cd "$base"

exercise() {
  local installer="$1" path="$base/$1/bin" package="$2"
  "$python_bin" -m venv "$base/$installer"
  if [[ "$installer" == pip ]]; then
    "$path/python" -m pip install --index-url https://pypi.org/simple --upgrade pip
    "$path/python" -m pip install --index-url https://pypi.org/simple "$package"
  else
    uv pip install --default-index https://pypi.org/simple --python "$path/python" "$package"
    uv pip check --python "$path/python"
  fi
  "$path/python" -m pip check
  "$path/python" -IB "$tools/check_wheel.py" --platform "$HOST" --release --wheel "$wheel"
  "$path/python" -IB -c 'import gmsh, skfem, pyvistaqt, watcad.ui, watcad.reports.export, watcad.pyscript.snapshot'
  "$path/watcad" view --help
  "$path/watcad" sim --help
}

wheels=("$base"/wheel/*.whl)
[[ -f "${wheels[0]}" && "${#wheels[@]}" == 1 ]]
wheel="${wheels[0]}"
if [[ "$stage" == installed ]]; then
  # Both resolvers fetch from the production index; compare installed bytes
  # against the already approved local wheel, including the native libraries.
  exercise pip "watcad==$VERSION"
  exercise uv "watcad==$VERSION"
  exit 0
fi
exercise pip "$wheel"
if [[ "$stage" == create ]]; then
  exercise uv "$wheel"
  "$base/pip/bin/python" -IB "$tools/smoke_test.py" --output "$base/geometry"
  "$base/pip/bin/watcad" verify all --quick --output "$base/structural"
  "$base/uv/bin/python" -IB "$tools/release_smoke.py" create --platform "$HOST" --output "$base/out"
  "$base/pip/bin/python" -m pip install 'pytest>=8,<10'
  "$base/pip/bin/python" -IB -m pytest -q -p no:cacheprovider \
    "$repo/tests/test_cli.py" "$repo/tests/test_ci_release_smoke.py" "$repo/tests/test_ai_credentials.py"
  "$base/pip/bin/python" -IB - "$tools" "$base" <<'PY'
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
import build
print("Passed", build.regress(sys.executable, Path(sys.argv[2])), "MVP regression tests")
PY
else
  "$base/pip/bin/python" -IB "$tools/release_smoke.py" "$stage" --platform "$HOST" \
    --input "$base/peer" --output "$base/out"
fi
