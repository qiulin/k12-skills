# wordpaper

`word-paper` 是一个 Agent Skill：输入**学生阶段**和 **5–12 个英语单词/词组**，自动生成 **5 页 A4 可打印的「5 天单词闯关」PDF**。每天一页、每轮 5 天、每页都覆盖全部单词，全程纸笔互动。

仓库采用标准的 `skills/<skill-name>/SKILL.md` 目录布局，可通过 [skills.sh](https://skills.sh) 的 `skills` CLI 安装。

## 安装

### 通过 skills.sh CLI

```bash
# 先查看仓库里可安装的 skill
npx skills add qiulin/wordpaper --list

# 安装到当前项目（默认）
npx skills add qiulin/wordpaper --skill word-paper

# 安装为用户级（全局可用）
npx skills add qiulin/wordpaper --skill word-paper -g

# 指定某个支持的 agent，例如 Claude Code
npx skills add qiulin/wordpaper --skill word-paper -a claude-code -g
```

> 通过 `owner/repo` 安装需要仓库已 push 到 GitHub 且为公开仓库；私有仓库可在本地路径或配置好 Git 凭据后安装。

### 手动安装到 WorkBuddy

```bash
# macOS / Linux
git clone --depth 1 git@github.com:qiulin/wordpaper.git /tmp/wordpaper
cp -R /tmp/wordpaper/skills/word-paper ~/.workbuddy/skills/word-paper
```

```powershell
# Windows (PowerShell)
git clone --depth 1 git@github.com:qiulin/wordpaper.git "$env:TEMP\wordpaper"
Copy-Item -Recurse -Force "$env:TEMP\wordpaper\skills\word-paper" "$env:USERPROFILE\.workbuddy\skills\word-paper"
```

安装后在对话里直接说：

> 用 word-paper 技能：学生是小学四年级上，单词是 plant, seed, sunlight, grow, week, careful, wait for, wonderful

详细工作流与内容编写规则见 [`skills/word-paper/SKILL.md`](skills/word-paper/SKILL.md)。

## 直接运行（不经过对话）

只需要 Python 3.9+ 和本机 Chrome / Edge：

```bash
python skills/word-paper/scripts/render_workbook.py \
  --plan skills/word-paper/references/example-plan-lower.json \
  --out output/单词能量站_二年级上_10词_5天闯关.pdf
```

- 默认在 PDF 同目录生成同名 `.html` 便于预览；加 `--html-only` 只生成 HTML。
- 浏览器不在默认位置时，用环境变量 `CHROME_PATH` 指向可执行文件。
- 脚本会校验 plan、生成 5 页 A4、调用无头浏览器打印，并核对 PDF 恰好 5 页且为 A4 尺寸。

## 5 天结构

| 天 | 任务 | 记忆方式 |
|---|---|---|
| Day 1 | 图标/词义 + 动作或用法提示；读 3 遍；描红（低年级）或写 1 遍 | 多感官输入 |
| Day 2 | 打乱单词银行 → 分类归队 → 首字母补全书写 → 30 秒口头复述 | 语义组块 |
| Day 3 | 字母排序的工具箱 → 情境故事选词填空 → 朗读三连击 | 语境编码 |
| Day 4 | 每个词一把密码锁（首字母/缺字母/字母乱队/单词碎片）→ 对照 Day 1 自查 | 游戏化提取 |
| Day 5 | 看中文写英文（顺序打乱）→ 4 格错词急救站 → 通关证书 | 独立提取与纠错闭环 |

- 学段自动切换：一至二年级用带「能量仔」的卡通版；三年级以上及初高中切换为无卡通、无描红的词义/搭配版。
- 词数 5–6 自动放宽、7–10 标准、11–12 自动压缩；奇数词数自动补提示卡；底部能量条格数随词数变化。

## 目录结构

```text
.
├── README.md
├── .gitignore
└── skills/
    └── word-paper/                   # Skill 根目录（目录名与 frontmatter name 一致）
        ├── SKILL.md                  # 元数据、触发条件、工作流与内容规则
        ├── scripts/
        │   └── render_workbook.py    # plan.json 校验 → HTML → PDF → 页数/A4 校验
        ├── assets/
        │   ├── theme.css             # A4 五页版式与稀疏/密集/学段变体
        │   └── icons.svg             # 内置线条图标与能量仔
        └── references/
            ├── plan-schema.md        # plan.json 字段规范、示例、常见错误
            ├── example-plan-lower.json  # 二年级上 10 词示例
            └── example-plan-upper.json  # 小学五年级上 8 词示例（emoji 图标）
```

## 输入契约

每次生成只需要一个 `plan.json`（由 Skill 自动编写，通常无需用户手写），核心字段：

```json
{
  "stage": "二年级上",
  "band": "lower",
  "words": [{ "en": "phone", "cn": "手机", "cue": "放耳边：Hello!" }],
  "groups": [{ "title": "随身装备舱", "sub": "看得见的物品", "words": ["phone"] }],
  "story": [{ "text": "Xiaoyu picks up his {phone} and calls Grandpa." }]
}
```

完整字段、约束与排错见 [`skills/word-paper/references/plan-schema.md`](skills/word-paper/references/plan-schema.md)。

## 环境说明

- Python 3.9+；Windows 默认查找 Chrome / Edge，其他系统可用 `CHROME_PATH` 指定 Chromium 内核浏览器。
- 版式假设系统具备 `Microsoft YaHei`、`Trebuchet MS`、`Bahnschrift`、`Comic Sans MS`、`Segoe UI Emoji`；在非 Windows 环境字体回退后需目检排版。
- 修改内容只需改 `plan.json` 后重跑；升级版式改 `assets/theme.css`，新增内置图标改 `assets/icons.svg` 并同步 `scripts/render_workbook.py` 里的 `BUILTIN_ICONS` / `ICON_IDS`。
