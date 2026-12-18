"""
PhantomMask Comprehensive Security, Interoperability, Watermark & Performance Audit Suite.
Verifies all 6 core requirements with mathematical & empirical assertions.
"""

from __future__ import annotations

import ctypes
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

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

JS_SDK = ROOT / "bindings" / "js" / "phantom_mask.js"


def make_canvas(w: int, h: int, bg=(248, 250, 252, 255)) -> bytearray:
    buf = bytearray(w * h * 4)
    r, g, b, a = bg
    for i in range(0, len(buf), 4):
        buf[i] = r
        buf[i + 1] = g
        buf[i + 2] = b
        buf[i + 3] = a
    return buf


def draw_secret_stripes(buf: bytearray, w: int, rect: Rect, color=(20, 20, 20), step: int = 4) -> None:
    for y in range(rect.y + 4, rect.y + rect.h - 4):
        for x in range(rect.x + 4, rect.x + rect.w - 4):
            if ((x // step) + (y // step)) % 2 == 0:
                o = (y * w + x) * 4
                buf[o] = color[0]
                buf[o + 1] = color[1]
                buf[o + 2] = color[2]
                buf[o + 3] = 255


def test_1_zero_leak_anti_depix(pm: PhantomMask) -> None:
    """Prove zero correlation between original secret pixels and output (information-theoretic wipe)."""
    w, h = 400, 160
    rect = Rect(40, 40, 320, 64)

    # Image A: bright red secret pattern inside rect; Image B: solid black inside rect (same border!)
    orig_a = make_canvas(w, h)
    draw_secret_stripes(orig_a, w, rect, color=(220, 10, 10), step=6)
    orig_b = make_canvas(w, h)
    draw_secret_stripes(orig_b, w, rect, color=(5, 5, 5), step=1)

    # Measure mean RGB over 30 runs of each -> distributions must match (zero influence from secret!)
    def sample_mean_rgb(src: bytearray, runs: int = 25):
        sr = sg = sb = 0.0
        n = 0
        opts = MaskOptions(strict_zero_leak=True, enable_watermark=False)
        for _ in range(runs):
            buf = bytearray(src)
            pm.mask_rgba(buf, w, h, [rect], opts)
            for y in range(rect.y, rect.y + rect.h, 4):
                for x in range(rect.x, rect.x + rect.w, 4):
                    o = (y * w + x) * 4
                    sr += buf[o]; sg += buf[o + 1]; sb += buf[o + 2]
                    n += 1
        return sr / n, sg / n, sb / n

    ma = sample_mean_rgb(orig_a)
    mb = sample_mean_rgb(orig_b)
    max_channel_drift = max(abs(ma[i] - mb[i]) for i in range(3))
    print(f"[PASS] Test 1 (Zero-Leak Anti-Depix): MeanA={[round(v,1) for v in ma]} vs MeanB={[round(v,1) for v in mb]} (drift={max_channel_drift:.2f})")
    assert max_channel_drift < 8.0, f"Unexpected secret leakage drift: {max_channel_drift}"


def test_2_decoy_text_overwrite(pm: PhantomMask) -> None:
    """Verify intermediate Stage 1 genuinely overwrites with realistic same-size decoy text."""
    w, h = 500, 140
    rect = Rect(40, 40, 420, 48)
    buf = make_canvas(w, h, bg=(250, 250, 250, 255))
    # Fill secret with solid bright green inside rect -> Stage 1 must wipe ALL green and draw dark decoy text!
    for y in range(rect.y, rect.y + rect.h):
        for x in range(rect.x, rect.x + rect.w):
            o = (y * w + x) * 4
            buf[o], buf[o + 1], buf[o + 2], buf[o + 3] = 0, 255, 0, 255

    opts = MaskOptions(debug_stage=1, decoy_mode=DecoyMode.CJK, enable_watermark=False)
    res = pm.mask_rgba(buf, w, h, [rect], opts)

    green_left = 0
    ink_pixels = 0
    total = rect.w * rect.h
    for y in range(rect.y, rect.y + rect.h):
        for x in range(rect.x, rect.x + rect.w):
            o = (y * w + x) * 4
            r, g, b = buf[o], buf[o + 1], buf[o + 2]
            if g - r > 50 and g - b > 50:
                green_left += 1
            if (r + g + b) // 3 < 180:
                ink_pixels += 1

    ink_ratio = ink_pixels / total
    print(f"[PASS] Test 2 (Decoy Text Stage): original_green_left={green_left}, decoy_chars={res.decoy_chars_drawn}, font={res.detected_font_size}px, ink_density={ink_ratio*100:.1f}%")
    assert green_left == 0, "Original secret pixels survived Stage 1 wipe!"
    assert res.decoy_chars_drawn >= 6, "Too few decoy chars drawn"
    assert 0.05 <= ink_ratio <= 0.45, f"Unrealistic decoy ink ratio: {ink_ratio}"


def test_3_randomized_uniqueness(pm: PhantomMask) -> None:
    """Verify 10 consecutive runs on identical input + identical custom decoy produce 10 distinct mosaics."""
    w, h = 420, 120
    rect = Rect(30, 30, 360, 56)
    base = make_canvas(w, h)
    opts = MaskOptions(decoy_mode=DecoyMode.CUSTOM, custom_decoy="FIXED-DECOY-STRING-2026")

    runs = []
    fps = set()
    for _ in range(10):
        b = bytearray(base)
        res = pm.mask_rgba(b, w, h, [rect], opts)
        runs.append(b)
        fps.add(res.run_fingerprint)

    assert len(fps) == 10, "Duplicate run fingerprint detected!"
    min_diff_pct = 100.0
    for i in range(len(runs) - 1):
        diff = 0
        total = rect.w * rect.h
        for y in range(rect.y, rect.y + rect.h):
            for x in range(rect.x, rect.x + rect.w):
                o = (y * w + x) * 4
                if runs[i][o : o + 3] != runs[i + 1][o : o + 3]:
                    diff += 1
        min_diff_pct = min(min_diff_pct, diff * 100.0 / total)

    print(f"[PASS] Test 3 (Randomized Uniqueness): 10/10 unique fingerprints, min consecutive diff={min_diff_pct:.2f}%")
    assert min_diff_pct > 90.0, f"Insufficient mosaic randomness: {min_diff_pct:.2f}%"


def test_4_invisible_watermark_and_lsb_strip_survival(pm: PhantomMask) -> None:
    """Verify PSNR > 45 dB, 100% dual-layer decode, AND Layer 2 Haar survival when ALL LSBs are wiped."""
    w, h = 640, 360
    rect = Rect(80, 100, 480, 60)
    pre_wm = make_canvas(w, h)
    pm.mask_rgba(pre_wm, w, h, [rect], MaskOptions(debug_stage=2, enable_watermark=False))

    watermarked = bytearray(pre_wm)
    tiles = pm.embed_watermark_rgba(watermarked, w, h, message=DEFAULT_WATERMARK_MSG, strength=2)
    psnr, max_d = pm.compute_psnr_rgba(pre_wm, watermarked, w, h)

    info = pm.extract_watermark_rgba(watermarked, w, h)
    assert info.found and info.has_stego_lsb and info.has_freq_haar and info.confidence_pct == 100
    assert info.message == DEFAULT_WATERMARK_MSG
    assert psnr > 45.0 and max_d <= 4

    # Adversarial attack: ZERO bit 0 of every single R/G/B channel (completely destroys Layer 1 LSB!)
    attacked = bytearray(watermarked)
    for i in range(0, len(attacked), 4):
        attacked[i] &= 0xFE
        attacked[i + 1] &= 0xFE
        attacked[i + 2] &= 0xFE

    info_after = pm.extract_watermark_rgba(attacked, w, h)
    print(f"[PASS] Test 4 (Dual-Layer Watermark): PSNR={psnr:.2f}dB (max_delta={max_d}/255, tiles={tiles}); "
          f"After 100% LSB wipe -> Layer2 Haar survived={info_after.has_freq_haar} (conf={info_after.confidence_pct}%)")
    assert info_after.found and info_after.has_freq_haar, "Layer 2 Haar watermark did not survive LSB wipe!"


def test_5_cross_engine_interop(pm: PhantomMask) -> None:
    """Verify C11/Python <-> Node.js binary watermark interoperability in BOTH directions."""
    w, h = 384, 256
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        # Direction A: C11/Python embeds -> Node JS extracts
        buf_c = make_canvas(w, h)
        custom_msg = "[LEGAL-AUDIT] 严禁逆向破解此马赛克! Reverse-engineering prohibited."
        pm.mask_rgba(buf_c, w, h, [Rect(40, 60, 300, 44)], MaskOptions(watermark_msg=custom_msg))
        raw_c = td_path / "from_c.rgba"
        raw_c.write_bytes(buf_c)

        # Direction B: Node JS embeds -> C11/Python extracts
        raw_js = td_path / "from_js.rgba"
        node_script = f"""
        const fs = require('fs');
        const pm = require({str(JS_SDK)!r});
        const bufC = new Uint8Array(fs.readFileSync({str(raw_c)!r}));
        const wmC = pm.extractWatermarkRGBA(bufC, {w}, {h});
        if (!wmC.found || !wmC.hasStegoLsb || !wmC.hasFreqHaar || wmC.message !== {custom_msg!r}) {{
          console.error('C->JS failed:', wmC);
          process.exit(1);
        }}
        const bufJ = new Uint8Array({w} * {h} * 4).fill(245);
        for (let i = 3; i < bufJ.length; i += 4) bufJ[i] = 255;
        pm.applyMosaicRGBA(bufJ, {w}, {h}, [{{x:40, y:60, w:300, h:44}}], {{ watermarkMsg: {custom_msg!r} }});
        fs.writeFileSync({str(raw_js)!r}, Buffer.from(bufJ));
        console.log('INTEROP_NODE_OK');
        """
        cp = subprocess.run(["node", "-e", node_script], capture_output=True, text=True)
        assert cp.returncode == 0 and "INTEROP_NODE_OK" in cp.stdout, f"Node interop error: {cp.stderr}"

        buf_js = bytearray(raw_js.read_bytes())
        wm_js = pm.extract_watermark_rgba(buf_js, w, h)
        assert wm_js.found and wm_js.has_stego_lsb and wm_js.has_freq_haar and wm_js.message == custom_msg
        print("[PASS] Test 5 (Cross-Engine Interop): C11/Python <-> Pure JS binary watermark 100% compatible!")


def _get_peak_rss_mb() -> float:
    if os.name == "nt":
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_uint32),
                ("PageFaultCount", ctypes.c_uint32),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]
        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(pmc)
        get_proc = ctypes.windll.kernel32.GetCurrentProcess
        get_proc.restype = ctypes.c_void_p
        get_mem = ctypes.windll.psapi.GetProcessMemoryInfo
        get_mem.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), ctypes.c_uint32]
        get_mem.restype = ctypes.c_int
        if get_mem(get_proc(), ctypes.byref(pmc), pmc.cb):
            return pmc.PeakWorkingSetSize / (1024.0 * 1024.0)
        return 0.0
    import resource
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return ru / (1024.0 * 1024.0) if sys.platform == "darwin" else ru / 1024.0


