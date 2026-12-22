# Rev 1 适配说明

本文记录《Naruto RPG - Uketsugareshi Hi no Ishi (Japan) (Rev 1)》相对 Rev 0 的移植要点，以及构建脚本中对应的实现位置。

## 版本识别

| 版本 | SHA-256 | MD5 |
|------|---------|-----|
| 日版 Rev 0 | `df4c388a4f900b9a1eca038db591533864d9dbb98c00f41ad076b5b55c877538` | `edebadbee7e89aede8bdf6d245580085` |
| 日版 Rev 1 | `8b38c03b9b4e5caafc5421429ba1072228a172fc54a4833731f3ea8d417e1e80` | `064b4a2a29134a638f4d38f3c3fd4b98` |

`rom_profiles.py` 的 `detect_profile()` 只接受完整文件的 SHA-256；`patch.py --version` 默认为 `auto`，也可显式指定 `rev0` 或 `rev1`，但显式指定时仍会校验哈希。哈希不匹配不会写盘。

## 空闲区与地址迁移

Rev 1 的代码、文本和原字库位置与 Rev 0 不同。构建时先校验源 ROM 中待复制的源区域和查表函数签名，再要求所有目标区域确实为 `0xFF` 空闲字节，随后写入以下布局：

| 区域 | Rev 1 源偏移 | 新位置 | 大小/说明 |
|------|--------------|--------|-----------|
| 8×16 原字库 | `0xD31EC` | `0x4FC900` | `0xC000` |
| 8×8 原字库 | `0xDF1EC` | `0x4B2D00` | `0x1C00` |
| 8×16 原映射表 | `0x47650C` | `0x4EABE0` | `0xAF0`，699 项（`0x2BB`） |
| 8×8 原映射表 | `0x477000` | `0x616070` | `0x32C`，202 项（`0xCA`） |
| 8×16 查表 hook 本体 | — | `0x4EAAC0` | 由 `prepatch.json` 的 hook 代码复制并修正指针 |
| 8×8 查表 hook 本体 | — | `0x615FC0` | 同上 |

原查表入口 `0x5D888` / `0x5D920` 被替换为 8 字节 veneer，跳转到上述新 hook。Rev 1 的字模基址指针位于 `0x5B8F4` / `0x5B928`（8×16）与 `0x5B970` / `0x5B9A4`（8×8），构建时改指向新字库基址。

新增字符分别追加到：

| 项目 | 8×16 | 8×8 |
|------|------|-----|
| 追加映射起点 | `0x4EB6D0` | `0x61639C` |
| 追加字模起点 | `0x508900` | `0x4B4900` |
| 映射容量终点 | `0x4ED884` | `0x618550` |
| 字模容量终点 | `0x52A440` | `0x4C56A0` |
| 字符数地址 | `0x4EAB04` | `0x616058` |

两版的空闲区推导容量均为 **2157** 个新字符（`profile_capacity()` 取四处上限的最小值）。当前译文、字体与 `muzai12` 渲染方式正好使用 2157 个新字模；如果以后增加新译文字符，构建会在写盘前报告容量不足，需要先扩大布局或合并/替换现有字形。

## 文本偏移映射

Rev 1 的文本槽位整体移动，但不是单一常数偏移。`map_rev1_text_offset()` 实现如下规则（输入为 `translations.json` 中的 Rev 0 源偏移）：

| Rev 0 源偏移 | Rev 1 目标偏移 |
|--------------|----------------|
| `0x6DA84` ≤ offset < `0x70FC4` | `offset + 0x94` |
| `offset == 0x70FC4` | `0x71068` |
| `offset == 0x97AAA` | `0x97B40` |
| 其余 `0x70FC4` < offset ≤ `0xD025A` | `offset + 0x98` |

`0x70FC4` 是特殊的开场台词槽位：Rev 1 把原文缩短为 `これでキミもナイス・ガイだ！` 并移动到了独立槽位，因此 `prepare_translations()` 会同时替换该条的 `original`、`hex`、`length`。另有 6 条原文在 Rev 1 发生改写，集中定义在 `REV1_CHANGED_ORIGINALS` 中（`0x74FBC`、`0x74FCC`、`0x74FE0`、`0x74FF4`、`0x75008`、`0x75118`）。源 ROM 逐条校验仍会核对每个 `hex`，任何版本不符都会中止。

## 两个运行时问题

### 1. 8×8 与 8×16 必须共享同一个 mapping key

