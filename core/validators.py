from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator

MAX_IMAGE_BYTES = 5 * 1024 * 1024
image_extension = FileExtensionValidator(["jpg", "jpeg", "png", "webp", "gif"])  # no SVG: it can carry scripts


def validate_image_size(f):
    if f.size > MAX_IMAGE_BYTES:
        raise ValidationError("Images can be up to 5 MB.")


IMAGE_VALIDATORS = [image_extension, validate_image_size]
