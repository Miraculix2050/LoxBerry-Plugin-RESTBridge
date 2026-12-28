import unittest
from pathlib import Path
from unittest.mock import patch
import bridge as b


class ServiceTests(unittest.TestCase):
    @patch.object(b, "ROOT", Path("/opt/loxberry/config/plugins/restbridge"))
    @patch("bridge.subprocess.run")
    @patch("bridge.subprocess.check_output")
    @patch("bridge.report")
    def test_control(self, report, show, run):
        show.return_value = "MainPID=51\nLoadState=loaded\nActiveState=active\nSubState=running\n"
        self.assertEqual(b.api(dict(action="service", command="status"))["pid"], 51)
        run.assert_not_called()
        for verb in ("stop", "start", "restart"):
            b.service(verb)
            self.assertEqual(run.call_args.args[0], ["/usr/bin/sudo", "-n", "/bin/systemctl", verb, "restbridge.service"])
        with self.assertRaises(ValueError):
            b.service("disable")
        self.assertEqual(run.call_count, 3)

    @patch.object(b, "ROOT", Path("/opt/loxberry/config/plugins/other"))
    def test_invalid_unit(self):
        with self.assertRaises(ValueError):
            b.service("restart")
