"""
PhantomMask (幻影马赛克) - Native Offline Desktop GUI Demo
Zero third-party packages required (Python stdlib tkinter + PhantomMask C11 engine).
Strictly offline, zero network calls, low RAM footprint (< 50 MB).
"""

from __future__ import annotations

import base64
import io
import os
import struct
import sys
import time
import zlib
from pathlib import Path
from typing import List, Optional, Tuple

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bindings" / "python"))

from phantom_mask import (  # noqa: E402
    DEFAULT_WATERMARK_MSG,
    DecoyMode,
    MaskOptions,
    PhantomMask,
    Rect,
    load_png_rgba,
    save_png_rgba,
)


def rgba_to_png_bytes(width: int, height: int, rgba: bytes | bytearray) -> bytes:
    """Fast in-memory PNG encoding for Tkinter PhotoImage display (zlib level 1 for instant UI)."""
    sig = b"\x89PNG\r\n\x1a\n"

    def chunk(ct: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + ct + data + struct.pack(">I", zlib.crc32(ct + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    row_len = width * 4
    raw = bytearray((row_len + 1) * height)
    mv = memoryview(rgba)
    for y in range(height):
        dst = y * (row_len + 1)
        raw[dst] = 0
        raw[dst + 1 : dst + 1 + row_len] = mv[y * row_len : (y + 1) * row_len]
    idat = zlib.compress(bytes(raw), level=1)
    return sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


class PhantomMaskDesktopApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("PhantomMask 幻影马赛克 - 防逆推离线安全打码工具 (Desktop Demo)")
        self.geometry("1180x740")
        self.configure(bg="#0f172a")

        self.pm = PhantomMask()
        self.img_w = 0
        self.img_h = 0
        self.orig_rgba: Optional[bytearray] = None
        self.curr_rgba: Optional[bytearray] = None
        self.rects: List[Rect] = []
        self.drag_start: Optional[Tuple[int, int]] = None
        self.drag_rect_id: Optional[int] = None
        self.photo: Optional[tk.PhotoImage] = None

        self._build_ui()
        # Load built-in sample if available
        sample = ROOT / "demo_samples" / "01_original.png"
        if sample.exists():
            self._load_png(str(sample))
            self.rects = [Rect(240, 142, 660, 44), Rect(240, 204, 620, 44), Rect(240, 268, 420, 40)]
            self._redraw_canvas()

    def _build_ui(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background="#0f172a")
        style.configure("Panel.TFrame", background="#1e293b")
        style.configure("TLabel", background="#1e293b", foreground="#e2e8f0", font=("Microsoft YaHei UI", 9))
        style.configure("Title.TLabel", background="#0f172a", foreground="#38bdf8", font=("Microsoft YaHei UI", 13, "bold"))

        top = ttk.Frame(self, padding=(12, 8))
        top.pack(fill="x")
        ttk.Label(top, text=f"PhantomMask v{self.pm.version}  |  零泄露假文本覆盖 + 随机网格马赛克 + 不可见AI法律水印 (100% 离线)", style="Title.TLabel").pack(side="left")

        body = ttk.Frame(self, padding=10)
        body.pack(fill="both", expand=True)

        # Left controls panel
        ctrl = ttk.Frame(body, style="Panel.TFrame", padding=12, width=300)
        ctrl.pack(side="left", fill="y", padx=(0, 10))
        ctrl.pack_propagate(False)

        tk.Button(ctrl, text="打开 PNG 图片", command=self._on_open, bg="#2563eb", fg="white", relief="flat", pady=6).pack(fill="x", pady=(0, 6))
        tk.Button(ctrl, text="保存打码结果 (PNG)", command=self._on_save, bg="#059669", fg="white", relief="flat", pady=6).pack(fill="x", pady=(0, 6))
        tk.Button(ctrl, text="检测图片 AI 不可见水印", command=self._on_verify_file, bg="#7c3aed", fg="white", relief="flat", pady=6).pack(fill="x", pady=(0, 12))

        self.var_block = tk.IntVar(value=10)
        self.var_jitter = tk.IntVar(value=3)
        self.var_noise = tk.IntVar(value=10)
        self.var_font = tk.IntVar(value=0)
        self.var_decoy = tk.StringVar(value="auto")
        self.var_custom_decoy = tk.StringVar(value="合规示例假文本 Placeholder 2026")
        self.var_stage = tk.IntVar(value=0)
        self.var_wm = tk.BooleanVar(value=True)

        def add_slider(label: str, var: tk.IntVar, lo: int, hi: int) -> None:
            row = ttk.Frame(ctrl, style="Panel.TFrame")
            row.pack(fill="x", pady=3)
            ttk.Label(row, text=label).pack(side="left")
            ttk.Label(row, textvariable=var).pack(side="right")
            tk.Scale(ctrl, from_=lo, to=hi, orient="horizontal", variable=var, bg="#1e293b", fg="#e2e8f0",
                     highlightthickness=0, troughcolor="#334155", showvalue=False).pack(fill="x", pady=(0, 4))

        add_slider("马赛克基础块大小 (px)", self.var_block, 5, 32)
        add_slider("非固定网格随机抖动 (px)", self.var_jitter, 0, 10)
        add_slider("随机色块扰动强度", self.var_noise, 0, 28)
        add_slider("假文字字号 (0=自动等大)", self.var_font, 0, 48)

        ttk.Label(ctrl, text="假文字覆盖类型:").pack(anchor="w", pady=(6, 2))
        ttk.Combobox(ctrl, textvariable=self.var_decoy, values=["auto", "cjk", "ascii", "digits", "custom"], state="readonly").pack(fill="x", pady=(0, 6))

        ttk.Label(ctrl, text="自定义假文字 (custom模式):").pack(anchor="w")
        tk.Entry(ctrl, textvariable=self.var_custom_decoy, bg="#0f172a", fg="#e2e8f0", insertbackground="white").pack(fill="x", pady=(2, 8))

        ttk.Label(ctrl, text="管线视图模式:").pack(anchor="w")
        for text, val in [("完整流程 (假文字→随机马赛克→AI水印)", 0), ("中间层检视 (仅显示假文字覆盖层)", 1)]:
            tk.Radiobutton(ctrl, text=text, variable=self.var_stage, value=val, bg="#1e293b", fg="#cbd5e1",
                           selectcolor="#0f172a", activebackground="#1e293b", activeforeground="white").pack(anchor="w")

        tk.Checkbutton(ctrl, text="嵌入人类不可见双层AI法律警告水印", variable=self.var_wm,
                       bg="#1e293b", fg="#38bdf8", selectcolor="#0f172a",
                       activebackground="#1e293b", activeforeground="#38bdf8").pack(anchor="w", pady=(6, 10))

        tk.Button(ctrl, text="执行防逆推打码 / 重新随机", command=self._on_apply, bg="#0ea5e9", fg="white",
                  font=("Microsoft YaHei UI", 10, "bold"), relief="flat", pady=8).pack(fill="x", pady=(0, 6))

        btn_row = ttk.Frame(ctrl, style="Panel.TFrame")
        btn_row.pack(fill="x", pady=(0, 6))
        tk.Button(btn_row, text="撤销选区", command=self._on_undo_rect, bg="#475569", fg="white", relief="flat", pady=5).pack(side="left", expand=True, fill="x", padx=(0, 4))
        tk.Button(btn_row, text="清空/还原", command=self._on_reset, bg="#475569", fg="white", relief="flat", pady=5).pack(side="right", expand=True, fill="x", padx=(4, 0))

        self.status_var = tk.StringVar(value="提示: 在右侧画布按住鼠标左键框选敏感文字区域，再点击“执行防逆推打码”。")
        tk.Label(ctrl, textvariable=self.status_var, bg="#0f172a", fg="#94a3b8", wraplength=265, justify="left",
                 padx=8, pady=8, font=("Microsoft YaHei UI", 8)).pack(fill="both", expand=True, pady=(8, 0))

        # Right canvas area
        canvas_frame = ttk.Frame(body, style="Panel.TFrame", padding=6)
        canvas_frame.pack(side="right", fill="both", expand=True)

        self.canvas = tk.Canvas(canvas_frame, bg="#020617", highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", self._on_mouse_down)
        self.canvas.bind("<B1-Motion>", self._on_mouse_move)
        self.canvas.bind("<ButtonRelease-1>", self._on_mouse_up)

    def _load_png(self, path: str) -> None:
        w, h, rgba, _ = load_png_rgba(path)
        self.img_w, self.img_h = w, h
        self.orig_rgba = bytearray(rgba)
        self.curr_rgba = bytearray(rgba)
        self.rects.clear()
        self._redraw_canvas()
        self.status_var.set(f"已加载: {Path(path).name} ({w}×{h})。请拖选敏感区域。")

    def _redraw_canvas(self) -> None:
        if self.curr_rgba is None:
            return
        png_bytes = rgba_to_png_bytes(self.img_w, self.img_h, self.curr_rgba)
        b64 = base64.b64encode(png_bytes)
        self.photo = tk.PhotoImage(data=b64)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self.photo)
        for idx, r in enumerate(self.rects):
            self.canvas.create_rectangle(r.x, r.y, r.x + r.w, r.y + r.h, outline="#38bdf8", width=2, dash=(4, 3))
            self.canvas.create_text(r.x + 4, r.y - 8, text=f"#{idx + 1}", fill="#38bdf8", anchor="w", font=("Consolas", 9, "bold"))

    def _on_mouse_down(self, e: tk.Event) -> None:
        if self.orig_rgba is None:
            return
        self.drag_start = (e.x, e.y)
        self.drag_rect_id = self.canvas.create_rectangle(e.x, e.y, e.x, e.y, outline="#f43f5e", width=2)

    def _on_mouse_move(self, e: tk.Event) -> None:
        if self.drag_start and self.drag_rect_id:
            self.canvas.coords(self.drag_rect_id, self.drag_start[0], self.drag_start[1], e.x, e.y)

    def _on_mouse_up(self, e: tk.Event) -> None:
        if not self.drag_start:
            return
        x0, y0 = self.drag_start
        x1, y1 = e.x, e.y
        self.drag_start = None
        if self.drag_rect_id:
            self.canvas.delete(self.drag_rect_id)
            self.drag_rect_id = None
        rx, ry = max(0, min(x0, x1)), max(0, min(y0, y1))
        rw, rh = min(self.img_w, max(x0, x1)) - rx, min(self.img_h, max(y0, y1)) - ry
        if rw >= 12 and rh >= 10:
            self.rects.append(Rect(rx, ry, rw, rh))
            self._redraw_canvas()
            self.status_var.set(f"已添加选区 #{len(self.rects)}: ({rx}, {ry}, {rw}×{rh})")

    def _on_open(self) -> None:
        p = filedialog.askopenfilename(filetypes=[("PNG Images", "*.png")])
        if p:
            try:
                self._load_png(p)
            except Exception as exc:
                messagebox.showerror("加载失败", str(exc))

    def _on_apply(self) -> None:
        if self.orig_rgba is None:
            messagebox.showwarning("提示", "请先打开一张 PNG 图片")
            return
        if not self.rects:
            messagebox.showwarning("提示", "请先在图片上拖动框选至少一个文字区域")
            return

        mode_map = {
            "auto": DecoyMode.AUTO, "cjk": DecoyMode.CJK,
            "ascii": DecoyMode.ASCII, "digits": DecoyMode.DIGITS, "custom": DecoyMode.CUSTOM,
        }
        opts = MaskOptions(
            block_size=self.var_block.get(),
            block_jitter=self.var_jitter.get(),
            color_noise=self.var_noise.get(),
            font_size=self.var_font.get(),
            decoy_mode=mode_map[self.var_decoy.get()],
            custom_decoy=self.var_custom_decoy.get(),
            enable_watermark=self.var_wm.get(),
            debug_stage=self.var_stage.get(),
        )
        buf = bytearray(self.orig_rgba)
        t0 = time.perf_counter()
        res = self.pm.mask_rgba(buf, self.img_w, self.img_h, self.rects, opts)
        dt = (time.perf_counter() - t0) * 1000.0
        self.curr_rgba = buf
        self._redraw_canvas()
        self.status_var.set(
            f"完成! 耗时 {dt:.2f} ms\n"
            f"覆盖假字符: {res.decoy_chars_drawn} 个 | 随机马赛克块: {res.blocks_generated} 个\n"
            f"AI水印瓦片: {res.watermark_tiles_embedded} 组 | 随机指纹: 0x{res.run_fingerprint:016X}\n"
            f"提示: 再次点击将生成完全不同的随机马赛克形态!"
        )

    def _on_save(self) -> None:
        if self.curr_rgba is None:
            return
        p = filedialog.asksaveasfilename(defaultextension=".png", filetypes=[("PNG Image", "*.png")])
        if p:
            save_png_rgba(p, self.img_w, self.img_h, self.curr_rgba, watermark_msg=DEFAULT_WATERMARK_MSG)
            self.status_var.set(f"已安全导出至: {p}")

    def _on_verify_file(self) -> None:
        p = filedialog.askopenfilename(filetypes=[("PNG Images", "*.png")])
        if not p:
            return
        try:
            info = self.pm.verify_png(p)
            if info.found:
                messagebox.showinfo(
                    "AI 不可见法律水印验证通过",
                    f"状态: 已检测到合法 PhantomMask 不可见水印\n"
                    f"置信度: {info.confidence_pct}% (匹配瓦片数: {info.tiles_matched})\n"
                    f"验证层: LSB隐写={info.has_stego_lsb}, 4x4 Haar频域={info.has_freq_haar}\n\n"
                    f"提取的法律警告内容:\n{info.message}",
                )
            else:
                messagebox.showwarning("未检测到水印", "该图片未包含 PhantomMask 不可见 AI 法律警告水印。")
        except Exception as exc:
            messagebox.showerror("检测失败", str(exc))

    def _on_undo_rect(self) -> None:
        if self.rects:
            self.rects.pop()
            self._redraw_canvas()

    def _on_reset(self) -> None:
        if self.orig_rgba is not None:
            self.curr_rgba = bytearray(self.orig_rgba)
            self.rects.clear()
            self._redraw_canvas()
            self.status_var.set("已清空选区并恢复原图。")


if __name__ == "__main__":
    app = PhantomMaskDesktopApp()
    app.mainloop()
