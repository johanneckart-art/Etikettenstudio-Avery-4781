import io
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from main import LabelApp, SheetLayout, create_pdf, create_print_image, print_pdf
from webview.util import parse_file_type


class SheetLayoutTests(unittest.TestCase):
    def test_native_file_picker_filters_are_valid(self):
        self.assertEqual(parse_file_type("GIMP Dateien (*.xcf)"), ("GIMP Dateien", "*.xcf"))
        self.assertEqual(parse_file_type("Bilddateien (*.png;*.jpg;*.jpeg)"), ("Bilddateien", "*.png;*.jpg;*.jpeg"))

    @patch("main.get_printers")
    def test_initial_state_selects_canon_ir_adv_3530(self, get_printers):
        get_printers.return_value = [
            {"id": "First", "name": "First", "trays": []},
            {"id": "Canon", "name": "iR-ADV C3530", "trays": []},
        ]
        self.assertEqual(LabelApp().get_initial_state()["selectedPrinter"], "Canon")

    def test_default_layout_has_twelve_slots(self):
        layout = SheetLayout()
        layout.validate()
        self.assertEqual(len(layout.slots()), 12)
        self.assertEqual(layout.slots()[0], (8.0, 21.6))
        self.assertAlmostEqual(layout.slots()[-1][1] + layout.label_height_mm, 275.4)

    def test_offset_outside_a4_is_rejected(self):
        layout = SheetLayout(offset_x_mm=9)
        with self.assertRaisesRegex(ValueError, "außerhalb"):
            layout.validate()

    def test_non_finite_offset_is_rejected(self):
        layout = SheetLayout(offset_x_mm=float("nan"))
        with self.assertRaisesRegex(ValueError, "Zahlen"):
            layout.validate()

    def test_test_print_creates_a4_pdf(self):
        path = create_pdf(None, SheetLayout(), test_print=True)
        try:
            self.assertTrue(Path(path).is_file())
            self.assertGreater(Path(path).stat().st_size, 500)
        finally:
            Path(path).unlink(missing_ok=True)

    def test_motif_is_rendered_into_pdf(self):
        image_data = io.BytesIO()
        Image.new("RGB", (240, 100), "green").save(image_data, format="PNG")
        path = create_pdf(image_data.getvalue(), SheetLayout())
        try:
            self.assertTrue(Path(path).is_file())
            self.assertGreater(Path(path).stat().st_size, 1000)
        finally:
            Path(path).unlink(missing_ok=True)

    def test_windows_raster_places_motif_at_physical_label_position(self):
        image_data = io.BytesIO()
        Image.new("RGB", (4, 4), "red").save(image_data, format="PNG")
        page = create_print_image(image_data.getvalue(), SheetLayout(), test_print=False, dpi=25.4)
        self.assertEqual(page.size, (210, 297))
        self.assertEqual(page.getpixel((8, 22)), (255, 0, 0))
        self.assertEqual(page.getpixel((0, 0)), (255, 255, 255))
        first_label_pixel = page.getpixel((8 + 48, 22 + 21))
        for x, y in SheetLayout().slots():
            center = (round(x) + 48, round(y) + 21)
            self.assertEqual(page.getpixel(center), first_label_pixel)

    @patch("main.subprocess.run")
    @patch("main.shutil.which", return_value="lp")
    def test_cups_print_sets_a4_simplex_and_selected_tray(self, _which, run):
        run.return_value = SimpleNamespace(returncode=0, stdout="", stderr="")
        print_pdf(
            "labels.pdf",
            {
                "platform": "cups",
                "id": "Office",
                "name": "Office",
                "tray_option": "InputSlot",
                "selected_tray": "Multipurpose",
            },
        )
        command = run.call_args.args[0]
        self.assertIn("media=A4", command)
        self.assertIn("sides=one-sided", command)
        self.assertIn("InputSlot=Multipurpose", command)

    @patch("main.print_windows")
    @patch("main.get_printers")
    def test_windows_job_receives_selected_tray_and_simplex(self, get_printers, print_windows):
        printer = {
            "id": "Office",
            "name": "Office",
            "trays": [{"name": "Mehrzweckfach", "value": 4}],
            "selected_tray": 4,
            "sides_options": ["one-sided"],
            "simplex_available": True,
            "platform": "windows",
        }
        get_printers.return_value = [printer]
        app = LabelApp()
        app.image_bytes = b"motif"
        app.print_sheet("Office", tray_value="4", sides="one-sided")
        print_windows.assert_called_once_with(
            b"motif",
            app.layout,
            {**printer, "selected_tray": 4},
            False,
            4,
            "one-sided",
        )


if __name__ == "__main__":
    unittest.main()
