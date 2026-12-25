#!/usr/bin/env bash
# puts the flywheel code into a clean FtcRobotController project. usage: make_ftc_project.sh <new folder> [git ref]
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
out=${1:?give a folder that does not exist}
ref=${2:-master}
[ ! -e "$out" ] || { echo "$out exists" >&2; exit 1; }

git clone -q --depth 1 --branch "$ref" https://github.com/FIRST-Tech-Challenge/FtcRobotController.git "$out"
sdk=$(git -C "$out" rev-parse HEAD)
version=$(sed -n "s/.*ftc:RobotCore:\([0-9.]*\).*/\1/p" "$out/build.dependencies.gradle")
mosso=$(sed -n 's/.*VERSION = "\(.*\)";/\1/p' "$root/core/src/main/java/mosso/flywheel/TunerApi.java")
main=$out/TeamCode/src/main
mkdir -p "$main/resources"
cp -R "$root/core/src/main/java/." "$root/ftc/src/main/java/." "$main/java/"
cp -R "$root/core/src/main/resources/." "$main/resources/"
cp "$root"/examples/*.java "$main/java/org/firstinspires/ftc/teamcode/"
cat > "$out/MOSSO.md" <<END
A script makes this project. Do not edit it here. Make your own copy.

- FtcRobotController $version, commit $sdk
- mosso $mosso, commit $(git -C "$root" rev-parse HEAD)
- Flywheel code is in \`TeamCode/src/main/java/mosso\` and \`TeamCode/src/main/resources/mosso\`
- Tuner: OpMode "mosso tuner", then http://192.168.43.1:8080/flywheel
END
cat - "$out/README.md" > "$out/README.new" <<END
# mosso robot project

This is FtcRobotController $version with mosso $mosso, a flywheel tuner.

1. Open this project in Android Studio and install TeamCode on the robot.
2. Add the flywheel motor to the robot configuration.
3. Start the OpMode **mosso tuner** and open http://192.168.43.1:8080/flywheel.

On the computer, run \`pip install mosso==$mosso\`. The versions are in [MOSSO.md](MOSSO.md).

The text below is from FIRST.

END
mv "$out/README.new" "$out/README.md"
echo "FtcRobotController $version in $out"
