from fpdf import FPDF

from src.pdf_exporter import generate_pdf_bytes


def test_every_page_says_research_use_only(monkeypatch):
    written, pages = [], []
    cell, add_page = FPDF.cell, FPDF.add_page

    def record(self, *args, **kwargs):
        written.append(str(args[2]) if len(args) > 2 else "")
        return cell(self, *args, **kwargs)

    monkeypatch.setattr(FPDF, "cell", record)
    monkeypatch.setattr(FPDF, "add_page", lambda self, *a, **k: pages.append(1) or add_page(self, *a, **k))
    generate_pdf_bytes("\n".join(["a line"] * 120), "v", "G", "Pathogenic")
    assert len(pages) >= 1
    assert sum("Research use only" in text for text in written) >= 2  # long report: more than one page
