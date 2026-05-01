#!/usr/bin/env python3
"""
Game Ranking List Screenshot Capture Tool

Locates a game ranking list window on screen by matching a title bar
template image, then captures data columns page by page using arrow
button clicks for navigation.

Usage:
    python capture_ranking.py          # Debug mode: verify positioning, 1 test page
    python capture_ranking.py --full   # Full mode: capture 10 pages
"""

import pyautogui
from PIL import Image, ImageDraw
from pyscreeze import Box
import time
import sys
import os
import ctypes
from datetime import datetime

# ============================================================
# CONFIGURATION
# ============================================================

# Directory containing template images
FEATURE_DIR = "feature"

# Template image filenames
TITLE_FILE = "title"          # auto-detects .png/.jpg
ARROW_LEFT_FILE = "arrow_left.png"
ARROW_RIGHT_FILE = "arrow_right.png"

# ---- Data area geometry ----
# All values are relative to the title bar position found on screen.
# Derived from panorama.png analysis:
#   Title in panorama: (955, 10), size 170x35  -> bottom at y=45
#   Data rows start at y=80, end at y=800  (10 visible rows, bottom row is
#   the player's own data for comparison and should be excluded)
#   Table spans x=[40, 1110] with 6 columns:
#     Col1: 排名      center ~x=73
#     Col2: 名字      center ~x=221
#     Col3: 所属大陆   center ~x=417  (not captured)
#     Col4: 最高战斗力  center ~x=616  <-- this is what we want
#     Col5: 称号      center ~x=839  (not captured)
#     Col6: 擅长英雄   center ~x=1024 (not captured)

# Offset from title BOTTOM to first data row
DATA_TOP_OFFSET = 35

# Data capture area: left edge relative to title LEFT edge
DATA_LEFT_OFFSET = -945

# Data capture area width (covers 3 columns: rank, name, power)
DATA_WIDTH = 730

# Data capture area height (9 data rows, excluding player's own row at bottom)
DATA_HEIGHT = 650

# ---- Column sub-regions within the capture area ----
# Each column is defined as (left_offset, width) relative to the
# capture area's top-left corner.  Set width=0 to skip a column.
# Offsets from data left edge (panorama x=40, now shifted left 30px):
#   Col1 (排名):      center 73  -> offset ~0-120
#   Col2 (名字):      center 221 -> offset ~140-315
#   Col4 (最高战斗力):  center 616 -> offset ~585-710
COLUMNS = {
    "rank":  {"left": 0,   "width": 120, "label": "Rank"},
    "name":  {"left": 110, "width": 205, "label": "Name"},
    "power": {"left": 585, "width": 125, "label": "Power"},
}

# ---- Arrow positions ----
# Relative to title position (from panorama analysis):
#   Left arrow:  x_offset = -533, y_from_title_bottom = 781
#   Right arrow: x_offset = -279, y_from_title_bottom = 775
# On screen, we search for arrows in a region around the expected position.
ARROW_SEARCH_MARGIN = 60  # px around expected position to search for arrow

# ---- Timing ----
CLICK_WAIT = 0.5       # pause after clicking an arrow
PAGE_WAIT = 1.0        # pause for page transition animation

# ---- Page number monitoring (between arrows) ----
PAGE_NUMBER_WIDTH = 120
PAGE_NUMBER_HEIGHT = 30
PAGE_CHANGE_THRESHOLD = 80000  # pixel diff threshold for page flip detection

# ---- Capture ----
TOTAL_PAGES = 12
OUTPUT_DIR = "screenshots"

# ---- Template matching ----
CONFIDENCE = 0.8        # for title matching
ARROW_CONFIDENCE = 0.85  # for arrow matching


# ============================================================
# HELPERS
# ============================================================

def log(msg: str):
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}")



def resolve_image_path(basename: str) -> str | None:
    """Find an image file: tries feature/ dir first, then cwd."""
    base, _ = os.path.splitext(basename)
    for ext in (".png", ".jpg", ".jpeg"):
        for d in (FEATURE_DIR, "."):
            path = os.path.join(d, base + ext)
            if os.path.exists(path):
                return path
    return None


