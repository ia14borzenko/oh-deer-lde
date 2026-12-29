"""Рендер Word-документа в отдельном профиле, без перезаписи одноимённого LaTeX-PDF."""
from pathlib import Path
import subprocess
import tempfile


def render_pdf(docx: Path, pdf: Path, timeout: int = 600) -> bool:
    """Обновить pdf только при успешном рендере. При ошибке прежний файл не является результатом."""
    try:
        # soffice всегда создаёт <stem>.pdf. Перенос в целевой файл идёт на том же разделе.
        with tempfile.TemporaryDirectory(prefix=".lde-lo-", dir=pdf.parent) as td:
            profile = (Path(td) / "profile").resolve().as_uri()
            r = subprocess.run(["soffice", f"-env:UserInstallation={profile}", "--headless",
                                "--convert-to", "pdf", "--outdir", td, str(docx)],
                               capture_output=True, timeout=timeout)
            produced = Path(td) / (docx.stem + ".pdf")
            if r.returncode or not produced.is_file() or not produced.stat().st_size:
                return False
            produced.replace(pdf)
            return True
    except (OSError, subprocess.TimeoutExpired):
        return False
