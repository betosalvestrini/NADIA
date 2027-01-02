#!/usr/bin/env bash
# Reproducible Fedora/RHEL/openSUSE .rpm packager for N.A.D.I.A.
set -euo pipefail

VERSION="${1:-2.0.0}"
RELEASE="${2:-1}"
OUT_DIR="dist/installers"
TOPDIR="$(pwd)/dist/rpmbuild"

mkdir -p "${TOPDIR}"/{BUILD,RPMS,SOURCES,SPECS,SRPMS} "${OUT_DIR}"

cp installers/linux/install-appliance.sh "${TOPDIR}/SOURCES/install-appliance.sh"

cat > "${TOPDIR}/SPECS/nadia-ai.spec" <<EOF
Name:           nadia-ai
Version:        ${VERSION}
Release:        ${RELEASE}
Summary:        N.A.D.I.A. hardware-aware local AI orchestrator (4-16 GB RAM)
License:        Apache-2.0
BuildArch:      noarch
Requires:       python3 >= 3.10
Source0:        install-appliance.sh

%description
Privacy-first local LLM gateway, companion UI, and old-hardware rescue appliance.

%prep
# nothing to unpack

%build
# pure launcher + appliance script

%install
mkdir -p %{buildroot}/usr/local/bin
mkdir -p %{buildroot}/usr/share/nadia
mkdir -p %{buildroot}/usr/share/applications

install -m 0755 %{SOURCE0} %{buildroot}/usr/share/nadia/install-appliance.sh

cat > %{buildroot}/usr/local/bin/nadia-desktop <<'LAUNCHER'
#!/usr/bin/env bash
set -euo pipefail
VENV="\${HOME}/.local/share/nadia/.venv"
if [[ ! -x "\${VENV}/bin/nadia" ]]; then
  echo "Run: bash /usr/share/nadia/install-appliance.sh"
  exit 1
fi
exec "\${VENV}/bin/nadia" ui open --url "http://127.0.0.1:8080"
LAUNCHER
chmod 0755 %{buildroot}/usr/local/bin/nadia-desktop

cat > %{buildroot}/usr/share/applications/nadia.desktop <<'DESKTOP'
[Desktop Entry]
Name=N.A.D.I.A.
Comment=Local AI Assistant for 4-16 GB RAM systems
Exec=/usr/local/bin/nadia-desktop
Type=Application
Categories=Utility;
DESKTOP

%files
/usr/local/bin/nadia-desktop
/usr/share/nadia/install-appliance.sh
/usr/share/applications/nadia.desktop
EOF

if command -v rpmbuild >/dev/null 2>&1; then
  rpmbuild --define "_topdir ${TOPDIR}" -bb "${TOPDIR}/SPECS/nadia-ai.spec"
  cp "${TOPDIR}"/RPMS/noarch/*.rpm "${OUT_DIR}/"
  echo "Built RPM in ${OUT_DIR}/"
else
  echo "rpmbuild not installed; spec staged at ${TOPDIR}/SPECS/nadia-ai.spec"
fi
