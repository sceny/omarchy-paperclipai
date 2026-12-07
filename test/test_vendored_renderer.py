"""The vendored notification renderer is the one Omarchy installs.

    python3 test/test_vendored_renderer.py

test/test_model.mjs feeds toast text through Omarchy's own renderer, copied
into test/vendor/omarchy-notifications/ and pinned by the sha256 in its
README. That test means something only while the copy is what users run, so:

  * each vendored file has the hash its README pins;
  * where Omarchy is installed, each installed file has that hash too. A
    changed renderer upstream fails here, and the copy, the table and
    test_model.mjs are brought up to it. Without Omarchy (CI) this skips;
    OMARCHY_REQUIRED=1 makes the skip a failure, as the release regression
    runs it.

OMARCHY_NOTIFICATIONS_DIR points the comparison at another folder.
"""

import hashlib
import os
import re
import shutil
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENDOR_DIR = os.path.join(ROOT, "test", "vendor", "omarchy-notifications")
README = os.path.join(VENDOR_DIR, "README.md")
INSTALLED_DIR = os.environ.get("OMARCHY_NOTIFICATIONS_DIR",
                               "/usr/share/omarchy/shell/plugins/notifications")
REQUIRED = os.environ.get("OMARCHY_REQUIRED") == "1"

# | `Markup.js` | `/usr/share/.../Markup.js` | `<sha256>` |
ROW = re.compile(r"^\|\s*`([^`]+)`\s*\|[^|]*\|\s*`([0-9a-f]{64})`\s*\|\s*$", re.M)


def pinned():
    """{file name: sha256} from the README's table."""
    with open(README, encoding="utf-8") as handle:
        return dict(ROW.findall(handle.read()))


def sha256(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def mismatches(pins, folder):
    """One line per file in `folder` that is missing or differs from its pin."""
    bad = []
    for name, want in sorted(pins.items()):
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            bad.append("%s: missing" % path)
        elif sha256(path) != want:
            bad.append("%s: sha256 %s, pinned %s" % (path, sha256(path), want))
    return bad


class VendoredRenderer(unittest.TestCase):
    def test_readme_pins_both_files(self):
        self.assertEqual(sorted(pinned()), ["Markup.js", "Security.js"])

    def test_vendored_files_match_their_pins(self):
        self.assertEqual(mismatches(pinned(), VENDOR_DIR), [])

    def test_installed_renderer_matches_the_pins(self):
        if not os.path.isdir(INSTALLED_DIR):
            if REQUIRED:
                self.fail("no Omarchy notification renderer at %s, and OMARCHY_REQUIRED=1" % INSTALLED_DIR)
            self.skipTest("no Omarchy on this machine (%s)" % INSTALLED_DIR)
        self.assertEqual(mismatches(pinned(), INSTALLED_DIR), [],
                         "Omarchy's notification renderer is not the vendored one. Copy the "
                         "installed files into test/vendor/omarchy-notifications/, update the "
                         "README's table and version, and run node test/test_model.mjs.")

    def test_one_changed_byte_is_caught(self):
        # The comparison itself: an exact copy passes, one byte changed fails.
        pins = pinned()
        with tempfile.TemporaryDirectory() as folder:
            for name in pins:
                shutil.copy(os.path.join(VENDOR_DIR, name), folder)
            self.assertEqual(mismatches(pins, folder), [])
            path = os.path.join(folder, "Markup.js")
            with open(path, "r+b") as handle:
                first = handle.read(1)
                handle.seek(0)
                handle.write(bytes([first[0] ^ 1]))
            bad = mismatches(pins, folder)
            self.assertEqual(len(bad), 1)
            self.assertIn("Markup.js: sha256", bad[0])
            os.remove(os.path.join(folder, "Security.js"))
            self.assertIn("Security.js: missing", "\n".join(mismatches(pins, folder)))


if __name__ == "__main__":
    unittest.main()
