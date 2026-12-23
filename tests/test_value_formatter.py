"""Unit tests for PdfValueFormatter."""

import pytest

from pdf_probe.values import PdfValueFormatter

pytestmark = pytest.mark.unit


class TestHumanize:
    def test_none(self):
        assert PdfValueFormatter.humanize(None) is None

    def test_bool(self):
        assert PdfValueFormatter.humanize(True) == "Yes"
        assert PdfValueFormatter.humanize(False) == "No"

    def test_number(self):
        assert PdfValueFormatter.humanize(42) == "42"
        assert PdfValueFormatter.humanize(3.14) == "3.14"

    def test_string(self):
        assert PdfValueFormatter.humanize("hello") == "hello"
        assert PdfValueFormatter.humanize("  hello  world  ") == "hello world"

    def test_list(self):
        assert PdfValueFormatter.humanize([1, 2, 3]) == "1, 2, 3"

    def test_dict_xdefault(self):
        assert PdfValueFormatter.humanize({"x-default": "value"}) == "value"

    def test_empty_dict_is_none(self):
        assert PdfValueFormatter.humanize({}) is None


class TestPickFirst:
    def test_first_non_null_value(self):
        assert PdfValueFormatter.pick_first(None, "value", "other") == "value"
        assert PdfValueFormatter.pick_first(None, None, "value") == "value"

    def test_all_none(self):
        assert PdfValueFormatter.pick_first(None, None, None) is None


class TestCountEntries:
    def test_none(self):
        assert PdfValueFormatter.count_entries(None) == 0

    def test_list(self):
        assert PdfValueFormatter.count_entries([1, 2, 3]) == 3

    def test_string(self):
        assert PdfValueFormatter.count_entries("hello") == 5


class TestFormatDate:
    def test_plain_pdf_date(self):
        assert PdfValueFormatter.format_date("D:20240115120000") == "2024-01-15T12:00:00"

    def test_utc_pdf_date(self):
        assert PdfValueFormatter.format_date("D:20240115120000Z") == "2024-01-15T12:00:00+00:00"

    def test_offset_pdf_date(self):
        assert (
            PdfValueFormatter.format_date("D:20240115120000+02'00") == "2024-01-15T12:00:00+02:00"
        )

    def test_non_date_passthrough(self):
        assert PdfValueFormatter.format_date("not a date") == "not a date"


class TestDecodeBytes:
    def test_utf8_text(self):
        result = PdfValueFormatter.decode_bytes("héllo".encode())
        assert result["text"] == "héllo"
        assert result["type"] == "bytes"


class TestGetMappingValue:
    def test_returns_first_present_key(self):
        assert PdfValueFormatter.get_mapping_value({"a": 1, "b": 2}, "c", "b") == 2

    def test_non_dict_returns_none(self):
        assert PdfValueFormatter.get_mapping_value(None, "a") is None


class TestNormalize:
    def test_self_referential_dict_is_short_circuited(self):
        cyclic: dict = {"name": "root"}
        cyclic["self"] = cyclic

        result = PdfValueFormatter.normalize(cyclic)

        assert result["self"] == "<already-shown-elsewhere>"

    def test_shared_object_reached_from_many_branches_is_not_reexpanded(self):
        # Mirrors a PDF where many pages all reference the same resource
        # (e.g. a font) rather than each holding their own copy. Dedup must
        # be global, not per-path, or fan-out across branches that all
        # reach the same object makes traversal blow up combinatorially.
        shared = {"kind": "font"}
        branches = [{"resources": shared, "index": i} for i in range(200)]
        root = {"pages": branches}

        result = PdfValueFormatter.normalize(root)

        resources_seen = [branch["resources"] for branch in result["pages"]]
        assert resources_seen[0] == {"kind": "font"}
        assert all(entry == "<already-shown-elsewhere>" for entry in resources_seen[1:])
