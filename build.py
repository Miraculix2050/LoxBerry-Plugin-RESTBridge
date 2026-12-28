from configparser import ConfigParser
import os
import re
from pathlib import Path
import zipfile

root = Path(__file__).resolve().parent
cfg = ConfigParser(interpolation=None)
cfg.read(root / "plugin.cfg", encoding="utf8")
version = cfg["PLUGIN"]["VERSION"]
if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
    raise ValueError("Expected a stable version number")
if os.environ.get("GITHUB_REF_TYPE") == "tag" and os.environ.get("GITHUB_REF_NAME") != f"v{version}":
    raise ValueError("Tag does not match plugin.cfg")
repo = "https://github.com/Miraculix2050/LoxBerry-Plugin-RESTBridge"
assert cfg["AUTOUPDATE"].getboolean("AUTOMATIC_UPDATES")
assert cfg["AUTOUPDATE"]["RELEASECFG"] == repo + "/releases/latest/download/release.cfg"
target = root / "dist" / f"LoxBerry-Plugin-RESTBridge-{version}.zip"
target.parent.mkdir(exist_ok=True)
files = ["bin/vendor/python_jsonpath-2.4.1-py3-none-any.whl", "plugin.cfg", "postroot.sh", "preupgrade.sh", "uninstall/uninstall.sh", "icons/icon.svg",
         "dpkg/apt", "bin/bridge.py", "bin/ui.html", "bin/templates.json",
         "templates/lang/language_de.ini", "templates/lang/language_en.ini",
         "webfrontend/htmlauth/index.cgi", "webfrontend/htmlauth/htaccess"]
with zipfile.ZipFile(target, "w") as archive:
    for name in files:
        path = root / name
        if path.resolve() != path or not path.is_file():
            raise ValueError(f"Expected a regular project file: {name}")
        entry = zipfile.ZipInfo(name)
        entry.create_system = 3
        entry.external_attr = (0o100755 if name.endswith((".sh", ".cgi")) else 0o100644) << 16
        archive.writestr(entry, (root / name).read_bytes() if name.endswith(".whl")
                         else (root / name).read_text(encoding="utf8").encode(),
                         compress_type=zipfile.ZIP_DEFLATED)
with zipfile.ZipFile(target) as archive:
    assert archive.testzip() is None
    assert archive.namelist() == files and len(set(files)) == len(files)
# The feed and its archive are published together as GitHub release assets.
feed = target.with_name("release.cfg")
feed.write_bytes(("[AUTOUPDATE]\n"
                  f"VERSION={version}\n"
                  f"ARCHIVEURL={repo}/releases/download/v{version}/{target.name}\n"
                  f"INFOURL={repo}/releases/tag/v{version}\n").encode())
print(target)
print(feed)
