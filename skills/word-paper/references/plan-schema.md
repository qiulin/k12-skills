# plan.json 规范

`plan.json` 是唯一需要编写的输入文件；版式、校验、PDF 导出全部由 `scripts/render_workbook.py` 完成。UTF-8 编码，标准 JSON（不要注释、不要尾逗号）。

## 最小结构

```json
{
  "stage": "二年级上",
  "band": "lower",
  "words": [
    { "en": "phone", "cn": "手机", "cue": "放耳边：Hello!", "icon": "i-phone" }
  ],
  "groups": [
    { "title": "随身装备舱", "sub": "看得见的物品", "words": ["phone"] }
  ],
  "story": [
    { "text": "Xiaoyu picks up his {phone} and calls Grandpa." }
  ]
}
```

实际 `words` 需要 5–12 个，`groups` 需要 2–4 个且覆盖全部词，`story` 需要 3–6 个场景且覆盖全部词。

## 顶层字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `stage` | 是 | 学段/年级，如 `二年级上`、`小学五年级上`、`初一上`；显示在每页标题旁和 PDF 标题里，最多 18 字符 |
| `band` | 否 | `lower`（幼儿/小学 1–2 年级）或 `upper`（小学 3–6 年级/初高中）。省略时由 `stage` 推断：含“幼儿/学前/一年级/二年级/低年级”等判为 `lower`，其余为 `upper` |
| `words` | 是 | 5–12 个词条对象，顺序即 Day 1 与 Day 4 的顺序 |
| `groups` | 是 | 2–4 个分类，供 Day 2 归队；每个词必须出现且只出现一次 |
| `story` | 是 | 3–6 个场景（也接受 `{"scenes":[...]}`），供 Day 3 选词填空 |
| `test_order` | 否 | Day 5 看中文写英文的顺序；必须恰好包含全部词各一次。省略时按 `stage + words` 生成稳定的打乱顺序 |

## words[] 字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `en` | 是 | 英文单词/词组，保留空格；不含 `{ } < >`；最多 36 字符；不可重复（忽略大小写） |
| `cn` | 是 | 中文意思，建议 ≤ 8 个汉字，避免括号套括号 |
| `cue` | 是 | 低年级：动作口令/联想；高年级：搭配用法 + 中文。卡片最多显示 2 行 |
| `story_cn` | 否 | 仅在故事语境中的中文与 `cn` 不同时填写（如 `swing`：卡片 `荡秋千`，故事 `秋千`） |
| `icon` | 否 | 内置图标 id、对应英文词键，或单个 emoji；省略时优先匹配内置图标，否则用首字母色块 |
| `puzzle` | 否 | `first_letter` / `missing` / `scramble` / `fragments`；省略时自动分配 |

### 内置图标

- 这些 `en` 自动匹配：`phone`、`easier`、`simple`、`energy`、`pull or push`、`swing`、`make a list`、`camera`、`lift`、`lay the table`。
- 也可显式写 id：`i-phone`、`i-easier`、`i-simple`、`i-energy`、`i-pullpush`、`i-swing`、`i-list`、`i-camera`、`i-lift`、`i-table`。
- 其他图标写单个 emoji，例如 `"icon": "🌍"`。
- 不写或留空：Day 1 用首字母色块，Day 2/3 用首字母小色块。
- 不要写 `"i-xxx"` 形式的不存在 id，脚本会报错。

### puzzle 类型

| 值 | 适用 | 生成效果 |
|---|---|---|
| `first_letter` | 单词/词组 | 每个实词只给首字母，其余为空位；`a/an/the/or/and/of/to/in/on/at/for/with` 及 ≤2 字母词整词保留 |
| `missing` | 单词/词组 | 在第一个 ≥3 字母的词中隐藏一个元音（无元音则隐藏中间字母） |
| `scramble` | **仅单个单词，≥3 字母** | 把字母打乱后逐个显示 |
| `fragments` | **仅词组（≥2 个词）** | 把单词顺序打乱，用 `+` 连接显示 |

不写 `puzzle` 时，脚本会在可用类型中自动均衡分配，避免一半以上的锁都是同一种玩法。手动指定时注意：给词组写 `scramble` 或给单词写 `fragments` 会触发 `PLAN ERROR`。

## groups[]

```json
{
  "title": "动作发动机",
  "sub": "做出来的动作",
  "words": ["pull or push", "swing", "lift", "make a list", "lay the table"],
  "color": "#D94C1C"
}
```

- `title` 必填，建议 ≤ 8 个汉字；`sub` 选填，建议 ≤ 12 个汉字；`words` 必填。
- `color` 选填（`#RRGGBB`）；默认按 橙 / 蓝 / 紫 / 青 分配。
- 推荐 3 组（脚本把词数最多的一组放左侧大舱，另两组上下叠放）；2 组为左右两栏；4 组为四列。
- 所有 `words` 的并集必须恰好等于全部词条；拼写需与 `en` 一致（忽略大小写），空白会归一化。

