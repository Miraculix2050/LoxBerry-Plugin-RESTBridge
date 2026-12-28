# Developing REST Bridge

Use Python 3 with paho-mqtt installed and Node.js for the JSONPath suggestion tests. The plugin bundles python-jsonpath 2.4.1 as an unmodified wheel with its MIT license.

```sh
PYTHONPATH=bin python -m unittest discover -s tests
node --test tests/test_paths.cjs
python build.py
```

On PowerShell, set `$env:PYTHONPATH="bin"` before running the Python tests. The installer ZIP is written to `dist/`. Keep the version in `plugin.cfg` and the archive name in `build.py` in sync. Add new runtime files to the build allowlist.

## Adding a device template

Copy an entry in `bin/templates.json`. Set `name`, `url`, `user`, `subtopic`, `interval` (seconds), `mapping` (one rule per line) and `hint_key`. Use a placeholder hostname and omit credentials. Add the hint under the same key in both `templates/lang/language_*.ini` files.

Test the mapping against reordered data and missing fields. Keep MQTT topic names and JSONPath expressions independent of the UI language. Check both rendered fragments by setting `RESTBRIDGE_LANG` to `de` and `en` before running `python bin/bridge.py fragment`.
