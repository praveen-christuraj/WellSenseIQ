"""Resource-bounded PDF parsing in a disposable process."""
from __future__ import annotations

import logging
import multiprocessing
from io import BytesIO

log = logging.getLogger(__name__)

MAX_PDF_BYTES = 25 * 1024 * 1024
MAX_PDF_PAGES = 80
MAX_PAGE_TEXT = 500_000
MAX_TOTAL_TEXT = 5_000_000
MAX_EXPANDED_STREAM_BYTES = 100 * 1024 * 1024
MAX_EXPANSION_RATIO = 100
PDF_TIMEOUT_SECONDS = 20
PDF_MEMORY_BYTES = 512 * 1024 * 1024


def _parse_worker(content: bytes, sender) -> None:
    try:
        try:
            import resource
            resource.setrlimit(resource.RLIMIT_AS, (PDF_MEMORY_BYTES, PDF_MEMORY_BYTES))
            resource.setrlimit(resource.RLIMIT_CPU, (PDF_TIMEOUT_SECONDS, PDF_TIMEOUT_SECONDS + 1))
        except (ImportError, OSError, ValueError):
            log.debug("Could not apply PDF resource limits in the parse worker.", exc_info=True)
        from pypdf import PdfReader
        reader = PdfReader(BytesIO(content), strict=False)
        if reader.is_encrypted:
            sender.send((False, "Password required. Provide an unencrypted PDF copy."))
            return
        if len(reader.pages) > MAX_PDF_PAGES:
            sender.send((False, f"Split the PDF into individual reports ({MAX_PDF_PAGES} pages maximum)."))
            return
        expanded = 0
        texts: list[str] = []
        boxes: list[dict] = []
        # Kept local to the worker: no untrusted PDF object survives the hard timeout.
        from app.services.operations.openwells import _source_row_boxes
        for page in reader.pages:
            contents = page.get_contents()
            if contents is not None:
                streams = contents if isinstance(contents, list) else [contents]
                for stream in streams:
                    expanded += len(stream.get_data())
                    if expanded > MAX_EXPANDED_STREAM_BYTES or expanded > max(len(content), 1) * MAX_EXPANSION_RATIO:
                        sender.send((False, "PDF stream expansion exceeds the safe processing limit."))
                        return
            text = page.extract_text(extraction_mode="layout", layout_mode_space_vertically=False) or ""
            if len(text) > MAX_PAGE_TEXT:
                sender.send((False, "A PDF page exceeds the safe text limit."))
                return
            texts.append(text)
            boxes.append(_source_row_boxes(page))
            if sum(map(len, texts)) > MAX_TOTAL_TEXT:
                sender.send((False, "The PDF exceeds the safe total text limit."))
                return
        sender.send((True, (texts, boxes)))
    except BaseException as exc:  # child-process boundary; send only a safe message
        try:
            sender.send((False, f"The PDF could not be safely parsed ({type(exc).__name__})."))
        except Exception:
            # The parent has already stopped listening (timeout or cancellation).
            log.debug("Could not report the PDF parse failure; the pipe is closed.", exc_info=True)
    finally:
        sender.close()


def parse_pdf_bounded(content: bytes) -> tuple[list[str], list[dict]]:
    """Return page text and optional row boxes, enforcing byte, expansion, CPU and memory caps."""
    if len(content) > MAX_PDF_BYTES:
        raise ValueError(f"PDF exceeds the {MAX_PDF_BYTES // (1024 * 1024)} MB processing limit.")
    if not content.startswith(b"%PDF-"):
        raise ValueError("The uploaded file is not a valid PDF.")
    parent, child = multiprocessing.get_context("spawn").Pipe(duplex=False)
    process = multiprocessing.get_context("spawn").Process(target=_parse_worker, args=(content, child), daemon=True)
    process.start()
    child.close()
    try:
        if not parent.poll(PDF_TIMEOUT_SECONDS):
            process.terminate()
            process.join(timeout=2)
            if process.is_alive():
                process.kill()
                process.join()
            raise ValueError("PDF parsing exceeded the 20-second processing limit.")
        success, result = parent.recv()
        process.join(timeout=1)
        if not success:
            raise ValueError(str(result))
        return result
    finally:
        parent.close()
        if process.is_alive():
            process.terminate()
            process.join(timeout=2)
