"""Check and store the files that the staff uploads."""

import os
from uuid import uuid4

from flask import current_app
from flask_babel import gettext as _
from PIL import Image, ImageOps

MAX_IMAGE_SIZE = (1600, 1600)


class UploadError(Exception):
    """The file is not valid. The message is safe to show."""


def upload_folder():
    return os.path.join(current_app.instance_path, "uploads")


def _new_path(extension):
    os.makedirs(upload_folder(), exist_ok=True)
    filename = f"{uuid4().hex}.{extension}"
    return filename, os.path.join(upload_folder(), filename)


def save_image(file):
    """Store a photo as WebP and return its name, width and height.

    The new file holds no EXIF data: a phone writes the GPS position there.
    """
    try:
        image = ImageOps.exif_transpose(Image.open(file.stream))
        image.thumbnail(MAX_IMAGE_SIZE)
        image = image.convert("RGBA" if image.has_transparency_data else "RGB")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise UploadError(
            _("This file is not an image we can read. Use a JPG, PNG or WebP file.")
        ) from error
    filename, path = _new_path("webp")
    image.save(path, "WEBP", quality=82)
    return filename, image.width, image.height


def save_logo(file):
    """Store a logo. An SVG stays a vector; any other image becomes WebP."""
    if file.filename.lower().endswith(".svg"):
        return _save_checked(file, "svg", lambda data: b"<svg" in data)
    return save_image(file)[0]


def save_document(file):
    return _save_checked(file, "pdf", lambda data: data.startswith(b"%PDF-"))


def save_font(file):
    return _save_checked(file, "woff2", lambda data: data.startswith(b"wOF2"))


def _save_checked(file, extension, is_valid):
    data = file.read()
    if not is_valid(data):
        raise UploadError(
            _("This file is not a valid %(type)s file.", type=extension.upper())
        )
    filename, path = _new_path(extension)
    with open(path, "wb") as target:
        target.write(data)
    return filename


def delete_file(filename):
    if filename:
        try:
            os.remove(os.path.join(upload_folder(), filename))
        except FileNotFoundError:
            pass
