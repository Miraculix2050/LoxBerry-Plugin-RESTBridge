#!/bin/bash
set -eu
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
old="$work/config/plugins/restbridge"
mkdir -p "$old" "$work/upload"
args=(test restbridge restbridge 0.9.3 "$work" "$work/upload")
bash preupgrade.sh "${args[@]}"
test ! -e "$work/upload/config"
printf '%s' '{"mqtt":{"base":"test"},"sources":{}}' > "$old/settings.json"
echo '{"local":{"home/test/value":"test"}}' > "$old/retained.json"
touch "$old/obsolete"
bash preupgrade.sh "${args[@]}"
mv "$old" "$work/original"
mkdir "$old"
cp -r "$work/upload/config/"* "$old/"
cmp "$work/original/settings.json" "$old/settings.json"
test "$(stat -c %a "$old/settings.json")" = 600
cmp "$work/original/retained.json" "$old/retained.json"
test ! -e "$old/obsolete"
# A staging failure must stop LoxBerry before it purges the old directory.
rc=0
bash preupgrade.sh "${args[@]}" 2>/dev/null || rc=$?
test "$rc" = 2
