import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from package import pack, verify, digest

SOURCE = "1" * 40


class Candidate(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.registry = self.root / "registry"
        self.registry.mkdir()
        (self.registry / "test.json").write_text('{"example": true}')
        self.binary = self.root / "crectl"
        self.binary.write_bytes(b"synthetic placeholder, never executed")
        self.info = self.root / "info"
        self.info.write_text("go build provenance\n")
        self.components = self.root / "components"
        self.components.write_text("stdlib\n")
        self.a = self.root / "a.zip"
        self.build(self.a)

    def build(self, path):
        return pack(self.binary, self.info, self.components, self.registry, path, SOURCE, "go1.26.12")

    def rewrite(self, name, mutate):
        dest = self.root / name
        with zipfile.ZipFile(self.a) as old, zipfile.ZipFile(dest, "x") as new:
            for i in old.infolist():
                data = old.read(i)
                new.writestr(i, mutate(i.filename, data))
        return dest

    def test_exact_reproducibility_and_install(self):
        b = self.root / "b.zip"
        self.build(b)
        self.assertEqual(digest(self.a.read_bytes()), digest(b.read_bytes()))
        out = self.root / "installed"
        verify(self.a, SOURCE, self.registry, out)
        self.assertEqual((out / "bin/crectl").read_bytes(), self.binary.read_bytes())
        self.assertEqual((out / "bin/crectl").stat().st_mode & 0o777, 0o755)

    def test_wrong_source(self):
        with self.assertRaises(ValueError):
            verify(self.a, "2" * 40, self.registry)

    def test_changed_binary(self):
        bad = self.rewrite("bad.zip", lambda p, b: b + b"x" if p == "bin/crectl" else b)
        with self.assertRaises(ValueError):
            verify(bad, SOURCE, self.registry)

    def test_changed_registry_checkout(self):
        (self.registry / "test.json").write_text("{}")
        with self.assertRaises(ValueError):
            verify(self.a, SOURCE, self.registry)

    def test_unexpected_and_duplicate(self):
        for name in ("../escape", "bin/crectl"):
            b = self.root / ("bad-extra.zip" if name.startswith(".") else "bad-dupe.zip")
            b.write_bytes(self.a.read_bytes())
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                with zipfile.ZipFile(b, "a") as z:
                    z.writestr(name, b"unexpected")
            with self.assertRaises(ValueError):
                verify(b, SOURCE, self.registry)


if __name__ == "__main__":
    unittest.main()
