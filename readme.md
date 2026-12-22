# 火影忍者 RPG 汉化工程 (GBA)

本仓库为 GBA 游戏《火影忍者 RPG》的汉化与发布工程，**不包含、不分发任何 ROM 文件**。发布形式为：**汉化数据 + 与原版 ROM 的 binary diff**，配合 **HTML 网页 Patcher**，由用户在本机使用自有原版 ROM 打补丁得到汉化版。本工程采用 **MIT License** 开源，详见 [LICENSE](LICENSE)。

目前同时支持日版 **Rev 0** 与修订版 **Rev 1**。`patch.py` 和网页 Patcher 都会按 ROM 的 SHA-256 自动识别版本，并选择对应的地址布局与补丁数据。Rev 1 的移植细节见 [docs/REV1_PORT.md](docs/REV1_PORT.md)。

## 发布与使用方式

- **不提供 ROM**：请自行准备原版《火影忍者 RPG》GBA ROM。
- **补丁方式**：提供与**原版 ROM** 的 **binary diff**（补丁文件）以及 **HTML Patcher** 源码/页面。
- **用户流程**：在 [Patcher 页面](https://suhli.github.io/gba-narutorpg-chs/) 选择本地原版 ROM → 应用补丁 → 下载生成的汉化 ROM。

## 工程结构

```
gba-narutorpg-chs/
├── readme.md              # 本文件
├── LICENSE                # MIT License
├── hexproj/               # 静态分析：ImHex 工程
│   ├── font_edit.hexproj  # 字体/映射等标注（需自备 ROM 并重命名为 font_edit）
│   └── original.hexproj   # 原版 ROM 分析用工程（可选）
├── python/                # Python 工具脚本
│   ├── requirements.txt   # freetype-py, pillow, click
│   ├── rom_profiles.py    # Rev 0 / Rev 1 地址布局、哈希与文本偏移适配
│   ├── patch.py           # 构建汉化 ROM：字模注入 + 译文写回（产出供 differ 生成 diff）
│   ├── differ.py          # 生成原版→汉化 ROM 的 diff.json（供网页 Patcher 使用）
│   └── debug/             # 字模、文本导出等脚本
│       ├── 8x8_font.py    # TTF → 8×8 GBA 字模
│       ├── 8x16_font.py   # TTF → 8×16 GBA 字模
│       ├── text_dumper.py # ROM 文本导出为 JSON（Shift-JIS）
│       └── text_dump/     # 文本导出输出（text_chunk_*.json）
├── assets/fonts/          # 构建用开源字体及许可证
├── tests/                 # pytest 单元测试与可选真实 ROM 集成校验
├── docs/                  # 技术说明
└── patcher/               # HTML Patcher 源码
    ├── diff.json          # Rev 0 汉化补丁
    └── diff-rev1.json     # Rev 1 汉化补丁
```

| 模块 | 说明 | 状态 |
|------|------|------|
| **hexproj** | ImHex 工程：ROM 内字体、mapping、二分查找等区域标注，便于分析与手工编辑 | ✅ 已有 |
| **python** | 构建汉化 ROM（patch.py）与生成 diff.json（differ.py）的流水线；字模/文本导出脚本 | ✅ 就绪 |
| **patcher** | 网页端 Patcher：用户在本机用 **diff.json** 对原版 ROM 打补丁得到汉化 ROM（含 ROM 内预制 patch）；在线地址见下方 | ✅ 可用 |

---

## 开发方式

### 环境与依赖

- **Python**：3.14+，用于汉化构建与 diff 生成（见下方 python 模块）。
- **Node/pnpm**：用于 Patcher 前端开发与构建（见下方 patcher 模块）。
- **ImHex**（可选）：用于 ROM 静态分析与字体编辑（见下方 hexproj 模块）。

### 支持的原版 ROM

| 版本 | SHA-256 | MD5 |
|------|---------|-----|
| 日版 Rev 0 | `df4c388a4f900b9a1eca038db591533864d9dbb98c00f41ad076b5b55c877538` | `edebadbee7e89aede8bdf6d245580085` |
| 日版 Rev 1 | `8b38c03b9b4e5caafc5421429ba1072228a172fc54a4833731f3ea8d417e1e80` | `064b4a2a29134a638f4d38f3c3fd4b98` |

请使用未修改的对应版本 ROM；哈希不匹配时构建脚本与网页 Patcher 都会拒绝处理。仓库和发布页面均不提供 ROM。

### hexproj（ImHex 静态分析）

- 使用 [ImHex](https://github.com/WerWolv/ImHex) 打开工程，需在同目录下放置并重命名好的 GBA ROM。

| 工程文件 | 用途 | 所需 ROM 文件名 |
|----------|------|-----------------|
| **font_edit.hexproj** | 字体编辑：字模、mapping、二分查找等标注 | 将 ROM 重命名为 `font_edit`（或 `font_edit.gba`） |
| **original.hexproj** | 原版 ROM 静态分析、阅读与定位 | 将原版 ROM 重命名为 **`original.gba`** |

**font_edit 使用**：ROM 放到 `hexproj/`，重命名为 `font_edit` 或 `font_edit.gba`，用 ImHex 打开 `font_edit.hexproj`。  
**original 使用**：原版 ROM 重命名为 `original.gba`，用 ImHex 打开 `original.hexproj`。

工程内已标注：8×8/8×16 字模与 mapping、迁移后二分查找、新加 8×8 mapping、8×16 映射引用、菜单表与剧情样本等，便于汉化时定位与修改。请使用与本工程对应的 GBA ROM，否则偏移可能不匹配；ROM 需自行准备，仓库不包含任何 ROM。

### python（汉化构建与 diff 生成）

- **用途**：制作汉化数据与 diff，**不是**用户打补丁用。`patch.py` 在本地将字模与译文写回 ROM，产出完整汉化 ROM；`differ.py` 比较原版与汉化 ROM，生成 **diff.json** 供网页 Patcher 使用。

**字体**（8×8 与 8×16 可指定不同字体，只传一个路径则共用同一字体）：

| 尺寸 | 推荐字体 | 来源与文件 |
|------|----------|------------|
| **8×8** 小字 | [Fusion Pixel Font](https://github.com/TakWolf/fusion-pixel-font)（缝合像素字体） | 使用其 **8px 等宽 TTF**，如 `fusion-pixel-8px-monospaced-zh_hans.ttf` |
| **8×16** 大字 | [MuzaiPixel](https://github.com/DWNfonts/MuzaiPixel)（目哉像素 k8x12） | 使用仓库自带的 `MZPXorig.ttf`；以 12px 原生单色点阵渲染，按基线放入 8×16 |

GBA 的 8×16 字模每格只有 8×16 像素。MuzaiPixel k8x12 本来就是为 8px 宽、12px 高的点阵设计的：`MZPXorig.ttf` 在 FreeType 的 12px 单色模式下，每个汉字约 7×11 像素、步进 8px，能完整放入 8×16 格而不需要横向挤压。`patch.py` 用字形自身的 `bitmap_left` / `bitmap_top` 按 12px 基线定位，不做缩放、重采样或灰度阈值；笔画是确定的 1px 像素。与把 16×16 字体压成 8px 宽相比，它保留了更宽松的横向笔画间距；与旧版把 12px 字形塞进 8×12 格再拉伸相比，它不会丢列或断笔。仓库自带的 `MZPXorig.ttf` 覆盖当前全部 2,157 个字（含 `β`，缺字 0），许可原文见 `assets/fonts/MuzaiPixel-LICENSE.md`。

8×8 标题与小字继续使用 Fusion Pixel 8px；它的字形本来就是原生 7×7 点阵，和官方 BDF 位图逐像素一致。标题菜单此前显得“涂抹”，主要原因是未选中项使用 BGR555 `0x5AD6`（约 `#B5B5B5`，在白底上对比度仅约 2.1:1），密集汉字在低对比度下很容易发虚。Rev 1 构建会把该调色板项改为 `0x35AD`（约 `#6B6B6B`，对比度约 5.3:1），选中项的深蓝色保持不变。

构建器还会把同一字符的 Fusion Pixel 9px 渲染结果仅作为“候选笔画掩码”，不把 9px 字模直接写进 ROM。只有候选像素同时邻接当前 8px 字模中至少两个不同的八邻域连通块时，才补上这一个像素；补完后立即重算连通块，因此同一缺口只会接通一次，不会被填成粗线。全量 2,157 字中有 425 字发生这种最小补笔，共增加 548 个像素（每个受影响字符平均 1.29 个），八邻域连通块由 3,160 降到 2,592；没有断笔的字形和标题选中项保持原样，其余笔画也不会被重画。

自动补笔之后，构建器只对实机复核仍过密的“始”“删”使用两项明确的 7×7 手调覆写：让“女/台”和“册/刂”各自成为独立部件，并保留 8×8 格右下角的空列、空行。覆写仅进入 8×8 字模，不改动 8×16 正文或其他标题字形。

`--8x16-scale` 默认为 `muzai12`，即上述正式方案。`bitmap`（16px 原生点阵横向 OR 压缩，适用于 Unifont 等 16×16 字体）、`none`（矢量字体 32px 超采样，可配合 `--8x16-weight` 调可变字重）与 `scale|pad`（旧版 8×12 压缩兼容路径）仅作实验或兼容保留，不用于当前参考构建。

Rev 1 译文库还做了一轮全量精校：补齐遗漏、半译和空槽，重排超出单行宽度的断句，统一人物、地名、组织与忍术专名，并修正病句、语气和火影世界观术语。文本库共有 12,633 条记录，其中 82 条标记为跳过、5 条为同一地址的重复提取残留；最终构建写入 12,546 条有效译文。有效空槽、括号外残留假名和旧专名异译均为 0。详细范围与验证数据见 [docs/REV1_PORT.md](docs/REV1_PORT.md)。

**依赖**：

```bash
pip install -r python/requirements.txt   # freetype-py, pillow, click
```

**常用命令**（在仓库根目录执行）：

| 操作 | 命令 |
|------|------|
| 构建汉化 ROM | `python python/patch.py 原版.gba assets/fonts/fusion-pixel-8px-monospaced-zh_hans.ttf assets/fonts/MZPXorig.ttf --fallback-font assets/fonts/MZPXorig.ttf -o 汉化.gba -m font_mapping.json`（`--version auto` 自动识别 Rev 0 / Rev 1） |
| 生成补丁 | `python python/differ.py 汉化.gba 原版.gba -o patcher/diff.json`（顺序是“汉化 ROM、原版 ROM”；Rev 1 输出到 `patcher/diff-rev1.json`） |
| 8×8 字模（debug） | `python python/debug/8x8_font.py`（脚本内配置 `font_path`、`chars`） |
| 8×16 字模（debug） | `python python/debug/8x16_font.py` |
| 文本导出（debug） | `python python/debug/text_dumper.py`（脚本内配置 `ROM_PATH`；输出到 `python/debug/text_dump`） |

**Rev 1 完整构建示例**（PowerShell，在仓库根目录执行）：

```powershell
$env:PYTHONPATH = (Resolve-Path vendor\pylibs).Path
python python\patch.py `
  "Naruto RPG - Uketsugareshi Hi no Ishi (Japan) (Rev 1).gba" `
  assets\fonts\fusion-pixel-8px-monospaced-zh_hans.ttf `
  assets\fonts\MZPXorig.ttf `
  --fallback-font assets\fonts\MZPXorig.ttf `
  -o "Naruto RPG - Uketsugareshi Hi no Ishi (Japan) (Rev 1) (CHS).gba" `
  -m font_mapping_rev1.json

python python\differ.py `
  "Naruto RPG - Uketsugareshi Hi no Ishi (Japan) (Rev 1) (CHS).gba" `
  "Naruto RPG - Uketsugareshi Hi no Ishi (Japan) (Rev 1).gba" `
  -o patcher\diff-rev1.json
```

`patch.py` 会先检查源 ROM 哈希、原文槽位、目标空闲区与字模容量，所有修改先在内存中完成；容量不足、缺字或越界时不会写出半成品。Rev 0 与 Rev 1 的字模扩展容量均为 2157 字，当前译文正好用满该容量。

字模输出为 `.bin` 与 `_preview.png`；文本导出为 `text_dump/text_chunk_*.json`。

**汉化导入流程**：从 `python/debug/text_dump/` 的 chunk 运行 `python python/translate_with_glm.py` 可生成/合并 `translate/translations.json`（需配置 `.env` 中的智谱 API Key）。`patch.py` 读取该文件将译文写回 ROM。

**直接优化汉化（修改 `translate/translations.json`）**：

- **手工或脚本编辑**：直接改 `translate/translations.json` 里对应条目的 `translation` 等字段即可生效，下次运行 `patch.py` 会使用新译文。编辑时须遵守下方「汉化原则」：**长度与 `original` 对齐**、**符号与控制符原样保留**。
- **批量重翻部分条目**（脚本会合并进现有 `translations.json`，无需从 text_dump 重新导出全部）：
  | 目的 | 命令 |
  |------|------|
  | 只重翻此前标为「不翻译」的条目 | `python python/translate_with_glm.py --skiped-only` |
  | 只重翻「原文与译文相同」的条目 | `python python/translate_with_glm.py --same-only` |
  | 全部重翻 | `python python/translate_with_glm.py --no-skip` |
  | 仅处理指定 chunk | `python python/translate_with_glm.py --files text_chunk_001.json` |
  | 仅统计待翻条数 | `python python/translate_with_glm.py --dry-run` |
  | 调整每批条数 | `python python/translate_with_glm.py --batch-size 200` |

完整翻译 prompt 见 `python/translate.instruction.md`。

### patcher（网页 Patcher）

- **技术栈**：Vite + Vue 3 + TypeScript，UnoCSS，包管理器 **pnpm**。
- **diff.json**：汉化补丁，由 `python/differ.py` 生成后放入 `patcher/diff.json`，格式为 `[{"pos": "0x...", "bytes": [...]}]`。

**开发与构建**：

```bash
cd patcher
pnpm install
pnpm dev      # 开发
pnpm build    # 构建，产物输出到 workspace/pages（供 GitHub Pages 托管）
pnpm preview  # 预览构建结果
```

用户打开部署页面或本地 `pnpm preview`，选择原版 GBA ROM，点击「打补丁并下载」即可；ROM 不上传，全部在浏览器内完成。

---

## 汉化原则

修改或生成 `translate/translations.json` 中的译文时，须遵守以下两点，否则 `patch.py` 写回 ROM 可能错位或乱码：

- **长度限制**：`patch.py` 会去掉译文首尾空白，并在写回时用半角/全角空格补齐到原文槽位；因此去掉首尾空白后的**字符数不得超过**对应 `original`。若表达过长，请压缩或删减；脚本不会静默截断超长译文，而是报错中止构建。同一句内多段（如菜单多项）时，各段总长度同样不能超过原文。
- **符号**：原文中的标点、控制符、占位符（如 `\n`、`%d`、`{name}`、`♥`、`…`、`！` 等）必须原样保留，不得删改或替换。

---

## 各模块说明

### hexproj（静态分析）

- 使用 [ImHex](https://github.com/WerWolv/ImHex) 打开 `font_edit.hexproj`，需在同目录下放置并重命名为 `font_edit` 的 GBA ROM。
- 工程内已标注 8×8/8×16 字模、mapping、二分查找函数、菜单与剧情样本等（详见上文「开发方式 → hexproj」）。

### python（脚本工具）

- **patch.py**：校验 `translate/translations.json`，按 `--version auto|rev0|rev1` 识别并适配 ROM，从 TTF 渲染 8×8/8×16 字模并注入 ROM，写入扩展字符映射，再将汉化文本写回 ROM，产出完整汉化 ROM，供 differ 生成 diff。`--fallback-font` 可指定主字体缺字时的回退 TTF。
- **differ.py**：第一个参数是汉化 ROM、第二个参数是原版 ROM，生成的 diff 中 `bytes` 为第一个参数（汉化后）的字节。Rev 0 输出 `patcher/diff.json`，Rev 1 输出 `patcher/diff-rev1.json`。
- **rom_profiles.py**：定义两个版本的哈希、字库/映射/查表 hook 的目标地址、文本偏移映射与容量检查。
- **tests/**：`pytest` 覆盖哈希识别、地址迁移、hook 端点修复、空格/`@` 编码、两张映射表共享 key、容量与缺字错误；若仓库父目录存在原版与汉化 Rev 1 ROM，还会自动运行真实 ROM 的一致性校验（未找到时跳过）。
- **debug/**：8×8/8×16 字模脚本、`text_dumper.py` 文本导出（Shift-JIS 扫描，导出为 JSON 分块）。依赖见 `requirements.txt`。

### patcher（HTML Patcher）

- **在线 Patcher**：[https://suhli.github.io/gba-narutorpg-chs/](https://suhli.github.io/gba-narutorpg-chs/)
- 用户在本机选择原版 ROM，网页先计算 SHA-256 并显示识别出的版本，再自动选用 **diff.json**（Rev 0）或 **diff-rev1.json**（Rev 1）打补丁。补丁内容包含 ROM 内预制修改与字模/译文等汉化数据。
- 纯前端 HTML/JS，无后端、无上传 ROM，所有处理在用户本机完成。

### 测试

```powershell
$env:PYTHONPATH = (Resolve-Path vendor\pylibs).Path
python -m pytest tests -q
```

默认单元测试不依赖商业 ROM。若将原版 Rev 1 放在仓库父目录（或通过 `NARUTO_REV1_ROM` 指定），并可选地通过 `NARUTO_CHS_ROM` 指定已构建汉化 ROM，则集成测试会检查 12,000 余条译文的源槽位、编码一致性、映射表顺序、hook 指针、非空字模以及“所有差异字节均位于允许写入区”。

## License

本工程采用 [MIT License](LICENSE) 开源。

## 法律与免责

- 本工程仅提供汉化数据与打补丁工具，不提供任何游戏 ROM。
- 请仅对您合法拥有的原版 ROM 进行打补丁；使用与传播 ROM 的责任由用户自行承担。
