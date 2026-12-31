"""PDFium is not thread-safe: parallel renders drop or misplace glyphs. Every use of it takes this lock."""
import threading

PDFIUM_LOCK = threading.Lock()
