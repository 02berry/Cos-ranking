# CLAUDE.md - Ranking List Capture Project

## 项目概述

游戏排行榜自动截图 + OCR 数据提取工具。两阶段工作流：
1. `capture_ranking.py` — 模板匹配定位排行榜窗口，手动翻页 + OCR 识别页码，逐页截取排名/名字/战力列
2. `extract_excel.py` — 从截图用 easyocr 识别每行数据，输出 `ranking_data.xlsx`（100 名玩家，3 列）

游戏屏蔽所有模拟输入，翻页由用户手动点击箭头完成，脚本通过监控页面变化自动触发截图。

## 文件结构

| 文件 | 作用 |
|------|------|
| `capture_ranking.py` | 截图脚本：定位窗口 → 读取页码 → 等待翻页 → 截取 3 列 |
| `extract_excel.py` | 提取脚本：读取截图 → 检测行边界 → GPU OCR 识别 → 输出 Excel |
| `feature/` | 模板图片：title.jpg, arrow_left.png, arrow_right.png |
| `screenshots/` | 中间截图输出（page_XX.png / page_XX_name.png / page_XX_power.png） |
| `ranking_data.xlsx` | 最终输出：排名、名字、最高战斗力 |
| `requirements.txt` | 依赖清单 |

## Python 环境

- **无本地 venv**（已删除），使用 test 项目的 Python 3.12 venv
- Python 路径：`E:/PythonProject/test/.venv/Scripts/python.exe`
- PyCharm 解释器同样指向该路径
- 该 venv 包含 CUDA torch（GPU 加速 easyocr，RTX 5070）
- 安装新依赖：`"E:/PythonProject/test/.venv/Scripts/python.exe" -m pip install <package>`

## 两阶段工作流

### 阶段 1：截图（capture_ranking.py）

```
python capture_ranking.py
```

1. 定位屏幕上的标题栏（`feature/title.jpg`，置信度 0.8）
2. 找到左右箭头（`feature/arrow_left.png` / `arrow_right.png`，置信度 0.85）
3. OCR 读取箭头中间的页码（120×30px 区域，格式 "1/12"）
4. 截取当前页 3 列 → `screenshots/page_XX_rank.png / _name.png / _power.png`
5. 提示用户手动点击右箭头翻页
6. 监控页码变化（像素差异 > 5000 触发），自动进入下一页
7. 自动跳过已截取页面，缺失页最后汇总提示

### 阶段 2：提取 Excel（extract_excel.py）

```
python extract_excel.py
```

1. 扫描 `screenshots/` 目录找到所有已截取页面
2. 初始化 easyocr：优先中文+英文模型（GPU），失败则回退英文模型
3. 对每页的名称列图片检测行边界（水平投影法，检测 10 行后跳过表头）
4. 裁剪每行单元格，名字 OCR（中英文）、战力 OCR（纯数字 allowlist）
5. 排名按公式计算：`(page_num - 1) × 9 + row_index`（从第 1 名到第 100 名）
6. 写入 `ranking_data.xlsx`，列：排名 | 名字 | 最高战斗力

## 关键配置参数

### capture_ranking.py
- `TOTAL_PAGES = 12`，`ROWS_PER_PAGE = 9`
- `DATA_TOP_OFFSET = 35`（标题栏下沿到首行数据）
- `DATA_LEFT_OFFSET = -945`，`DATA_WIDTH = 730`，`DATA_HEIGHT = 650`
- 列定义：rank(120px) / name(205px) / power(125px)
- `PAGE_NUMBER_WIDTH = 120`，`PAGE_NUMBER_HEIGHT = 30`
- `PAGE_FLIP_TRIGGER_DIFF = 5000`（翻页触发像素差）

### extract_excel.py
- `SCREENSHOT_DIR = "screenshots"`，`OUTPUT_EXCEL = "ranking_data.xlsx"`
- `ROWS_PER_PAGE = 9`，`TOTAL_PAGES = 12`
- 行检测：在等分区域上 1/4 处用水平投影最低点找行间隙
- 列宽：排名 8，名字 20，战力 16

## 注意事项

- 游戏禁止模拟点击/键盘，只能移动鼠标，安全退出：鼠标移到屏幕左上角 (0,0)
- easyocr 中文模型需 VPN 下载（代理 127.0.0.1:7897），英文模型离线可用
- Windows 终端 GBK 编码会导致中文输出乱码（仅显示问题，Excel 数据正确）
- 截图时需确保游戏窗口不被遮挡，排行榜处于展开状态
