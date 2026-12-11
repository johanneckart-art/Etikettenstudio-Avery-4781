from __future__ import annotations

import base64
import ctypes
import io
import importlib
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

try:
    import webview
except ImportError:
    webview = None

try:
    import requests
except ImportError:
    requests = None

APP_VERSION = "1.0.0"
APP_VERSION = "1.0.0"
UPDATE_URL = "https://raw.githubusercontent.com/johanneckart-art/Etikettenstudio-Avery-4781/main/version.json"


APP_DIR = Path(__file__).resolve().parent
DEFAULT_IMAGE_DIR = Path("\\\\Walhalla\\Gemuese\\Werbung\\Etiketten")
MM_TO_PT = 72.0 / 25.4


@dataclass
class SheetLayout:
    sheet_width_mm: float = 210.0
    sheet_height_mm: float = 297.0
    label_width_mm: float = 97.0
    label_height_mm: float = 42.3
    columns: int = 2
    rows: int = 6
    left_mm: float = 8.0
    top_mm: float = 21.6
    horizontal_gap_mm: float = 0.0
    vertical_gap_mm: float = 0.0
    offset_x_mm: float = 0.0
    offset_y_mm: float = 0.0

    def validate(self) -> None:
        numeric = asdict(self)
        if any(not isinstance(value, (int, float)) or not math.isfinite(value) for value in numeric.values()):
            raise ValueError("Alle MaÃŸe mÃ¼ssen Zahlen sein.")
        if any(value <= 0 for key, value in numeric.items() if key.endswith("_mm") and key.startswith(("sheet_", "label_"))):
            raise ValueError("Bogen- und EtikettenmaÃŸe mÃ¼ssen grÃ¶ÃŸer als 0 sein.")
        if self.horizontal_gap_mm < 0 or self.vertical_gap_mm < 0:
            raise ValueError("EtikettenabstÃ¤nde dÃ¼rfen nicht negativ sein.")
        if self.columns < 1 or self.rows < 1 or self.columns > 20 or self.rows > 30:
            raise ValueError("Das Raster muss mindestens 1 und darf hÃ¶chstens 20 Ã— 30 Etiketten enthalten.")
        for row in range(self.rows):
            for column in range(self.columns):
                x = self.left_mm + column * (self.label_width_mm + self.horizontal_gap_mm) + self.offset_x_mm
                y = self.top_mm + row * (self.label_height_mm + self.vertical_gap_mm) + self.offset_y_mm
                if x < 0 or y < 0 or x + self.label_width_mm > self.sheet_width_mm or y + self.label_height_mm > self.sheet_height_mm:
                    raise ValueError("Der Versatz oder das Raster verschiebt mindestens ein Etikett auÃŸerhalb des A4-Bogens.")

    def slots(self) -> list[tuple[float, float]]:
        return [
            (
                self.left_mm + column * (self.label_width_mm + self.horizontal_gap_mm) + self.offset_x_mm,
                self.top_mm + row * (self.label_height_mm + self.vertical_gap_mm) + self.offset_y_mm,
            )
            for row in range(self.rows)
            for column in range(self.columns)
        ]