def match_template(screenshot: Image.Image, template_path: str,
                   confidence: float, search_region: tuple | None = None):
    """
    Find a template image within a screenshot.
    If search_region is given as (left, top, width, height), only search
    within that region (much faster).
    Returns pyautogui Box(left, top, width, height) or None.
    """
    template = Image.open(template_path)
    if search_region is not None:
        sx, sy, sw, sh = search_region
        # Clamp to screenshot bounds
        sx = max(0, int(sx))
        sy = max(0, int(sy))
        sw = min(int(sw), screenshot.width - sx)
        sh = min(int(sh), screenshot.height - sy)
        if sw <= 0 or sh <= 0:
            return None
        crop = screenshot.crop((sx, sy, sx + sw, sy + sh))
        try:
            loc = pyautogui.locate(template, crop, confidence=confidence)
        except Exception:
            return None
        if loc is None:
            return None
        # Offset back to full-screen coordinates
        return Box(loc.left + sx, loc.top + sy, loc.width, loc.height)
    else:
        try:
            return pyautogui.locate(template, screenshot, confidence=confidence)
        except Exception:
            return None


def to_ints(*values) -> tuple:
    """Convert all values to Python int (opencv may return numpy ints)."""
    return tuple(int(v) for v in values)


def capture_region(region: tuple, filepath: str):
    """Capture a screen region and save to file."""
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    region = to_ints(*region)
    img = pyautogui.screenshot(region=region)
    img.save(filepath)
    log(f"  Saved: {filepath}  ({img.size[0]}x{img.size[1]}px)")


# ============================================================
# GEOMETRY CALCULATION
# ============================================================

def calc_regions(title_loc):
    """
    Given the title bar location on screen, compute all derived regions.
    Returns a dict with keys: data, arrows_left_expected, arrows_right_expected,
    and per-column capture regions.
    """
    tx = int(title_loc.left)
    ty = int(title_loc.top)
    tw = int(title_loc.width)
    th = int(title_loc.height)
    title_bottom = ty + th

    regions = {}

    # Data capture area (full width covering all 3 columns)
    data_left = tx + DATA_LEFT_OFFSET
    data_top = title_bottom + DATA_TOP_OFFSET
    regions["data"] = (data_left, data_top, DATA_WIDTH, DATA_HEIGHT)

    # Expected arrow positions (center of search area)
    regions["arrow_left_expected"] = (
        tx + (-533),                    # x center
        title_bottom + 781,             # y center
    )
    regions["arrow_right_expected"] = (
        tx + (-279),                    # x center
        title_bottom + 775,             # y center
    )

    # Per-column capture regions (relative to the data capture area)
    regions["columns"] = {}
    for col_key, col_cfg in COLUMNS.items():
        if col_cfg["width"] <= 0:
            continue
        col_left = data_left + col_cfg["left"]
        col_top = data_top
        col_width = col_cfg["width"]
        col_height = DATA_HEIGHT
        regions["columns"][col_key] = (col_left, col_top, col_width, col_height)

    return regions


