from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from local_stamp_app.ui import BatchRecord, next_output_path


class BatchUtilityTests(unittest.TestCase):
    def test_record_is_ready_only_for_clean_analysis(self) -> None:
        record = BatchRecord(Path("sample.pdf"))
        self.assertFalse(record.ready)

    def test_output_path_does_not_overwrite_existing_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            source = output_dir / "合同.pdf"
            existing = output_dir / "合同_已盖章.pdf"
            existing.touch()
            result = next_output_path(source, output_dir)
            self.assertEqual(result.name, "合同_已盖章_2.pdf")

    def test_output_paths_are_unique_for_duplicate_stems(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            reserved: set[Path] = set()
            first = next_output_path(Path("A/发票.pdf"), output_dir, reserved)
            second = next_output_path(Path("B/发票.pdf"), output_dir, reserved)
            self.assertEqual(first.name, "发票_已盖章.pdf")
            self.assertEqual(second.name, "发票_已盖章_2.pdf")


if __name__ == "__main__":
    unittest.main()
