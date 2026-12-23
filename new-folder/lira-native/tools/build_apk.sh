#!/usr/bin/env bash
# Builds a signed Lira from the previous APK (7.8.0 from 7.7.0). Nothing is fetched here.
# usage: KS=release.keystore KS_PASS_FILE=pass.txt build_apk.sh BASE.apk page.html VERSION_CODE VERSION_NAME OUT.apk
set -euo pipefail
BASE=$(realpath "$1"); PAGE=$(realpath "$2"); CODE=$3; NAME=$4; OUT=$(realpath -m "$5")
T=${T:-/tmp/claude-0/tools}; BT=${BT:-$T/bt/android-14}; AJ=${AJ:-$T/plat/android-34/android.jar}; R8=${R8:-$T/r8-8.7.18.jar}
HERE=$(cd "$(dirname "$0")/.." && pwd); W=$(mktemp -d); N=com/local/simple/notes
java -jar "$T/apktool.jar" d -q -o "$W/dec" "$BASE"
M="$W/dec/smali/$N/MainActivity.smali"
grep -q LiraShell "$M" || python3 -I "$HERE/tools/smali_78.py" "$M"
python3 -I "$HERE/tools/smali_str.py" "$M" "$PAGE" inject
# classes that live here as Java are compiled from Java; only the four old ones stay as smali
find "$W/dec/smali/$N" -name '*.smali' ! -name MainActivity.smali ! -name PhotoChrome.smali ! -name HabitReceiver.smali ! -name HabitWebClient.smali -delete
java -jar "$T/apktool.jar" b -q -o "$W/smali.apk" "$W/dec" && unzip -qo "$W/smali.apk" classes.dex -d "$W/d1"
mkdir "$W/cls"
javac -source 8 -target 8 -nowarn -encoding UTF-8 -bootclasspath "$AJ" -d "$W/cls" $(find "$HERE/src/main/java" -name '*.java')
(cd "$W/cls" && jar cf ../native.jar com)
mkdir "$W/dex" && java -cp "$R8" com.android.tools.r8.D8 --release --min-api 23 --lib "$AJ" --output "$W/dex" "$W/d1/classes.dex" "$W/native.jar"
unzip -qo -p "$BASE" AndroidManifest.xml > "$W/m_in.xml"
python3 -I "$HERE/tools/set_version.py" "$W/m_in.xml" "$W/AndroidManifest.xml" "$CODE" "$NAME"
python3 -I - "$BASE" "$W" <<'PY'
import sys, zipfile
src = zipfile.ZipFile(sys.argv[1]); w = sys.argv[2]; out = zipfile.ZipFile(w + '/unaligned.apk', 'w')
repl = {'classes.dex': open(w + '/dex/classes.dex', 'rb').read(), 'AndroidManifest.xml': open(w + '/AndroidManifest.xml', 'rb').read()}
for i in src.infolist():
    if i.filename.startswith('META-INF/'): continue
    zi = zipfile.ZipInfo(i.filename, date_time=i.date_time); zi.compress_type = i.compress_type; zi.external_attr = i.external_attr
    out.writestr(zi, repl.get(i.filename, src.read(i.filename)))
out.close()
PY
"$BT/zipalign" -p -f 4 "$W/unaligned.apk" "$W/aligned.apk"
"$BT/apksigner" sign --ks "$KS" --ks-type PKCS12 --ks-key-alias notes --ks-pass "file:$KS_PASS_FILE" --min-sdk-version 23 --out "$OUT" "$W/aligned.apk"
rm -f "$OUT.idsig"; "$BT/zipalign" -c -p 4 "$OUT" && "$BT/apksigner" verify --print-certs "$OUT" | grep -i sha-256
rm -rf "$W"
