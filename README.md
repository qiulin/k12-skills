# K12 Skills

这是一个自用的 K12 阶段教育 Agent Skills 集合。仓库采用标准的 `skills/<skill-name>/SKILL.md` 目录布局，每个 skill 自包含说明、脚本与资源，可通过 [skills.sh](https://skills.sh) 的 `skills` CLI 或手动复制安装到支持 Agent Skills 的客户端（Claude Code、WorkBuddy 等）。

## 技能列表

| Skill | 用途 | 输入 | 产出 |
|---|---|---|---|
| [`vocabulary-challenge`](skills/vocabulary-challenge/SKILL.md) | 5 天单词闯关练习册 | 学生阶段 + 5–12 个英语单词/词组 | 5 页 A4 可打印 PDF（每天一页，全程纸笔互动） |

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

## vocabulary-challenge · 单词能量站

输入**学生阶段**和 **5–12 个英语单词/词组**，自动生成 **5 页 A4 可打印的「5 天单词闯关」PDF**：每天一页、每轮 5 天、每页都覆盖全部单词。适合每日单词背诵/检查/复习纸、5 天词汇打卡、听写练习、低年级看图记词、小学中高年级或初中词汇闯关。

### 使用方式（对话）

安装后在对话里直接说，例如：

> 用 vocabulary-challenge 技能：学生是小学四年级上，单词是 plant, seed, sunlight, grow, week, careful, wait for, wonderful

Skill 会自动整理 `plan.json`、调用渲染器并交付 PDF。详细工作流与内容编写规则见 [`skills/vocabulary-challenge/SKILL.md`](skills/vocabulary-challenge/SKILL.md)。

### 5 天结构

| 天 | 任务 | 记忆方式 |
|---|---|---|
| Day 1 | 图标/词义 + 动作或用法提示；读 3 遍；描红（低年级）或写 1 遍 | 多感官输入 |
| Day 2 | 打乱单词银行 → 分类归队 → 首字母补全书写 → 30 秒口头复述 | 语义组块 |
| Day 3 | 字母排序的工具箱 → 情境故事选词填空 → 朗读三连击 | 语境编码 |
| Day 4 | 每个词一把密码锁（首字母/缺字母/字母乱队/单词碎片）→ 对照 Day 1 自查 | 游戏化提取 |
| Day 5 | 看中文写英文（顺序打乱）→ 4 格错词急救站 → 通关证书 | 独立提取与纠错闭环 |

- **学段自适应**：幼儿/小学一至二年级（`lower`）使用带「能量仔」的卡通版，含描红、动作口令和「单词能量王」证书；小学三年级以上及初高中（`upper`）切换为无卡通、无描红的词义/搭配版，证书为「词汇通关王」。
- **词数与版式自适应**：5–6 词自动放宽（`n-sparse`），7–10 词标准（`n-normal`），11–12 词自动压缩（`n-dense`）；奇数词数自动补提示卡；底部能量条格数随词数变化。超过 12 个词按每轮 8–10 个拆成多轮。
- **质量校验**：渲染器自动检查词数、分组、故事占位符覆盖等约束，并核对输出 PDF 恰好 5 页且为 A4（210 × 297 mm）。

### 直接运行（不经过对话）

只需要 Python 3.9+ 和本机 Chrome / Edge / Chromium：

```bash
python skills/vocabulary-challenge/scripts/render_workbook.py \
  --plan skills/vocabulary-challenge/references/example-plan-lower.json \
  --out output/单词能量站_二年级上_10词_5天闯关.pdf
```

常用参数：

- 默认在 PDF 同目录生成同名 `.html` 便于预览；`--html-only` 只生成 HTML；`--html <path>` 指定中间 HTML 位置；`--quiet` 不打印 `WARN`。`--out` 省略时输出到当前目录 `output/单词能量站_<阶段>_<N>词_5天闯关.pdf`。
- 浏览器不在默认位置时，用环境变量 `CHROME_PATH`（或 `BROWSER_PATH`）指向可执行文件。
- 遇到 `PLAN ERROR:` 按提示修改 `plan.json` 后重跑；不要绕过校验去手改生成的 HTML。

### 输入契约（plan.json）

每次生成只需要一个 `plan.json`（由 Skill 自动编写，通常无需用户手写），核心字段如下（示例仅示意结构，实际需满足 5–12 词、2–4 个分组、3–6 个故事场景且覆盖全部单词）：

```json
{
  "stage": "二年级上",
  "band": "lower",
  "words": [{ "en": "phone", "cn": "手机", "cue": "放耳边：Hello!" }],
  "groups": [{ "title": "随身装备舱", "sub": "看得见的物品", "words": ["phone"] }],
  "story": [{ "text": "Xiaoyu picks up his {phone} and calls Grandpa." }]
}
```

完整字段、约束、排错与输出调试见 [`skills/vocabulary-challenge/references/plan-schema.md`](skills/vocabulary-challenge/references/plan-schema.md)。

### 修改与扩展

- 修改内容：只改 `plan.json` 后重跑渲染器，不手改产物。
- 升级版式：改 `skills/vocabulary-challenge/assets/theme.css`。
- 新增内置图标：在 `skills/vocabulary-challenge/assets/icons.svg` 中添加，并同步 `skills/vocabulary-challenge/scripts/render_workbook.py` 里的 `BUILTIN_ICONS` / `ICON_IDS`。

## 目录结构

```text
.
├── README.md
├── .gitignore
└── skills/
    └── vocabulary-challenge/              # Skill 根目录（目录名与 frontmatter name 一致）
        ├── SKILL.md                       # 元数据、触发条件、工作流与内容规则
        ├── scripts/
        │   └── render_workbook.py         # plan.json 校验 → HTML → PDF → 页数/A4 校验
        ├── assets/
        │   ├── theme.css                  # A4 五页版式与稀疏/密集/学段变体
        │   └── icons.svg                  # 内置线条图标与能量仔
        └── references/
            ├── plan-schema.md             # plan.json 字段规范、示例、常见错误
            ├── example-plan-lower.json    # 二年级上 10 词示例
            └── example-plan-upper.json    # 小学五年级上 8 词示例（emoji 图标）
```

## 环境说明

- Python 3.9+。
- 脚本自动查找本机 Chrome / Edge / Chromium（支持 Windows、macOS、Linux）；找不到时用 `CHROME_PATH`（或 `BROWSER_PATH`）指定。
- `vocabulary-challenge` 版式假设系统具备 `Microsoft YaHei`、`Trebuchet MS`、`Bahnschrift`、`Comic Sans MS`、`Segoe UI Emoji`；在非 Windows 环境字体回退后需目检排版。

## 新增 Skill 约定

- 目录放在 `skills/<skill-name>/`，`SKILL.md` frontmatter 的 `name` 与目录名一致，`description` 写清触发场景。
- 脚本、模板资源、参考资料分别放进 `scripts/`、`assets/`、`references/`，并在 `SKILL.md` 末尾列出。
- 生成产物写到工作区或临时目录，不写进技能目录（本仓库 `.gitignore` 已忽略 `/output/`）。
