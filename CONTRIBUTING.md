# Developing REST Bridge

Use Python 3 with paho-mqtt installed and Node.js for the JSONPath suggestion tests. The plugin bundles python-jsonpath 2.4.1 as an unmodified wheel with its MIT license.

```sh
PYTHONPATH=bin python -m unittest discover -s tests
node --test tests/test_paths.cjs
python build.py
```

On PowerShell, set `$env:PYTHONPATH="bin"` before running the Python tests. The installer ZIP is written to `dist/`. Set the stable version in `plugin.cfg` before building. Add new runtime files to the build allowlist.

## Adding a device template

Copy an entry in `bin/templates.json`. Set `name`, `url`, `user`, `subtopic`, `interval` (seconds), `mapping` (one rule per line) and `hint_key`. Use a placeholder hostname and omit credentials. Add the hint under the same key in both `templates/lang/language_*.ini` files.

Test the mapping against reordered data and missing fields. Keep MQTT topic names and JSONPath expressions independent of the UI language. Check both rendered fragments by setting `RESTBRIDGE_LANG` to `de` and `en` before running `python bin/bridge.py fragment`.

## Testing upgrades

LoxBerry removes the plugin configuration directory during upgrades. Keep `preupgrade.sh` in the installer. It stages the saved settings for the installer to copy back with mode 0600. Run `bash tests/test_upgrade.sh` on Linux. Before a live test, make a private backup outside the plugin directories and verify the restored file after the installer finishes.

## Publishing a stable update

Push a tag matching `plugin.cfg` (for example `v0.9.3`) on a tested master commit. The release workflow runs the tests, builds the allowlisted package and publishes the ZIP and `release.cfg` together. LoxBerry reads the feed via the latest stable release and downloads the version-specific ZIP. Verify the public feed and compare the downloaded archive with the local build before announcing the update.

The Appstore entry is maintained separately in the LoxBerry wiki. Use the version-specific archive URL from the feed for installation and [GitHub Issues](https://github.com/Miraculix2050/LoxBerry-Plugin-RESTBridge/issues) as the forum link.
