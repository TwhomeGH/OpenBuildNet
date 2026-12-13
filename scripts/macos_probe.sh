#!/bin/bash
# 僅供已知的兩個本專案探針使用。每次由提交端建立全新工作目錄。
set -euo pipefail
case "$1" in APlain|BuildServiceProbe) ;; *) exit 2 ;; esac
export DEVELOPER_DIR=/Applications/Xcode-26.6.0-Release.Candidate.app/Contents/Developer
export TOOLCHAINS=com.apple.dt.toolchain.XcodeDefault
started=$SECONDS
task=$(basename "$PWD")
cat > input.zip
unzip -q input.zip
xcodebuild -version
sdk="$DEVELOPER_DIR/Platforms/iPhoneOS.platform/Developer/SDKs/iPhoneOS.sdk"
xcrun --sdk "$sdk" --show-sdk-version
cd "$1.swiftpm"
xcrun --find swiftc
app=../DerivedData/Build/Products/Debug-iphoneos/$1.app
mkdir -p "$app"
if [[ "$1" == APlain ]]; then
    SDKROOT="$sdk" xcrun --sdk "$sdk" swiftc -sdk "$sdk" -target arm64-apple-ios18.0 -parse-as-library \
        -Xlinker -no_adhoc_codesign ProbeApp.swift ContentView.swift -o "$app/APlain"
else
    export SDKROOT="$DEVELOPER_DIR/Platforms/MacOSX.platform/Developer/SDKs/MacOSX.sdk"
    opts=(--sdk "$sdk" --triple arm64-apple-ios18.0 --jobs 2)
    if [[ -n "${OBN_SCRATCH:-}" ]]; then
        opts+=(--scratch-path "$OBN_SCRATCH")
    fi
    xcrun swift build "${opts[@]}" --disable-automatic-resolution --product "$1" -Xlinker -no_adhoc_codesign
    bin=$(xcrun swift build "${opts[@]}" --show-bin-path)
    cp "$bin/$1" "$app/$1"
    for resource in "$bin"/*.bundle; do
        ditto "$resource" "$app/$(basename "$resource")"
    done
fi
cat > "$app/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>$1</string>
<key>CFBundleIdentifier</key><string>org.openbuildnet.$1</string>
<key>CFBundleName</key><string>$1</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleVersion</key><string>1</string>
<key>CFBundleShortVersionString</key><string>1.0</string>
<key>CFBundleSupportedPlatforms</key><array><string>iPhoneOS</string></array>
<key>UIDeviceFamily</key><array><integer>2</integer></array>
<key>MinimumOSVersion</key><string>18.0</string>
<key>LSRequiresIPhoneOS</key><true/>
<key>UILaunchScreen</key><dict/>
</dict></plist>
PLIST
if [[ -f Sources/IPadBuildServiceProbe/LANSubmission.swift ]]; then
    stamp=$(date -u '+%Y-%m-%dT%H:%M:%SZ')
    /usr/libexec/PlistBuddy -c 'Set :CFBundleShortVersionString 5.1.3' "$app/Info.plist"
    /usr/libexec/PlistBuddy -c 'Set :CFBundleVersion 513' "$app/Info.plist"
    /usr/libexec/PlistBuddy -c "Add :OBNPackagedAt string $stamp" "$app/Info.plist"
    /usr/libexec/PlistBuddy -c "Add :OBNBuildSeconds integer $((SECONDS-started))" "$app/Info.plist"
    /usr/libexec/PlistBuddy -c "Add :OBNBuildTask string $task" "$app/Info.plist"
    /usr/libexec/PlistBuddy -c "Add :OBNXcode string $(xcodebuild -version | head -1)" "$app/Info.plist"
    /usr/libexec/PlistBuddy -c "Add :OBNSDK string $(xcrun --sdk "$sdk" --show-sdk-version)" "$app/Info.plist"
    /usr/libexec/PlistBuddy -c 'Add :NSLocalNetworkUsageDescription string 將所選建構目標提交至區域網路內的 OpenBuildNet Dashboard 預覽。' "$app/Info.plist"
    /usr/libexec/PlistBuddy -c 'Add :NSAppTransportSecurity:NSAllowsLocalNetworking bool true' "$app/Info.plist"
fi
cd ..
apps=(DerivedData/Build/Products/Debug-iphoneos/*.app)
[[ ${#apps[@]} == 1 && -d "${apps[0]}" ]]
mkdir Payload
ditto "${apps[0]}" "Payload/$1.app"
binary=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleExecutable' "Payload/$1.app/Info.plist")
xcrun lipo "Payload/$1.app/$binary" -verify_arch arm64
xcrun vtool -show-build "Payload/$1.app/$binary" | tee platform.txt
grep -Eq 'platform +IOS$' platform.txt
if codesign -dv "Payload/$1.app" 2>/dev/null; then exit 3; fi
ditto -c -k --keepParent Payload unsigned.ipa
echo "IPA_SHA256=$(shasum -a 256 unsigned.ipa | cut -d ' ' -f 1)"
