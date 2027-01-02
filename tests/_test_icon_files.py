"""Tests for reading image files at a given size, and Windows icon files in particular"""

import io
import os
import struct
import tempfile
from unittest import TestCase
from unittest.mock import patch

from gi.repository import GLib
from PIL import Image

from lutris.util.test_config import setup_test_environment

setup_test_environment()

from lutris.gui.widgets.utils import get_pixbuf_at_size  # noqa: E402

COLORS = {48: (255, 0, 0, 255), 256: (0, 0, 255, 255)}


class TestIconFiles(TestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.path = os.path.join(temp_dir.name, "icon.ico")

    def write_icon(self, *images):
        """Write an icon file with images of these sizes and formats, as "png" or "bmp" """
        entries, data = b"", b""
        for size, bitmap_format in images:
            buffer = io.BytesIO()
            Image.new("RGBA", (size, size), COLORS[size]).save(
                buffer, "ICO", sizes=[(size, size)], bitmap_format=bitmap_format
            )
            icon = buffer.getvalue()
            length, offset = struct.unpack("<II", icon[14:22])
            entries += icon[6:14] + struct.pack("<II", length, 6 + 16 * len(images) + len(data))
            data += icon[offset : offset + length]
        with open(self.path, "wb") as icon_file:
            icon_file.write(struct.pack("<HHH", 0, 1, len(images)) + entries + data)

    def assert_icon(self, color):
        pixbuf = get_pixbuf_at_size(self.path, (128, 128))
        self.assertEqual((pixbuf.get_width(), pixbuf.get_height()), (128, 128))
        self.assertEqual(tuple(pixbuf.get_pixels()[:4]), color)

    def test_largest_image_is_used_if_it_is_a_png(self):
        self.write_icon((256, "png"), (48, "bmp"))
        self.assert_icon(COLORS[256])

    def test_icon_with_only_a_png(self):
        self.write_icon((256, "png"))
        self.assert_icon(COLORS[256])

    def test_icon_without_a_png(self):
        self.write_icon((48, "bmp"))
        self.assert_icon(COLORS[48])

    def test_aspect_ratio_is_kept(self):
        Image.new("RGBA", (64, 32), (1, 2, 3, 255)).save(self.path, "ICO", sizes=[(64, 32)])
        pixbuf = get_pixbuf_at_size(self.path, (128, 128))
        self.assertEqual((pixbuf.get_width(), pixbuf.get_height()), (128, 64))

    def test_transparency_is_kept(self):
        image = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
        image.paste((0, 255, 0, 255), (64, 64, 192, 192))
        image.save(self.path, "ICO", sizes=[(256, 256)])
        pixbuf = get_pixbuf_at_size(self.path, (128, 128))
        pixels, stride = pixbuf.get_pixels(), pixbuf.get_rowstride()
        self.assertEqual(pixels[3], 0)  # the corner is transparent
        self.assertEqual(tuple(pixels[64 * stride + 64 * 4 :][:4]), (0, 255, 0, 255))  # the middle is not

    def test_icon_pillow_refuses_is_left_to_gdkpixbuf(self):
        self.write_icon((48, "bmp"))
        # Pillow raises DecompressionBombError for an image with over twice this many pixels
        with patch.object(Image, "MAX_IMAGE_PIXELS", 1000):
            self.assert_icon(COLORS[48])

    def test_other_formats_are_left_to_gdkpixbuf(self):
        # Pillow would turn this grey image white
        Image.new("I;16", (8, 8), 0x8000).save(self.path, "PNG")
        pixbuf = get_pixbuf_at_size(self.path, (128, 128))
        self.assertEqual((pixbuf.get_width(), pixbuf.get_height()), (128, 128))
        self.assertEqual(tuple(pixbuf.get_pixels()[:3]), (128, 128, 128))

    def test_unreadable_files_raise_an_error(self):
        with open(self.path, "wb") as icon_file:
            icon_file.write(b"not an image")
        with self.assertRaises(GLib.Error):
            get_pixbuf_at_size(self.path, (128, 128))
        with self.assertRaises(GLib.Error):
            get_pixbuf_at_size(self.path + ".missing", (128, 128))
