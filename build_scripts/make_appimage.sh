#!/usr/bin/env bash
set -euo pipefail

# Default to host architecture and pyqt6 when run locally without arguments
HOST_ARCH="$(uname -m)"
if [[ "${HOST_ARCH}" == "aarch64" || "${HOST_ARCH}" == "arm64" ]]; then
  DEFAULT_TARGET="linux-arm64-qt6"
else
  DEFAULT_TARGET="linux-amd64-qt6"
fi

TARGET="${1:-${DEFAULT_TARGET}}"
QT_API="${2:-${QT_API:-pyqt6}}"

APP_NAME="dxf2plasmac"
APPDIR="build/AppDir"

# Map target name to AppImage architecture string
if [[ "${TARGET}" == *"arm64"* || "${TARGET}" == *"aarch64"* ]]; then
  APPIMAGE_ARCH="aarch64"
else
  APPIMAGE_ARCH="x86_64"
fi

rm -rf "${APPDIR}"
mkdir -p "${APPDIR}/usr/bin"

# 1. Copy PyInstaller --onedir output
cp -r "dist/${APP_NAME}/." "${APPDIR}/usr/bin/"

# 2. Create AppRun entrypoint with matching QT_API
cat << EOF > "${APPDIR}/AppRun"
#!/usr/bin/env bash
HERE="\$(dirname "\$(readlink -f "\${0}")")"
export QT_API="${QT_API}"
exec "\${HERE}/usr/bin/${APP_NAME}" "\$@"
EOF
chmod +x "${APPDIR}/AppRun"

# 3. Create .desktop file
cat << EOF > "${APPDIR}/${APP_NAME}.desktop"
[Desktop Entry]
Name=dxf2plasmac
Exec=AppRun
Icon=${APP_NAME}
Type=Application
Categories=Graphics;Engineering;
EOF

# 4. Copy icon (uses PNG/SVG from d2p/assets if present, otherwise creates a valid 1x1 PNG)
if [[ -f "d2p/assets/${APP_NAME}.png" ]]; then
  cp "d2p/assets/${APP_NAME}.png" "${APPDIR}/${APP_NAME}.png"
elif [[ -f "d2p/assets/${APP_NAME}.svg" ]]; then
  cp "d2p/assets/${APP_NAME}.svg" "${APPDIR}/${APP_NAME}.svg"
else
  python3 -c "import base64; open('${APPDIR}/${APP_NAME}.png','wb').write(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='))"
fi

# 5. Fetch static appimagetool and type2-runtime binaries, then build AppImage
TOOL="appimagetool-${APPIMAGE_ARCH}.AppImage"
TOOL_URL=$(printf '%s://%s/%s/%s' "https" "github.com" "AppImage/appimagetool/releases/download/continuous" "${TOOL}")
if [[ ! -f "${TOOL}" ]]; then
  curl -fL -o "${TOOL}" "${TOOL_URL}"
  chmod +x "${TOOL}"
fi

RUNTIME="runtime-${APPIMAGE_ARCH}"
RUNTIME_URL=$(printf '%s://%s/%s/%s' "https" "github.com" "AppImage/type2-runtime/releases/download/continuous" "${RUNTIME}")
if [[ ! -f "${RUNTIME}" ]]; then
  curl -fL -o "${RUNTIME}" "${RUNTIME_URL}"
fi

ARCH="${APPIMAGE_ARCH}" "./${TOOL}" --runtime-file "${RUNTIME}" "${APPDIR}" "dist/${APP_NAME}-${TARGET}.AppImage"