## story[]

```json
[
  { "text": "It is Sunday. Xiaoyu picks up his {phone} and calls Grandpa. “Let’s {make a list} for the day!”" },
  { "text": "At the park, they have a cart. Grandpa asks, “{pull or push}?” Xiaoyu says, “Pull!” Then he runs to the {swing}.",
    "icons": ["pull or push", "swing"] }
]
```

- 元素可以是字符串，或 `{"text": "...", "icons": [...]}`；`icons` 最多 2 个，可填该场景相关的 `en`、内置图标 id 或 emoji；省略时自动取场景内前两个不同词条的图标。
- 场景数 3–6；每个场景必须有 1–3 个占位符 `{en}`；`{` `}` 必须成对且不能有未知名字。
- 占位符大小写不敏感匹配 `en`，输出使用 `en` 的规范写法。
- 每个词至少出现一次；重复出现会给 `WARN`；漏掉任何一个词会 `PLAN ERROR`。
- 中文提示由模板自动加在空格后（默认 `cn`，可被 `story_cn` 覆盖）；不要在 `text` 里手写中文。
- 长度建议：≤5 个场景时每场 ≤ 220 字符；6 个场景时每场 ≤ 150 字符。超过时会 `WARN`，请精简以免 Day 3 溢出。
- 文本会做 HTML 转义；可以直接用英文弯引号 `“ ” ’` 和普通标点。

## 布局自适应规则

| 词数 N | 页面密度 | 说明 |
|---|---|---|
| 5–6 | `n-sparse` | 图标/字号放大，卡片更宽松；奇数时自动补提示卡 |
| 7–10 | `n-normal` | 标准密度（原 10 词版本） |
| 11–12 | `n-dense` | Day 1/4/5 自动压缩间距与字号；奇数时自动补提示卡 |

- Day 1 卡片行数 = `ceil(N/2)`；Day 4 锁数量 = N（奇数补提示卡）；Day 5 测试题数量 = N（奇数补检查口诀卡）。
- Day 2 的 3 组布局：词数最多的一组在左侧，其余两组在右侧按词数比例分高度。
- Day 3 场景数 4/5/6 时自动微调正文字号；6 场景时图标与行距收紧。
- 能量条格数 = N（底部完成 1 词涂 1 格）。
- 证书印章显示 `N/N`，正文中的词数也随 N 变化。

## 校验与常见错误

| 报错/提示 | 处理 |
|---|---|
| `缺少 "stage"` | 补学段，如 `"小学四年级下"` |
| `一个 5 天周期支持 5–12 个…` | 超过 12 个拆成多轮；少于 5 个补复习词或询问用户 |
| `单词重复：...` | 去掉重复词条（忽略大小写） |
| `以下单词还没有分到 groups 里` | 把漏掉的 `en` 加进某个分组 |
| `...不在 words 列表中` | 检查占位符/分组里的拼写是否与 `en` 完全一致（含空格） |
| `story 第 k 个场景需要 1–3 个 {单词} 空位` | 调整该场景的 `{en}` 数量；或拆成多个场景 |
| `以下单词没有出现在 story 里` | 在某个场景里补上 `{en}` |
| `...不能使用 puzzle="scramble"` | 单词用 `scramble`，词组改用 `fragments` / `first_letter` / `missing` |
| `WARN: ... 偏长` | 精简 `cue` / `cn` / 故事句，然后重新渲染 |

## 输出与调试

```bash
python "<skill_dir>/scripts/render_workbook.py" \
  --plan "<plan.json>" \
  --out "<workspace>/output/单词能量站_二年级上_10词_5天闯关.pdf"
```

- 默认在同目录生成同名 `.html`，可用浏览器直接打开检查或截图；`--html-only` 只生成 HTML。
- `--html <path>` 可指定中间 HTML 位置；`--quiet` 不打印 `WARN`。
- 脚本用 Chrome/Edge 无头模式打印，并校验：PDF 恰好 5 页、页面为 A4（约 210 × 297 mm）。校验不通过会报错而不是交付坏文件。
- 需要改版式时改 `assets/theme.css`，需要加内置图标时改 `assets/icons.svg` 并同步脚本里的 `BUILTIN_ICONS` / `ICON_IDS`。

## 两个完整示例

- `references/example-plan-lower.json`：二年级上 10 词，展示内置图标、自定义 `puzzle`、`story_cn`、5 场景故事、指定 `test_order`。
- `references/example-plan-upper.json`：小学五年级上 8 词，展示 `upper` 学段、emoji 图标、4 场景故事、自动打乱顺序。
