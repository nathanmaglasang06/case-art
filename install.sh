#!/usr/bin/env bash
# Install Case Art for the current user: dependencies, launcher, app menu entry,
# icon, .caseart file association and man page. Run ./install.sh --help for options.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PREFIX="${PREFIX:-$HOME/.local}"
MODE=link            # link: run from this folder (git pull updates it); copy: standalone copy
ACTION=install
ASSUME_YES=0
SKIP_DEPS=0

usage() {
    cat <<EOF
Usage: ./install.sh [options]

Installs Case Art for the current user (no root needed, except to install
missing system packages, which it asks about first).

Options:
  --copy          copy the app to \$PREFIX/share/case-art instead of running it
                  from this folder (then you can delete or move the folder)
  --prefix DIR    install under DIR instead of ~/.local
  --skip-deps     don't check or install PyQt6 and Pillow
  -y, --yes       don't ask before installing packages
  --uninstall     remove everything this script installed
  -h, --help      show this help

What gets installed (under \$PREFIX, default ~/.local):
  bin/case-art, bin/caseart                       launchers
  share/applications/case-art.desktop             app menu entry
  share/icons/hicolor/scalable/apps/case-art.svg  icon
  share/mime/packages/case-art.xml                .caseart file type
  share/man/man1/case-art.1                       man page (man case-art)
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --copy) MODE=copy ;;
        --prefix) PREFIX="${2:?--prefix needs a folder}"; shift ;;
        --prefix=*) PREFIX="${1#*=}" ;;
        --skip-deps) SKIP_DEPS=1 ;;
        -y|--yes) ASSUME_YES=1 ;;
        --uninstall) ACTION=uninstall ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
    shift
done

BIN="$PREFIX/bin"
SHARE="$PREFIX/share"
APPDIR="$SHARE/case-art"
DESKTOP="$SHARE/applications/case-art.desktop"
ICON="$SHARE/icons/hicolor/scalable/apps/case-art.svg"
MIME="$SHARE/mime/packages/case-art.xml"
MAN="$SHARE/man/man1/case-art.1"

if [[ -t 1 ]]; then B=$'\e[1m'; G=$'\e[32m'; Y=$'\e[33m'; R=$'\e[31m'; N=$'\e[0m'; else B= G= Y= R= N=; fi
step() { echo "${B}==>${N} $*"; }
ok()   { echo "    ${G}✓${N} $*"; }
warn() { echo "    ${Y}!${N} $*"; }
die()  { echo "${R}error:${N} $*" >&2; exit 1; }

ask() {   # ask "question" -> 0 for yes
    [[ $ASSUME_YES == 1 ]] && return 0
    [[ -t 0 ]] || return 1
    read -r -p "    $1 [Y/n] " reply
    [[ -z "$reply" || "$reply" =~ ^[Yy] ]]
}

refresh_caches() {
    command -v update-desktop-database >/dev/null && update-desktop-database -q "$SHARE/applications" 2>/dev/null || true
    command -v update-mime-database >/dev/null && update-mime-database "$SHARE/mime" >/dev/null 2>&1 || true
    command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t -f "$SHARE/icons/hicolor" 2>/dev/null || true
    command -v mandb >/dev/null && mandb -q --user-db >/dev/null 2>&1 || true
}

# ---------------------------------------------------------------- uninstall

if [[ $ACTION == uninstall ]]; then
    step "Removing Case Art from $PREFIX"
    for f in "$BIN/case-art" "$BIN/caseart" "$DESKTOP" "$ICON" "$MIME" "$MAN"; do
        if [[ -e "$f" || -L "$f" ]]; then rm -f "$f"; ok "removed $f"; fi
    done
    if [[ -d "$APPDIR" ]]; then rm -rf "$APPDIR"; ok "removed $APPDIR"; fi
    refresh_caches
    echo
    echo "Done. Your projects and settings in ~/.config/case-art were left alone."
    exit 0
fi

# ---------------------------------------------------------------- dependencies

PY="$(command -v python3 || true)"
[[ -n "$PY" ]] || die "python3 isn't installed. Install Python 3.10 or newer first."
"$PY" -c 'import sys; sys.exit(sys.version_info < (3, 10))' \
    || die "Case Art needs Python 3.10 or newer; found $("$PY" --version 2>&1)."

