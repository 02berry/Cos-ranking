#!/usr/bin/env python3
"""
游戏排行榜截图工具

通过模板匹配定位屏幕上的排行榜窗口标题栏，然后逐页截取排名数据列。
页面导航依靠监测箭头中间的页数变化来自动触发截取。

用法：
    python capture_ranking.py          # 调试模式：验证定位，截取1张测试页
    python capture_ranking.py --full   # 完整模式：截取全部12页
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
# 配置参数
# ============================================================

# 模板图片所在目录
FEATURE_DIR = "feature"

# 模板文件名
TITLE_FILE = "title"          # 自动检测 .png/.jpg 后缀
ARROW_LEFT_FILE = "arrow_left.png"
ARROW_RIGHT_FILE = "arrow_right.png"

# ---- 数据区域几何参数 ----
# 所有数值均为相对于屏幕上找到的标题栏位置的偏移量。
# 基于 panorama.png 分析得出：
#   Panorama 中标题栏位置：(955, 10), 尺寸 170x35 -> 底部 y=45
#   数据行从 y=80 开始，到 y=800 结束（10行可见，最后一行是玩家自己的数据，需排除）
#   表格跨度 x=[40, 1110]，共6列：
#     Col1: 排名      中心 ~x=73
#     Col2: 名字      中心 ~x=221
#     Col3: 所属大陆   中心 ~x=417  （不截取）
#     Col4: 最高战斗力  中心 ~x=616  <-- 需要截取
#     Col5: 称号      中心 ~x=839  （不截取）
#     Col6: 擅长英雄   中心 ~x=1024 （不截取）

# 从标题栏底部到第一行数据的偏移量
DATA_TOP_OFFSET = 35

# 数据截取区域左边缘（相对于标题栏左边缘的偏移）
DATA_LEFT_OFFSET = -945

# 数据截取区域宽度（覆盖3列：排名、名字、战力）
DATA_WIDTH = 730

# 数据截取区域高度（9行数据，排除底部玩家自己的那一行）
DATA_HEIGHT = 650

# ---- 截取区域内各列的边界 ----
# 每列定义为 (左偏移, 宽度)，相对于截取区域左上角。width=0 表示跳过该列。
# 从数据区域左边缘算起的偏移量（panorama 中 x=40，已向左扩展30px）：
#   排名列：     中心 73  -> 偏移 ~0-120
#   名字列：     中心 221 -> 偏移 ~140-315
#   最高战斗力列： 中心 616 -> 偏移 ~585-710
COLUMNS = {
    "rank":  {"left": 0,   "width": 120, "label": "Rank"},
    "name":  {"left": 110, "width": 205, "label": "Name"},
    "power": {"left": 585, "width": 125, "label": "Power"},
}

# ---- 箭头位置 ----
# 相对于标题栏位置的偏移量（基于 panorama 分析）：
#   左箭头：  x偏移 = -533, 标题栏底部下方 781
#   右箭头：  x偏移 = -279, 标题栏底部下方 775
# 实际查找时，在预期位置周围搜索箭头。
ARROW_SEARCH_MARGIN = 60  # 在预期位置周围搜索箭头的范围（像素）

# ---- 计时参数 ----
CLICK_WAIT = 0.5       # 点击箭头后的暂停时间
PAGE_WAIT = 1.0        # 页面切换动画的等待时间

# ---- 页数OCR识别（箭头中间） ----
PAGE_NUMBER_WIDTH = 120
PAGE_NUMBER_HEIGHT = 30
PAGE_FLIP_TRIGGER_DIFF = 5000  # 触发OCR验证的画面变化阈值

# ---- 截取参数 ----
TOTAL_PAGES = 12
OUTPUT_DIR = "screenshots"

# ---- 模板匹配参数 ----
CONFIDENCE = 0.8        # 标题栏匹配置信度
ARROW_CONFIDENCE = 0.85  # 箭头匹配置信度


# ============================================================
# 工具函数
# ============================================================

def log(msg: str):
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}")



def resolve_image_path(basename: str) -> str | None:
    """查找图片文件：先在 feature/ 目录找，再找当前目录。"""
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
    在截图中查找模板图片。
    如果指定了 search_region（左, 上, 宽, 高），则只在该区域内搜索（速度更快）。
    返回 pyautogui Box(left, top, width, height) 或 None。
    """
    template = Image.open(template_path)
    if search_region is not None:
        sx, sy, sw, sh = search_region
        # 限制在截图范围内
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
        # 偏移回全屏坐标
        return Box(loc.left + sx, loc.top + sy, loc.width, loc.height)
    else:
        try:
            return pyautogui.locate(template, screenshot, confidence=confidence)
        except Exception:
            return None


