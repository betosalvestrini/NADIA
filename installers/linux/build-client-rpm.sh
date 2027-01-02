#!/usr/bin/env bash
# Reproducible Fedora/RHEL/openSUSE .rpm packager for N.A.D.I.A. Thin Client (zero LLM weights)
set -euo pipefail

VERSION="${1:-2.0.0}"
RELEASE="${2:-1}"
OUT_DIR="dist/installers"
TOPDIR="$(pwd)/dist/rpmbuild-client"

rm -rf "${TOPDIR}"
mkdir -p "${TOPDIR}"/{BUILD,RPMS,SOURCES,SPECS,SRPMS} "${OUT_DIR}"
tar -czf "${TOPDIR}/SOURCES/nadia-client-web.tar.gz" -C apps/desktop/dist .

cat > "${TOPDIR}/SPECS/nadia-client.spec" <<EOF
Name:           nadia-client
Version:        ${VERSION}
Release:        ${RELEASE}
Summary:        N.A.D.I.A. lightweight thin client (zero local LLM RAM)
License:        Apache-2.0
BuildArch:      noarch
Requires:       xdg-utils
Source0:        nadia-client-web.tar.gz

%description
Connects to a remote N.A.D.I.A. Server (--serve-only) over LAN or VPN.

%install
mkdir -p %{buildroot}/usr/local/bin %{buildroot}/usr/share/nadia-client/web %{buildroot}/usr/share/applications
tar -xzf %{SOURCE0} -C %{buildroot}/usr/share/nadia-client/web
cat > %{buildroot}/usr/local/bin/nadia-client <<'LAUNCHER'
#!/usr/bin/env bash
set -euo pipefail
URL="file:///usr/share/nadia-client/web/index.html"
if [[ -n "\${1:-}" ]]; then
  URL="\${URL}?server=\${1}"
fi
exec xdg-open "\${URL}"
LAUNCHER
chmod 0755 %{buildroot}/usr/local/bin/nadia-client
cat > %{buildroot}/usr/share/applications/nadia-client.desktop <<'DESKTOP'
[Desktop Entry]
Name=N.A.D.I.A. Client
Comment=Lightweight thin client for N.A.D.I.A. Server
Exec=/usr/local/bin/nadia-client
Type=Application
Categories=Utility;
DESKTOP

%files
/usr/local/bin/nadia-client
/usr/share/nadia-client/web
/usr/share/applications/nadia-client.desktop
EOF

if command -v rpmbuild >/dev/null 2>&1; then
  rpmbuild --define "_topdir ${TOPDIR}" -bb "${TOPDIR}/SPECS/nadia-client.spec"
  cp "${TOPDIR}"/RPMS/noarch/*.rpm "${OUT_DIR}/"
  echo "Built Client RPM in ${OUT_DIR}/"
fi