同一段两字节文本会在不同界面被 8×8 和 8×16 两套查表例程复用。Rev 0 上游实现曾让 8×8 表从另一个 key 起点追加，结果同一串 ROM 字节在对话（8×16）能查到字，在标题菜单（8×8）却查到错误或重复字形。

现在两张表都写入：

```text
mapping_key = profile.mapping_key_start_8x16 + index
```

只让两项指向的字模索引不同：8×16 使用 `font_index_start_8x16 + index`，8×8 使用 `font_index_start_8x8 + index`。Rev 1 的新 key 从 `0xE5B4` 开始：Rev 1 原有 8×16 表比 Rev 0 多出 `0xE5B3` 一项，所以不能沿用 `0xE5B0` 起点。

### 2. hook 末尾端点仍残留 Rev 0 value-table 指针

`prepatch.json` 来自 Rev 0。它的查表 hook 主体已把主要二分查找 literal 改到 Rev 1 的新映射表，但函数末尾处理首尾端点时还留有一个旧地址：

- 8×16 hook：`0x08476412`
- 8×8 hook：`0x08476F02`

二分查找在中途命中时通常走另一个已重定向的 literal，但空格（`0x8140`）等位于表首/表尾的 key 会命中残留指针。Rev 1 下该地址读出的不是映射表，索引随机，表现为标题菜单空格变成重复乱码。

`build_memory_patches()` 在写入前强制要求旧指针恰好出现一次，并分别替换为：

- 8×16：`0x084EABE2`（`NEW_MAPPING_TABLE_8X16 + 2`）
- 8×8：`0x08616072`（`NEW_MAPPING_TABLE_8X8 + 2`）

最终 hook 中两个 value-table literal 都指向同一张新表的 value 字段起点；`tests/test_integration_rev1.py` 会在真实构建产物上验证旧指针为零、新指针出现两次。

## 字体渲染与可读性优化

8×8 小字使用 Fusion Pixel 8px 等宽字体，8×16 大字使用上游作者推荐的 MuzaiPixel k8x12（`MZPXorig.ttf`）。两套都是原生点阵设计，渲染时不做缩放、抗锯齿或灰度阈值。

### 8×8 标题与小字

- 仓库字体 `fusion-pixel-8px-monospaced-zh_hans.ttf` 与官方最新发行版 `2026.11.10` 中的同名字体逐字节一致。FreeType 以 `px_size=8 + FT_LOAD_TARGET_MONO` 渲染出的 7×7 位图，与官方 `bdf` / `ms.bitmap.ttf` 的原生 strike 逐像素一致（官方 BDF 只是把同一字形在 8×8 格内下移一行，笔画与亮点数相同）。所以标题菜单不是字体选错，也不是轮廓被隐式缩小。
- 真正的可读性问题来自配色：标题菜单未选中项原来使用调色板 BG00 第 5 色 `0x5AD6`，即约 `#B5B5B5`；它在白底上的对比度只有约 2.1:1。7×7 的复杂简体字笔画很密，在这个对比度下容易看成发虚或涂抹。
- Rev 1 的 `build_memory_patches()` 会在 ROM `0xD0618` 处校验原值 `0x5AD6`，再写入 `0x35AD`（约 `#6B6B6B`，白底对比度约 5.3:1）。这是标题菜单 BG00 的第 5 个 BGR555 颜色，选中项的深蓝色 `0x30C6` 不受影响；实机截图逐色统计确认只有未选中文字的 181/181/181 变成 107/107/107，其余标题画面颜色不变。
- 把 Fusion Pixel 8px 改成 9px 会让 8×8 格内亮点数增加约 26%（例如“影”25→38），复杂字反而更拥挤；因此正式方案保留 8px 原生点阵，只提高未选中文字的对比度。

### 8×16 正文

