from __future__ import annotations

import hashlib
import io
import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pdfplumber
import pypdfium2 as pdfium
from PIL import Image
from pypdf import PdfReader, PdfWriter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


class StampAppError(RuntimeError):
    """A safe, user-facing processing error."""


@dataclass(frozen=True)
class Company:
    company_id: str
    name: str
    aliases: tuple[str, ...]
    stamp_path: Path
    stamp_sha256: str


@dataclass(frozen=True)
class Placement:
    role: str
    page: str | int
    x_ratio: float
    y_ratio: float
    width_ratio: float
    rotation: float = 0


@dataclass(frozen=True)
class Template:
    template_id: str
    document_type: str
    display_name: str
    page_width: float
    page_height: float
    size_tolerance: float
    anchors: tuple[str, ...]
    role_regions: dict[str, tuple[float, float, float, float]]
    placements: tuple[Placement, ...]


@dataclass(frozen=True)
class PlannedStamp:
    role: str
    company: Company
    placement: Placement


@dataclass(frozen=True)
class AnalysisResult:
    source_path: Path
    source_sha256: str
    template: Template
    parties: dict[str, Company]
    planned_stamps: tuple[PlannedStamp, ...]
    page_count: int
    warnings: tuple[str, ...]
    evidence: dict[str, str]

    @property
    def can_stamp(self) -> bool:
        return not self.warnings


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def normalize_name(value: str) -> str:
    return re.sub(r"[\s:：()（）\-—_]+", "", value).casefold()


class Config:
    def __init__(self, app_dir: Path):
        self.app_dir = app_dir
        self.companies = self._load_companies(app_dir / "config" / "companies.json")
        self.templates = self._load_templates(app_dir / "config" / "templates.json")

    def _resolve_path(self, value: str) -> Path:
        path = Path(value)
        if not path.is_absolute():
            path = self.app_dir / path
        return path.resolve()

    def _load_companies(self, path: Path) -> tuple[Company, ...]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise StampAppError(f"无法读取公司配置：{path}\n{exc}") from exc
        companies = []
        for item in data.get("companies", []):
            companies.append(
                Company(
                    company_id=item["id"],
                    name=item["name"],
                    aliases=tuple(item.get("aliases", [])),
                    stamp_path=self._resolve_path(item["stamp_path"]),
                    stamp_sha256=item.get("stamp_sha256", "").upper(),
                )
            )
        if not companies:
            raise StampAppError("公司配置为空，请至少配置一家公司。")
        return tuple(companies)

    def _load_templates(self, path: Path) -> tuple[Template, ...]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise StampAppError(f"无法读取模板配置：{path}\n{exc}") from exc
        templates = []
        for item in data.get("templates", []):
            templates.append(
                Template(
                    template_id=item["id"],
                    document_type=item["document_type"],
                    display_name=item["display_name"],
                    page_width=float(item["page_size"][0]),
                    page_height=float(item["page_size"][1]),
                    size_tolerance=float(item.get("size_tolerance", 4)),
                    anchors=tuple(item["anchors"]),
                    role_regions={
                        role: tuple(float(number) for number in region)
                        for role, region in item["role_regions"].items()
                    },
                    placements=tuple(
                        Placement(
                            role=placement["role"],
                            page=placement["page"],
                            x_ratio=float(placement["x_ratio"]),
                            y_ratio=float(placement["y_ratio"]),
                            width_ratio=float(placement["width_ratio"]),
                            rotation=float(placement.get("rotation", 0)),
                        )
                        for placement in item["placements"]
                    ),
                )
            )
        if not templates:
            raise StampAppError("模板配置为空。")
        return tuple(templates)


