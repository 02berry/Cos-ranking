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
    """初始化OCR引擎（GPU加速）。先尝试中文模型（名字识别更准），失败则用英文模型。"""
    import easyocr
    print("初始化OCR引擎（GPU）...")
    try:
        reader = easyocr.Reader(['ch_sim', 'en'], gpu=True)
        print("  中文+英文模型就绪")
        return reader
    except Exception as e:
        print(f"  中文模型加载失败: {e}")
        print("  改用英文模型（名字识别可能不准，建议开VPN后重试）")
        return easyocr.Reader(['en'], gpu=True)


def detect_row_bounds(img: Image.Image, num_rows: int):
    """
    检测列图片中的行边界。
    先用水平投影找行间隙，失败则回退到等分法。
    返回 [(top, bottom), ...] 共 num_rows 个区间。
    """
    h = img.height
    row_h = h / num_rows

    # 尝试用水平投影找行间隙
    gray = img.convert('L')
    arr = np.array(gray, dtype=int)
    projection = arr.mean(axis=1)

    # 在每个等分区域的上1/4处找最低点（行间隙）
    gaps = []
    for i in range(1, num_rows):
        lo = int(i * row_h - row_h * 0.25)
        hi = int(i * row_h + row_h * 0.10)
        lo, hi = max(0, lo), min(h - 1, hi)
        if hi > lo:
            gap_pos = lo + int(np.argmin(projection[lo:hi]))
        else:
            gap_pos = int(i * row_h)
        gaps.append(gap_pos)

    # 如果检测到的间隙数量不对或间距太离谱，用等分法
    if len(gaps) != num_rows - 1:
        gaps = [int(i * row_h) for i in range(1, num_rows)]

    # 从间隙构建行边界
    bounds = []
    prev_bot = 0
    for gap in gaps:
        bounds.append((prev_bot, gap))
        prev_bot = gap
    bounds.append((prev_bot, h))

    return bounds


def ocr_number(reader, img: Image.Image) -> str:
    """识别纯数字（战力）。"""
    # 放大2倍提升识别率
    w, h = img.size
    big = img.resize((w * 2, h * 2), Image.LANCZOS)
    arr = np.array(big)
    results = reader.readtext(arr, allowlist='0123456789', detail=0)
    if results:
        return results[0].strip().replace(' ', '')
    return ''


def ocr_name(reader, img: Image.Image) -> str:
    """识别玩家名字（中文）。"""
    # 放大2倍提升识别率
    w, h = img.size
    big = img.resize((w * 2, h * 2), Image.LANCZOS)
    arr = np.array(big)
    results = reader.readtext(arr, detail=0)
    if results:
        return results[0].strip()
    return ''


def extract_page(reader, page_num: int) -> list[tuple]:
    """
    提取一页的数据。
    排名按页数计算（第1页第1行=第1名，第12页最后一行=第100名）。
    返回 [(排名, 名字, 战力), ...]。
    """
    name_path = os.path.join(SCREENSHOT_DIR, f"page_{page_num:02d}_name.png")
    power_path = os.path.join(SCREENSHOT_DIR, f"page_{page_num:02d}_power.png")

    if not all(os.path.exists(p) for p in [name_path, power_path]):
        print(f"  第{page_num}页缺少文件，跳过")
        return []

    name_img = Image.open(name_path)
    power_img = Image.open(power_path)

    # 用名字列检测行边界，跳过第一行（表头）
    row_bounds = detect_row_bounds(name_img, ROWS_PER_PAGE + 1)
    row_bounds = row_bounds[1:]  # 跳过表头行
    row_bounds = row_bounds[:ROWS_PER_PAGE]  # 最多取9行

    # 排名起始值：第1页从1开始，第2页从10开始...
    rank_start = (page_num - 1) * ROWS_PER_PAGE + 1

    data = []
    for i, (top, bot) in enumerate(row_bounds):
        name_cell = name_img.crop((0, top, name_img.width, bot))
        power_cell = power_img.crop((0, top, power_img.width, bot))

        rank = rank_start + i
        name_text = ocr_name(reader, name_cell)
        power_text = ocr_number(reader, power_cell)

        # 跳过空行（最后一页可能不足9行）
        if not name_text and not power_text:
            continue

        power_clean = re.sub(r'\D', '', power_text)

        data.append((str(rank), name_text, power_clean))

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
