#!/usr/bin/env bash
# Build UniTrack-debug.apk without Gradle: aapt2 + javac + d8 + apksigner.
# Needs JDK 17 and Android SDK platform 34 + build-tools 34.
# Env: JAVA_HOME, ANDROID_HOME (defaults to ../mobile-tools if present).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
export JAVA_HOME="${JAVA_HOME:-$ROOT/mobile-tools/jdk-17.0.21.1+2}"
export ANDROID_HOME="${ANDROID_HOME:-$ROOT/mobile-tools/android-sdk}"
export PATH="$JAVA_HOME/bin:$PATH"
BT="$ANDROID_HOME/build-tools/34.0.0"
ANDROID_JAR="$ANDROID_HOME/platforms/android-34/android.jar"
OUT="$HERE/build"
rm -rf "$OUT"; mkdir -p "$OUT/gen" "$OUT/classes" "$OUT/dex"

"$BT/aapt2" compile --dir "$HERE/app/src/main/res" -o "$OUT/res.zip"
"$BT/aapt2" link -o "$OUT/unsigned.apk" -I "$ANDROID_JAR" \
  --manifest "$HERE/app/src/main/AndroidManifest.xml" \
  --java "$OUT/gen" --min-sdk-version 26 --target-sdk-version 34 --version-code 1 --version-name 1.0 \
  "$OUT/res.zip"
find "$HERE/app/src/main/java" "$OUT/gen" -name '*.java' > "$OUT/sources.txt"
"$JAVA_HOME/bin/javac" -encoding UTF-8 -source 17 -target 17 -classpath "$ANDROID_JAR" \
  -d "$OUT/classes" @"$OUT/sources.txt"
"$BT/d8" --lib "$ANDROID_JAR" --min-api 26 --output "$OUT/dex" \
  $(find "$OUT/classes" -name '*.class')
cd "$OUT/dex" && zip -q ../unsigned.apk classes.dex && cd "$HERE"
"$BT/zipalign" -f 4 "$OUT/unsigned.apk" "$OUT/aligned.apk"
if [ ! -f "$HERE/debug.keystore" ]; then
  "$JAVA_HOME/bin/keytool" -genkeypair -keystore "$HERE/debug.keystore" \
    -storepass android -keypass android -alias unitrack-debug \
    -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=UniTrack Debug, O=Hamza, C=PK" >/dev/null 2>&1
fi
"$BT/apksigner" sign --ks "$HERE/debug.keystore" --ks-pass pass:android \
  --key-pass pass:android --out "$ROOT/UniTrack-debug.apk" "$OUT/aligned.apk"
"$BT/apksigner" verify "$ROOT/UniTrack-debug.apk"
ls -lh "$ROOT/UniTrack-debug.apk"
