"""Resource-bounded PDF parsing in a disposable process."""
from __future__ import annotations

import logging
import multiprocessing
import math
from functools import wraps
from threading import BoundedSemaphore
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


_slots = BoundedSemaphore(2)


def worker_slot(function):
    @wraps(function)
    def bounded(*args, **kwargs):
        if not _slots.acquire(blocking=False):
            raise ValueError("PDF processing is busy. Please retry shortly.")
        try:
            return function(*args, **kwargs)
        finally:
            _slots.release()
    return bounded


def check_objects(reader):
    count = sum(len(entries) for entries in reader.xref.values()) + len(reader.xref_objStm)
    if max(count, int(reader.trailer.get("/Size", 0))) > 100_000:
        raise ValueError("PDF exceeds the object limit.")


def render_size(width, height):
    pixels = math.ceil(width * 150 / 72) * math.ceil(height * 150 / 72)
    if min(width, height) <= 0 or max(width, height) > 10_000 or pixels > 16_000_000:
        raise ValueError("PDF page dimensions exceed the rendering limit.")
    return pixels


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
        check_objects(reader)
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


@worker_slot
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
        try:
            success, result = parent.recv()
        except (EOFError, OSError) as exc:
            raise ValueError("The PDF worker stopped unexpectedly.") from exc
        process.join(timeout=1)
        if not success:
            raise ValueError(str(result))
        return result
    finally:
        parent.close()
        if process.is_alive():
            process.terminate()
            process.join(timeout=2)
        if process.is_alive():
            process.kill()
            process.join()
        process.close()


def _render_worker(content, number, limit, sender):
    try:
        try:
            import resource
            resource.setrlimit(resource.RLIMIT_AS, (PDF_MEMORY_BYTES, PDF_MEMORY_BYTES))
            resource.setrlimit(resource.RLIMIT_CPU, (PDF_TIMEOUT_SECONDS, PDF_TIMEOUT_SECONDS + 1))
        except ImportError:
            pass  # Parent still enforces wall time, page dimensions and output bytes.
        import fitz
        with fitz.open(stream=content, filetype="pdf") as document:
            if not 1 <= number <= document.page_count <= MAX_PDF_PAGES or document.xref_length() > 100_000:
                raise ValueError
            page = document.load_page(number - 1)
            render_size(page.rect.width, page.rect.height)
            image = page.get_pixmap(matrix=fitz.Matrix(150 / 72, 150 / 72), alpha=False).tobytes("png")
            if len(image) > limit:
                raise ValueError
            sender.send_bytes(image)
    except ImportError:
        sender.send_bytes(b"unavailable")
    except Exception:
        sender.send_bytes(b"invalid")
    finally:
        sender.close()


@worker_slot
def render_pdf_page(content: bytes, number: int, limit: int) -> bytes:
    """Called only after bounded text and stream validation of the same bytes."""
    if len(content) > MAX_PDF_BYTES or number < 1:
        raise ValueError("Invalid PDF size or page.")
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe(duplex=False)
    worker = ctx.Process(target=_render_worker, args=(content, number, limit, child), daemon=True)
    try:
        worker.start()
        child.close()
        if not parent.poll(PDF_TIMEOUT_SECONDS):
            raise ValueError("PDF rendering timed out.")
        result = parent.recv_bytes(maxlength=limit)
        if result == b"unavailable":
            raise ImportError
        if not result.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("The page could not be rendered within safe limits.")
        return result
    except (EOFError, OSError) as error:
        raise ValueError("The PDF rendering worker stopped unexpectedly.") from error
    finally:
        parent.close()
        child.close()
        if worker.pid:
            worker.join(timeout=0.5)
            if worker.is_alive():
                worker.kill()
                worker.join()
        worker.close()