missing() {
    "$PY" - <<'EOF'
import importlib.util
need = {"PyQt6": "PyQt6", "PIL": "Pillow"}
print(" ".join(pkg for mod, pkg in need.items() if importlib.util.find_spec(mod) is None))
EOF
}

if [[ $SKIP_DEPS == 0 ]]; then
    step "Checking dependencies"
    ok "$("$PY" --version)"
    MISSING="$(missing)"
    if [[ -n "$MISSING" ]]; then
        warn "missing: $MISSING"
        CMD=""
        if command -v apt-get >/dev/null; then
            CMD="sudo apt-get install -y python3-pyqt6 python3-pil"
        elif command -v dnf >/dev/null; then
            CMD="sudo dnf install -y python3-pyqt6 python3-pillow"
        elif command -v pacman >/dev/null; then
            CMD="sudo pacman -S --needed --noconfirm python-pyqt6 python-pillow"
        elif command -v zypper >/dev/null; then
            CMD="sudo zypper install -y python3-PyQt6 python3-Pillow"
        fi
        if [[ -n "$CMD" ]] && ask "Install them with: $CMD ?"; then
            $CMD
        elif ask "Install them with pip for your user only (pip install --user $MISSING)?"; then
            "$PY" -m pip install --user $MISSING \
                || "$PY" -m pip install --user --break-system-packages $MISSING
        fi
        MISSING="$(missing)"
        [[ -z "$MISSING" ]] || die "still missing: $MISSING. Install them and run this again."
    fi
    ok "PyQt6 $("$PY" -c 'from PyQt6.QtCore import PYQT_VERSION_STR as v; print(v)')"
    ok "Pillow $("$PY" -c 'import PIL; print(PIL.__version__)')"
fi

# ---------------------------------------------------------------- files

step "Installing to $PREFIX"
mkdir -p "$BIN" "$(dirname "$DESKTOP")" "$(dirname "$ICON")" "$(dirname "$MIME")" "$(dirname "$MAN")"

if [[ $MODE == copy ]]; then
    rm -rf "$APPDIR"
    mkdir -p "$APPDIR"
    cp -r "$REPO/case-art" "$REPO/caseart" "$REPO/assets" "$APPDIR/"
    find "$APPDIR" -name __pycache__ -prune -exec rm -rf {} +
    TARGET="$APPDIR/case-art"
    ok "copied the app to $APPDIR"
else
    [[ -d "$APPDIR" ]] && rm -rf "$APPDIR"      # left over from an earlier --copy install
    TARGET="$REPO/case-art"
    ok "running from $REPO (a git pull updates it)"
fi
chmod +x "$TARGET"
ln -sfn "$TARGET" "$BIN/case-art"
ln -sfn "$TARGET" "$BIN/caseart"
ok "launchers: $BIN/case-art, $BIN/caseart"

sed "s|@BIN@|$BIN/case-art|g" "$REPO/packaging/case-art.desktop" > "$DESKTOP"
ok "app menu entry"
install -m 644 "$REPO/assets/case-art.svg" "$ICON"
ok "icon"
install -m 644 "$REPO/packaging/case-art-mime.xml" "$MIME"
ok ".caseart files open in Case Art"
install -m 644 "$REPO/docs/case-art.1" "$MAN"
ok "man page"

refresh_caches
command -v xdg-mime >/dev/null && xdg-mime default case-art.desktop application/x-caseart 2>/dev/null || true

# ---------------------------------------------------------------- check

step "Checking the install"
"$BIN/case-art" --version >/dev/null && ok "$("$BIN/case-art" --version) runs"
case ":$PATH:" in
    *":$BIN:"*) ;;
    *) warn "$BIN isn't on your PATH. Add this to your shell profile:"
       echo "        export PATH=\"$BIN:\$PATH\"" ;;
esac

echo
echo "${G}Case Art is installed.${N} Start it from your app menu, or run: case-art"
echo "Manual: man case-art   ·   Remove: ./install.sh --uninstall"
