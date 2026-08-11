from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pypdf import PdfReader

from local_stamp_app.engine import StampEngine
from tests.fixtures import BUYER_NAME, SELLER_NAME, create_fixture_app, make_pdf


class FixedTemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp_app = tempfile.TemporaryDirectory()
        cls.app_dir = Path(cls.temp_app.name)
        create_fixture_app(cls.app_dir)
        cls.contract = cls.app_dir / "contract.pdf"
        cls.invoice = cls.app_dir / "invoice.pdf"
        make_pdf(cls.contract, "contract")
        make_pdf(cls.invoice, "invoice")
        cls.engine = StampEngine(cls.app_dir)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temp_app.cleanup()

    def test_contract_analysis(self) -> None:
        result = self.engine.analyze(self.contract)
        self.assertEqual(result.template.document_type, "contract")
        self.assertEqual(result.parties["seller"].name, SELLER_NAME)
        self.assertEqual(result.parties["buyer"].name, BUYER_NAME)
        self.assertEqual(len(result.planned_stamps), 2)
        self.assertFalse(result.warnings)

    def test_invoice_analysis(self) -> None:
        result = self.engine.analyze(self.invoice)
        self.assertEqual(result.template.document_type, "invoice")
        self.assertEqual(result.parties["seller"].name, SELLER_NAME)
        self.assertEqual(result.parties["buyer"].name, BUYER_NAME)
        self.assertEqual(len(result.planned_stamps), 1)
        self.assertFalse(result.warnings)

    def test_export_preserves_page_count(self) -> None:
        result = self.engine.analyze(self.contract)
        with tempfile.TemporaryDirectory() as temp_dir:
            destination = Path(temp_dir) / "contract_stamped.pdf"
            self.engine.export(result, destination)
            self.assertTrue(destination.is_file())
            self.assertEqual(
                len(PdfReader(str(destination)).pages),
                len(PdfReader(str(self.contract)).pages),
            )


if __name__ == "__main__":
    unittest.main()
