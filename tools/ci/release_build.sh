#!/usr/bin/env bash
set -euo pipefail

work="$RUNNER_TEMP/release"
mkdir "$work/wheel"
python -m venv "$work/build-env"
tool="$work/build-env/bin"
uv pip install --python "$tool/python" twine==7.0.0 packaging==26.4
if [[ "$HOST" == linux ]]; then
  # The source and kernel are read-only. Only the checked wheel leaves the container.
  docker run --rm --platform linux/amd64 -e GITHUB_SHA -e GITHUB_ACTIONS=true \
    -e AUDITWHEEL_PLAT=manylinux_2_34_x86_64 -e UV_CACHE_DIR=/tmp/uv \
    -v "$GITHUB_WORKSPACE:/src:ro" -v "$work/wheel:/out" -w /src \
    quay.io/pypa/manylinux_2_34_x86_64@sha256:59316b52fd303a1951028e7c5ae8f32b489a974ee8dac4091320d9ee1274457e \
    bash -euc '
      git config --global --add safe.directory /src
      git config --global --add safe.directory /src/usd-brep
      /opt/python/cp312-cp312/bin/python -m venv /tmp/tools
      export PATH="/tmp/tools/bin:$PATH"
      python -m pip install uv==0.12.5 ninja==1.13.2 auditwheel==6.8.2 packaging==26.4
      python -IB tools/ci/release_wheel.py build --platform linux --work /tmp/release-build --out-dir /out
    '
elif [[ "$HOST" == macos ]]; then
  export DEVELOPER_DIR=/Applications/Xcode_16.4.app/Contents/Developer
  uv pip install --python "$tool/python" delocate==0.13.0 ninja==1.13.2
  PATH="$tool:$PATH" "$tool/python" -IB tools/ci/release_wheel.py build --platform macos \
    --work "$work/native-build" --out-dir "$work/wheel"
else
  exit 1
fi
"$tool/twine" check --strict "$work"/wheel/*.whl
