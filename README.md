# K12 Skills

这是一个自用的 K12 阶段教育 Agent Skills 集合。仓库采用标准的 `skills/<skill-name>/SKILL.md` 目录布局，每个 skill 自包含说明、脚本与资源，可通过 [skills.sh](https://skills.sh) 的 `skills` CLI 或手动复制安装到支持 Agent Skills 的客户端（Claude Code、WorkBuddy 等）。

## 技能列表

| Skill | 用途 | 输入 | 产出 |
|---|---|---|---|
| [`vocabulary-challenge`](skills/vocabulary-challenge/SKILL.md) | 以“记住并能默写”为目标的词汇训练册 | 年龄段或学习阶段 + 单词/词组列表（中文翻译可有可无）+ 学习周期（几天）+ 其他说明 | A4 可打印 PDF（天数任意，一天可多页；含每日默写、练习、家长听写、错词急救、通关证书与家长答案页） |

## 安装

### 通过 skills.sh CLI

```bash
# 查看仓库里可安装的 skill
npx skills add qiulin/k12-skills --list

# 安装指定 skill 到当前项目（默认）
npx skills add qiulin/k12-skills --skill vocabulary-challenge

# 安装为用户级（全局可用）
npx skills add qiulin/k12-skills --skill vocabulary-challenge -g

# 指定某个支持的 agent，例如 Claude Code
npx skills add qiulin/k12-skills --skill vocabulary-challenge -a claude-code -g
```

> 通过 `owner/repo` 安装需要仓库已 push 到 GitHub 且为公开仓库；私有仓库可在本地路径或配置好 Git 凭据后安装。

### 手动安装

把 `skills/<skill-name>` 整个目录复制到目标客户端的 skills 目录即可：
Claude Code 为 `~/.claude/skills/`，WorkBuddy 为 `~/.workbuddy/skills/`。

```bash
# macOS / Linux（以 Claude Code 为例）
git clone --depth 1 git@github.com:qiulin/k12-skills.git /tmp/k12-skills
mkdir -p ~/.claude/skills
cp -R /tmp/k12-skills/skills/vocabulary-challenge ~/.claude/skills/vocabulary-challenge
```

```powershell
# Windows (PowerShell)，复制到 WorkBuddy
git clone --depth 1 git@github.com:qiulin/k12-skills.git "$env:TEMP\k12-skills"
New-Item -ItemType Directory -Force "$env:USERPROFILE\.workbuddy\skills" | Out-Null
Copy-Item -Recurse -Force "$env:TEMP\k12-skills\skills\vocabulary-challenge" "$env:USERPROFILE\.workbuddy\skills\vocabulary-challenge"
```

## vocabulary-challenge · 单词挑战（词汇默写训练册）

输入**年龄段或学习阶段**、**单词/词组列表**（可以带中文翻译，也可以不带）、**学习周期（几天）**和**其他说明**，自动设计并生成一册 A4 可打印的「单词挑战」PDF。核心目的是让学生**记住这些词，并且能独立默写出来**。

- **任意学习周期**：`days` 支持 1–30 天；不限定 5 天，也不限定页数。
- **一天可以多页**：每项活动按学段和每页容量自动均衡分页；词多、低龄或活动多时，同一天会自然拆成多页。
- **单词量 1–60 个**：单词和词组均可；相同计划每次生成的内容与打乱顺序一致。
- **学段自适应**：幼儿/学前、小学低年级、小学中高年级、初高中四个学段自动调整每页题量、是否描红、是否有单词银行/图标/卡通“能量仔”、页面标题与字号。

### 使用方式（对话）

安装后在对话里直接说即可，例如：

> 用 vocabulary-challenge 技能：孩子小学二年级上，5 天，把这几个水果词做成默写册：apple, banana, orange, grape, pear, peach

也可以不给中文、只给年龄或加上说明：

> 用 vocabulary-challenge 技能：9 岁，一周背完这 10 个词：seed, sunlight, plant, grow, water, flower, wait for, careful, week, wonderful。不需要家长听写，每天 15 分钟左右。

Skill 会理解你的输入并补齐每个词的教学内容（缺中文时按学段补简洁中文，并补记法提示、字母块、图标、例句等），写成 `plan.json`，调用渲染器并交付 PDF。如果没提天数，默认按 5 天并在回复里说明；如果只给英文没给中文，会告诉你可以修改自动补写的中文。详细工作流与内容编写规则见 [`skills/vocabulary-challenge/SKILL.md`](skills/vocabulary-challenge/SKILL.md)。

### 册子结构与记忆设计

从“记住并能默写”出发，脚本按下面的节奏自动排程（具体以渲染器打印的 `DAY d:` 和 `PAGES:` 为准）：

| 阶段 | 页面 | 记忆方式 |
|---|---|---|
| Day 1 | 学习卡片（按容量分页）+ 学完小测 | 图标、中文、字母块、读 3 遍、低龄描红/写 1 遍；合上学习页立即看中文+首字母回忆 |
| 中间日（Day 2 … Day N−1） | 每天第一页固定是“每日默写”，之后轮换一个强化主题：词义配对 / 语境填空 / 拼写解码 / 家长听写 | 先闭卷默写再练习；用配对的单词银行、语境例句、首字母/缺字母/字母乱队/词组碎片线索加固拼写；间隔复习，顺序每次打乱 |
| 最后一天（Day N） | 通关默写 + 通关听写（若开启）+ 错词急救站 + 通关证书 | 完全闭卷检测；家长按答案页词序朗读英文；错词按“读 3 遍 → 订正 2 遍 → 再默写 1 遍”闭环；证书上的默写/听写成绩留空由家长批改后手写 |
| 家长 / 答案部分 | 家长使用指南 + 单词总表（参考答案）+ 答案序号与听写词序 | 家长知道每天怎么用、怎么批改；答案页题号与题目页严格一致 |

其他规则：

- **提示逐步撤除**：Day 1 的学完小测带首字母提示；低学段在 Day 2 的每日默写仍保留首字母提示；之后撤掉；最后一天通关默写完全闭卷。
- **一天冲刺（1 天）**：Day 1 依次完成学习卡片、学完小测、通关默写、通关听写、错词急救/证书。
- **可选开关**：`options.dictation`（默认 `true`，关闭后无家长听写和通关听写）、`options.tracing`（默认低学段开启、其余关闭，控制学习卡片描红行）、`options.certificate`（默认 `true`，关闭后证书换成完成卡片）。
- **内容缺口自动回退**：只有全部词都提供了 `sentence` 才生成“语境填空”页；部分或全部缺少时会跳过该页并用配对/拼写等回退，同时在命令行提示 `WARN`。
- **质量校验**：渲染器自动校验字段约束、中文缺失、重复词、占位符、题型适用性等，并核对输出 PDF 的实际页数等于排程页数且为 A4（210 × 297 mm）。

### 直接运行（不经过对话）

只需要 Python 3.9+ 和本机 Chrome / Edge / Chromium：

```bash
python skills/vocabulary-challenge/scripts/render_workbook.py \
  --plan skills/vocabulary-challenge/references/example-plan-lower.json \
  --out output/单词挑战_小学二年级上_6词_5天默写册.pdf
```

```bash
python skills/vocabulary-challenge/scripts/render_workbook.py \
  --plan skills/vocabulary-challenge/references/example-plan-upper.json \
  --out output/单词挑战_小学四年级上_10词_6天默写册.pdf
```

常用参数：

- 默认在 PDF 同目录生成同名 `.html` 便于预览；`--html-only` 只生成 HTML；`--html <path>` 指定中间 HTML 位置；`--quiet` 不打印 `WARN`。
- `--out` 省略时输出到当前目录 `output/单词挑战_<阶段>_<N>词_<D>天默写册.pdf`。
- 脚本会打印阶段、学段、天数、词数、每天页数与活动、答案页数以及 `PAGES: n (A4, 210 × 297 mm)`。
- 浏览器不在默认位置时，用环境变量 `CHROME_PATH`（或 `BROWSER_PATH`）指向可执行文件。
- 遇到 `PLAN ERROR:` 按中文提示修改 `plan.json` 后重跑；不要绕过校验去手改生成的 HTML。

### 输入契约（plan.json）

每次生成只需要一个 `plan.json`（由 Skill 自动编写，通常无需用户手写）。核心字段示例：

```json
{
  "stage": "小学二年级上",
  "age": "8岁",
  "days": 5,
  "words": [
    { "en": "apple", "cn": "苹果", "cue": "咬一口：红苹果", "chunks": "ap·ple", "icon": "🍎", "sentence": "I have a red {apple}." },
    { "en": "wait for", "cn": "等待", "cue": "wait for the rain 等待下雨", "icon": "⏳", "sentence": "We {wait for} the bus." }
  ],
  "notes": "每天约 10 分钟，重点是看中文能独立默写。",
  "options": { "dictation": true, "tracing": true, "certificate": true }
}
```

顶层 `stage` 与 `age` 至少填一个；`band` 可手动覆盖学段；`days` 为 1–30 的整数；`words` 为 1–60 项，每项 `en` 和 `cn` 必填，`cue`、`chunks`、`icon`、`sentence`、`puzzle` 可选；`notes` 为特别说明（≤ 1000 字符）；`options` 支持 `dictation` / `tracing` / `certificate` 三个布尔开关。完整字段、约束、日程与分页规则、常见报错见 [`skills/vocabulary-challenge/references/plan-schema.md`](skills/vocabulary-challenge/references/plan-schema.md)。

### 修改与扩展

- 修改内容：只改 `plan.json` 后重跑渲染器，不手改产物。
- 升级版式：改 `skills/vocabulary-challenge/assets/theme.css`。
- 调整各学段每页容量或分页：改 `skills/vocabulary-challenge/scripts/render_workbook.py` 顶部 `BANDS` 与相关排程函数。
- 新增内置图标：在 `skills/vocabulary-challenge/assets/icons.svg` 中添加，并同步 `skills/vocabulary-challenge/scripts/render_workbook.py` 里的 `BUILTIN_ICONS` / `ICON_IDS`。

## 目录结构

```text
.
├── README.md
├── .gitignore
└── skills/
    └── vocabulary-challenge/              # Skill 根目录（目录名与 frontmatter name 一致）
        ├── SKILL.md                       # 元数据、触发条件、输入假设、工作流与内容规则
        ├── scripts/
        │   └── render_workbook.py         # plan.json 校验 → 日程排程/自动分页 → HTML → PDF → 页数/A4 校验
        ├── assets/
        │   ├── theme.css                  # A4 多页版式、四学段微调、各题型与家长页样式
        │   └── icons.svg                  # 内置线条图标与能量仔吉祥物
        └── references/
            ├── plan-schema.md             # plan.json 字段规范、日程算法、报错与示例说明
            ├── example-plan-lower.json    # 小学二年级上 · 5 天 · 6 词示例
            └── example-plan-upper.json    # 小学四年级上 · 6 天 · 10 词示例
```

## 环境说明

- Python 3.9+。
- 脚本自动查找本机 Chrome / Edge / Chromium（支持 Windows、macOS、Linux）；找不到时用 `CHROME_PATH`（或 `BROWSER_PATH`）指定。
- `vocabulary-challenge` 版式假设系统具备 `Microsoft YaHei`、`Trebuchet MS`、`Bahnschrift`、`Comic Sans MS`、`Segoe UI Emoji`；在非 Windows 环境字体回退后需目检排版。

## 新增 Skill 约定

- 目录放在 `skills/<skill-name>/`，`SKILL.md` frontmatter 的 `name` 与目录名一致，`description` 写清触发场景。
- 脚本、模板资源、参考资料分别放进 `scripts/`、`assets/`、`references/`，并在 `SKILL.md` 末尾列出。
- 生成产物写到工作区或临时目录，不写进技能目录（本仓库 `.gitignore` 已忽略 `/output/`）。