def to_ints(*values) -> tuple:
    """将所有值转换为 Python int（opencv 可能返回 numpy int）。"""
    return tuple(int(v) for v in values)


def capture_region(region: tuple, filepath: str):
    """截取屏幕指定区域并保存到文件。"""
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    region = to_ints(*region)
    img = pyautogui.screenshot(region=region)
    img.save(filepath)
    log(f"  已保存: {filepath}  ({img.size[0]}x{img.size[1]}px)")


# ============================================================
# 几何计算
# ============================================================

def calc_regions(title_loc):
    """
    根据标题栏位置计算所有衍生区域。
    返回字典，包含：data（数据区）、arrows_left_expected（左箭头预期位置）、
    arrows_right_expected（右箭头预期位置）、columns（各列截取区域）。
    """
    tx = int(title_loc.left)
    ty = int(title_loc.top)
    tw = int(title_loc.width)
    th = int(title_loc.height)
    title_bottom = ty + th

    regions = {}

    # 数据截取区域（覆盖全部3列的完整宽度）
    data_left = tx + DATA_LEFT_OFFSET
    data_top = title_bottom + DATA_TOP_OFFSET
    regions["data"] = (data_left, data_top, DATA_WIDTH, DATA_HEIGHT)

    # 箭头预期位置（搜索区域的中心）
    regions["arrow_left_expected"] = (
        tx + (-533),                    # x 中心
        title_bottom + 781,             # y 中心
    )
    regions["arrow_right_expected"] = (
        tx + (-279),                    # x 中心
        title_bottom + 775,             # y 中心
    )

    # 各列截取区域（相对于数据截取区域）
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
    在屏幕上查找箭头按钮。
    先在预期位置（基于 panorama 分析）附近搜索，找不到再全屏搜索。
    返回箭头中心点坐标 (x, y) 或 None。
    """
    arrow_path = resolve_image_path(arrow_file)
    if not arrow_path:
        log(f"  错误: 找不到箭头图片 '{arrow_file}'!")
        return None

    ex, ey = int(expected_xy[0]), int(expected_xy[1])
    margin = ARROW_SEARCH_MARGIN

    # 先在预期区域搜索
    search_rect = (ex - margin, ey - margin, margin * 2, margin * 2)
    result = match_template(screenshot, arrow_path, ARROW_CONFIDENCE, search_rect)

    if result is None:
        log(f"  箭头未在预期区域找到，尝试全屏搜索...")
        result = match_template(screenshot, arrow_path, ARROW_CONFIDENCE)

    if result is not None:
        # 返回中心点
        return (int(result.left + result.width // 2),
                int(result.top + result.height // 2))

    return None


def get_page_number_region(arrow_left_pt: tuple, arrow_right_pt: tuple) -> tuple:
    """计算两个箭头中间的页数显示区域。"""
    cx = (int(arrow_left_pt[0]) + int(arrow_right_pt[0])) // 2
    cy = (int(arrow_left_pt[1]) + int(arrow_right_pt[1])) // 2
    return (cx - PAGE_NUMBER_WIDTH // 2, cy - PAGE_NUMBER_HEIGHT // 2,
            PAGE_NUMBER_WIDTH, PAGE_NUMBER_HEIGHT)


# OCR引擎（延迟初始化）
_ocr_reader = None


def _init_ocr():
    """初始化 easyocr 引擎（首次调用较慢）。"""
    global _ocr_reader
    if _ocr_reader is None:
        import easyocr
        log("  正在初始化 OCR 引擎（首次加载模型约需几秒）...")
        _ocr_reader = easyocr.Reader(['en'], gpu=False)
        log("  OCR 引擎就绪")
    return _ocr_reader


def read_page_number(region: tuple) -> int | None:
    """
    用 OCR 读取页数区域的页码数字。
    识别 "1/12"、"10/12" 等格式，返回斜杠前的数字。
    返回 int 或 None（识别失败）。
    """
    import numpy as np
    rx, ry, rw, rh = [int(v) for v in region]
    img = pyautogui.screenshot(region=(rx, ry, rw, rh))
    arr = np.array(img)
    reader = _init_ocr()
    results = reader.readtext(arr, allowlist='0123456789/', detail=0)
    for text in results:
        text = text.strip().replace(' ', '')
        if '/' in text:
            try:
                return int(text.split('/')[0])
            except ValueError:
                pass
    return None


def wait_for_page_flip(region: tuple, timeout: float = 60.0) -> bool:
    """
    监控页数区域像素变化。用低阈值检测画面变动，触发后返回 True。
    如果鼠标移到 (0,0) 则触发安全退出。
    """
    import numpy as np
    rx, ry, rw, rh = [int(v) for v in region]
    time.sleep(0.3)
    ref = pyautogui.screenshot(region=(rx, ry, rw, rh))
    ref_arr = np.array(ref).astype(int)
    start = time.time()
    while time.time() - start < timeout:
        time.sleep(0.3)
        mx, my = pyautogui.position()
        if mx == 0 and my == 0:
            log("  安全退出（鼠标在 0,0）。")
            sys.exit(1)
        cur = pyautogui.screenshot(region=(rx, ry, rw, rh))
        cur_arr = np.array(cur).astype(int)
        diff = int(np.sum(np.abs(ref_arr - cur_arr)))
        if diff > PAGE_FLIP_TRIGGER_DIFF:
            log(f"  画面变化 (diff={diff})，等待翻页完成...")
            time.sleep(0.3)
            return True
    log(f"  警告: 等待翻页超时 ({timeout}秒)")
    return False


# ============================================================
# 调试标注图
# ============================================================

def draw_debug_overlay(full_img: Image.Image, title_loc, regions: dict,
                       arrow_left_pt, arrow_right_pt, page_num_region=None):
    """
    在全屏截图上绘制彩色标注：
      绿色   = 匹配到的标题栏
      红色   = 数据截取区域（3列合并）
      蓝色   = 各列边界
      黄色   = 箭头匹配位置
      青色   = 箭头搜索区域
      品红色 = 页数监测区域
    """
    overlay = full_img.copy()
    draw = ImageDraw.Draw(overlay)

    # 绿色 - 标题栏匹配
    draw.rectangle(
        [title_loc.left, title_loc.top,
         title_loc.left + title_loc.width, title_loc.top + title_loc.height],
        outline="green", width=4,
    )

    # 红色 - 完整数据截取区域
    dx, dy, dw, dh = regions["data"]
    draw.rectangle([dx, dy, dx + dw, dy + dh], outline="red", width=4)

    # 蓝色 - 各列边界
    for col_key, col_region in regions["columns"].items():
        cx, cy, cw, ch = col_region
        draw.rectangle([cx, cy, cx + cw, cy + ch], outline="blue", width=2)

    # 青色 - 箭头搜索区域
    for ax, ay in [regions["arrow_left_expected"], regions["arrow_right_expected"]]:
        m = ARROW_SEARCH_MARGIN
        draw.rectangle([ax - m, ay - m, ax + m, ay + m], outline="cyan", width=2)

    # 黄色十字 - 箭头匹配位置
    for pt, color in [(arrow_left_pt, "yellow"), (arrow_right_pt, "yellow")]:
        if pt is None:
            continue
        px, py = pt
        r = 15
        draw.line([(px - r, py), (px + r, py)], fill=color, width=3)
        draw.line([(px, py - r), (px, py + r)], fill=color, width=3)

    # 品红色 - 页数监测区域
    if page_num_region is not None:
        px, py, pw, ph = page_num_region
        draw.rectangle([px, py, px + pw, py + ph], outline="magenta", width=3)

    path = os.path.join(OUTPUT_DIR, "debug_marked.png")
    overlay.save(path)
    log(f"  已保存: {path}")
    log(f"    绿色=标题栏, 红色=数据区域, 蓝色=列边界")
    log(f"    青色=箭头搜索区, 黄色十字=箭头匹配")
    log(f"    品红色=页数监测区域")


# ============================================================
# 调试模式
# ============================================================

def run_debug_mode():
    log("=" * 55)
    log("  调试模式 - 验证标题栏、箭头、数据区域定位")
    log("=" * 55)

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # 1. 全屏截图
    log("步骤 1/6: 截取全屏...")
    full = pyautogui.screenshot()
    full.save(os.path.join(OUTPUT_DIR, "debug_fullscreen.png"))
    log(f"  已保存: debug_fullscreen.png  ({full.size[0]}x{full.size[1]}px)")

    # 2. 查找标题栏
    log("步骤 2/6: 定位标题栏...")
    title_path = resolve_image_path(TITLE_FILE)
    if not title_path:
        log("错误: 找不到标题栏图片!")
        sys.exit(1)
    title_loc = match_template(full, title_path, CONFIDENCE)
    if title_loc is None:
        log("错误: 屏幕上找不到标题栏!")
        log("  检查: 排行榜窗口是否可见?")
        log(f"  检查: debug_fullscreen.png 中是否有与 {title_path} 匹配的区域?")
        sys.exit(1)
    log(f"  标题栏: left={title_loc.left}, top={title_loc.top}, "
        f"{title_loc.width}x{title_loc.height}px")

    # 3. 计算各区域
    log("步骤 3/6: 计算数据区域和列边界...")
    regions = calc_regions(title_loc)
    log(f"  数据区域: {regions['data']}")
    for k, v in regions["columns"].items():
        log(f"  列 '{k}': {v}")

    # 4. 查找箭头
    log("步骤 4/6: 定位箭头按钮...")
    arrow_left_pt = find_arrow(full, ARROW_LEFT_FILE,
                               regions["arrow_left_expected"], title_loc)
    arrow_right_pt = find_arrow(full, ARROW_RIGHT_FILE,
                                regions["arrow_right_expected"], title_loc)
    log(f"  左箭头:  {arrow_left_pt}")
    log(f"  右箭头: {arrow_right_pt}")

    if arrow_left_pt is None or arrow_right_pt is None:
        log("  警告: 一个或多个箭头未找到!")
        log("  请确认 arrow_left.png 和 arrow_right.png 与当前界面匹配。")
        log("  脚本仍会生成调试图片供你检查。")

    # 计算页数监测区域用于标注
    page_num_region = None
    if arrow_left_pt and arrow_right_pt:
        page_num_region = get_page_number_region(arrow_left_pt, arrow_right_pt)
        log(f"  页数区域: {page_num_region}")
    else:
        log("  页数区域: 无法计算（箭头缺失）")

    # 5. 绘制标注图
    log("步骤 5/6: 绘制调试标注图...")
    draw_debug_overlay(full, title_loc, regions, arrow_left_pt, arrow_right_pt,
                       page_num_region)

    # 6. 截取测试页
    log("步骤 6/6: 截取测试页...")
    data_region = regions["data"]
    # 点击聚焦窗口
    cx = data_region[0] + data_region[2] // 2
    cy = data_region[1] + data_region[3] // 2
    pyautogui.click(int(cx), int(cy))
    time.sleep(0.3)

    # 截取完整数据区域
    capture_region(data_region, os.path.join(OUTPUT_DIR, "test_page.png"))

    # 截取各列
    for col_key, col_region in regions["columns"].items():
        fname = os.path.join(OUTPUT_DIR, f"test_col_{col_key}.png")
        capture_region(col_region, fname)

    log("")
    log("=" * 55)
    log("  调试完成 - 请检查 screenshots/ 目录")
    log("=" * 55)
    log("")
    log("  待检查文件:")
    log("    1. debug_fullscreen.png - 全屏截图")
    log("    2. debug_marked.png     - 标注图（含所有标记）")
    log("       绿色=标题栏, 红色=数据区域, 蓝色=列边界")
    log("       青色=箭头搜索区, 黄色十字=箭头匹配")
    log("    3. test_page.png        - 完整数据截取（3列）")
    log("    4. test_col_rank.png    - 排名列")
    log("    5. test_col_name.png    - 名字列")
    log("    6. test_col_power.png   - 战力列")
    log("")
    log("  如果位置有偏差，修改脚本顶部的参数后重新运行调试模式。")
    log("")
    log("  确认无误后运行: --full")
    log("")


# ============================================================
# 完整模式
# ============================================================

def run_full_mode():
    log("=" * 55)
    log(f"  完整模式 - 共 {TOTAL_PAGES} 页（OCR智能识别）")
    log("=" * 55)

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # 定位标题栏
    log("正在定位标题栏...")
    full = pyautogui.screenshot()
    title_path = resolve_image_path(TITLE_FILE)
    title_loc = match_template(full, title_path, CONFIDENCE)
    if title_loc is None:
        log("错误: 找不到标题栏!")
        sys.exit(1)

    regions = calc_regions(title_loc)
    log(f"数据区域: {regions['data']}")

    # 查找箭头
    log("正在定位箭头...")
    arrow_left_pt = find_arrow(full, ARROW_LEFT_FILE,
                                regions["arrow_left_expected"], title_loc)
    arrow_right_pt = find_arrow(full, ARROW_RIGHT_FILE,
                                regions["arrow_right_expected"], title_loc)
    if arrow_right_pt is None:
        log("错误: 找不到右箭头，无法翻页。")
        sys.exit(1)
    if arrow_left_pt is None:
        arrow_left_pt = (arrow_right_pt[0] - 254, arrow_right_pt[1])
        log(f"左箭头未找到，已估算位置: {arrow_left_pt}")
    else:
        log(f"左箭头:  {arrow_left_pt}")
    log(f"右箭头: {arrow_right_pt}")

    # 计算页数监测区域
    page_num_region = get_page_number_region(arrow_left_pt, arrow_right_pt)
    log(f"页数识别区域: {page_num_region}")

    # 初始化OCR（首次会下载/加载模型）
    _init_ocr()

    log("")
    log("  >>> 游戏屏蔽了模拟点击。 <<<")
    log("  >>> 看到提示后，请手动点击游戏中的右箭头! <<<")
    log("")

    captured = set()  # 已截取的页码

    while len(captured) < TOTAL_PAGES:
        # OCR识别当前页码
        log("  识别当前页码...")
        page_num = read_page_number(page_num_region)
        if page_num is None:
            log("  警告: 无法识别页码，1秒后重试...")
            time.sleep(1)
            continue

        log(f"  当前页码: {page_num}")

        if page_num in captured:
            log(f"  >>> 第 {page_num} 页已截过，请翻页 <<<")
        else:
            # 截取这一页
            log(f"--- 截取第 {page_num} 页 ---")
            capture_region(regions["data"],
                           os.path.join(OUTPUT_DIR, f"page_{page_num:02d}.png"))
            for col_key, col_region in regions["columns"].items():
                capture_region(col_region,
                               os.path.join(OUTPUT_DIR,
                                            f"page_{page_num:02d}_{col_key}.png"))
            captured.add(page_num)
            log(f"  已截取: {sorted(captured)}")

        # 检查是否全部完成
        missing = sorted(set(range(1, TOTAL_PAGES + 1)) - captured)
        if not missing:
            log("  全部页面已截取!")
            break

        log(f"  缺失: {missing}")
        log(f"  [!] 请点击右箭头翻页...")
        if not wait_for_page_flip(page_num_region):
            log("  超时，退出。")
            break
        # 等待翻页动画完成
        time.sleep(0.5)

    # 最终报告
    log("")
    log("=" * 55)
    missing = sorted(set(range(1, TOTAL_PAGES + 1)) - captured)
    if missing:
        log(f"  截取完成! 已截取: {sorted(captured)}")
        log(f"  缺失页面: {missing}")
        log(f"  请翻到缺失的页面后重新运行 --full")
    else:
        log(f"  全部 {TOTAL_PAGES} 页截取完成!")
    log(f"  文件保存在 '{OUTPUT_DIR}/'")
    log("=" * 55)


# ============================================================
# 入口
# ============================================================

def main():
    log("PyAutoGUI 安全退出: 随时将鼠标移到屏幕左上角 (0,0) 即可中止。")
    log(f"模板目录: '{FEATURE_DIR}/'")
    log(f"截取列: {[c['label'] for c in COLUMNS.values() if c['width'] > 0]}")
    log(f"数据区域: 标题栏左侧 {DATA_LEFT_OFFSET}px, 标题栏下方 {DATA_TOP_OFFSET}px, "
        f"{DATA_WIDTH}x{DATA_HEIGHT}px")
    log("")

    if len(sys.argv) > 1 and sys.argv[1] == "--full":
        run_full_mode()
    else:
        run_debug_mode()


if __name__ == "__main__":
    main()