- 旧参考构建用 `cell_size=(8, 12)` 调 FreeType，把 12px 的字形横向挤成 5×11，再上下填充到 8×16，笔画和列大量丢失，正是最早“瘦长、断笔”的根因。
- 也试过把矢量黑体压成 8×16，以及把 GNU Unifont 16px 原生点阵用横向 OR 压缩成 8px 宽。这两条路线虽然都是确定的 1px 像素，但 16px 高的字形在 8px 宽度下仍偏瘦高、笔画密集，实机长段阅读明显不如 12px 点阵轻松，因此不再作为正式方案。
- `MZPXorig.ttf` 在 `set_pixel_sizes(0, 12) + FT_LOAD_TARGET_MONO` 下，汉字约 7×11 像素、步进 8px，本来就是为 8px 宽的 k8x12 格设计的。`_render_8x16()` 的默认 `muzai12` 模式用 `ft_render_mono_metrics()` 保留 `bitmap_left` / `bitmap_top`，再由 `blit_baseline(..., baseline=12)` 原样放入 8×16 格，不缩放也不重采样。
- `MZPXorig.ttf` 覆盖当前全部 2,157 个字符（含 Fusion Pixel 8px 缺少的 `β`，缺字 0）。许可证见 `assets/fonts/MuzaiPixel-LICENSE.md`。旧的 Unifont 文件与许可证已移除。

`--8x16-scale` 默认为 `muzai12`，即上述正式方案。其余取值仅作兼容或实验用途：`bitmap` 为 16px 原生点阵横向 OR 压缩（适用于 Unifont 等 16×16 字体），`none` 为矢量字体 32px 超采样覆盖度压缩（配合 `--8x16-weight` 调整可变字重），`scale|pad` 为旧版 8×12 压缩路径，均不用于当前参考构建。

## 构建与补丁

当前参考构建命令见根目录 `readme.md`。使用仓库自带的 Fusion Pixel 8px、`MZPXorig.ttf` 与 `--fallback-font .../MZPXorig.ttf`（默认 `--8x16-scale muzai12`）时，构建统计为：

- 有效译文：12,546 条
- 新增字模：2,157 个（容量 2,157，正好用满）
- 版本适配/预制补丁：13 处（含标题未选中文字对比度调色板 1 处）
- 当前参考汉化 ROM SHA-256：`04de4ea87a4f702da728c5f02280f8835b13cba352d092cf258dc8e15e6a91c9`

译文、字体或代码再次变更后，该哈希会变化；应以构建命令输出的哈希为准，并重新生成 `patcher/diff-rev1.json`。`differ.py` 会把**第一个参数**的字节写入 diff，因此生成汉化补丁的调用顺序必须是：

```powershell
python python\differ.py `
  "Naruto RPG - Uketsugareshi Hi no Ishi (Japan) (Rev 1) (CHS).gba" `
  "Naruto RPG - Uketsugareshi Hi no Ishi (Japan) (Rev 1).gba" `
  -o patcher\diff-rev1.json
```

不要在生成 Rev 1 补丁时覆盖 `patcher/diff.json`，后者仍对应 Rev 0。`python/font_mapping.json` 同样保持为 Rev 0 数据；Rev 1 的映射输出建议写到单独的 `font_mapping_rev1.json`。

## 验证记录

- `pytest`：34 项通过，1 项跳过（`SourceHanSansCN-VF.ttf` 未随仓库分发时的可选可变字重测试）。覆盖哈希识别、显式版本校验、Rev 1 源/目标区校验、hook 旧指针替换、标题调色板原值校验与改写、文本偏移特例、`@`/空格编码、定长对齐、双表共享 key、容量错误、缺字回退、MuzaiPixel 原生 12px 基线定位、原生点阵 OR 压缩路径、灰度超采样辅助函数，以及真实 Rev 1 原版与当前汉化 ROM 的全量一致性。
- 静态产物：12,546 条译文写回后逐字节一致；2,157 个 8×8 与 8×16 字模均非空；`patcher/diff-rev1.json` 共 31,553 条、回放后与正式汉化 ROM 逐字节一致；607,786 个差异字节全部落在 13 处内存补丁、字数、映射表、字模与译文槽位的允许区间内。前端 `vue-tsc --noEmit` 与 Vite 生产构建通过。
- mGBA 0.10.5 实机（4× 整数缩放、软件显示驱动）：标题四项菜单中未选中文字由 181/181/181 变为 107/107/107，选中项蓝色保持 49/49/99，其余标题画面颜色不变；从“开始”进入开场中文旁白，连续核对“这里是火之国（ひのくに）的木叶隐村（このはがくれのさと）”“忍者学校（学院）的吊车尾”“鸣人每天总是恶作剧”“有一次鸣人利用自己／想要抢夺卷轴（まきもの）的水木那里”“得知了自己的身体里封印着袭击村子”等段落，汉字、假名注音、括号均笔画完整、行距稳定，未再出现瘦长压缩或灰阶涂抹。