class StampEngine:
    def __init__(self, app_dir: Path):
        self.app_dir = app_dir.resolve()
        self.config = Config(self.app_dir)
        self.data_dir = self.app_dir / "data"
        self.preview_dir = self.data_dir / "previews"
        self.audit_path = self.data_dir / "audit.jsonl"

    def reload_config(self) -> None:
        self.config = Config(self.app_dir)

    def analyze(self, source_path: Path) -> AnalysisResult:
        source_path = source_path.resolve()
        if not source_path.is_file() or source_path.suffix.lower() != ".pdf":
            raise StampAppError("请选择有效的 PDF 文件。")

        try:
            reader = PdfReader(str(source_path))
        except Exception as exc:
            raise StampAppError(f"PDF 无法读取：{exc}") from exc
        if reader.is_encrypted:
            raise StampAppError("暂不处理加密 PDF。")
        if not reader.pages:
            raise StampAppError("PDF 没有页面。")

        first_page = reader.pages[0]
        page_width = float(first_page.mediabox.width)
        page_height = float(first_page.mediabox.height)
        words = self._extract_words(source_path, page_number=0)
        template = self._match_template(page_width, page_height, words)

        parties: dict[str, Company] = {}
        evidence: dict[str, str] = {}
        warnings: list[str] = []
        for role, region in template.role_regions.items():
            matches, region_text = self._match_company_in_region(
                words, region, page_width, page_height
            )
            evidence[role] = region_text
            if len(matches) == 1:
                parties[role] = matches[0]
            elif not matches:
                warnings.append(
                    f"未能在{self._role_name(role)}区域精确识别公司名称。"
                )
            else:
                names = "、".join(company.name for company in matches)
                warnings.append(
                    f"{self._role_name(role)}区域匹配到多家公司：{names}。"
                )

        planned: list[PlannedStamp] = []
        for placement in template.placements:
            company = parties.get(placement.role)
            if company is None:
                continue
            try:
                self._validate_stamp(company)
            except StampAppError as exc:
                warnings.append(str(exc))
                continue
            planned.append(
                PlannedStamp(
                    role=placement.role,
                    company=company,
                    placement=placement,
                )
            )

        if len(planned) != len(template.placements):
            warnings.append("盖章计划不完整，程序已禁止导出。")

        if planned and self._detect_existing_red_seal(
            source_path, reader, tuple(planned)
        ):
            warnings.append("目标区域疑似已经存在红色印章，请人工检查。")

        return AnalysisResult(
            source_path=source_path,
            source_sha256=sha256_file(source_path),
            template=template,
            parties=parties,
            planned_stamps=tuple(planned),
            page_count=len(reader.pages),
            warnings=tuple(dict.fromkeys(warnings)),
            evidence=evidence,
        )

    def create_preview(self, analysis: AnalysisResult) -> Path:
        if not analysis.can_stamp:
            raise StampAppError("当前识别结果存在风险，不能生成盖章预览。")
        self.preview_dir.mkdir(parents=True, exist_ok=True)
        preview_pdf = self.preview_dir / (
            f"{analysis.source_path.stem}_{analysis.source_sha256[:10]}_preview.pdf"
        )
        self._apply_plan(analysis, preview_pdf)
        return self.render_page(preview_pdf, "last")

    def export(self, analysis: AnalysisResult, destination: Path) -> Path:
        if not analysis.can_stamp:
            raise StampAppError("当前识别结果存在风险，不能导出。")
        destination = destination.resolve()
        if destination == analysis.source_path:
            raise StampAppError("不能覆盖原始 PDF，请选择新的文件名。")
        self._apply_plan(analysis, destination)
        reopened = PdfReader(str(destination))
        if len(reopened.pages) != analysis.page_count:
            raise StampAppError("输出 PDF 页数校验失败。")
        self._write_audit(analysis, destination)
        return destination

    def render_page(self, pdf_path: Path, page: str | int = "last") -> Path:
        self.preview_dir.mkdir(parents=True, exist_ok=True)
        document = pdfium.PdfDocument(str(pdf_path))
        if page == "last":
            index = len(document) - 1
        elif page == "first":
            index = 0
        else:
            index = int(page) - 1
        rendered = document[index].render(scale=1.6).to_pil().convert("RGB")
        output = self.preview_dir / f"{pdf_path.stem}_page-{index + 1}.png"
        rendered.save(output, "PNG")
        document.close()
        return output

    def _extract_words(self, path: Path, page_number: int) -> list[dict[str, Any]]:
        try:
            with pdfplumber.open(path) as pdf:
                page = pdf.pages[page_number]
                return page.extract_words(
                    x_tolerance=2,
                    y_tolerance=2,
                    keep_blank_chars=False,
                    use_text_flow=True,
                )
        except Exception as exc:
            raise StampAppError(f"无法提取 PDF 文字：{exc}") from exc

    def _match_template(
        self, width: float, height: float, words: list[dict[str, Any]]
    ) -> Template:
        tokens = {normalize_name(str(word["text"])) for word in words}
        matches: list[Template] = []
        for template in self.config.templates:
            size_ok = (
                abs(width - template.page_width) <= template.size_tolerance
                and abs(height - template.page_height) <= template.size_tolerance
            )
            anchors_ok = all(normalize_name(anchor) in tokens for anchor in template.anchors)
            if size_ok and anchors_ok:
                matches.append(template)
        if not matches:
            raise StampAppError(
                "文件不符合已配置的合同或发票固定模板，程序不会猜测盖章。"
            )
        if len(matches) > 1:
            raise StampAppError("文件同时匹配多个模板，请检查模板配置。")
        return matches[0]

    def _match_company_in_region(
        self,
        words: list[dict[str, Any]],
        region: tuple[float, float, float, float],
        page_width: float,
        page_height: float,
    ) -> tuple[list[Company], str]:
        x0_ratio, top_ratio, x1_ratio, bottom_ratio = region
        region_words = []
        for word in words:
            center_x = (float(word["x0"]) + float(word["x1"])) / 2
            center_top = (float(word["top"]) + float(word["bottom"])) / 2
            if (
                page_width * x0_ratio <= center_x <= page_width * x1_ratio
                and page_height * top_ratio <= center_top <= page_height * bottom_ratio
            ):
                region_words.append(str(word["text"]))

        normalized_words = {normalize_name(word) for word in region_words}
        # PDF extractors commonly split English company names at spaces.
        # Match the complete normalized name against the ordered region text,
        # while still requiring a unique configured company for the role.
        normalized_region_text = normalize_name(" ".join(region_words))
        matches: list[Company] = []
        for company in self.config.companies:
            candidates = (company.name, *company.aliases)
            if any(
                (normalized := normalize_name(name))
                and (
                    normalized in normalized_words
                    or normalized in normalized_region_text
                )
                for name in candidates
            ):
                matches.append(company)
        return matches, " | ".join(region_words)

    def _validate_stamp(self, company: Company) -> None:
        if not company.stamp_path.is_file():
            raise StampAppError(f"{company.name}的公章文件不存在。")
        actual_hash = sha256_file(company.stamp_path)
        if company.stamp_sha256 and actual_hash != company.stamp_sha256:
            raise StampAppError(f"{company.name}的公章哈希校验失败。")
        try:
            with Image.open(company.stamp_path) as image:
                if image.width < 100 or image.height < 100:
                    raise StampAppError(f"{company.name}的公章图片尺寸过小。")
        except OSError as exc:
            raise StampAppError(f"{company.name}的公章图片无法读取。") from exc

    def _apply_plan(self, analysis: AnalysisResult, destination: Path) -> None:
        reader = PdfReader(str(analysis.source_path))
        writer = PdfWriter()
        grouped: dict[int, list[PlannedStamp]] = {}
        for item in analysis.planned_stamps:
            index = self._page_index(len(reader.pages), item.placement.page)
            grouped.setdefault(index, []).append(item)

        for page_index, page in enumerate(reader.pages):
            page_stamps = grouped.get(page_index, [])
            if page_stamps:
                page_width = float(page.mediabox.width)
                page_height = float(page.mediabox.height)
                buffer = io.BytesIO()
                overlay = canvas.Canvas(buffer, pagesize=(page_width, page_height))
                for item in page_stamps:
                    placement = item.placement
                    with Image.open(item.company.stamp_path) as image:
                        aspect = image.height / image.width
                    width = page_width * placement.width_ratio
                    height = width * aspect
                    x = page_width * placement.x_ratio
                    y = page_height * placement.y_ratio
                    overlay.saveState()
                    overlay.translate(x + width / 2, y + height / 2)
                    overlay.rotate(placement.rotation)
                    overlay.drawImage(
                        ImageReader(str(item.company.stamp_path)),
                        -width / 2,
                        -height / 2,
                        width,
                        height,
                        mask="auto",
                    )
                    overlay.restoreState()
                overlay.save()
                buffer.seek(0)
                page.merge_page(PdfReader(buffer).pages[0])
            writer.add_page(page)

        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("wb") as stream:
            writer.write(stream)

    def _detect_existing_red_seal(
        self,
        source_path: Path,
        reader: PdfReader,
        planned: tuple[PlannedStamp, ...],
    ) -> bool:
        document = pdfium.PdfDocument(str(source_path))
        cache: dict[int, Image.Image] = {}
        try:
            for item in planned:
                page_index = self._page_index(len(reader.pages), item.placement.page)
                if page_index not in cache:
                    cache[page_index] = (
                        document[page_index].render(scale=1.2).to_pil().convert("RGB")
                    )
                image = cache[page_index]
                page_width = float(reader.pages[page_index].mediabox.width)
                page_height = float(reader.pages[page_index].mediabox.height)
                placement = item.placement
                with Image.open(item.company.stamp_path) as stamp:
                    stamp_aspect = stamp.height / stamp.width
                width_ratio = placement.width_ratio
                height_ratio = width_ratio * (page_width / page_height) * stamp_aspect
                left = max(0, int(image.width * placement.x_ratio))
                right = min(
                    image.width,
                    int(image.width * (placement.x_ratio + width_ratio)),
                )
                top = max(
                    0,
                    int(image.height * (1 - placement.y_ratio - height_ratio)),
                )
                bottom = min(
                    image.height,
                    int(image.height * (1 - placement.y_ratio)),
                )
                if right <= left or bottom <= top:
                    continue
                crop = image.crop((left, top, right, bottom))
                red = 0
                total = crop.width * crop.height
                pixels = (
                    crop.get_flattened_data()
                    if hasattr(crop, "get_flattened_data")
                    else crop.getdata()
                )
                for r, g, b in pixels:
                    if r >= 150 and r >= g * 1.45 and r >= b * 1.45:
                        red += 1
                if total and red / total >= 0.002:
                    return True
        finally:
            document.close()
        return False

    @staticmethod
    def _page_index(page_count: int, value: str | int) -> int:
        if value == "first":
            return 0
        if value == "last":
            return page_count - 1
        index = int(value) - 1
        if index < 0 or index >= page_count:
            raise StampAppError(f"盖章页码越界：{value}")
        return index

    @staticmethod
    def _role_name(role: str) -> str:
        return {"seller": "卖方", "buyer": "买方"}.get(role, role)

    def _write_audit(self, analysis: AnalysisResult, destination: Path) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        record = {
            "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
            "source_path": str(analysis.source_path),
            "source_sha256": analysis.source_sha256,
            "output_path": str(destination),
            "output_sha256": sha256_file(destination),
            "template_id": analysis.template.template_id,
            "document_type": analysis.template.document_type,
            "parties": {
                role: {
                    "company_id": company.company_id,
                    "name": company.name,
                    "stamp_sha256": sha256_file(company.stamp_path),
                }
                for role, company in analysis.parties.items()
            },
        }
        with self.audit_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
