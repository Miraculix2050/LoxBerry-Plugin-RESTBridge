import configparser
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest
from unittest.mock import patch

import bridge

ROOT = Path(__file__).resolve().parents[1]


class Localization(unittest.TestCase):
    def test_languages(self):
        signatures = []
        mappings = []
        for lang in ("de", "en"):
            parser = configparser.ConfigParser(interpolation=None, delimiters=("=",))
            parser.optionxform = str
            parser.read(ROOT / "templates" / "lang" / f"language_{lang}.ini", encoding="utf8")
            labels = parser["RESTBRIDGE"]
            signatures.append({k: sorted(re.findall(r"{\w+}", v)) for k, v in labels.items()})
            with patch.dict(os.environ, RESTBRIDGE_LANG=lang):
                html = subprocess.check_output([sys.executable, "bin/bridge.py", "fragment"],
                                               cwd=ROOT, encoding="utf8")
                self.assertIn(f'lang="{lang}"', html)
                self.assertNotRegex(html, r"__[A-Z_]+__|{{[A-Z_]+}}")
                model = json.loads(html.split("const model=")[1].split(";\n")[0])
                self.assertEqual(model["templates"][0]["hint"], labels["FEMS_HINT"])
                mappings.append(model["templates"][0]["mapping"])
                with self.assertRaises(ValueError) as err:
                    bridge.rules("invalid")
                self.assertEqual(str(err.exception), labels["BAD_RULE"])
        self.assertEqual(*signatures)
        self.assertEqual(*mappings)

    def test_guide_examples(self):
        for lang in ("de", "en"):
            guide = (ROOT / "docs" / lang / "README.md").read_text(encoding="utf8")
            data = json.loads(guide.split("```json")[1].split("```")[0])
            weather, pv = re.findall(r"```text\n([^`]+)```", guide)
            data["sensors"].reverse()
            self.assertEqual(list(bridge.values(data, weather).values()), [7.5, 21])
            self.assertEqual(bridge.values([{"address": "charger0/ActualPower", "value": 500}], pv),
                             {"pv1/leistung_w": 500})
