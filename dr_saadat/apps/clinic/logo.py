"""Only persist newly encoded pixels. Never use client names as paths."""

import base64
import binascii
import re
from io import BytesIO

from PIL import Image
from rest_framework import serializers


class ClinicLogoField(serializers.Field):
    def to_representation(self, value: bytes | None) -> str | None:
        return "data:image/png;base64," + base64.b64encode(value).decode() if value else None

    def to_internal_value(self, value: object) -> bytes:
        if value == {"remove": True}:
            return b""
        invalid = serializers.ValidationError(
            "تصویر معتبر PNG، JPEG یا WebP تا یک مگابایت و ۲۰۴۸ پیکسل انتخاب کنید."
        )
        if not isinstance(value, dict) or set(value) != {"name", "data"}:
            raise invalid
        name, data = value["name"], value["data"]
        if not isinstance(name, str) or not re.fullmatch(
            r"[^./\\:\x00-\x1f]{1,120}\.(png|jpe?g|webp)", name, re.I
        ):
            raise invalid
        ext = name.rsplit(".", 1)[1].lower()
        fmt = "jpeg" if ext == "jpg" else ext
        prefix = f"data:image/{fmt};base64,"
        if not isinstance(data, str) or len(data) > 1_400_000 or not data.startswith(prefix):
            raise invalid
        try:
            raw = base64.b64decode(data[len(prefix) :], validate=True)
            if len(raw) > 1024 * 1024:
                raise invalid
            with Image.open(BytesIO(raw), formats=[fmt.upper()]) as source:
                if max(source.size) > 2048 or getattr(source, "is_animated", False):
                    raise invalid
                source.verify()
            with Image.open(BytesIO(raw), formats=[fmt.upper()]) as source:
                pixels = source.convert("RGBA")
                pixels.info.clear()
                pixels.thumbnail((384, 384), Image.Resampling.LANCZOS)
                output = BytesIO()
                pixels.save(output, format="PNG")
                return output.getvalue()
        except (
            OSError,
            ValueError,
            SyntaxError,
            Image.DecompressionBombError,
            binascii.Error,
        ) as exc:
            raise invalid from exc
