#!/usr/bin/env bash
# Build dist/snmpeye-<version>-1.noarch.rpm. Needs nfpm, or Docker:
#   NFPM="docker run --rm -e VERSION -v $PWD:/w -w /w goreleaser/nfpm" scripts/build-rpm.sh
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' snmpeye/__init__.py)"
export VERSION
ROOT=dist/rpm-root
rm -rf "$ROOT"
install -d "$ROOT/usr/lib/snmpeye" "$ROOT/usr/bin" "$ROOT/usr/share/snmpeye" "$ROOT/usr/share/doc/snmpeye" "$ROOT/usr/lib/systemd/system"
cp -r snmpeye "$ROOT/usr/lib/snmpeye/"
find "$ROOT" -name __pycache__ -prune -exec rm -rf {} +
cp -r ui "$ROOT/usr/share/snmpeye/ui"
install -m 0755 packaging/snmpeye-wrapper "$ROOT/usr/bin/snmpeye"
install -m 0644 README.md CHANGELOG.md LICENSE "$ROOT/usr/share/doc/snmpeye/"
for unit in snmpeye snmpeye-agent; do
    sed 's#/opt/snmpeye#/usr/lib/snmpeye#g' "deploy/$unit.service" > "$ROOT/usr/lib/systemd/system/$unit.service"
done
find "$ROOT" -type d -exec chmod 0755 {} +
chmod -R go-w,a+rX "$ROOT"
${NFPM:-nfpm} package --packager rpm --config packaging/nfpm.yaml --target dist/
rm -rf "$ROOT"
