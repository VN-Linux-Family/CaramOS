"""Sign PDF files with pyHanko: an incremental update (earlier signatures stay valid), PAdES with a timestamp when a
server answers, an optional visible stamp, and a new file next to the original (which is never overwritten)."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from . import stamp, use_vendored
from .i18n import _

use_vendored()
from pyhanko.pdf_utils import generic  # noqa: E402
from pyhanko.pdf_utils.images import PdfImage  # noqa: E402
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter  # noqa: E402
from pyhanko.sign import fields  # noqa: E402
from pyhanko.sign.signers import PdfSignatureMetadata, PdfSigner  # noqa: E402
from pyhanko.sign.timestamps import HTTPTimeStamper  # noqa: E402
from pyhanko.stamp import StaticStampStyle  # noqa: E402

SUFFIX = "-da-ky"
MARGIN_PT = 36  # half an inch from the page's edges
GAP_PT = 8      # between two stamps
KEY_USAGE = {"digital_signature", "non_repudiation"}


class EncryptedPdf(Exception):
    """The PDF is encrypted (has a password): signing it is not supported."""


@dataclass
class SignOptions:
    visible: bool = True
    page: str = "last"         # 'last' or 'first'
    reason: str = ""
    location: str = ""
    tsa_url: Optional[str] = None
    signer_name: str = ""
    signer_org: str = ""
    extra: dict = field(default_factory=dict)


def output_path(source: Path) -> Path:
    """<name>-da-ky.pdf next to the source, or <name>-da-ky-2.pdf and so on if that exists."""

    candidate = source.with_name(f"{source.stem}{SUFFIX}.pdf")
    number = 2
    while candidate.exists():
        candidate = source.with_name(f"{source.stem}{SUFFIX}-{number}.pdf")
        number += 1
    return candidate


def free_field_name(writer) -> str:
    taken = {name for name, _value, _ref in fields.enumerate_sig_fields(writer)}
    number = 1
    while f"Signature{number}" in taken:
        number += 1
    return f"Signature{number}"


def _inherited(page: generic.DictionaryObject, key: str):
    node = page
    while node is not None:
        if key in node:
            return node[key]
        parent = node.get("/Parent")
        node = parent.get_object() if parent is not None else None
    return None


def _widget_rects(page: generic.DictionaryObject) -> list[tuple[float, float, float, float]]:
    """The rectangles of the form fields already on the page, earlier signatures' stamps among them."""

    rects = []
    try:
        annots = page["/Annots"]
    except KeyError:
        return rects
    for index in range(len(annots)):
        try:
            annot = annots[index]
            if annot.get("/Subtype") != "/Widget":
                continue
            x1, y1, x2, y2 = (float(v) for v in annot["/Rect"])
        except Exception:  # an annotation without a usable rectangle
            continue
        rects.append((min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)))
    return rects


def _overlaps(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def stamp_box(writer, page_index: int) -> tuple[int, int, int, int]:
    """The field's rectangle at the bottom right of the page (in the page's own, unrotated coordinates), or left of
    the stamps already there, then a row higher: the second person's stamp does not cover the first one's."""

    page_ref, _resources = writer.find_page_for_modification(page_index)
    page = page_ref.get_object()
    box = _inherited(page, "/CropBox") or _inherited(page, "/MediaBox") or [0, 0, 595, 842]
    llx, lly, urx, ury = (float(v) for v in box)
    width, height = stamp.WIDTH_PT, stamp.HEIGHT_PT
    taken = _widget_rects(page)
    y1 = lly + MARGIN_PT
    while y1 + height <= ury - MARGIN_PT:
        x2 = urx - MARGIN_PT
        while x2 - width >= llx + MARGIN_PT:
            rect = (x2 - width, y1, x2, y1 + height)
            if not any(_overlaps(rect, other) for other in taken):
                return tuple(int(v) for v in rect)
            x2 -= width + GAP_PT
        y1 += height + GAP_PT
    x2, y1 = urx - MARGIN_PT, lly + MARGIN_PT  # a page full of fields: the usual corner
    return (int(x2 - width), int(y1), int(x2), int(y1 + height))


def stamp_lines(options: SignOptions, when: dt.datetime) -> list[str]:
    lines = [_("Signed by: %s") % options.signer_name]
    if options.signer_org:
        lines.append(options.signer_org)
    lines.append(_("Time: %s") % when.strftime("%d/%m/%Y %H:%M"))
    if options.reason:
        lines.append(_("Reason: %s") % options.reason)
    if options.location:
        lines.append(_("Place: %s") % options.location)
    return lines


def sign_file(signer, source: Path, options: SignOptions, timestamper=None,
              now: Callable[[], dt.datetime] = dt.datetime.now) -> Path:
    destination = output_path(source)
    with source.open("rb") as handle:
        writer = IncrementalPdfFileWriter(handle, strict=False)
        if writer.prev.encrypted:
            raise EncryptedPdf(source.name)
        name = free_field_name(writer)
        meta = PdfSignatureMetadata(
            field_name=name, md_algorithm="sha256", reason=options.reason or None,
            location=options.location or None, subfilter=fields.SigSeedSubFilter.PADES,
            signer_key_usage=KEY_USAGE,
        )
        spec = None
        style = None
        if options.visible:
            page_index = -1 if options.page == "last" else 0
            spec = fields.SigFieldSpec(sig_field_name=name, on_page=page_index, box=stamp_box(writer, page_index))
            picture = stamp.render(stamp_lines(options, now()))
            style = StaticStampStyle(background=PdfImage(picture), border_width=0, background_opacity=1.0)
        pdf_signer = PdfSigner(meta, signer=signer, timestamper=timestamper, stamp_style=style,
                               new_field_spec=spec)
        partial = destination.with_name(destination.name + ".part")
        try:
            with partial.open("wb") as out:
                pdf_signer.sign_pdf(writer, output=out)
            partial.rename(destination)
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
    return destination


def timestamper_for(url: Optional[str]):
    return HTTPTimeStamper(url, timeout=15) if url else None
