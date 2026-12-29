#!/bin/bash
# Build Deskflow 1.27.0 from Flathub's recipe plus our three patches, and with
# --install put it over the Flathub version (same app ID, so settings are kept).
# Undo: flatpak install --user --reinstall flathub org.deskflow.deskflow
# Needs: flatpak install --user flathub org.flatpak.Builder org.kde.Sdk//6.11
set -euo pipefail
cd "$(dirname "$0")"
WORK=${WORK:-$HOME/.cache/deskflow-build}
mkdir -p "$WORK"
# Limit parallel compiler jobs: with 32 threads the build ran a 16 GB laptop out of memory.
flatpak run org.flatpak.Builder --user --force-clean --jobs="${JOBS:-4}" --default-branch=stable --disable-rofiles-fuse \
    --state-dir="$WORK/state" --repo="$WORK/repo" "$WORK/build" org.deskflow.deskflow.yml
echo "Built in $WORK/repo"
if [ "${1:-}" = "--install" ]; then
    # The build is your own and unsigned, so it is installed from a local source without a signature check.
    flatpak remote-add --user --if-not-exists --no-gpg-verify deskbond-local "file://$WORK/repo"
    flatpak install --user --reinstall --noninteractive -y deskbond-local org.deskflow.deskflow
fi
