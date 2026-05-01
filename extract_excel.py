#!/usr/bin/env python3
"""
排行榜截图数据提取工具

读取 screenshots/ 中截好的列图片，用OCR识别每行的排名、名字、战力，
输出为 Excel 表格。
"""

import os
import glob
import re
import numpy as np
from PIL import Image
import openpyxl

# ============================================================
# 配置参数
# ============================================================

SCREENSHOT_DIR = "screenshots"
OUTPUT_EXCEL = "ranking_data.xlsx"
ROWS_PER_PAGE = 9          # 每页数据行数（最后一页可能不足）
TOTAL_PAGES = 12


# ============================================================
# 工具函数
# ============================================================

def init_ocr():
    """初始化OCR引擎（支持中文+数字）。"""
    import easyocr
    print("初始化OCR引擎...")
    return easyocr.Reader(['ch_sim', 'en'], gpu=False)


def detect_row_bounds(img: Image.Image, num_rows: int):
    """
    检测列图片中的行边界。
    使用水平投影法：找各行之间的间隙（像素值低谷）。
    返回 [(top, bottom), ...] 共 num_rows 个区间。
    """
    gray = img.convert('L')
    arr = np.array(gray, dtype=int)
    h, w = arr.shape

    # 水平投影：每行的像素总和
    projection = arr.sum(axis=1)

    # 用等分法作为初始估计
    row_h = h / num_rows

    bounds = []
    for i in range(num_rows):
        center = int((i + 0.5) * row_h)
        # 在中心附近找投影最小值（行间隙）
        search_radius = int(row_h * 0.3)
        lo = max(0, center - search_radius)
        hi = min(h - 1, center + search_radius)
        gap_y = lo + int(np.argmin(projection[lo:hi + 1]))

        # 等分边界作为默认
        top = int(i * row_h)
        bot = int((i + 1) * row_h)

        if i > 0:
            # 上边界：上半部分的中点
            prev_center = int((i - 0.5) * row_h)
            top = (prev_center + gap_y) // 2
        if i < num_rows - 1:
            # 下边界：下半部分的中点
            next_center = int((i + 1.5) * row_h)
            bot = (gap_y + next_center) // 2

        top = max(0, min(top, h - 5))
        bot = max(top + 5, min(bot, h))
        bounds.append((top, bot))

    return bounds


def ocr_number(reader, img: Image.Image) -> str:
    """识别纯数字（排名、战力）。"""
    arr = np.array(img)
    results = reader.readtext(arr, allowlist='0123456789', detail=0)
    if results:
        return results[0].strip().replace(' ', '')
    return ''


def ocr_name(reader, img: Image.Image) -> str:
    """识别玩家名字（中文）。"""
    arr = np.array(img)
    results = reader.readtext(arr, detail=0)
    if results:
        return results[0].strip()
    return ''


def extract_page(reader, page_num: int) -> list[tuple]:
    """
    提取一页的数据。
    读取该页的三列图片，切割成行，逐行OCR。
    返回 [(排名, 名字, 战力), ...]。
    """
    rank_path = os.path.join(SCREENSHOT_DIR, f"page_{page_num:02d}_rank.png")
    name_path = os.path.join(SCREENSHOT_DIR, f"page_{page_num:02d}_name.png")
    power_path = os.path.join(SCREENSHOT_DIR, f"page_{page_num:02d}_power.png")

    if not all(os.path.exists(p) for p in [rank_path, name_path, power_path]):
        print(f"  第{page_num}页缺少文件，跳过")
        return []

    rank_img = Image.open(rank_path)
    name_img = Image.open(name_path)
    power_img = Image.open(power_path)

    # 用名字列（最宽、文字最多的列）检测行边界
    row_bounds = detect_row_bounds(name_img, ROWS_PER_PAGE)

    data = []
    for i, (top, bot) in enumerate(row_bounds):
        rank_cell = rank_img.crop((0, top, rank_img.width, bot))
        name_cell = name_img.crop((0, top, name_img.width, bot))
        power_cell = power_img.crop((0, top, power_img.width, bot))

        rank_text = ocr_number(reader, rank_cell)
        name_text = ocr_name(reader, name_cell)
        power_text = ocr_number(reader, power_cell)

        # 跳过空行（最后一页可能不足9行）
        if not rank_text and not name_text and not power_text:
            continue

        # 战力文本清理
        power_clean = re.sub(r'\D', '', power_text)

        data.append((rank_text, name_text, power_clean))

    return data


# ============================================================
# 主流程
# ============================================================

def main():
    print("=" * 55)
    print("  排行榜数据提取 -> Excel")
    print("=" * 55)

    # 查找已截取的页面
    rank_files = sorted(glob.glob(os.path.join(SCREENSHOT_DIR, "page_*_rank.png")))
    if not rank_files:
        print("没有找到截图文件！请先运行 capture_ranking.py 截取排行榜。")
        return

    pages = []
    for f in rank_files:
        m = re.search(r'page_(\d+)_rank', os.path.basename(f))
        if m:
            pages.append(int(m.group(1)))
    pages = sorted(pages)

    print(f"找到 {len(pages)} 个已截取页面: {pages}")

    missing = sorted(set(range(1, TOTAL_PAGES + 1)) - set(pages))
    if missing:
        print(f"缺失页面: {missing}")
        print(f"请先截取缺失的页面")

    reader = init_ocr()

    all_data = []
    for page_num in pages:
        print(f"处理第 {page_num} 页...")
        page_data = extract_page(reader, page_num)
        all_data.extend(page_data)
        print(f"  提取 {len(page_data)} 行")

    if not all_data:
        print("没有提取到数据！")
        return

    # 写入Excel
    print(f"\n写入Excel: {OUTPUT_EXCEL}")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "排行榜数据"
    ws.append(["排名", "名字", "最高战斗力"])

    for rank, name, power in all_data:
        ws.append([rank, name, power])

    # 自动调整列宽
    ws.column_dimensions['A'].width = 8
    ws.column_dimensions['B'].width = 20
    ws.column_dimensions['C'].width = 16

    wb.save(OUTPUT_EXCEL)

    print(f"\n完成! 共 {len(all_data)} 行数据 -> {OUTPUT_EXCEL}")

    if missing:
        print(f"注意: 缺失第 {missing} 页的数据，请补截后重新运行此脚本。")


if __name__ == "__main__":
    main()