def find_arrow(screenshot: Image.Image, arrow_file: str,
               expected_xy: tuple, title_loc) -> tuple | None:
    """
    Find an arrow button on screen.
    Searches in a region around the expected position (derived from panorama).
    Falls back to full-screen search if not found in the expected region.
    """
    arrow_path = resolve_image_path(arrow_file)
    if not arrow_path:
        log(f"  ERROR: Arrow image '{arrow_file}' not found!")
        return None

    ex, ey = int(expected_xy[0]), int(expected_xy[1])
    margin = ARROW_SEARCH_MARGIN

    # Try searching in the expected region first
    search_rect = (ex - margin, ey - margin, margin * 2, margin * 2)
    result = match_template(screenshot, arrow_path, ARROW_CONFIDENCE, search_rect)

    if result is None:
        log(f"  Arrow not found in expected region, trying full screen...")
        result = match_template(screenshot, arrow_path, ARROW_CONFIDENCE)

    if result is not None:
        # Return center point
        return (int(result.left + result.width // 2),
                int(result.top + result.height // 2))

    return None


def get_page_number_region(arrow_left_pt: tuple, arrow_right_pt: tuple) -> tuple:
    """Calculate the page number region centered between two arrow buttons."""
    cx = (int(arrow_left_pt[0]) + int(arrow_right_pt[0])) // 2
    cy = (int(arrow_left_pt[1]) + int(arrow_right_pt[1])) // 2
    return (cx - PAGE_NUMBER_WIDTH // 2, cy - PAGE_NUMBER_HEIGHT // 2,
            PAGE_NUMBER_WIDTH, PAGE_NUMBER_HEIGHT)


def wait_for_page_flip(region: tuple, timeout: float = 60.0) -> bool:
    """
    Monitor a screen region and return True when its content changes significantly.
    Polls every 0.5s, gives up after timeout seconds.
    Also exits if mouse moves to (0,0) (pyautogui failsafe).
    """
    import numpy as np
    rx, ry, rw, rh = [int(v) for v in region]
    log(f"  Monitoring page number region ({rw}x{rh}px)...")
    # Take reference after a short settle
    time.sleep(0.3)
    ref = pyautogui.screenshot(region=(rx, ry, rw, rh))
    ref_arr = np.array(ref).astype(int)
    start = time.time()
    last_diff = 0
    while time.time() - start < timeout:
        time.sleep(0.5)
        # Check failsafe
        mx, my = pyautogui.position()
        if mx == 0 and my == 0:
            log("  Failsafe triggered (mouse at 0,0). Aborting.")
            sys.exit(1)
        cur = pyautogui.screenshot(region=(rx, ry, rw, rh))
        cur_arr = np.array(cur).astype(int)
        diff = int(np.sum(np.abs(ref_arr - cur_arr)))
        if diff != last_diff:
            log(f"  diff={diff}")
            last_diff = diff
        if diff > PAGE_CHANGE_THRESHOLD:
            log(f"  Page flip detected! (diff={diff} > {PAGE_CHANGE_THRESHOLD})")
            return True
    log(f"  WARNING: Timeout waiting for page flip after {timeout}s")
    return False


# ============================================================
# DEBUG OVERLAY
# ============================================================

def draw_debug_overlay(full_img: Image.Image, title_loc, regions: dict,
                       arrow_left_pt, arrow_right_pt, page_num_region=None):
    """
    Draw colored overlays on the full screenshot:
      Green   = matched title bar
      Red     = data capture area (3 columns combined)
      Blue    = individual column boundaries
      Yellow  = arrow button matches
      Cyan    = arrow search regions
      Magenta = page number monitoring region
    """
    overlay = full_img.copy()
    draw = ImageDraw.Draw(overlay)

    # Green - title match
    draw.rectangle(
        [title_loc.left, title_loc.top,
         title_loc.left + title_loc.width, title_loc.top + title_loc.height],
        outline="green", width=4,
    )

    # Red - full data capture area
    dx, dy, dw, dh = regions["data"]
    draw.rectangle([dx, dy, dx + dw, dy + dh], outline="red", width=4)

    # Blue - individual column boundaries
    for col_key, col_region in regions["columns"].items():
        cx, cy, cw, ch = col_region
        draw.rectangle([cx, cy, cx + cw, cy + ch], outline="blue", width=2)

    # Cyan - arrow search regions
    for ax, ay in [regions["arrow_left_expected"], regions["arrow_right_expected"]]:
        m = ARROW_SEARCH_MARGIN
        draw.rectangle([ax - m, ay - m, ax + m, ay + m], outline="cyan", width=2)

    # Yellow cross at arrow match points
    for pt, color in [(arrow_left_pt, "yellow"), (arrow_right_pt, "yellow")]:
        if pt is None:
            continue
        px, py = pt
        r = 15
        draw.line([(px - r, py), (px + r, py)], fill=color, width=3)
        draw.line([(px, py - r), (px, py + r)], fill=color, width=3)

    # Magenta - page number monitoring region
    if page_num_region is not None:
        px, py, pw, ph = page_num_region
        draw.rectangle([px, py, px + pw, py + ph], outline="magenta", width=3)

    path = os.path.join(OUTPUT_DIR, "debug_marked.png")
    overlay.save(path)
    log(f"  Saved: {path}")
    log(f"    green=title, red=data area, blue=column splits")
    log(f"    cyan=arrow search area, yellow+=arrow matches")
    log(f"    magenta=page number monitoring region")


# ============================================================
# DEBUG MODE
# ============================================================

def run_debug_mode():
    log("=" * 55)
    log("  DEBUG MODE - verify title, arrows, data region")
    log("=" * 55)

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # 1. Full screenshot
    log("Step 1/6: Taking full-screen screenshot...")
    full = pyautogui.screenshot()
    full.save(os.path.join(OUTPUT_DIR, "debug_fullscreen.png"))
    log(f"  Saved: debug_fullscreen.png  ({full.size[0]}x{full.size[1]}px)")

    # 2. Find title
    log("Step 2/6: Locating title bar...")
    title_path = resolve_image_path(TITLE_FILE)
    if not title_path:
        log("ERROR: Title image not found!")
        sys.exit(1)
    title_loc = match_template(full, title_path, CONFIDENCE)
    if title_loc is None:
        log("ERROR: Could not find title bar on screen!")
        log("  Check: Is the ranking list window visible?")
        log(f"  Check: debug_fullscreen.png - does the title match {title_path}?")
        sys.exit(1)
    log(f"  Title: left={title_loc.left}, top={title_loc.top}, "
        f"{title_loc.width}x{title_loc.height}px")

    # 3. Calculate regions
    log("Step 3/6: Calculating data & column regions...")
    regions = calc_regions(title_loc)
    log(f"  Data area: {regions['data']}")
    for k, v in regions["columns"].items():
        log(f"  Column '{k}': {v}")

    # 4. Find arrows
    log("Step 4/6: Locating arrow buttons...")
    arrow_left_pt = find_arrow(full, ARROW_LEFT_FILE,
                               regions["arrow_left_expected"], title_loc)
    arrow_right_pt = find_arrow(full, ARROW_RIGHT_FILE,
                                regions["arrow_right_expected"], title_loc)
    log(f"  Left arrow:  {arrow_left_pt}")
    log(f"  Right arrow: {arrow_right_pt}")

    if arrow_left_pt is None or arrow_right_pt is None:
        log("  WARNING: One or both arrows not found!")
        log("  Make sure arrow_left.png and arrow_right.png match the current UI.")
        log("  The script will still produce debug images for you to review.")

    # Calculate page number region for overlay
    page_num_region = None
    if arrow_left_pt and arrow_right_pt:
        page_num_region = get_page_number_region(arrow_left_pt, arrow_right_pt)
        log(f"  Page number region: {page_num_region}")
    else:
        log("  Page number region: N/A (arrows missing)")

    # 5. Draw overlay
    log("Step 5/6: Drawing debug overlay...")
    draw_debug_overlay(full, title_loc, regions, arrow_left_pt, arrow_right_pt,
                       page_num_region)

    # 6. Capture test page
    log("Step 6/6: Capturing test page...")
    data_region = regions["data"]
    # Click to focus
    cx = data_region[0] + data_region[2] // 2
    cy = data_region[1] + data_region[3] // 2
    pyautogui.click(int(cx), int(cy))
    time.sleep(0.3)

    # Capture full data area
    capture_region(data_region, os.path.join(OUTPUT_DIR, "test_page.png"))

    # Also capture individual columns
    for col_key, col_region in regions["columns"].items():
        fname = os.path.join(OUTPUT_DIR, f"test_col_{col_key}.png")
        capture_region(col_region, fname)

    log("")
    log("=" * 55)
    log("  DEBUG COMPLETE - please review screenshots/")
    log("=" * 55)
    log("")
    log("  Files to check:")
    log("    1. debug_fullscreen.png - your entire screen")
    log("    2. debug_marked.png     - overlay with all markers")
    log("       green=title, red=data area, blue=columns")
    log("       cyan=arrow search region, yellow cross=arrow match")
    log("    3. test_page.png        - full data capture (3 cols)")
    log("    4. test_col_rank.png    - rank column only")
    log("    5. test_col_name.png    - name column only")
    log("    6. test_col_power.png   - power column only")
    log("")
    log("  If anything is misaligned, adjust the values at the top")
    log("  of this script and re-run debug mode.")
    log("")
    log("  When ready for full capture, type: --full")
    log("")


# ============================================================
# FULL MODE
# ============================================================

def run_full_mode():
    log("=" * 55)
    log(f"  FULL MODE - capturing {TOTAL_PAGES} pages")
    log("=" * 55)

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # Locate title
    log("Locating title bar...")
    full = pyautogui.screenshot()
    title_path = resolve_image_path(TITLE_FILE)
    title_loc = match_template(full, title_path, CONFIDENCE)
    if title_loc is None:
        log("ERROR: Title not found!")
        sys.exit(1)

    regions = calc_regions(title_loc)
    log(f"Data region: {regions['data']}")

    # Find arrows once before the loop
    log("Locating arrows...")
    arrow_left_pt = find_arrow(full, ARROW_LEFT_FILE,
                                regions["arrow_left_expected"], title_loc)
    arrow_right_pt = find_arrow(full, ARROW_RIGHT_FILE,
                                regions["arrow_right_expected"], title_loc)
    if arrow_right_pt is None:
        log("ERROR: Right arrow not found. Cannot navigate pages.")
        sys.exit(1)
    if arrow_left_pt is None:
        # Fallback: estimate left arrow position based on right arrow
        arrow_left_pt = (arrow_right_pt[0] - 254, arrow_right_pt[1])
        log(f"Left arrow not found, estimated: {arrow_left_pt}")
    else:
        log(f"Left arrow:  {arrow_left_pt}")
    log(f"Right arrow: {arrow_right_pt}")

    # Calculate page number monitoring region
    page_num_region = get_page_number_region(arrow_left_pt, arrow_right_pt)
    log(f"Page number region: {page_num_region}")

    log("")
    log("  >>> The game blocks simulated clicks. <<<")
    log("  >>> Click the RIGHT ARROW in the game when you see 'Waiting...' <<<")
    log("")

    for page in range(1, TOTAL_PAGES + 1):
        log(f"--- Page {page}/{TOTAL_PAGES} ---")

        # Capture full data area
        capture_region(regions["data"],
                       os.path.join(OUTPUT_DIR, f"page_{page:02d}.png"))

        # Capture individual columns
        for col_key, col_region in regions["columns"].items():
            capture_region(col_region,
                           os.path.join(OUTPUT_DIR, f"page_{page:02d}_{col_key}.png"))

        if page < TOTAL_PAGES:
            log(f"  [!] Click RIGHT ARROW to go to page {page+1}...")
            wait_for_page_flip(page_num_region)
            # Wait for page transition animation to fully complete
            log(f"  Waiting for page to settle...")
            time.sleep(1.0)
            log(f"  Capturing...")

    log("")
    log("=" * 55)
    log(f"  DONE! {page} pages saved to '{OUTPUT_DIR}/'")
    log("=" * 55)


# ============================================================
# ENTRY POINT
# ============================================================

def main():
    log("PyAutoGUI FailSafe: move mouse to (0,0) to abort at any time.")
    log(f"Templates directory: '{FEATURE_DIR}/'")
    log(f"Columns: {[c['label'] for c in COLUMNS.values() if c['width'] > 0]}")
    log(f"Data area: {DATA_LEFT_OFFSET}px from title left, "
        f"{DATA_TOP_OFFSET}px below title, {DATA_WIDTH}x{DATA_HEIGHT}px")
    log("")

    if len(sys.argv) > 1 and sys.argv[1] == "--full":
        run_full_mode()
    else:
        run_debug_mode()


if __name__ == "__main__":
    main()
