"""Дистрибутив и подсказки для установки. Без сети и системных изменений."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class DistributionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.release = self.root / "etc/os-release"
        self.release.parent.mkdir()
        self.vendor = self.root / "usr/lib/os-release"
        self.vendor.parent.mkdir(parents=True)

    def detect(self, *packages):
        script = """
        set -eu
        . toolchain/distro.sh
        lde_detect_distro "$1"
        shift
        printf '%s\\n' "$LDE_OS_ID" "$LDE_OS_NAME" "$LDE_OS_VERSION" "$LDE_PKG_MANAGER"
        lde_package_hint Install "$@"
        """
        result = subprocess.run(["bash", "-c", script, "test", str(self.root), *packages],
                                check=True, text=True, cwd=ROOT, capture_output=True)
        return result.stdout.splitlines()

    def test_arch_derivatives_and_deduplication(self):
        self.release.write_text('ID="test-linux"\nID_LIKE="arch"\nPRETTY_NAME="Test Linux"')
        self.assertEqual(self.detect("python3", "venv", "poppler", "poppler", "numpy", "libreoffice"),
                         ["test-linux", "Test Linux", "", "pacman",
                          "Install: sudo pacman -S --needed python poppler python-numpy libreoffice-fresh"])

    def test_ubuntu_takes_precedence_over_debian(self):
        self.vendor.write_text("ID=arch\n")
        self.release.write_text("NAME='Ubuntu'\nID=ubuntu\nID_LIKE=debian\nVERSION_ID=\"26.04\"\n")
        self.assertEqual(self.detect("venv", "chromium", "xz", "poppler", "octave"),
                         ["ubuntu", "Ubuntu 26.04", "26.04", "apt",
                          "Install: sudo apt install python3-venv chromium-browser xz-utils poppler-utils octave"])

    def test_vendor_fallback(self):
        self.vendor.write_text("ID=debian\n")
        self.assertEqual(self.detect("chromium", "libreoffice")[-1],
                         "Install: sudo apt install chromium libreoffice-writer")

    def test_ordered_parents_and_fedora_packages(self):
        self.release.write_text('ID=sample\nID_LIKE="other fedora debian"\n')
        self.assertEqual(self.detect("imagemagick", "matplotlib", "gnuplot")[-1],
                         "Install: sudo dnf install ImageMagick python3-matplotlib gnuplot")

    def test_unknown_distro_does_not_guess_or_execute(self):
        self.assertEqual(self.detect("git")[-1], "Install — установите вручную: git")
        mark = self.root / "executed"
        self.release.write_text(f'ID=custom\nID_LIKE=nonarch\nPRETTY_NAME="$(touch {mark})"\n')
        result = self.detect("python3")
        self.assertFalse(mark.exists())
        self.assertEqual(result[3], "")
        self.assertNotIn("sudo", result[-1])

    def test_system_mode_without_venv_or_python(self):
        # Имитируем чистую систему, оставляем только bash и базовые команды.
        tools = self.root / "bin"
        tools.mkdir()
        for cmd in ("bash", "readlink", "dirname", "mkdir", "date", "tee", "uname", "head", "cut"):
            (tools / cmd).symlink_to(shutil.which(cmd))
        (tools / "chromium").symlink_to(shutil.which("true"))
        for cmd in ("sudo", "pacman", "apt", "dnf", "curl"):
            stub = tools / cmd
            stub.write_text('#!/bin/bash\necho "$0" >> "$HOME/unexpected"\nexit 1\n')
            stub.chmod(0o755)
        env = dict(HOME=str(self.root), PATH=str(tools), LDE_PY=str(self.root / "none"),
                   LDE_VENV=str(self.root / "venv"), LDE_LOG_DIR=str(self.root / "logs"))
        for cli in ([str(ROOT / "bin/lde")], [sys.executable, "-m", "lde"]):
            with self.subTest(cli=cli):
                check = subprocess.run([*cli, "doctor", "--system"], cwd=ROOT, env=env,
                                       check=True, capture_output=True, text=True)
                self.assertIn("Пакетный менеджер:", check.stdout)
                self.assertIn("Для установки LDE", check.stdout)
                self.assertIn("octave", check.stdout)
                self.assertRegex(check.stdout, r"браузер\s+OK\s+.*chromium")
                self.assertNotIn("TinyTeX", check.stdout)
                self.assertFalse((self.root / "unexpected").exists())


if __name__ == "__main__":
    unittest.main()
