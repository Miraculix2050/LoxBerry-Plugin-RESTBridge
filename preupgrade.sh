#!/bin/bash
# LoxBerry purges the old plugin directory after this hook. Stage settings
# in the installer's private upload tree for the normal config copy step.
set -eu
trap 'exit 2' ERR
umask 077
[[ "$3" =~ ^restbridge[0-9]*$ ]] || exit 2
source_dir="$5/config/plugins/$3"
[[ -d "$source_dir" && -r "$source_dir" && -x "$source_dir" ]] || exit 2
[[ -e "$source_dir/settings.json" ]] || exit 0
[[ -f "$source_dir/settings.json" && ! -L "$source_dir/settings.json" ]] || exit 2
exec 9>"$source_dir/.settings.lock"
flock -x 9
mkdir -m 700 -- "$6/config"
install -m 600 -- "$source_dir/settings.json" "$6/config/settings.json"
cmp -- "$source_dir/settings.json" "$6/config/settings.json"
if [[ -f "$source_dir/retained.json" && ! -L "$source_dir/retained.json" ]]; then
    install -m 600 -- "$source_dir/retained.json" "$6/config/retained.json"
    cmp -- "$source_dir/retained.json" "$6/config/retained.json"
fi
