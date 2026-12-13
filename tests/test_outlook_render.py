"""The Outlook renderer (roadmap v0.9.0), against a fake COM surface: no Windows needed."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from qa import outlook_render
from qa.fixtures import all_fixtures


class FakeAccessor:
    def __init__(self) -> None:
        self.props: dict[str, Any] = {}

    def SetProperty(self, name: str, value: Any) -> None:  # noqa: N802 - COM's spelling
        self.props[name] = value


class FakeMail:
    def __init__(self, fail_export: bool = False) -> None:
        self.attachments: list[tuple[str, FakeAccessor]] = []
        self.closed_with: int | None = None
        self.saved = self.sent = False
        self.HTMLBody = ""
        self.setup = SimpleNamespace()
        self.exported: str | None = None
        self.fail_export = fail_export
        self.Attachments = SimpleNamespace(Add=self._add)
        mail = self

        class Editor:
            PageSetup = mail.setup

            def ExportAsFixedFormat(self, path: str, fmt: int) -> None:  # noqa: N802
                if mail.fail_export:
                    raise RuntimeError("export refused")
                assert fmt == outlook_render.WD_EXPORT_PDF
                mail.exported = path
                Path(path).write_bytes(b"%PDF-1.4 fake")

        class Inspector:
            WordEditor = Editor()
            WindowState = 0

            def Display(self, modal: bool) -> None:  # noqa: N802
                assert modal is False

        self.GetInspector = Inspector()

    def _add(self, path: str, how: int) -> SimpleNamespace:
        assert how == outlook_render.OL_BY_VALUE and Path(path).is_file()
        accessor = FakeAccessor()
        self.attachments.append((Path(path).name, accessor))
        return SimpleNamespace(PropertyAccessor=accessor)

    def Save(self) -> None:  # noqa: N802
        self.saved = True

    def Send(self) -> None:  # noqa: N802
        self.sent = True

    def Close(self, how: int) -> None:  # noqa: N802
        self.closed_with = how


class FakeOutlook:
    Version = "16.0.0.0"

    def __init__(self, fail_export: bool = False, gone: int = 0) -> None:
        self.mails: list[FakeMail] = []
        self.fail_export = fail_export
        self.gone = gone

    def CreateItem(self, kind: int) -> FakeMail:  # noqa: N802
        if self.gone:
            self.gone -= 1
            raise OSError(-2147023174, "The RPC server is unavailable.")
        mail = FakeMail(self.fail_export)
        self.mails.append(mail)
        return mail


class TestOneEmail:
    def test_it_is_exported_and_discarded_never_saved_or_sent(self, tmp_path: Path):
        outlook = FakeOutlook()
        pdf = outlook_render.render_email(all_fixtures()["minimal"](), "minimal", tmp_path, outlook)
        (mail,) = outlook.mails
        assert pdf == (tmp_path / "minimal.pdf").resolve() and mail.exported == str(pdf)
        assert mail.closed_with == outlook_render.OL_DISCARD
        assert not mail.saved and not mail.sent

    def test_a_failed_export_still_discards_the_message(self, tmp_path: Path):
        outlook = FakeOutlook(fail_export=True)
        with pytest.raises(RuntimeError, match="export refused"):
            outlook_render.render_email(all_fixtures()["minimal"](), "minimal", tmp_path, outlook)
        assert outlook.mails[0].closed_with == outlook_render.OL_DISCARD

    def test_every_attached_image_carries_its_content_id_hidden(self, tmp_path: Path):
        email = all_fixtures()["image_matrix"]()
        outlook = FakeOutlook()
        outlook_render.render_email(email, "image_matrix", tmp_path, outlook)
        mail = outlook.mails[0]
        ids = [
            accessor.props[outlook_render.PR_ATTACH_CONTENT_ID] for _, accessor in mail.attachments
        ]
        assert ids == [asset.content_id for asset in email.assets()] and ids
        assert all(
            a.props[outlook_render.PR_ATTACHMENT_HIDDEN] is True for _, a in mail.attachments
        )
        assert mail.HTMLBody == email.render()

    def test_the_page_is_as_tall_as_word_allows(self, tmp_path: Path):
        outlook = FakeOutlook()
        outlook_render.render_email(all_fixtures()["minimal"](), "minimal", tmp_path, outlook)
        assert outlook.mails[0].setup.PageHeight == outlook_render.PAGE_HEIGHT_PT == 1584


class TestTheGallery:
    def test_an_outlook_that_quits_is_reached_again_once(self, tmp_path: Path, monkeypatch):
        monkeypatch.setattr(outlook_render, "rasterise", lambda pdf: [pdf.with_suffix(".png")])
        fresh = FakeOutlook()
        run = outlook_render.render_gallery(
            ["minimal"], tmp_path, FakeOutlook(gone=1), reconnect=lambda: fresh
        )
        assert run["fixtures"] == {"minimal": ["minimal.png"]} and len(fresh.mails) == 1
        assert (tmp_path / "run.json").is_file()

    def test_any_other_failure_stops_the_run(self, tmp_path: Path, monkeypatch):
        monkeypatch.setattr(outlook_render, "rasterise", lambda pdf: [])
        with pytest.raises(RuntimeError):
            outlook_render.render_gallery(["minimal"], tmp_path, FakeOutlook(fail_export=True))

    def test_an_unknown_fixture_is_named(self, tmp_path: Path):
        with pytest.raises(SystemExit, match="no such fixture: nope"):
            outlook_render.render_gallery(["nope"], tmp_path, FakeOutlook())


def _word_rules(path: Path, tops: list[float]) -> None:
    """A PDF drawn as Word exports a ruled cell: a fill, a 0.8px rule, the next fill against it."""
    pdfium = pytest.importorskip("pypdfium2", reason='rasterising is the "[qa]" extra')
    raw = pytest.importorskip("pypdfium2.raw", reason='rasterising is the "[qa]" extra')
    pt = 0.75
    pdf = pdfium.PdfDocument.new()
    height = 400 * pt
    page = pdf.new_page(100 * pt, height)

    def rect(top: float, tall: float, rgb: tuple[int, int, int]) -> None:
        shape = raw.FPDFPageObj_CreateNewRect(0, height - (top + tall) * pt, 100 * pt, tall * pt)
        raw.FPDFPageObj_SetFillColor(shape, *rgb, 255)
        raw.FPDFPath_SetDrawMode(shape, raw.FPDF_FILLMODE_WINDING, False)
        raw.FPDFPage_InsertObject(page.raw, shape)

    for top in tops:
        rect(top - 40, 40, (255, 255, 255))
        rect(top, 0.8, (0xD6, 0xD2, 0xCB))
        rect(top + 0.8, 5.6, (255, 255, 255))
    raw.FPDFPage_GenerateContent(page.raw)
    pdf.save(str(path))


class TestTheRaster:
    """#494: Word's hairlines survive the raster wherever they fall on the pixel grid."""

    #: Each rule's offset within its pixel; .73 is where a fact list's rule sat in organised_layout.
    TOPS = [50.0, 100.25, 150.5, 200.73, 250.9]

    def test_every_hairline_is_drawn(self, tmp_path: Path):
        pil = pytest.importorskip("PIL.Image", reason='rasterising is the "[qa]" extra')
        pdf = tmp_path / "rules.pdf"
        _word_rules(pdf, self.TOPS)
        (png,) = outlook_render.rasterise(pdf)
        image = pil.open(png).convert("L")
        assert image.size == (100, 400), "still one pixel per CSS px"
        for top in self.TOPS:
            darkest = min(image.getpixel((50, y)) for y in range(int(top) - 1, int(top) + 3))
            assert darkest <= 240, f"the rule at {top}px is gone: its darkest pixel is {darkest}"

    def test_the_one_to_one_raster_lost_them(self, tmp_path: Path, monkeypatch):
        """The test above fails without supersampling: two of the five rules vanish."""
        pil = pytest.importorskip("PIL.Image", reason='rasterising is the "[qa]" extra')
        monkeypatch.setattr(outlook_render, "SUPERSAMPLE", 1)
        pdf = tmp_path / "rules.pdf"
        _word_rules(pdf, self.TOPS)
        (png,) = outlook_render.rasterise(pdf)
        image = pil.open(png).convert("L")
        lost = [
            top
            for top in self.TOPS
            if min(image.getpixel((50, y)) for y in range(int(top) - 1, int(top) + 3)) == 255
        ]
        assert lost == [200.73, 250.9]


class TestConnecting:
    def test_a_one_file_viewer_is_refused_by_name_before_any_call(self, monkeypatch):
        monkeypatch.setattr(
            outlook_render, "outlook_application", lambda: pytest.fail("reached Outlook")
        )
        viewer = [(14928, r'"C:\Office16\OUTLOOK.EXE" /eml "C:\out\kitchen_sink.eml"')]
        with pytest.raises(SystemExit, match="one-file viewer.*process 14928.*Close it"):
            outlook_render._connect(viewers=lambda: viewer)

    @pytest.mark.parametrize(
        ("line", "single"),
        [
            (r'"OUTLOOK.EXE" /eml "x.eml"', True),
            (r'"OUTLOOK.EXE" /f "x.msg"', True),
            (r'"OUTLOOK.EXE" /recycle', False),
            (r'"OUTLOOK.EXE"', False),
        ],
    )
    def test_what_counts_as_a_one_file_viewer(self, line, single):
        assert bool(outlook_render._SINGLE_FILE.search(line + " ")) is single
