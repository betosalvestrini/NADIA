#!/usr/bin/env bash
# Reproducible Fedora/RHEL/openSUSE .rpm packager for N.A.D.I.A. Server (--serve-only host)
set -euo pipefail

VERSION="${1:-2.0.0}"
RELEASE="${2:-1}"
OUT_DIR="dist/installers"
TOPDIR="$(pwd)/dist/rpmbuild-server"

rm -rf "${TOPDIR}"
mkdir -p "${TOPDIR}"/{BUILD,RPMS,SOURCES,SPECS,SRPMS} "${OUT_DIR}"
cp installers/linux/install-appliance.sh "${TOPDIR}/SOURCES/install-appliance.sh"

cat > "${TOPDIR}/SPECS/nadia-server.spec" <<EOF
Name:           nadia-server
Version:        ${VERSION}
Release:        ${RELEASE}
Summary:        N.A.D.I.A. headless --serve-only local AI server
License:        Apache-2.0
BuildArch:      noarch
Requires:       python3 >= 3.10
Source0:        install-appliance.sh

%description
Serves OpenAI-compatible local LLM APIs to NadiaClient desktop/mobile apps.

%install
mkdir -p %{buildroot}/usr/local/bin %{buildroot}/usr/share/nadia-server
install -m 0755 %{SOURCE0} %{buildroot}/usr/share/nadia-server/install-appliance.sh
cat > %{buildroot}/usr/local/bin/nadia-server-start <<'LAUNCHER'
#!/usr/bin/env bash
set -euo pipefail
VENV="\${HOME}/.local/share/nadia/.venv"
MODEL="\${1:-gemma-4-e2b}"
if [[ ! -x "\${VENV}/bin/nadia" ]]; then
  exec bash /usr/share/nadia-server/install-appliance.sh --model "\${MODEL}"
fi
exec "\${VENV}/bin/nadia" serve "\${MODEL}" --serve-only --host 0.0.0.0 --port 8080
LAUNCHER
chmod 0755 %{buildroot}/usr/local/bin/nadia-server-start

%files
/usr/local/bin/nadia-server-start
/usr/share/nadia-server/install-appliance.sh
EOF

if command -v rpmbuild >/dev/null 2>&1; then
  rpmbuild --define "_topdir ${TOPDIR}" -bb "${TOPDIR}/SPECS/nadia-server.spec"
  cp "${TOPDIR}"/RPMS/noarch/*.rpm "${OUT_DIR}/"
  echo "Built Server RPM in ${OUT_DIR}/"
fi
