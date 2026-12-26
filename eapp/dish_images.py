"""Kiểm tra và lưu ảnh món; tên tệp do máy chủ tạo."""
from io import BytesIO
from pathlib import Path
import secrets
import warnings

from flask import current_app
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 16_000_000


def image_directory():
    return Path(current_app.config.get("DISH_IMAGE_DIR") or
                Path(current_app.static_folder) / "uploads" / "dishes")


def save_image(upload, required=False):
    if not upload or not upload.filename:
        if required:
            raise ValueError("Vui lòng chọn hình ảnh cho món mới.")
        return None
    data=upload.stream.read(MAX_IMAGE_BYTES+1)
    if len(data)>MAX_IMAGE_BYTES:
        raise ValueError("Ảnh món phải có dung lượng tối đa 5 MB.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error",Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as source:
                if source.format not in ("JPEG","PNG","WEBP"):
                    raise ValueError("Chọn ảnh JPG, PNG hoặc WebP.")
                if source.width*source.height>MAX_IMAGE_PIXELS:
                    raise ValueError("Ảnh quá lớn. Chọn ảnh tối đa 16 triệu điểm ảnh.")
                source.load()
                photo=ImageOps.exif_transpose(source).convert("RGB")
                photo.thumbnail((1600,1600))
                output=BytesIO()
                photo.save(output,format="WEBP",quality=85)
    except (UnidentifiedImageError,OSError,Image.DecompressionBombError,Image.DecompressionBombWarning) as exc:
        raise ValueError("Tệp không phải ảnh hợp lệ hoặc ảnh đã bị hỏng.") from exc
    directory=image_directory()
    directory.mkdir(parents=True,exist_ok=True)
    filename=secrets.token_hex(16)+".webp"
    path=directory/filename
    try:
        path.write_bytes(output.getvalue())
    except OSError:
        path.unlink(missing_ok=True)
        raise
    return filename


def discard_image(filename):
    if filename:
        (image_directory()/filename).unlink(missing_ok=True)