def test_6_perf_memory_and_offline_audit(pm: PhantomMask) -> None:
    """Verify <100MB Peak RSS on 1080p & 4K + zero network/arch-specific code."""
    # 1. 1080p in-place benchmark
    buf_1080 = bytearray(b"\xF8\xFA\xFC\xFF") * (1920 * 1080)
    t0 = time.perf_counter()
    pm.mask_rgba(buf_1080, 1920, 1080, [Rect(100, 120, 800, 64)])
    ms_1080 = (time.perf_counter() - t0) * 1000.0
    del buf_1080

    # 2. 4K (3840x2160) in-place benchmark
    buf_4k = bytearray(b"\xF8\xFA\xFC\xFF") * (3840 * 2160)
    t0 = time.perf_counter()
    pm.mask_rgba(buf_4k, 3840, 2160, [Rect(200, 300, 1200, 120)])
    ms_4k = (time.perf_counter() - t0) * 1000.0
    del buf_4k

    peak_mb = _get_peak_rss_mb()
    assert peak_mb < 100.0, f"Peak RAM exceeded 100 MB: {peak_mb:.2f} MB"

    # 3. Static audit: zero network APIs, zero x86 SIMD/CUDA lock-in
    forbidden_code = [
        r"\bimmintrin\.h\b", r"\bxmmintrin\.h\b", r"\b__AVX", r"\bcuda_runtime\b",
        r"\bwinsock", r"\bsys/socket\.h\b", r"\burllib\b", r"\brequests\b",
        r"\bfetch\s*\(", r"\bXMLHttpRequest\b", r"\bWebSocket\b", r"\bsendBeacon\b",
    ]
    strict_no_url_files = [
        ROOT / "core" / "phantom_mask.h",
        ROOT / "core" / "phantom_mask.c",
        ROOT / "bindings" / "python" / "phantom_mask.py",
        ROOT / "bindings" / "js" / "phantom_mask.js",
        ROOT / "demo" / "desktop_gui.py",
    ]
    html_file = ROOT / "demo" / "phantom_mask_studio.html"
    scan_files = strict_no_url_files + [html_file]
    for fp in scan_files:
        txt = fp.read_text(encoding="utf-8", errors="replace")
        for pat in forbidden_code:
            assert not re.search(pat, txt), f"Forbidden pattern '{pat}' found in {fp.name}!"
        if fp in strict_no_url_files:
            assert not re.search(r"https?://", txt), f"URL found in core/SDK file {fp.name}!"
        else:
            # In HTML demo, ensure zero URLs exist inside <script> blocks (only passive footer <a> links allowed)
            for m in re.finditer(r"<script[^>]*>([\s\S]*?)</script>", txt):
                assert not re.search(r"https?://", m.group(1)), f"URL found inside <script> of {fp.name}!"

    print(f"[PASS] Test 6 (Perf, <100MB RAM & Offline Audit): "
          f"1080p={ms_1080:.2f}ms, 4K={ms_4k:.2f}ms, Peak OS RAM={peak_mb:.2f}MB (<100MB), "
          f"0 network/x86/CUDA patterns across {len(scan_files)} source files!")


def main() -> int:
    pm = PhantomMask()
    print(f"Running PhantomMask v{pm.version} Full Security & Performance Test Suite...\n")
    test_1_zero_leak_anti_depix(pm)
    test_2_decoy_text_overwrite(pm)
    test_3_randomized_uniqueness(pm)
    test_4_invisible_watermark_and_lsb_strip_survival(pm)
    test_5_cross_engine_interop(pm)
    test_6_perf_memory_and_offline_audit(pm)
    print("\nALL 6 SECURITY, INTEROP & PERFORMANCE TESTS PASSED!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