def _find_gimp() -> str | None:
    names = ("gimp", "gimp-console", "gimp-console-3.0", "gimp-3.0")
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    if sys.platform == "win32":
        roots = (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"))
        for root in filter(None, roots):
            for candidate in (Path(root) / "GIMP" / "3" / "bin" / "gimp-3.0.exe", Path(root) / "GIMP 2" / "bin" / "gimp-console-2.10.exe"):
                if candidate.is_file():
                    return str(candidate)
    return None


def render_motif(path: Path) -> tuple[bytes, tuple[int, int]]:
    source = path
    if path.suffix.lower() == ".xcf":
        try:
            xcf_module = importlib.import_module("gimpformats.GimpIOBase")
            from gimpformats.gimpXcfDocument import GimpDocument
        except ImportError as exc:
            raise RuntimeError("Die XCF-UnterstÃ¼tzung fehlt. Installiere die ProjektabhÃ¤ngigkeiten mit: python -m pip install -r requirements.txt") from exc

        base_class = xcf_module.GimpIOBase
        original_property_decoder = base_class._propertyDecode

        def decode_unknown_xcf_properties(document: Any, property_id: int, data: bytearray) -> int:
            if property_id >= len(xcf_module.ImageProperties):
                return len(data)
            return original_property_decoder(document, property_id, data)

        try:
            base_class._propertyDecode = decode_unknown_xcf_properties
            document = GimpDocument(str(path))
            image = document.image.convert("RGBA")
        except Exception as decoder_error:
            gimp = _find_gimp()
            if not gimp:
                raise RuntimeError(
                    f"Die XCF-Datei konnte nicht gerendert werden ({decoder_error}). "
                    "Installiere GIMP als Fallback oder verwende PNG."
                ) from decoder_error
            with tempfile.TemporaryDirectory(prefix="avery-label-") as directory:
                rendered = Path(directory) / "motif.png"
                command = [gimp, "--no-interface", "--no-splash", f"--export-filename={rendered}", str(path)]
                try:
                    result = subprocess.run(command, capture_output=True, text=True, timeout=120, check=False)
                except subprocess.TimeoutExpired as exc:
                    raise RuntimeError("GIMP hat das XCF-Bild nach 120 Sekunden nicht exportiert.") from exc
                if result.returncode != 0 or not rendered.is_file():
                    details = (result.stderr or result.stdout or "").strip()
                    raise RuntimeError("GIMP konnte die XCF-Datei nicht automatisch rendern." + (f" {details[-500:]}" if details else ""))
                with Image.open(rendered) as fallback_image:
                    image = fallback_image.convert("RGBA")
        finally:
            base_class._propertyDecode = original_property_decoder

        if image.size != (document.width, document.height):
            raise RuntimeError("Der XCF-Decoder hat eine unerwartete MotivgrÃ¶ÃŸe zurÃ¼ckgegeben.")
        output = io.BytesIO()
        image.save(output, format="PNG")
        return output.getvalue(), image.size
    try:
        with Image.open(source) as image:
            image = image.convert("RGBA")
            size = image.size
            output = io.BytesIO()
            image.save(output, format="PNG")
            return output.getvalue(), size
    except Exception as exc:
        raise RuntimeError(f"Die Motiv-Datei konnte nicht als Bild geÃ¶ffnet werden: {exc}") from exc


def _parse_cups_options(printer: str) -> list[dict[str, Any]]:
    try:
        result = subprocess.run(["lpoptions", "-p", printer, "-l"], capture_output=True, text=True, timeout=8, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0:
        return []
    options: list[dict[str, Any]] = []
    for line in result.stdout.splitlines():
        match = re.match(r"^([^/\s:]+)(?:/[^:]+)?:\s*(.*)$", line.strip())
        if not match:
            continue
        key, raw_values = match.groups()
        values = []
        default = None
        for item in raw_values.split():
            is_default = item.startswith("*")
            value = item.lstrip("*")
            values.append(value)
            if is_default:
                default = value
        if values:
            options.append({"key": key, "values": values, "default": default})
    return options


def _cups_printers() -> list[dict[str, Any]]:
    if not shutil.which("lpstat"):
        return []
    try:
        result = subprocess.run(["lpstat", "-p"], capture_output=True, text=True, timeout=8, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return []
    printers: list[dict[str, Any]] = []
    for line in result.stdout.splitlines():
        match = re.match(r"printer\s+(\S+)\s+", line)
        if not match:
            continue
        name = match.group(1)
        options = _parse_cups_options(name)
        source = next((option for option in options if option["key"].lower() in ("inputslot", "inputbin", "media-source")), None)
        sides = next((option for option in options if option["key"].lower() == "sides"), None)
        sides_options = sides["values"] if sides else ["one-sided"]
        trays = []
        if source:
            trays = [{"name": value, "value": value, "option": source["key"]} for value in source["values"]]
        preferred = next((tray for tray in trays if re.search(r"multi.?purpose|multipurpose|bypass|mehrzweck|\bmp\b", tray["name"], re.I)), None)
        printers.append({
            "id": name,
            "name": name,
            "trays": trays,
            "selected_tray": preferred["value"] if preferred else (source["default"] if source else None),
            "tray_option": source["key"] if source else None,
            "sides_options": sides_options,
            "simplex_available": "one-sided" in sides_options,
            "duplex_available": any(value.startswith("two-sided-") for value in sides_options),
            "platform": "cups",
        })
    return printers


def get_printers() -> list[dict[str, Any]]:
    if sys.platform.startswith("linux") or sys.platform == "darwin":
        return _cups_printers()
    if sys.platform == "win32":
        try:
            import win32con
            import win32print
        except ImportError:
            return []
        flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
        printers = []
        for item in win32print.EnumPrinters(flags, None, 2):
            name = item["pPrinterName"]
            trays = []
            settings_error = None
            try:
                handle = win32print.OpenPrinter(name)
                try:
                    names = win32print.DeviceCapabilities(name, item.get("pPortName"), win32con.DC_BINNAMES)
                    bins = win32print.DeviceCapabilities(name, item.get("pPortName"), win32con.DC_BINS)
                    trays = [{"name": tray.strip(), "value": int(bin_id), "option": "DefaultSource"} for tray, bin_id in zip(names or [], bins or [])]
                    mode = win32print.GetPrinter(handle, 2).get("pDevMode")
                    duplex_available = bool(mode and mode.Fields & win32con.DM_DUPLEX)
                finally:
                    win32print.ClosePrinter(handle)
            except Exception as exc:
                trays = []
                duplex_available = False
                settings_error = f"{type(exc).__name__}: {exc}"
            preferred = next((tray for tray in trays if re.search(r"multi.?purpose|multipurpose|bypass|mehrzweck|\bmp\b", tray["name"], re.I)), None)
            sides_options = ["one-sided"]
            if duplex_available:
                sides_options.extend(["two-sided-long-edge", "two-sided-short-edge"])
            printers.append({
                "id": name,
                "name": name,
                "trays": trays,
                "selected_tray": preferred["value"] if preferred else (trays[0]["value"] if trays else None),
                "tray_option": "DefaultSource" if trays else None,
                "simplex_available": True,
                "duplex_available": duplex_available,
                "sides_options": sides_options,
                "settings_error": settings_error,
                "platform": "windows",
            })
        return printers
    return []


def create_pdf(
    motif_map: dict[str, bytes],
    slots: list[str | None],
    layout: SheetLayout,
    test_print: bool = False
) -> str:
    layout.validate()
    temporary = tempfile.NamedTemporaryFile(prefix="avery-4781-", suffix=".pdf", delete=False)
    path = temporary.name
    temporary.close()
    page_width, page_height = A4
    pdf = canvas.Canvas(path, pagesize=A4, pageCompression=1)
    pdf.setTitle("Avery Zweckform 4781 â€“ Etikettenbogen")
    
    # Pre-decode for reportlab
    readers = {mid: ImageReader(io.BytesIO(mbytes)) for mid, mbytes in motif_map.items()}
    
    for i, (x_mm, top_mm) in enumerate(layout.slots()):
        x = x_mm * MM_TO_PT
        y = page_height - (top_mm + layout.label_height_mm) * MM_TO_PT
        width = layout.label_width_mm * MM_TO_PT
        height = layout.label_height_mm * MM_TO_PT
        
        motif_id = slots[i] if i < len(slots) else None
        if motif_id and motif_id in readers and not test_print:
            pdf.drawImage(readers[motif_id], x, y, width, height, preserveAspectRatio=False, mask="auto")
            
        if test_print:
            pdf.setStrokeColorRGB(0.55, 0.58, 0.62)
            pdf.setLineWidth(0.35)
            pdf.rect(x, y, width, height)
            pdf.line(x, y, x + width, y + height)
            pdf.line(x + width, y, x, y + height)
            
    if test_print:
        pdf.setFillColorRGB(0.35, 0.38, 0.43)
        pdf.setFont("Helvetica", 8)
        pdf.drawString(10 * MM_TO_PT, 8 * MM_TO_PT, "TESTDRUCK â€“ Rasterkontrolle")
    pdf.showPage()
    pdf.save()
    return path


def create_print_image(
    motif_map: dict[str, bytes],
    slots: list[str | None],
    layout: SheetLayout,
    test_print: bool,
    dpi: int = 300,
) -> Image.Image:
    layout.validate()
    pixels_per_mm = dpi / 25.4
    page = Image.new(
        "RGB",
        (round(layout.sheet_width_mm * pixels_per_mm), round(layout.sheet_height_mm * pixels_per_mm)),
        "white",
    )
    
    # Pre-decode motifs to avoid repetitive opening
    decoded_motifs = {}
    for motif_id, m_bytes in motif_map.items():
        with Image.open(io.BytesIO(m_bytes)) as source:
            decoded_motifs[motif_id] = source.convert("RGBA")
            
    if not test_print:
        for i, (x_mm, top_mm) in enumerate(layout.slots()):
            if i >= len(slots):
                break
            motif_id = slots[i]
            if motif_id and motif_id in decoded_motifs:
                motif = decoded_motifs[motif_id]
                x = round(x_mm * pixels_per_mm)
                y = round(top_mm * pixels_per_mm)
                width = round(layout.label_width_mm * pixels_per_mm)
                height = round(layout.label_height_mm * pixels_per_mm)
                resized = motif.resize((width, height), Image.Resampling.LANCZOS)
                page.paste(resized, (x, y), resized.getchannel("A"))
    
    if test_print:
        draw = ImageDraw.Draw(page)
        for x_mm, top_mm in layout.slots():
            x = round(x_mm * pixels_per_mm)
            y = round(top_mm * pixels_per_mm)
            width = round(layout.label_width_mm * pixels_per_mm)
            height = round(layout.label_height_mm * pixels_per_mm)
            draw.rectangle((x, y, x + width - 1, y + height - 1), outline="#828b95", width=2)
            draw.line((x, y, x + width, y + height), fill="#a5adb5", width=1)
            draw.line((x + width, y, x, y + height), fill="#a5adb5", width=1)
        draw.text((round(10 * pixels_per_mm), round(8 * pixels_per_mm)), "TESTDRUCK â€“ Rasterkontrolle", fill="#59616b")
    return page


def _windows_devmode_buffer(mode: Any, tray_value: int | None, sides: str) -> Any:
    from ctypes import wintypes

    class PointL(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    class PaperMode(ctypes.Structure):
        _fields_ = [
            ("orientation", wintypes.SHORT),
            ("paper_size", wintypes.SHORT),
            ("paper_length", wintypes.SHORT),
            ("paper_width", wintypes.SHORT),
            ("scale", wintypes.SHORT),
            ("copies", wintypes.SHORT),
            ("default_source", wintypes.SHORT),
            ("print_quality", wintypes.SHORT),
        ]

    class DisplayMode(ctypes.Structure):
        _fields_ = [
            ("orientation", wintypes.DWORD),
            ("fixed_output", wintypes.DWORD),
        ]

    class ModeUnion(ctypes.Union):
        _fields_ = [
            ("position", PointL),
            ("display", DisplayMode),
            ("paper", PaperMode),
        ]

    class DevModeW(ctypes.Structure):
        _fields_ = [
            ("device_name", wintypes.WCHAR * 32),
            ("spec_version", wintypes.WORD),
            ("driver_version", wintypes.WORD),
            ("size", wintypes.WORD),
            ("driver_extra", wintypes.WORD),
            ("fields", wintypes.DWORD),
            ("union", ModeUnion),
            ("color", wintypes.SHORT),
            ("duplex", wintypes.SHORT),
            ("y_resolution", wintypes.SHORT),
            ("tt_option", wintypes.SHORT),
            ("collate", wintypes.SHORT),
            ("form_name", wintypes.WCHAR * 32),
            ("log_pixels", wintypes.WORD),
            ("bits_per_pixel", wintypes.DWORD),
            ("pixels_width", wintypes.DWORD),
            ("pixels_height", wintypes.DWORD),
            ("display_flags", wintypes.DWORD),
            ("display_frequency", wintypes.DWORD),
            ("icm_method", wintypes.DWORD),
            ("icm_intent", wintypes.DWORD),
            ("media_type", wintypes.DWORD),
            ("dither_type", wintypes.DWORD),
            ("reserved1", wintypes.DWORD),
            ("reserved2", wintypes.DWORD),
            ("panning_width", wintypes.DWORD),
            ("panning_height", wintypes.DWORD),
        ]

    import win32con

    native = DevModeW()
    native.device_name = mode.DeviceName
    native.spec_version = mode.SpecVersion
    native.driver_version = mode.DriverVersion
    native.size = mode.Size
    native.driver_extra = mode.DriverExtra
    native.fields = mode.Fields | win32con.DM_PAPERSIZE | win32con.DM_ORIENTATION
    native.union.paper.orientation = win32con.DMORIENT_PORTRAIT
    native.union.paper.paper_size = win32con.DMPAPER_A4
    native.union.paper.paper_length = mode.PaperLength
    native.union.paper.paper_width = mode.PaperWidth
    native.union.paper.scale = mode.Scale
    native.union.paper.copies = mode.Copies
    native.union.paper.default_source = int(tray_value) if tray_value is not None else mode.DefaultSource
    native.union.paper.print_quality = mode.PrintQuality
    native.color = mode.Color
    if mode.Fields & win32con.DM_DUPLEX:
        if sides == "one-sided":
            native.duplex = win32con.DMDUP_SIMPLEX
        elif sides == "two-sided-long-edge":
            native.duplex = win32con.DMDUP_VERTICAL
        elif sides == "two-sided-short-edge":
            native.duplex = win32con.DMDUP_HORIZONTAL
        native.fields |= win32con.DM_DUPLEX
    native.y_resolution = mode.YResolution
    native.tt_option = mode.TTOption
    native.collate = mode.Collate
    native.form_name = mode.FormName
    native.log_pixels = mode.LogPixels
    native.bits_per_pixel = mode.BitsPerPel
    native.pixels_width = mode.PelsWidth
    native.pixels_height = mode.PelsHeight
    native.display_flags = mode.DisplayFlags
    native.display_frequency = mode.DisplayFrequency
    native.icm_method = mode.ICMMethod
    native.icm_intent = mode.ICMIntent
    native.media_type = mode.MediaType
    native.dither_type = mode.DitherType
    native.reserved1 = mode.Reserved1
    native.reserved2 = mode.Reserved2
    native.panning_width = mode.PanningWidth
    native.panning_height = mode.PanningHeight

    struct_size = ctypes.sizeof(native)
    if struct_size != mode.Size:
        raise RuntimeError(f"Unbekannte Windows-Druckertreiber-Konfiguration (DEVMODE {mode.Size}/{struct_size} Bytes).")
    driver_data = mode.DriverData
    if len(driver_data) != mode.DriverExtra:
        raise RuntimeError("Der Druckertreiber meldet eine unvollstÃ¤ndige DEVMODE-Konfiguration.")
    buffer = ctypes.create_string_buffer(struct_size + len(driver_data))
    ctypes.memmove(buffer, ctypes.byref(native), struct_size)
    if driver_data:
        ctypes.memmove(ctypes.addressof(buffer) + struct_size, driver_data, len(driver_data))
    return buffer


def print_windows(
    motif_map: dict[str, bytes],
    slots: list[str | None],
    layout: SheetLayout,
    printer: dict[str, Any],
    test_print: bool,
    tray_value: int | None,
    sides: str,
) -> None:
    from ctypes import wintypes
    try:
        import win32con
        import win32print
        import win32ui
        from PIL import ImageWin
    except ImportError as exc:
        raise RuntimeError("Windows-Direktdruck benÃ¶tigt pywin32 und Pillow.") from exc

    printer_handle = win32print.OpenPrinter(printer["id"])
    try:
        mode = win32print.GetPrinter(printer_handle, 2).get("pDevMode")
        if not mode:
            raise RuntimeError("Der ausgewÃ¤hlte Druckertreiber stellt keine DEVMODE-Druckeinstellungen bereit.")
        if sides != "one-sided" and not mode.Fields & win32con.DM_DUPLEX:
            raise RuntimeError("Der ausgewÃ¤hlte Drucker unterstÃ¼tzt laut Treiber keinen Duplexdruck.")
        mode.Fields |= win32con.DM_PAPERSIZE | win32con.DM_ORIENTATION
        if tray_value is not None:
            mode.Fields |= win32con.DM_DEFAULTSOURCE
        mode_buffer = _windows_devmode_buffer(mode, tray_value, sides)
    finally:
        win32print.ClosePrinter(printer_handle)

    create_dc = ctypes.windll.gdi32.CreateDCW
    create_dc.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p]
    create_dc.restype = ctypes.c_void_p
    hdc = create_dc("WINSPOOL", printer["id"], None, ctypes.byref(mode_buffer))
    if not hdc:
        raise ctypes.WinError(ctypes.get_last_error())
    
    dc = None
    document_started = False
    try:
        dc = win32ui.CreateDCFromHandle(hdc)
        dpi_x = dc.GetDeviceCaps(win32con.LOGPIXELSX)
        dpi_y = dc.GetDeviceCaps(win32con.LOGPIXELSY)
        paper_width = dc.GetDeviceCaps(win32con.PHYSICALWIDTH)
        paper_height = dc.GetDeviceCaps(win32con.PHYSICALHEIGHT)
        offset_x = dc.GetDeviceCaps(win32con.PHYSICALOFFSETX)
        offset_y = dc.GetDeviceCaps(win32con.PHYSICALOFFSETY)
        
        if min(dpi_x, dpi_y, paper_width, paper_height) <= 0:
            raise RuntimeError("Der Druckertreiber meldet ungÃ¼ltige A4-DruckmaÃŸe.")
            
        expected_width = round(layout.sheet_width_mm * dpi_x / 25.4)
        expected_height = round(layout.sheet_height_mm * dpi_y / 25.4)
        
        if abs(paper_width - expected_width) > round(dpi_x * 3 / 25.4) or abs(paper_height - expected_height) > round(dpi_y * 3 / 25.4):
            raise RuntimeError("Der Druckertreiber hat A4 Hochformat nicht Ã¼bernommen. Bitte A4 als Papierformat am Drucker auswÃ¤hlen.")
        
        page = create_print_image(motif_map, slots, layout, test_print, dpi=300)
        dib = ImageWin.Dib(page)
        destination = (
            -offset_x,
            -offset_y,
            round(paper_width - offset_x),
            round(paper_height - offset_y),
        )
        dc.StartDoc("Avery Zweckform 4781")
        document_started = True
        dc.StartPage()
        dib.draw(hdc, destination)
        dc.EndPage()
        dc.EndDoc()
        document_started = False
    except Exception as exc:
        if document_started and dc is not None:
            dc.AbortDoc()
        if isinstance(exc, RuntimeError):
            raise
        raise RuntimeError(f"Der Windows-Druckertreiber konnte den Druckauftrag nicht ausfÃ¼hren: {exc}") from exc
    finally:
        if dc is not None:
            dc.DeleteDC()


def print_pdf(path: str, printer: dict[str, Any], sides: str = "one-sided") -> None:
    if printer.get("platform") == "cups":
        lp = shutil.which("lp")
        if not lp:
            raise RuntimeError("Der CUPS-Druckbefehl lp ist nicht verfÃ¼gbar.")
        args = [lp, "-d", printer["id"], "-o", "media=A4", "-o", f"sides={sides}"]
        if printer.get("tray_option") and printer.get("selected_tray") is not None:
            args.extend(["-o", f'{printer["tray_option"]}={printer["selected_tray"]}'])
        args.append(path)
        result = subprocess.run(args, capture_output=True, text=True, timeout=60, check=False)
        if result.returncode != 0:
            raise RuntimeError((result.stderr or result.stdout or "CUPS hat den Druckauftrag abgelehnt.").strip())
        return
    if printer.get("platform") == "windows":
        raise RuntimeError("Windows-DruckauftrÃ¤ge mÃ¼ssen direkt Ã¼ber den Druckertreiber gesendet werden.")
    raise RuntimeError("FÃ¼r dieses Betriebssystem ist kein Druckweg eingerichtet.")


class LabelApp:
    def __init__(self) -> None:
        self.layout = SheetLayout()
        self.motif_path: Path | None = None
        self.image_bytes: bytes | None = None
        self.image_size: tuple[int, int] | None = None
        self.printers = get_printers()

    def get_initial_state(self) -> dict[str, Any]:
        existing_default = DEFAULT_IMAGE_DIR if DEFAULT_IMAGE_DIR.is_dir() else APP_DIR
        directory_message = None
        if not DEFAULT_IMAGE_DIR.is_dir():
            directory_message = (
                f"Der Netzwerkordner {DEFAULT_IMAGE_DIR} ist nicht erreichbar; "
                "die Dateiauswahl startet stattdessen im Projektordner."
            )
        preferred_printer = next(
            (printer for printer in self.printers if "iR-ADV" in printer["name"]),
            self.printers[0] if self.printers else None,
        )
        return {
            "layout": asdict(self.layout),
            "defaultDirectory": str(DEFAULT_IMAGE_DIR),
            "pickerDirectory": str(existing_default),
            "defaultDirectoryExists": DEFAULT_IMAGE_DIR.is_dir(),
            "motifPath": None,
            "imageData": None,
            "imageSize": None,
            "printers": self.printers,
            "selectedPrinter": preferred_printer["id"] if preferred_printer else None,
            "message": directory_message,
            "version": APP_VERSION,
        }

    def check_updates(self) -> dict[str, Any]:
        """PrÃ¼ft online auf eine neuere Version."""
        if not requests:
            return {"status": "offline", "version": APP_VERSION}

        try:
            response = requests.get(UPDATE_URL, timeout=4)
            if response.status_code == 200:
                data = response.json()
                latest = data.get("version", APP_VERSION)
                # Einfacher String-Vergleich fÃ¼r SemVer (1.0.0 > 0.9.0)
                if latest > APP_VERSION:
                    return {
                        "status": "available",
                        "latest_version": latest,
                        "current_version": APP_VERSION,
                        "url": data.get("url"),
                        "download_url": data.get("download_url"),
                    }
                return {"status": "up_to_date", "version": APP_VERSION}
            return {"status": "offline", "version": APP_VERSION}
        except Exception:
            return {"status": "offline", "version": APP_VERSION}

    def perform_update(self, download_url: str) -> bool:
        """LÃ¤dt das Update herunter, entpackt es und startet die App neu."""
        if not requests:
            return False
            
        try:
            # 1. Download
            response = requests.get(download_url, stream=True, timeout=30)
            if response.status_code != 200:
                return False
                
            import time
            temp_dir = Path(tempfile.gettempdir()) / f"etiketten_update_{int(time.time())}"
            temp_dir.mkdir(parents=True, exist_ok=True)
            zip_path = temp_dir / "update.zip"
            
            with open(zip_path, "wb") as f:
                for chunk in response.iter_content(chunk_size=8192):
                    f.write(chunk)
            
            # 2. Extract
            import zipfile
            extract_path = temp_dir / "extracted"
            with zipfile.ZipFile(zip_path, "r") as z:
                z.extractall(extract_path)
            
            # GitHub Zips haben meist einen Unterordner (z.B. Repo-Name-main)
            subdirs = [d for d in extract_path.iterdir() if d.is_dir()]
            source_path = subdirs[0] if subdirs else extract_path
            
            # 3. Create Updater Script (Windows specific for now as requested)
            if sys.platform == "win32":
                updater_bat = temp_dir / "updater.bat"
                # Wir nutzen xcopy /E /I /Y um alles zu kopieren
                # /E kopiert Verzeichnisse und Unterverzeichnisse, einschlieÃŸlich leerer.
                # /I Wenn das Ziel nicht vorhanden ist und mehrere Dateien kopiert werden, wird angenommen, dass das Ziel ein Verzeichnis ist.
                # /Y UnterdrÃ¼ckt die Aufforderung zur BestÃ¤tigung, dass eine vorhandene Zieldatei Ã¼berschrieben werden soll.
                
                bat_content = f"""@echo off
timeout /t 2 /nobreak > nul
xcopy /E /I /Y "{source_path}\\*" "{APP_DIR}\\"
start "" /d "{APP_DIR}" pythonw main.py
(goto) 2>nul & del "%~f0"
"""
                updater_bat.write_text(bat_content, encoding="cp850") # Windows Batch encoding
                
                # Start updater and exit
                subprocess.Popen(["cmd.exe", "/c", str(updater_bat)], shell=True)
                os._exit(0)
            else:
                # Linux/Unix (CUPS path)
                updater_sh = temp_dir / "updater.sh"
                sh_content = f"""#!/bin/bash
sleep 2
cp -r {source_path}/* {APP_DIR}/
python3 {APP_DIR}/main.py &
rm -- "$0"
"""
                updater_sh.write_text(sh_content)
                os.chmod(updater_sh, 0o755)
                subprocess.Popen([str(updater_sh)], shell=True)
                os._exit(0)
                
            return True
        except Exception as e:
            print(f"Update failed: {e}")
            return False

    def choose_motif(self, xcf_only: bool = False, allow_multiple: bool = False) -> dict[str, Any]:
        if webview is None or not webview.windows:
            raise RuntimeError("Der Dateidialog ist nur in der Desktop-Anwendung verfÃ¼gbar.")
        start = DEFAULT_IMAGE_DIR if DEFAULT_IMAGE_DIR.is_dir() else APP_DIR
        file_types = ("GIMP Dateien (*.xcf)",) if xcf_only else (
            "GIMP Dateien (*.xcf)",
            "Bilddateien (*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.tif;*.tiff)",
            "Alle Dateien (*.*)",
        )
        selection = webview.windows[0].create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=allow_multiple,
            directory=str(start),
            file_types=file_types,
        )
        if not selection:
            return {"cancelled": True}
        
        results = []
        for s in selection:
            path = Path(s).resolve()
            try:
                data, size = render_motif(path)
                encoded = base64.b64encode(data).decode("ascii")
                results.append({
                    "path": str(path),
                    "size": list(size),
                    "dataUrl": f"data:image/png;base64,{encoded}",
                    "name": path.name
                })
            except Exception as e:
                # Skip failed ones or report error? Let's at least try to return what we got
                print(f"Error rendering {path}: {e}")
                
        if not results:
            return {"cancelled": True}
            
        return {
            "cancelled": False,
            "multiple": allow_multiple,
            "results": results if allow_multiple else results[0]
        }

    def set_layout(self, updates: dict[str, Any]) -> dict[str, Any]:
        allowed = {"offset_x_mm", "offset_y_mm"}
        if not isinstance(updates, dict) or set(updates) - allowed:
            raise ValueError("UngÃ¼ltige Rastereinstellung.")
        updated = asdict(self.layout)
        for key, value in updates.items():
            updated[key] = float(value)
        candidate = SheetLayout(**updated)
        candidate.validate()
        self.layout = candidate
        return asdict(self.layout)

    def refresh_printers(self) -> list[dict[str, Any]]:
        self.printers = get_printers()
        return self.printers

    def print_sheet(
        self,
        printer_id: str | None,
        test_print: bool = False,
        tray_value: str | int | None = None,
        sides: str = "one-sided",
        motif_list: list[dict[str, Any]] | None = None,
        slots: list[str | None] | None = None,
    ) -> dict[str, Any]:
        if not self.printers:
            raise RuntimeError("Es wurde kein verfÃ¼gbarer Drucker gefunden.")
        printer = next((item for item in self.printers if item["id"] == printer_id), None)
        if not printer:
            raise ValueError("Der ausgewÃ¤hlte Drucker ist nicht mehr verfÃ¼gbar. Bitte aktualisiere die Druckerliste.")
        if tray_value is not None:
            tray = next((item for item in printer.get("trays", []) if str(item["value"]) == str(tray_value)), None)
            if not tray:
                raise ValueError("Das ausgewÃ¤hlte Papierfach ist fÃ¼r diesen Drucker nicht mehr verfÃ¼gbar.")
            printer = {**printer, "selected_tray": tray["value"]}
        if sides not in printer.get("sides_options", ["one-sided"]):
            raise ValueError("Die gewÃ¤hlte Simplex-/Duplex-Einstellung wird von diesem Drucker nicht unterstÃ¼tzt.")
        
        # Prepare motif mapping
        motif_map = {}
        if motif_list:
            for m in motif_list:
                mid = m["id"]
                mpath = Path(m["path"])
                # We could cache this, but let's just re-render/load for safety
                mbytes, _ = render_motif(mpath)
                motif_map[mid] = mbytes
        elif not test_print and self.image_bytes:
            # Fallback for single motif legacy if called differently
            motif_map["default"] = self.image_bytes
            if not slots:
                slots = ["default"] * 12
        
        if not test_print and not motif_map:
            raise ValueError("Bitte wÃ¤hle zuerst mindestens ein Motiv aus.")
        
        if not slots:
            slots = [None] * 12

        if printer["platform"] == "windows":
            print_windows(motif_map, slots, self.layout, printer, test_print, printer.get("selected_tray"), sides)
            return {"ok": True, "testPrint": test_print, "printer": printer["name"], "sides": sides}
        
        pdf_path = create_pdf(motif_map, slots, self.layout, test_print)
        try:
            print_pdf(pdf_path, printer, sides)
        finally:
            try:
                os.unlink(pdf_path)
            except OSError:
                pass
        return {"ok": True, "testPrint": test_print, "printer": printer["name"], "sides": sides}


def main() -> None:
    if webview is None:
        raise SystemExit("pywebview fehlt. Installiere die AbhÃ¤ngigkeiten mit: python -m pip install -r requirements.txt")
    api = LabelApp()
    window = webview.create_window(
        "Avery 4781 â€“ Etikettendruck",
        str(APP_DIR / "ui" / "index.html"),
        js_api=api,
        width=1180,
        height=800,
        min_size=(920, 680),
        background_color="#101317",
    )
    webview.start(debug=False, http_server=False)


if __name__ == "__main__":
    main()
