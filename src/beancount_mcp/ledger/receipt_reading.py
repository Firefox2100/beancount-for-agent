"""Reading the text of a receipt: a PDF's own text layer where it has one, OCR of the picture where it does not.

Each page of a PDF is judged on its own, so a scanned page inside an otherwise digital PDF is still read. Results are
cached by the file's content, so a receipt is read once however often it is asked for, and a file put in the documents
folder by hand is read the same way as one that was uploaded.
"""

import hashlib
import io
import json
import os
import re
import statistics
from pathlib import Path

from beancount_mcp.ledger import receipts
from beancount_mcp.ledger.errors import ReceiptRefused
from beancount_mcp.ledger.sidecar import sidecar_dir
from beancount_mcp.models.receipts import ReceiptLine, ReceiptPage, ReceiptReading
from beancount_mcp.ocr import OcrRegistry
from beancount_mcp.ocr.base import OcrBackend, OcrBox, OcrUnavailable

LOW_CONFIDENCE = 0.85
TALL = 2.2  # taller than this many widths, and a picture is read in slices
SLICE = 1.8  # a slice is this many widths tall
OVERLAP = 0.12  # and shares this part of its height with the next, so no line is cut in half unseen
MAX_SLICES = 12
MAX_PICTURES = 4
RENDER_DPI = 200
IMAGE_EDGE = 1600
# A receipt is a page, not a poster: a rendered bitmap over this many pixels is refused rather than turned into
# gigabytes of memory (a 20,000 × 20,000 pt PDF page would render to 55,000 × 55,000 pixels at 200 DPI).
MAX_PIXELS = 40_000_000
_WORD = re.compile(r"[A-Za-z0-9一-鿿]")
_BROKEN = re.compile(r"�|\(cid:\d+\)")


def usable_text(text: str) -> bool:
    """Is this a PDF page's real text? A scan has none, and some PDFs carry unreadable placeholders instead."""
    stripped = text.strip()
    if len(_WORD.findall(stripped)) < 15:
        return False
    return len(_BROKEN.findall(stripped)) <= len(stripped) * 0.02


def rows(boxes: list[OcrBox]) -> list[ReceiptLine]:
    """Pieces of text grouped into the rows a person reads, left to right, so an item and its price stay together."""
    if not boxes:
        return []
    height = statistics.median(b.bottom - b.top for b in boxes) or 1
    grouped: list[list[OcrBox]] = []
    for box in sorted(boxes, key=lambda b: (b.top + b.bottom) / 2):
        middle = (box.top + box.bottom) / 2
        if grouped and abs(middle - statistics.mean((b.top + b.bottom) / 2 for b in grouped[-1])) <= height * 0.6:
            grouped[-1].append(box)
        else:
            grouped.append([box])
    lines = []
    for row in grouped:
        row.sort(key=lambda b: b.left)
        parts, previous = [], None
        for box in row:
            if previous is not None:
                parts.append("  " if box.left - previous.right > height else " ")
            parts.append(box.text)
            previous = box
        scores = [b.confidence for b in row if b.confidence is not None]
        lines.append(ReceiptLine(text="".join(parts), confidence=round(min(scores), 3) if scores else None))
    return lines


def slices(width: int, height: int) -> list[tuple[int, int]]:
    """The vertical spans (top, bottom) to read a picture in. A long receipt is read in overlapping slices because an OCR
    engine scales a whole picture to fit, and a tall one is shrunk until its text is too small to read."""
    if height <= width * TALL:
        return [(0, height)]
    size = int(width * SLICE)
    step = max(int(size * (1 - OVERLAP)), 1)
    spans, top = [], 0
    while True:
        bottom = min(top + size, height)
        spans.append((top, bottom))
        if bottom >= height or len(spans) >= MAX_SLICES:
            break
        top += step
    spans[-1] = (spans[-1][0], height)
    return spans


def merge(parts: list[list[OcrBox]]) -> list[OcrBox]:
    """The pieces of text found in each slice, as one list on the whole picture. A line seen in two slices counts once."""
    kept: list[OcrBox] = []
    for boxes in parts:
        for box in boxes:
            height = max(box.bottom - box.top, 1)
            twin = next((k for k in kept if k.text == box.text and abs(k.top - box.top) < height * 0.7 and abs(k.left - box.left) < height * 3), None)
            if twin is None:
                kept.append(box)
            elif (box.confidence or 0) > (twin.confidence or 0):
                kept[kept.index(twin)] = box
    return kept


def _recognise(backend: OcrBackend, image) -> list[OcrBox]:
    width, height = image.size
    parts = []
    for top, bottom in slices(width, height):
        found = backend.recognise(image.crop((0, top, width, bottom))) if bottom - top != height else backend.recognise(image)
        parts.append([OcrBox(b.text, b.left, b.top + top, b.right, b.bottom + top, b.confidence) for b in found])
    return merge(parts)


def _page_from_ocr(number: int, backend: OcrBackend, image) -> ReceiptPage:
    lines = rows(_recognise(backend, image))
    return ReceiptPage(
        number=number, source="ocr" if lines else "none", text="\n".join(line.text for line in lines), lines=lines,
        uncertain=[line.text for line in lines if line.confidence is not None and line.confidence < LOW_CONFIDENCE],
        note=None if lines else "No text was recognised on this page.",
    )


