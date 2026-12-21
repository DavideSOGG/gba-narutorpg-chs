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

两版的空闲区推导容量均为 **2157** 个新字符（`profile_capacity()` 取四处上限的最小值）。当前译文、字体与 `bitmap` 渲染方式正好使用 2157 个新字模；如果以后增加新译文字符，构建会在写盘前报告容量不足，需要先扩大布局或合并/替换现有字形。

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

## 8×16 字体渲染

8×8 小字使用 Fusion Pixel 8px 等宽字体，字模与上游 v0.1.15 一致。主要问题集中在 8×16 大字：

- 旧参考构建把 MuzaiPixel 的 12px 字形塞进 `cell_size=(8, 12)`，再上下填充到 8×16。12px 的点阵被强行横向挤成 8px，笔画和列大量丢失，所以实机文字瘦长、断裂。
- 也试过把矢量黑体（如思源黑体可变字体）压成 8×16：无论 16px 灰度覆盖度，还是 32px 超采样后按 4×2 面积覆盖率二值化，复杂字在 8px 宽度下仍需要靠阈值取舍，字重调低后笔画变细、调高后又容易在密集处出现涂抹粘连，长时间阅读不够稳定。

当前正式方案改用 **GNU Unifont 16.0.04**（`unifont-16.0.04.ttf`）。它是为 16×16 像素网格手工设计的原生点阵字体，和 GBA 的显示方式一致：

1. 用 FreeType 以 `16px + FT_LOAD_TARGET_MONO` 直接取出原始点阵，不再对矢量轮廓做抗锯齿或缩放。
2. 用 `blit_center()` 把字形放入 16×16 网格，再用 `compress_16w_to_8w(..., mode="or")` 把相邻两列合并成 8px 宽；这正是上游最早使用的 16px 点阵路线（`FashionBitmap16` 同款思路）。原生点阵的笔画本来就是 1px 的确定像素，OR 只负责保留笔画，不会产生灰阶混叠，因此比自动栅格化后再阈值化更干净。
3. 最后封装为原来的 GBA 4bpp 8×16 字模，不改变文本布局、字库容量或查表 hook。

仓库自带的 `unifont-16.0.04.ttf` 覆盖当前全部 2,157 个字符（缺字 0）。8×8 的 Fusion Pixel 缺少 `β`，由 `--fallback-font` 指向同一份 Unifont 补齐；Unifont 采用 SIL OFL 1.1 与 GPLv2+（含字体嵌入例外）双许可，随仓库附带 `Unifont-OFL-1.1.txt` 与 `Unifont-LICENSE.txt`。旧的 `MZPXorig.ttf` 与许可证已移除。

`--8x16-scale` 默认为 `bitmap`，即上述正式方案。其余取值仅作兼容或实验用途：`none` 为矢量字体 32px 超采样覆盖度压缩（配合 `--8x16-weight` 调整可变字重），`scale|pad` 为旧版 8×12 像素字体路径，均不用于当前参考构建。

## 构建与补丁

当前参考构建命令见根目录 `readme.md`。使用仓库自带的 Fusion Pixel 8px、`unifont-16.0.04.ttf` 与 `--fallback-font .../unifont-16.0.04.ttf`（默认 `--8x16-scale bitmap`）时，构建统计为：

- 有效译文：12,546 条
- 新增字模：2,157 个（容量 2,157，正好用满）
- 版本适配/预制补丁：12 处
- 当前参考汉化 ROM SHA-256：`6d25c3af1a449bb5a35e35965eb7905066d172aef73693d0023b98679b32fbef`

译文、字体或代码再次变更后，该哈希会变化；应以构建命令输出的哈希为准，并重新生成 `patcher/diff-rev1.json`。`differ.py` 会把**第一个参数**的字节写入 diff，因此生成汉化补丁的调用顺序必须是：

```powershell
python python\differ.py `
  "Naruto RPG - Uketsugareshi Hi no Ishi (Japan) (Rev 1) (CHS).gba" `
  "Naruto RPG - Uketsugareshi Hi no Ishi (Japan) (Rev 1).gba" `
  -o patcher\diff-rev1.json
```

不要在生成 Rev 1 补丁时覆盖 `patcher/diff.json`，后者仍对应 Rev 0。`python/font_mapping.json` 同样保持为 Rev 0 数据；Rev 1 的映射输出建议写到单独的 `font_mapping_rev1.json`。

## 验证记录

- `pytest`：32 项通过，1 项跳过（`SourceHanSansCN-VF.ttf` 未随仓库分发时的可选可变字重测试）。覆盖哈希识别、显式版本校验、Rev 1 源/目标区校验、hook 旧指针替换、文本偏移特例、`@`/空格编码、定长对齐、双表共享 key、容量错误、缺字回退、原生点阵 OR 压缩路径、灰度超采样辅助函数，以及真实 Rev 1 原版与当前汉化 ROM 的全量一致性。
- 静态产物：12,546 条译文写回后逐字节一致；2,157 个 8×8 与 8×16 字模均非空；607,784 个差异字节全部落在 12 处内存补丁、字数、映射表、字模与译文槽位的允许区间内。
- mGBA 0.10.5 实机：标题四项菜单正常；从“开始”进入开场中文旁白，连续核对“这里是火之国（ひのくに）的木叶隐村（このはがくれのさと）”“忍者学校（学院）的吊车尾”“给了鸣人巨大的影响／鸣人作为忍者（にんじゃ）觉醒了”“鸣人顺利从忍者学校毕业／迈出了下忍（げにん）的第一步”等段落，汉字、假名注音、括号与省略号均笔画清楚、间距稳定，未再出现灰阶涂抹感、粘连或断笔。
