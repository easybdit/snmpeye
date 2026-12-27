#!/usr/bin/env bash
# Build dist/snmpeye_<version>_all.deb from the source tree.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/snmpeye/__init__.py")"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
PKG="$STAGE/snmpeye_${VERSION}_all"

install -d "$PKG/usr/lib/snmpeye" "$PKG/usr/bin" "$PKG/usr/share/snmpeye" \
           "$PKG/usr/share/doc/snmpeye" "$PKG/etc/snmpeye" "$PKG/lib/systemd/system" \
           "$PKG/DEBIAN"

cp -r "$ROOT/snmpeye" "$PKG/usr/lib/snmpeye/"
find "$PKG/usr/lib/snmpeye" -name __pycache__ -prune -exec rm -rf {} +
cp -r "$ROOT/ui" "$PKG/usr/share/snmpeye/ui"

# Command wrapper: runs the packaged Python code with the system interpreter.
cat > "$PKG/usr/bin/snmpeye" <<'WRAP'
#!/bin/sh
PYTHONPATH=/usr/lib/snmpeye exec /usr/bin/python3 -B -m snmpeye "$@"
WRAP
chmod 0755 "$PKG/usr/bin/snmpeye"

# systemd units: same as deploy/, but using the packaged paths.
sed -e 's#/opt/snmpeye#/usr/lib/snmpeye#g' -e 's#PYTHONPATH=/usr/lib/snmpeye#PYTHONPATH=/usr/lib/snmpeye#' \
    "$ROOT/deploy/snmpeye.service" > "$PKG/lib/systemd/system/snmpeye.service"
sed -e 's#/opt/snmpeye#/usr/lib/snmpeye#g' \
    "$ROOT/deploy/snmpeye-agent.service" > "$PKG/lib/systemd/system/snmpeye-agent.service"

install -m 0644 "$ROOT/packaging/snmpeye.toml" "$PKG/etc/snmpeye/snmpeye.toml"
install -m 0640 "$ROOT/deploy/env.example" "$PKG/etc/snmpeye/env"

install -m 0644 "$ROOT/README.md" "$ROOT/CHANGELOG.md" "$ROOT/LICENSE" "$PKG/usr/share/doc/snmpeye/"
install -m 0644 "$ROOT/packaging/debian/copyright" "$PKG/usr/share/doc/snmpeye/copyright"

sed "s/@VERSION@/$VERSION/" "$ROOT/packaging/debian/control" > "$PKG/DEBIAN/control"
install -m 0644 "$ROOT/packaging/debian/conffiles" "$PKG/DEBIAN/conffiles"
install -m 0755 "$ROOT/packaging/debian/postinst" "$PKG/DEBIAN/postinst"
install -m 0755 "$ROOT/packaging/debian/prerm" "$PKG/DEBIAN/prerm"
install -m 0755 "$ROOT/packaging/debian/postrm" "$PKG/DEBIAN/postrm"

find "$PKG" -type d -exec chmod 0755 {} +
mkdir -p "$ROOT/dist"
dpkg-deb --build --root-owner-group "$PKG" "$ROOT/dist/snmpeye_${VERSION}_all.deb" >/dev/null
echo "built $ROOT/dist/snmpeye_${VERSION}_all.deb"