def _open_image(content: bytes):
    try:
        from PIL import Image, ImageOps
        from PIL.Image import DecompressionBombError
    except ImportError as error:
        raise OcrUnavailable("reading receipts needs the optional packages: install beancount-mcp with the `receipts` extra") from error
    Image.MAX_IMAGE_PIXELS = None  # the explicit bound below is the one that decides; Pillow's own guard stays off
    try:
        image = Image.open(io.BytesIO(content))
        width, height = image.size
        if width * height > MAX_PIXELS:
            raise ReceiptRefused(f"the picture is {width}×{height} pixels, too large to read safely")
        image.load()
    except DecompressionBombError as error:
        raise ReceiptRefused("the picture is too large to read safely: export it at a smaller size") from error
    return ImageOps.exif_transpose(image)


def _render(page, number: int):
    """Render one PDF page for OCR, refusing a page whose bitmap would be enormous."""
    width, height = page.get_size()
    scale = RENDER_DPI / 72
    if width * height * scale * scale > MAX_PIXELS:
        raise ReceiptRefused(f"page {number} is {width:.0f}×{height:.0f} points, too large to read safely: export it at a smaller size")
    return page.render(scale=scale).to_pil()


def _open_pdf(content: bytes):
    try:
        import pypdfium2
    except ImportError as error:
        raise OcrUnavailable("reading PDF receipts needs the optional packages: install beancount-mcp with the `receipts` extra") from error
    try:
        return pypdfium2.PdfDocument(content)
    except pypdfium2.PdfiumError as error:
        raise ReceiptRefused("this PDF cannot be opened: it is damaged or protected with a password") from error


def read(content: bytes, path: str, ocr: OcrRegistry, backend_id: str, max_pages: int, ocr_enabled: bool = True) -> ReceiptReading:
    """Read a receipt's text. Raises `ReceiptRefused` or `OcrUnavailable` with what to do about it."""
    kind = receipts.sniff(content)
    if kind is None:
        raise ReceiptRefused(f"{path} is not an image or PDF")
    backend = ocr.get(backend_id) if ocr_enabled else None
    if kind != "pdf":
        if backend is None:
            raise OcrUnavailable("this receipt is a picture and OCR is switched off")
        page = _page_from_ocr(1, backend, _open_image(content))
        return ReceiptReading(path=path, kind="image", engine=backend.id, pages=[page])
    document = _open_pdf(content)
    pages, used_ocr = [], False
    total = len(document)
    for index in range(min(total, max_pages)):
        page = document[index]
        text = page.get_textpage().get_text_range()
        if usable_text(text):
            lines = [ReceiptLine(text=line.strip()) for line in text.splitlines() if line.strip()]
            pages.append(ReceiptPage(number=index + 1, source="text", text="\n".join(line.text for line in lines), lines=lines))
        elif backend is None:
            pages.append(ReceiptPage(number=index + 1, source="none", note="This page is a picture and OCR is switched off."))
        else:
            pages.append(_page_from_ocr(index + 1, backend, _render(page, index + 1)))
            used_ocr = True
    if total > max_pages and pages:
        pages[-1].note = (pages[-1].note + " " if pages[-1].note else "") + f"Only the first {max_pages} of {total} pages were read."
    return ReceiptReading(path=path, kind="pdf", engine=backend.id if used_ocr and backend else None, pages=pages)


def pictures(content: bytes, max_pages: int = 3) -> list[tuple[bytes, str]]:
    """The receipt as pictures an agent's model can look at: the image itself, or the first pages of a PDF. Capped in size."""
    kind = receipts.sniff(content)
    if kind is None:
        return []
    media = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
    try:
        if kind == "pdf":
            document = _open_pdf(content)
            images = [_render(document[i], i + 1) for i in range(min(len(document), max_pages))]
        else:
            image = _open_image(content)
            if max(image.size) <= IMAGE_EDGE and image.size[1] <= image.size[0] * TALL:
                return [(content, media[kind])]
            images = [image]
    except OcrUnavailable:
        return [] if kind == "pdf" else [(content, media[kind])]
    out = []
    for image in images:
        # A long receipt would be shrunk until it cannot be read: send it in readable slices instead.
        pieces = [image.crop((0, top, image.size[0], bottom)) for top, bottom in slices(*image.size)[:MAX_PICTURES]]
        for piece in pieces:
            piece.thumbnail((IMAGE_EDGE, IMAGE_EDGE))
            buffer = io.BytesIO()
            piece.convert("RGB").save(buffer, "JPEG", quality=85)
            out.append((buffer.getvalue(), "image/jpeg"))
    return out


class ReadingCache:
    """Readings kept beside the ledger by the file's content, so a file is read once however often it is asked for."""

    def __init__(self, ledger_root: Path):
        self._dir = sidecar_dir(ledger_root) / "receipts"

    @staticmethod
    def key(content: bytes) -> str:
        return hashlib.sha256(content).hexdigest()

    def get(self, key: str, path: str) -> ReceiptReading | None:
        target = self._dir / f"{key}.json"
        if not target.is_file():
            return None
        try:
            return ReceiptReading.model_validate(json.loads(target.read_text(encoding="utf-8"))).model_copy(update={"path": path})
        except ValueError:
            return None

    def put(self, key: str, reading: ReceiptReading) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        target = self._dir / f"{key}.json"
        temp = target.with_suffix(".tmp")
        temp.write_text(reading.model_dump_json(indent=2), encoding="utf-8")
        os.replace(temp, target)
