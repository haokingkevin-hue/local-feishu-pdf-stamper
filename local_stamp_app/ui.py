from __future__ import annotations

import os
import subprocess
import sys
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from .engine import AnalysisResult, StampAppError, StampEngine


@dataclass
class BatchRecord:
    source_path: Path
    analysis: AnalysisResult | None = None
    error: str = ""
    preview_path: Path | None = None
    output_path: Path | None = None

    @property
    def ready(self) -> bool:
        return self.analysis is not None and self.analysis.can_stamp and not self.error


def next_output_path(
    source_path: Path, output_dir: Path, reserved: set[Path] | None = None
) -> Path:
    """Return a non-existing output path without overwriting another batch item."""
    reserved = reserved if reserved is not None else set()
    candidate = output_dir / f"{source_path.stem}_已盖章.pdf"
    counter = 2
    while candidate.exists() or candidate.resolve() in reserved:
        candidate = output_dir / f"{source_path.stem}_已盖章_{counter}.pdf"
        counter += 1
    reserved.add(candidate.resolve())
    return candidate


class StampApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("自动盖章助手（批量版）")
        self.geometry("1240x800")
        self.minsize(1040, 700)

        self.app_dir = (
            Path(sys.executable).resolve().parent
            if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parent.parent
        )
        self.engine = StampEngine(self.app_dir)
        self.records: dict[str, BatchRecord] = {}
        self.preview_photo: ImageTk.PhotoImage | None = None
        self.busy = False

        self.selection_var = tk.StringVar(value="尚未选择 PDF")
        self.status_var = tk.StringVar(
            value="请选择一个或多个合同、发票 PDF，然后点击“识别全部”。"
        )
        self._build_ui()

    def _build_ui(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        file_frame = ttk.LabelFrame(self, text="1. 选择文件", padding=12)
        file_frame.grid(row=0, column=0, sticky="ew", padx=14, pady=(14, 8))
        file_frame.columnconfigure(0, weight=1)
        ttk.Label(file_frame, textvariable=self.selection_var).grid(
            row=0, column=0, sticky="w"
        )
        self.choose_button = ttk.Button(
            file_frame, text="批量选择 PDF", command=self.choose_pdfs
        )
        self.choose_button.grid(row=0, column=1, padx=(8, 8))
        self.clear_button = ttk.Button(
            file_frame, text="清空列表", command=self.clear_records
        )
        self.clear_button.grid(row=0, column=2, padx=(0, 8))
        self.analyze_button = ttk.Button(
            file_frame, text="识别全部", command=self.analyze_all
        )
        self.analyze_button.grid(row=0, column=3)

        content = ttk.Panedwindow(self, orient=tk.VERTICAL)
        content.grid(row=1, column=0, sticky="nsew", padx=14, pady=8)

        result_frame = ttk.LabelFrame(content, text="2. 批量识别结果", padding=8)
        result_frame.rowconfigure(0, weight=1)
        result_frame.columnconfigure(0, weight=1)
        content.add(result_frame, weight=3)

        columns = ("status", "file", "type", "seller", "buyer", "note")
        self.result_tree = ttk.Treeview(
            result_frame,
            columns=columns,
            show="headings",
            height=10,
            selectmode="browse",
        )
        headings = {
            "status": "状态",
            "file": "文件名",
            "type": "类型",
            "seller": "卖方",
            "buyer": "买方",
            "note": "说明",
        }
        widths = {
            "status": 80,
            "file": 240,
            "type": 110,
            "seller": 220,
            "buyer": 210,
            "note": 310,
        }
        for column in columns:
            self.result_tree.heading(column, text=headings[column])
            self.result_tree.column(
                column,
                width=widths[column],
                minwidth=70,
                stretch=column in {"file", "seller", "buyer", "note"},
            )
        self.result_tree.grid(row=0, column=0, sticky="nsew")
        result_scroll = ttk.Scrollbar(
            result_frame, orient="vertical", command=self.result_tree.yview
        )
        result_scroll.grid(row=0, column=1, sticky="ns")
        self.result_tree.configure(yscrollcommand=result_scroll.set)
        self.result_tree.bind("<<TreeviewSelect>>", self._on_record_selected)

        preview_frame = ttk.LabelFrame(
            content, text="3. 所选文件的盖章预览", padding=8
        )
        preview_frame.rowconfigure(0, weight=1)
        preview_frame.columnconfigure(0, weight=1)
        content.add(preview_frame, weight=4)
        self.preview_label = ttk.Label(
            preview_frame,
            text="识别成功后，点击列表中的文件可查看盖章预览。",
            anchor="center",
        )
        self.preview_label.grid(row=0, column=0, sticky="nsew")

        bottom_frame = ttk.Frame(self, padding=(14, 8, 14, 14))
        bottom_frame.grid(row=2, column=0, sticky="ew")
        bottom_frame.columnconfigure(2, weight=1)
        ttk.Button(
            bottom_frame, text="打开公司配置", command=self.open_company_config
        ).grid(row=0, column=0, sticky="w")
        ttk.Button(
            bottom_frame, text="重新加载配置", command=self.reload_config
        ).grid(row=0, column=1, sticky="w", padx=8)
        ttk.Label(
            bottom_frame,
            textvariable=self.status_var,
            foreground="#2f5597",
            wraplength=700,
        ).grid(row=0, column=2, sticky="w", padx=8)
        self.export_button = ttk.Button(
            bottom_frame,
            text="确认并批量导出",
            command=self.export_batch,
            state="disabled",
        )
        self.export_button.grid(row=0, column=3, sticky="e")

    def choose_pdfs(self) -> None:
        selected = filedialog.askopenfilenames(
            title="选择一个或多个合同、发票 PDF",
            filetypes=[("PDF 文件", "*.pdf")],
        )
        if not selected:
            return
        paths = []
        seen: set[Path] = set()
        for value in selected:
            path = Path(value).resolve()
            if path not in seen:
                paths.append(path)
                seen.add(path)
        self._load_paths(paths)

    def _load_paths(self, paths: list[Path]) -> None:
        self.clear_records()
        for index, path in enumerate(paths, start=1):
            item_id = f"item-{index}"
            self.records[item_id] = BatchRecord(source_path=path)
            self.result_tree.insert(
                "",
                "end",
                iid=item_id,
                values=("待识别", path.name, "-", "-", "-", ""),
            )
        self.selection_var.set(f"已选择 {len(paths)} 个 PDF")
        self.status_var.set("文件已加入列表，请点击“识别全部”。")

    def clear_records(self) -> None:
        for item_id in self.result_tree.get_children():
            self.result_tree.delete(item_id)
        self.records.clear()
        self.preview_photo = None
        self.preview_label.configure(
            image="", text="识别成功后，点击列表中的文件可查看盖章预览。"
        )
        self.selection_var.set("尚未选择 PDF")
        self.export_button.configure(state="disabled")
        self.status_var.set("请选择一个或多个合同、发票 PDF。")

    def analyze_all(self) -> None:
        if not self.records:
            messagebox.showinfo("尚未选择文件", "请先选择一个或多个 PDF 文件。")
            return
        self._set_busy(True)
        self.export_button.configure(state="disabled")
        ready_count = 0
        problem_count = 0
        first_ready_id: str | None = None
        total = len(self.records)
        try:
            self.engine.reload_config()
            for position, (item_id, record) in enumerate(
                self.records.items(), start=1
            ):
                record.analysis = None
                record.error = ""
                record.preview_path = None
                record.output_path = None
                self.result_tree.item(
                    item_id,
                    values=("识别中", record.source_path.name, "-", "-", "-", ""),
                )
                self.status_var.set(f"正在识别 {position}/{total}：{record.source_path.name}")
                self.update_idletasks()
                try:
                    analysis = self.engine.analyze(record.source_path)
                    record.analysis = analysis
                    seller = (
                        analysis.parties["seller"].name
                        if "seller" in analysis.parties
                        else "未识别"
                    )
                    buyer = (
                        analysis.parties["buyer"].name
                        if "buyer" in analysis.parties
                        else "未识别"
                    )
                    if analysis.warnings:
                        record.error = "；".join(analysis.warnings)
                        problem_count += 1
                        status = "需检查"
                        note = record.error
                    else:
                        ready_count += 1
                        status = "可导出"
                        note = "识别及公章校验通过"
                        if first_ready_id is None:
                            first_ready_id = item_id
                    self.result_tree.item(
                        item_id,
                        values=(
                            status,
                            record.source_path.name,
                            analysis.template.display_name,
                            seller,
                            buyer,
                            note,
                        ),
                    )
                except StampAppError as exc:
                    record.error = str(exc)
                    problem_count += 1
                    self.result_tree.item(
                        item_id,
                        values=(
                            "失败",
                            record.source_path.name,
                            "-",
                            "-",
                            "-",
                            record.error,
                        ),
                    )
                except Exception as exc:
                    record.error = f"未预期错误：{exc}"
                    problem_count += 1
                    self.result_tree.item(
                        item_id,
                        values=(
                            "失败",
                            record.source_path.name,
                            "-",
                            "-",
                            "-",
                            record.error,
                        ),
                    )
        except StampAppError as exc:
            messagebox.showerror("配置错误", str(exc))
            self.status_var.set(str(exc))
            return
        finally:
            self._set_busy(False)

        if ready_count:
            self.export_button.configure(state="normal")
            if first_ready_id:
                self.result_tree.selection_set(first_ready_id)
                self.result_tree.focus(first_ready_id)
                self.result_tree.see(first_ready_id)
                self._show_record_preview(first_ready_id)
        summary = f"识别完成：{ready_count} 个可导出，{problem_count} 个需检查或失败。"
        self.status_var.set(summary)
        if problem_count:
            messagebox.showwarning(
                "部分文件未通过",
                summary + "\n\n未通过的文件不会参与批量导出，请查看列表“说明”列。",
            )

    def _on_record_selected(self, _event: tk.Event[tk.Misc]) -> None:
        if self.busy:
            return
        selected = self.result_tree.selection()
        if selected:
            self._show_record_preview(selected[0])

    def _show_record_preview(self, item_id: str) -> None:
        record = self.records.get(item_id)
        if record is None:
            return
        if not record.ready or record.analysis is None:
            detail = record.error or "此文件尚未识别。"
            self.preview_photo = None
            self.preview_label.configure(image="", text=detail)
            return
        try:
            if record.preview_path is None or not record.preview_path.is_file():
                self.preview_label.configure(image="", text="正在生成预览，请稍候……")
                self.update_idletasks()
                record.preview_path = self.engine.create_preview(record.analysis)
            self._show_preview(record.preview_path)
            plan_text = "、".join(
                f"{self._role_name(item.role)}={item.company.name}"
                for item in record.analysis.planned_stamps
            )
            self.status_var.set(f"{record.source_path.name}：{plan_text}")
        except StampAppError as exc:
            record.error = str(exc)
            self.result_tree.set(item_id, "status", "预览失败")
            self.result_tree.set(item_id, "note", record.error)
            self.preview_label.configure(image="", text=record.error)
            self._refresh_export_button()

    def export_batch(self) -> None:
        ready_records = [record for record in self.records.values() if record.ready]
        if not ready_records:
            messagebox.showinfo("没有可导出文件", "请先识别文件并处理异常项。")
            return
        selected = filedialog.askdirectory(title="选择批量盖章文件的输出文件夹")
        if not selected:
            return
        output_dir = Path(selected).resolve()
        skipped = len(self.records) - len(ready_records)
        question = (
            f"将盖章并导出 {len(ready_records)} 个 PDF 到：\n"
            f"{output_dir}\n\n"
            f"跳过 {skipped} 个未通过识别或校验的文件。\n"
            "程序不会覆盖原始文件或已有输出文件。是否继续？"
        )
        if not messagebox.askyesno("确认批量盖章", question):
            return

        self._set_busy(True)
        self.export_button.configure(state="disabled")
        success: list[Path] = []
        failed: list[BatchRecord] = []
        reserved: set[Path] = set()
        try:
            for position, record in enumerate(ready_records, start=1):
                item_id = self._item_id_for_record(record)
                self.status_var.set(
                    f"正在导出 {position}/{len(ready_records)}：{record.source_path.name}"
                )
                if item_id:
                    self.result_tree.set(item_id, "status", "导出中")
                self.update_idletasks()
                destination = next_output_path(
                    record.source_path, output_dir, reserved
                )
                try:
                    if record.analysis is None:
                        raise StampAppError("识别结果不存在，请重新识别。")
                    record.output_path = self.engine.export(
                        record.analysis, destination
                    )
                    success.append(record.output_path)
                    if item_id:
                        self.result_tree.set(item_id, "status", "已导出")
                        self.result_tree.set(
                            item_id, "note", record.output_path.name
                        )
                except Exception as exc:
                    record.error = str(exc)
                    failed.append(record)
                    if item_id:
                        self.result_tree.set(item_id, "status", "导出失败")
                        self.result_tree.set(item_id, "note", record.error)
        finally:
            self._set_busy(False)
            self._refresh_export_button()

        summary = f"批量导出完成：成功 {len(success)} 个，失败 {len(failed)} 个。"
        self.status_var.set(summary)
        if failed:
            messagebox.showwarning(
                "批量导出完成",
                summary + "\n\n失败原因已显示在列表“说明”列。",
            )
        elif messagebox.askyesno(
            "批量导出完成", summary + "\n\n是否打开输出文件夹？"
        ):
            self._open_folder(output_dir)

    def reload_config(self) -> None:
        try:
            self.engine.reload_config()
            for item_id, record in self.records.items():
                record.analysis = None
                record.error = ""
                record.preview_path = None
                record.output_path = None
                self.result_tree.item(
                    item_id,
                    values=("待识别", record.source_path.name, "-", "-", "-", ""),
                )
            self.preview_photo = None
            self.preview_label.configure(
                image="", text="配置已重新加载，请重新识别全部文件。"
            )
            self.export_button.configure(state="disabled")
            self.status_var.set("配置已重新加载，请点击“识别全部”。")
        except StampAppError as exc:
            messagebox.showerror("配置错误", str(exc))

    def open_company_config(self) -> None:
        self._open_path(self.app_dir / "config" / "companies.json")

    def _show_preview(self, path: Path) -> None:
        with Image.open(path) as image:
            preview = image.convert("RGB")
            preview.thumbnail((1120, 390), Image.Resampling.LANCZOS)
            self.preview_photo = ImageTk.PhotoImage(preview)
        self.preview_label.configure(image=self.preview_photo, text="")

    def _item_id_for_record(self, target: BatchRecord) -> str | None:
        for item_id, record in self.records.items():
            if record is target:
                return item_id
        return None

    def _refresh_export_button(self) -> None:
        state = "normal" if any(record.ready for record in self.records.values()) else "disabled"
        self.export_button.configure(state=state)

    def _set_busy(self, value: bool) -> None:
        self.busy = value
        state = "disabled" if value else "normal"
        self.choose_button.configure(state=state)
        self.clear_button.configure(state=state)
        self.analyze_button.configure(state=state)

    @staticmethod
    def _role_name(role: str) -> str:
        return {"seller": "卖方", "buyer": "买方"}.get(role, role)

    @staticmethod
    def _open_path(path: Path) -> None:
        if sys.platform == "win32":
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])

    @classmethod
    def _open_folder(cls, path: Path) -> None:
        cls._open_path(path)


def run() -> None:
    app = StampApp()
    app.mainloop()
