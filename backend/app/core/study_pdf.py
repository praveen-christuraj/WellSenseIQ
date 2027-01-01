"""Resource-bounded parser for long study PDFs, separate from daily reports."""
from __future__ import annotations

import logging
import multiprocessing
from io import BytesIO

from app.core.pdf_safety import check_objects, worker_slot

logger = logging.getLogger(__name__)

MAX_STUDY_PDF_BYTES = 40 * 1024 * 1024
MAX_STUDY_PAGES = 1000
MAX_PAGE_TEXT = 500_000
MAX_TOTAL_TEXT = 12_000_000
MAX_EXPANDED_BYTES = 200 * 1024 * 1024
MAX_EXPANSION_RATIO = 100
TIMEOUT_SECONDS = 120
MEMORY_BYTES = 768 * 1024 * 1024


def _worker(content: bytes, sender) -> None:
    try:
        try:
            import resource
            resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))
            resource.setrlimit(resource.RLIMIT_CPU, (TIMEOUT_SECONDS, TIMEOUT_SECONDS + 1))
        except (ImportError, OSError, ValueError):
            logger.warning("Study PDF worker could not apply OS resource limits")
        from pypdf import PdfReader
        reader = PdfReader(BytesIO(content), strict=False)
        check_objects(reader)
        if reader.is_encrypted and not reader.decrypt(""):
            sender.send((False, "Password required. Provide a usable unencrypted PDF copy."))
            return
        if len(reader.pages) > MAX_STUDY_PAGES:
            sender.send((False, f"Study PDF exceeds {MAX_STUDY_PAGES} pages."))
            return
        texts = []
        total = 0
        expanded = 0
        for page in reader.pages:
            contents = page.get_contents()
            if contents is not None:
                streams = contents if isinstance(contents, list) else [contents]
                for stream in streams:
                    expanded += len(stream.get_data())
                    if expanded > MAX_EXPANDED_BYTES or expanded > max(len(content), 1) * MAX_EXPANSION_RATIO:
                        raise ValueError("PDF stream expansion exceeds the safe study processing limit.")
            text = page.extract_text() or ""
            total += len(text)
            if len(text) > MAX_PAGE_TEXT or total > MAX_TOTAL_TEXT:
                raise ValueError("PDF text exceeds the safe study processing limit.")
            texts.append(text)
        sender.send((True, texts))
    except ValueError as exc:
        sender.send((False, str(exc)))
    except BaseException as exc:
        try:
            sender.send((False, f"The study PDF could not be safely parsed ({type(exc).__name__})."))
        except (OSError, ValueError):
            logger.debug("Study PDF result channel closed before error delivery")
    finally:
        sender.close()


@worker_slot
def parse_study_pdf(content: bytes) -> list[str]:
    """Extract one long document in a disposable, time and memory limited worker."""
    if len(content) > MAX_STUDY_PDF_BYTES:
        raise ValueError(f"Study PDF exceeds {MAX_STUDY_PDF_BYTES // (1024 * 1024)} MiB.")
    if not content.startswith(b"%PDF-"):
        raise ValueError("The study file is not a valid PDF.")
    parent, child = multiprocessing.get_context("spawn").Pipe(duplex=False)
    process = multiprocessing.get_context("spawn").Process(target=_worker, args=(content, child), daemon=True)
    process.start()
    child.close()
    try:
        if not parent.poll(TIMEOUT_SECONDS):
            raise ValueError(f"Study PDF parsing exceeded {TIMEOUT_SECONDS} seconds.")
        try:
            success, result = parent.recv()
        except EOFError as exc:
            raise ValueError("The study PDF worker stopped unexpectedly.") from exc
        if not success:
            raise ValueError(result)
        return result
    finally:
        parent.close()
        process.join(timeout=2)
        if process.is_alive():
            process.terminate()
            process.join(timeout=2)
        if process.is_alive():
            process.kill()
            process.join()
