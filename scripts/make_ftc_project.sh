#!/usr/bin/env bash
# Puts the flywheel code into a clean FtcRobotController project. Usage: make_ftc_project.sh <new folder> [git ref]
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
out=${1:?give a folder that does not exist}
ref=${2:-master}
[ ! -e "$out" ] || { echo "$out exists" >&2; exit 1; }

git clone -q --depth 1 --branch "$ref" https://github.com/FIRST-Tech-Challenge/FtcRobotController.git "$out"
sdk=$(git -C "$out" rev-parse HEAD)
version=$(sed -n "s/.*ftc:RobotCore:\([0-9.]*\).*/\1/p" "$out/build.dependencies.gradle")
main=$out/TeamCode/src/main
mkdir -p "$main/resources"
cp -R "$root/core/src/main/java/." "$root/ftc/src/main/java/." "$main/java/"
cp -R "$root/core/src/main/resources/." "$main/resources/"
cp "$root"/examples/*.java "$main/java/org/firstinspires/ftc/teamcode/"
cp "$root/THIRD_PARTY.md" "$main/resources/mosso/flywheel/"
cat > "$out/FLYWHEEL.md" <<END
A script makes this project. Do not edit it here. Make your own copy.

- FtcRobotController $version, commit $sdk
- Flywheel code, commit $(git -C "$root" rev-parse HEAD)
- Flywheel code is in \`TeamCode/src/main/java/mosso\` and \`TeamCode/src/main/resources/mosso\`
- Tuner: OpMode "Flywheel Tuner", then http://192.168.43.1:8080/flywheel
END
echo "FtcRobotController $version in $out"
