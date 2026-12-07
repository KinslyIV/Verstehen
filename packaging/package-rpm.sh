#!/bin/bash
set -euo pipefail

version=$(uv run --project backend python -c 'import tomllib; print(tomllib.load(open("backend/pyproject.toml", "rb"))["project"]["version"])')
topdir=$(mktemp -d)
trap 'rm -rf "$topdir"' EXIT

rpmbuild -bb \
  --define "_topdir $topdir" \
  --define "verstehen_version $version" \
  --define "verstehen_root $PWD" \
  packaging/verstehen.rpm.spec

rpm_path=$(find "$topdir/RPMS/x86_64" -maxdepth 1 -name "verstehen-${version}-*.rpm" -print -quit)
test -n "$rpm_path" || { echo "RPM output not found"; exit 1; }
out="/output/$(basename "$rpm_path")"
cp "$rpm_path" "$out"
rpm -qip "$out"
rpm -qlp "$out" > /output/package-contents-rpm.txt
