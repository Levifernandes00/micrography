from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import tkinter as tk
from tkinter import messagebox

import cv2

from micrography.ball_counter import ImageReport, analyze_image, build_debug_overlay


@dataclass
class ReviewParams:
    min_area_px: float = 40.0
    circularity_threshold: float = 0.75
    watershed: bool = False


class ReviewApp:
    CSV_HEADERS = [
        "timestamp_utc",
        "image_path",
        "decision",
        "computed_density",
        "computed_nodularity",
        "param_min_area_px",
        "param_circularity_threshold",
        "param_watershed",
        "corrected_density",
        "corrected_nodularity",
    ]

    THEME = {
        "bg_root": "#111827",
        "bg_panel": "#1F2937",
        "bg_surface": "#374151",
        "text_primary": "#FFFFFF",
        "text_muted": "#D1D5DB",
        "accent": "#F97316",
        "secondary": "#374151",
        "success": "#10B981",
        "danger": "#EF4444",
    }

    def __init__(self, image_paths: list[str], csv_path: Path) -> None:
        if not image_paths:
            raise ValueError("No images provided for review.")
        self.image_paths = image_paths
        self.csv_path = csv_path
        self.idx = 0
        self.current_report: ImageReport | None = None
        self.photo_ref = None
        self.no_mode_active = False

        self.root = tk.Tk()
        self.root.title("Micrography Review")
        self.root.geometry("1200x900")
        self.root.configure(bg=self.THEME["bg_root"])

        # Layout frames
        left = tk.Frame(self.root, bg=self.THEME["bg_root"])
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=8, pady=8)
        right = tk.Frame(self.root, bg=self.THEME["bg_panel"], bd=1, relief=tk.GROOVE)
        right.pack(side=tk.RIGHT, fill=tk.Y, padx=8, pady=8)

        self.image_label = tk.Label(
            left,
            text="Loading image...",
            bg=self.THEME["bg_surface"],
            fg=self.THEME["text_primary"],
        )
        self.image_label.pack(fill=tk.BOTH, expand=True)

        metrics = tk.Frame(left, bg=self.THEME["bg_root"])
        metrics.pack(fill=tk.X, pady=(6, 2))
        self.density_var = tk.StringVar(value="Density: -")
        self.nodularity_var = tk.StringVar(value="Nodularity: -")
        tk.Label(
            metrics,
            textvariable=self.density_var,
            font=("Inter", 34, "bold"),
            anchor="w",
            bg=self.THEME["bg_root"],
            fg=self.THEME["accent"],
        ).pack(fill=tk.X)
        tk.Label(
            metrics,
            textvariable=self.nodularity_var,
            font=("Inter", 34, "bold"),
            anchor="w",
            bg=self.THEME["bg_root"],
            fg=self.THEME["text_primary"],
        ).pack(fill=tk.X)

        self.meta_var = tk.StringVar(value="")
        tk.Label(
            left,
            textvariable=self.meta_var,
            justify=tk.LEFT,
            anchor="w",
            bg=self.THEME["bg_root"],
            fg=self.THEME["text_muted"],
            font=("Inter", 11),
        ).pack(fill=tk.X, pady=(6, 0))

        tk.Label(
            right,
            text="Is it right?",
            font=("Inter", 16, "bold"),
            bg=self.THEME["bg_panel"],
            fg=self.THEME["text_primary"],
        ).pack(anchor="w", pady=(8, 10), padx=10)

        # Parameter controls (hidden by default)
        self.min_area_var = tk.StringVar(value="40.0")
        self.circ_var = tk.StringVar(value="0.75")
        self.watershed_var = tk.BooleanVar(value=False)
        self.toggle_params_btn = self._create_button(
            right,
            text="Show Parameters",
            command=self._toggle_params_panel,
            variant="secondary",
        )
        self.toggle_params_btn.pack(anchor="w", pady=(0, 8), padx=10)
        self.params_panel = tk.Frame(right, bg=self.THEME["bg_surface"], bd=1, relief=tk.GROOVE)
        self._add_labeled_entry(self.params_panel, "min_area_px", self.min_area_var)
        self._add_labeled_entry(self.params_panel, "circularity_threshold", self.circ_var)
        tk.Checkbutton(
            self.params_panel,
            text="watershed",
            variable=self.watershed_var,
            bg=self.THEME["bg_surface"],
            fg=self.THEME["text_primary"],
            selectcolor=self.THEME["bg_surface"],
            activebackground=self.THEME["bg_surface"],
            activeforeground=self.THEME["text_primary"],
        ).pack(anchor="w", pady=(2, 6), padx=8)
        self._create_button(
            self.params_panel,
            text="Rerun with parameters",
            command=self._rerun,
            variant="primary",
        ).pack(anchor="w", pady=(0, 8), padx=8)

        # Corrected values (hidden until first No click)
        self.corrections_panel = tk.Frame(right, bg=self.THEME["bg_surface"], bd=1, relief=tk.GROOVE)
        tk.Label(
            self.corrections_panel,
            text="Provide corrections and click Confirm",
            bg=self.THEME["bg_surface"],
            fg=self.THEME["text_primary"],
            font=("Inter", 12, "bold"),
        ).pack(anchor="w", padx=8, pady=(8, 6))
        self.correct_density_var = tk.StringVar(value="")
        self.correct_nodularity_var = tk.StringVar(value="")
        self._add_labeled_entry(self.corrections_panel, "corrected_density", self.correct_density_var)
        self._add_labeled_entry(self.corrections_panel, "corrected_nodularity (%)", self.correct_nodularity_var)
        self.confirm_row = tk.Frame(self.corrections_panel, bg=self.THEME["bg_surface"])
        self.confirm_row.pack(anchor="w", padx=8, pady=(8, 8))
        self.confirm_btn = self._create_button(
            self.confirm_row,
            text="Confirm",
            command=self._on_confirm_clicked,
            variant="primary",
            width=12,
        )
        self.confirm_btn.pack(side=tk.LEFT, padx=(0, 8))
        self.cancel_btn = self._create_button(
            self.confirm_row,
            text="Cancel",
            command=self._on_cancel_no_mode,
            variant="secondary",
            width=12,
        )
        self.cancel_btn.pack(side=tk.LEFT)

        # Decisions
        self.decision_row = tk.Frame(right, bg=self.THEME["bg_panel"])
        self.decision_row.pack(anchor="w", pady=(12, 0), padx=10)
        self.yes_btn = self._create_button(
            self.decision_row,
            text="Yes",
            command=lambda: self._save_and_next("yes"),
            variant="primary",
            width=12,
        )
        self.yes_btn.pack(side=tk.LEFT, padx=(0, 8))
        self.no_btn = self._create_button(
            self.decision_row,
            text="No",
            command=self._on_no_clicked,
            variant="secondary",
            width=12,
        )
        self.no_btn.pack(side=tk.LEFT)

        self._render_current()

    def _add_labeled_entry(self, parent: tk.Widget, label: str, variable: tk.StringVar) -> None:
        tk.Label(
            parent,
            text=label,
            bg=self.THEME["bg_surface"],
            fg=self.THEME["text_muted"],
            font=("Inter", 11),
        ).pack(anchor="w", padx=8)
        tk.Entry(
            parent,
            textvariable=variable,
            width=24,
            bg=self.THEME["bg_panel"],
            fg=self.THEME["text_primary"],
            insertbackground=self.THEME["text_primary"],
            relief=tk.FLAT,
        ).pack(anchor="w", pady=(0, 4), padx=8)

    def _create_button(
        self,
        parent: tk.Widget,
        *,
        text: str,
        command,
        variant: str,
        width: int | None = None,
    ) -> tk.Label:
        bg = self.THEME["accent"] if variant == "primary" else self.THEME["secondary"]
        label = tk.Label(
            parent,
            text=text,
            bg=bg,
            fg=self.THEME["text_primary"],
            font=("Inter", 12, "bold"),
            cursor="hand2",
            padx=10,
            pady=7,
            width=width,
        )
        label.bind("<Button-1>", lambda _e: command())
        return label

    def _current_params(self) -> ReviewParams:
        try:
            min_area = float(self.min_area_var.get().strip())
            circ = float(self.circ_var.get().strip())
        except ValueError as exc:
            raise ValueError("Parameters must be numeric.") from exc
        return ReviewParams(min_area_px=min_area, circularity_threshold=circ, watershed=self.watershed_var.get())

    def _current_image_path(self) -> str:
        return self.image_paths[self.idx]

    def _render_current(self) -> None:
        params = self._current_params()
        image_path = self._current_image_path()
        self.current_report = analyze_image(
            image_path,
            min_area_px=params.min_area_px,
            circularity_threshold=params.circularity_threshold,
            watershed=params.watershed,
        )
        overlay = build_debug_overlay(
            image_path,
            min_area_px=params.min_area_px,
            circularity_threshold=params.circularity_threshold,
            watershed=params.watershed,
        )
        self._show_overlay(overlay)
        self._update_meta(params)

    def _show_overlay(self, overlay_bgr) -> None:
        rgb = cv2.cvtColor(overlay_bgr, cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]
        max_w, max_h = 900, 760
        scale = min(max_w / float(w), max_h / float(h), 1.0)
        if scale < 1.0:
            rgb = cv2.resize(rgb, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
        png = cv2.imencode(".png", rgb)[1].tobytes()
        self.photo_ref = tk.PhotoImage(data=png)
        self.image_label.configure(image=self.photo_ref, text="")

    def _update_meta(self, params: ReviewParams) -> None:
        assert self.current_report is not None
        density = self.current_report.rounded_balls_count
        nodularity = self.current_report.pct_rounded_balls
        self.density_var.set(f"Density: {density}")
        self.nodularity_var.set(f"Nodularity: {nodularity:.2f}%")
        msg = (
            f"Image {self.idx + 1}/{len(self.image_paths)}\n"
            f"{self.current_report.image_path}\n"
            f"(Hidden details) black_balls_count={self.current_report.black_balls_count}, "
            f"pct_black_balls_contour_area={self.current_report.pct_black_balls_contour_area:.2f}%\n"
            f"params: min_area={params.min_area_px}, circularity_threshold={params.circularity_threshold}, "
            f"watershed={params.watershed}"
        )
        self.meta_var.set(msg)

    def _toggle_params_panel(self) -> None:
        if self.params_panel.winfo_ismapped():
            self.params_panel.pack_forget()
            self.toggle_params_btn.configure(text="Show Parameters")
        else:
            self.params_panel.pack(anchor="w", fill=tk.X, pady=(0, 10), padx=10)
            self.toggle_params_btn.configure(text="Hide Parameters")

    def _rerun(self) -> None:
        try:
            self._render_current()
        except Exception as exc:
            messagebox.showerror("Rerun failed", str(exc))

    def _on_no_clicked(self) -> None:
        if self.no_mode_active:
            return
        self.no_mode_active = True
        self._set_no_mode_ui(True)

    def _on_cancel_no_mode(self) -> None:
        self.no_mode_active = False
        self._set_no_mode_ui(False)

    def _on_confirm_clicked(self) -> None:
        self._save_and_next("no")

    def _set_no_mode_ui(self, enabled: bool) -> None:
        if enabled:
            if self.decision_row.winfo_ismapped():
                self.decision_row.pack_forget()
            if not self.corrections_panel.winfo_ismapped():
                self.corrections_panel.pack(anchor="w", fill=tk.X, pady=(10, 8), padx=10)
        else:
            if self.corrections_panel.winfo_ismapped():
                self.corrections_panel.pack_forget()
            if not self.decision_row.winfo_ismapped():
                self.decision_row.pack(anchor="w", pady=(12, 0), padx=10)

    def _validated_corrections(self, decision: str) -> tuple[str, str]:
        c_density = self.correct_density_var.get().strip()
        c_nodularity = self.correct_nodularity_var.get().strip()
        if decision == "no":
            if not c_density or not c_nodularity:
                raise ValueError("For 'No', fill corrected Density and Nodularity.")
        if c_density:
            int(c_density)
        if c_nodularity:
            float(c_nodularity)
        return c_density, c_nodularity

    def _append_csv(self, decision: str) -> None:
        assert self.current_report is not None
        params = self._current_params()
        corr_density, corr_nodularity = self._validated_corrections(decision)

        is_new = not self.csv_path.exists()
        self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        with self.csv_path.open("a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=self.CSV_HEADERS)
            if is_new:
                writer.writeheader()
            writer.writerow(
                {
                    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                    "image_path": self.current_report.image_path,
                    "decision": decision,
                    "computed_density": self.current_report.rounded_balls_count,
                    "computed_nodularity": f"{self.current_report.pct_rounded_balls:.6f}",
                    "param_min_area_px": params.min_area_px,
                    "param_circularity_threshold": params.circularity_threshold,
                    "param_watershed": params.watershed,
                    "corrected_density": corr_density,
                    "corrected_nodularity": corr_nodularity,
                }
            )

    def _clear_corrections(self) -> None:
        self.correct_density_var.set("")
        self.correct_nodularity_var.set("")
        self.no_mode_active = False
        self._set_no_mode_ui(False)

    def _save_and_next(self, decision: str) -> None:
        try:
            self._append_csv(decision)
        except Exception as exc:
            messagebox.showerror("Save failed", str(exc))
            return

        self.idx += 1
        self._clear_corrections()
        if self.idx >= len(self.image_paths):
            messagebox.showinfo("Done", "All images reviewed.")
            self.root.destroy()
            return
        self._rerun()

    def run(self) -> None:
        self.root.mainloop()


def run_review_ui(image_paths: list[str], csv_path: Path) -> None:
    app = ReviewApp(image_paths=image_paths, csv_path=csv_path)
    app.run()

