from pathlib import Path
import zipfile

root = Path(__file__).resolve().parent
target = root / "dist" / "LoxBerry-Plugin-RESTBridge-0.9.0.zip"
target.parent.mkdir(exist_ok=True)
files = ["bin/vendor/python_jsonpath-2.4.1-py3-none-any.whl", "plugin.cfg", "postroot.sh", "uninstall/uninstall.sh", "icons/icon.svg",
         "dpkg/apt", "bin/bridge.py", "bin/ui.html", "bin/templates.json", "config/README.txt",
         "templates/lang/language_de.ini", "templates/lang/language_en.ini",
         "webfrontend/htmlauth/index.cgi", "webfrontend/htmlauth/htaccess"]
with zipfile.ZipFile(target, "w") as archive:
    for name in files:
        entry = zipfile.ZipInfo(name)
        entry.create_system = 3
        entry.external_attr = (0o100755 if name.endswith((".sh", ".cgi")) else 0o100644) << 16
        archive.writestr(entry, (root / name).read_bytes() if name.endswith(".whl")
                         else (root / name).read_text(encoding="utf8").encode(),
                         compress_type=zipfile.ZIP_DEFLATED)
with zipfile.ZipFile(target) as archive:
    assert archive.testzip() is None
    assert set(archive.namelist()) == set(files)
print(target)
