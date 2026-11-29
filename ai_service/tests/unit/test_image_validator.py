"""TF-01, TF-02 (B9 F2): ImageValidator and the pose-landmark to person mapping."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ai_service.adapters.person_detector import FULL_BODY, to_box
from ai_service.domain.images import (
    MAX_BYTES,
    NO_PERSON,
    NOT_FULL_BODY,
    SEVERAL_PEOPLE,
    ImageRejected,
    ImageValidator,
    PersonBox,
)
from ai_service.eval.fake_tryon import ONE_PERSON, FakePersonDetector
from tests.images import CAMERA_MODEL, GPS_IFD, opened, picture


def validator(people: list[PersonBox] | None = None) -> ImageValidator:
    return ImageValidator(FakePersonDetector(people))


def rejected(call, *args) -> ImageRejected:
    with pytest.raises(ImageRejected) as exc:
        call(*args)
    return exc.value


@pytest.mark.parametrize(
    ("kind", "content_type"),
    [("JPEG", "image/jpeg"), ("PNG", "image/png"), ("WEBP", "image/webp")],
)
def test_tf01_accepted_formats(kind: str, content_type: str) -> None:
    assert validator().content_type(picture(kind)) == content_type


@pytest.mark.parametrize("data", [b"", b"not an image", picture("GIF"), picture("BMP")])
def test_tf01_other_files_are_unsupported(data: bytes) -> None:
    assert rejected(validator().content_type, data).code == "UNSUPPORTED_FILE_TYPE"


def test_tf01_size_limits() -> None:
    too_big = picture() + b"\0" * MAX_BYTES
    assert rejected(validator().content_type, too_big).code == "FILE_TOO_LARGE"
    huge_pixels = picture("PNG", size=(8000, 6000))
    assert rejected(validator().content_type, huge_pixels).code == "FILE_TOO_LARGE"


@pytest.mark.parametrize(
    ("people", "reason"),
    [
        ([], NO_PERSON),
        ([ONE_PERSON, ONE_PERSON], SEVERAL_PEOPLE),
        ([PersonBox(0, 0, 1, 1, full_body=False)], NOT_FULL_BODY),
    ],
)
def test_tf01_person_rules(people, reason: str) -> None:
    error = rejected(validator(people).validate_person, picture())
    assert (error.code, error.detail) == ("INVALID_PERSON_PHOTO", reason)


def test_tf01_one_whole_person_passes() -> None:
    validator().validate_person(picture())


@pytest.mark.parametrize("kind", ["JPEG", "PNG", "WEBP"])
def test_tf02_metadata_is_removed(kind: str) -> None:
    original = picture(kind, metadata=True)
    assert opened(original).getexif()[CAMERA_MODEL] == "SecretPhone 12"
    clean = validator().strip_metadata(original)
    exif = opened(clean).getexif()
    assert dict(exif) == {} and exif.get_ifd(GPS_IFD) == {}
    assert b"SecretPhone" not in clean
    assert opened(clean).format == kind


def test_tf02_exif_orientation_is_applied_before_it_is_dropped() -> None:
    sideways = picture(size=(240, 120), orientation=6)  # rotate 90 degrees to show
    clean = validator().strip_metadata(sideways)
    assert opened(clean).size == (120, 240)


def landmarks(visibility: float = 0.9, **overrides):
    points = [SimpleNamespace(x=0.5, y=i / 33, visibility=visibility) for i in range(33)]
    for index, changes in overrides.items():
        points[int(index.removeprefix("p"))].__dict__.update(changes)
    return points


def test_tf01_full_body_needs_shoulders_hips_and_ankles() -> None:
    assert to_box(landmarks()).full_body
    for index in FULL_BODY:
        assert not to_box(landmarks(**{f"p{index}": {"visibility": 0.2}})).full_body
    assert not to_box(landmarks(p27={"y": 1.2})).full_body  # feet outside the frame
    assert to_box(landmarks(p0={"visibility": 0.0})).full_body  # the face may be hidden
