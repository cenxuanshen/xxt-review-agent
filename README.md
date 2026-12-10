# 学习通复习 Agent

> 把学习通里**你有权限查看**的作业题、章节测验、可回顾考试抓成本地题库，然后随机抽题考你，答错的自动进错题本，还能一键让 AI 讲解析。题库带本地向量索引，可按语义搜题，并让 Agent 自动规划、生成一份针对复习主题的试卷。

![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Backend-Flask-000000?logo=flask&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)
![License](https://img.shields.io/badge/License-MIT-green)

一个跑在**本地**的复习工具。不提交答案、不碰正在进行的考试，题目和答题记录都只存在你自己电脑上。

![界面预览](https://github.com/user-attachments/assets/a8015816-8942-4640-91fc-b3a85742fd5f)

---

## 功能

| 模块 | 说明 |
| --- | --- |
| **抓取题库** | 支持章节测验、独立作业、考试回顾、课程资料四类来源；已批阅的卷子会自动提取题目与正确答案 |
| **并发抓取** | 章节 / 作业 / 考试任务并发执行，默认 4 并发，可按需调低以规避风控 |
| **随机复习** | 单选、多选、判断、填空、简答五种题型；支持上一题 / 下一题、答完自动下一题 |
| **语义检索** | 题库自动建本地向量索引（中文 n-gram + TF-IDF，无需向量库/不联网），按意思找相似题，不依赖关键词原文匹配 |
| **Agent 智能组卷** | 输入主题，模型通过 Function Calling 输出多路检索计划（检索词 / 题型 / 难度），Agent 多路召回、去重、按难度排序组卷；未配置大模型时自动降级为本地查询扩展 |
| **题库编辑** | 分页浏览、搜索筛选，手动修改题干/选项/答案/课程章节，也能补充或删除题目；改过的题自动清除旧解析缓存 |
| **答题记录** | 记录每道题做过几次、当时选了什么、对错和时间；可只抽「没做过的题」 |
| **错题本** | 答错过的题自动归档，可反复重练 |
| **间隔重复** | 答对按 1 → 3 → 7 → 15 → 30 → 60 天排下次复习，答错打回重练；首页「今日待复习」一键开练 |
| **AI 解析** | 接任意 OpenAI 兼容接口，一键生成「为什么选这个 / 其他选项错在哪 / 知识点 / 记忆提示」，结果按题缓存 |
| **题目配图** | 题干和选项中的图片会下载到本地并展示，点击可放大 |
| **资料出题** | 支持从 PDF / Word / PPT / TXT 课程资料生成练习题 |
| **导出** | 题库可导出 JSON（完整备份）或 CSV（Excel 直接打开） |
| **一键登录** | 点一下自动弹出 Edge，登录后捕获 Cookie 并连上，不用 F12；保留手动粘贴备用 |
| **单文件分发** | 一条命令打包成 exe，双击即用，数据落在 exe 旁边 |

---

## 零基础快速部署

> 不想看后面的文档？下面两种方式选一个，几分钟就能跑起来。

### 方式 A：把链接丢给 AI 助手，让它带你做

豆包、DeepSeek、Kimi、ChatGPT、通义任意一个都行。把下面整段复制发给它：

```text
我要在自己电脑上运行这个开源项目：
https://github.com/cenxuanshen/xxt-review-agent

项目情况：Python + Flask + SQLite 的本地网页应用，入口是 agent.py，
依赖写在 requirements.txt，启动脚本是 start.bat（Windows）。

我的电脑：Windows，没装过 Python。
请一步一步带我跑起来，要求：
1. 每一步只给一条可以直接复制的命令，并说清在哪执行（PowerShell 还是浏览器）
2. 先帮我确认有没有 Python，没有就告诉我从 python.org 下载哪个版本、安装时怎么勾选
3. 装完怎么启动、浏览器该打开哪个地址
4. 最后列出 3 个最常见的报错和对应的解决办法（比如端口被占用、依赖装不上）

注意：不要让我部署到公网服务器。这个工具要读取我自己的学习通登录 Cookie，
只能在本机运行。
```

拿到步骤后照着做就行。**但要说清楚一点**：AI 只能给你操作步骤，不能远程替你操作电脑，最后点几下还是得你自己来。

### 方式 B：复制一行命令直接跑

**Windows（PowerShell）**，已装 Git 的话：

```powershell
git clone https://github.com/cenxuanshen/xxt-review-agent.git; cd xxt-review-agent; .\start.bat
```

没装 Git 也能用，直接下载 zip 运行：

```powershell
$z="$env:TEMP\xxt.zip"; irm https://github.com/cenxuanshen/xxt-review-agent/archive/refs/heads/main.zip -OutFile $z; Expand-Archive $z "$env:TEMP\xxt" -Force; cd "$env:TEMP\xxt\xxt-review-agent-main"; .\start.bat
```

**macOS / Linux**：

```bash
git clone https://github.com/cenxuanshen/xxt-review-agent.git && cd xxt-review-agent && chmod +x start.sh && ./start.sh
```

启动脚本会自动检查 Python 版本、缺什么依赖装什么，第一次跑可能要一两分钟。成功后浏览器会打开 `http://127.0.0.1:8765`。

> **不想装 Python？** 直接下载打包好的 Windows 程序：[Releases](https://github.com/cenxuanshen/xxt-review-agent/releases/latest) → `XXT-Review-Agent.exe`，双击即用。

---

## 快速开始

克隆仓库：

```bash
git clone https://github.com/cenxuanshen/xxt-review-agent.git
cd xxt-review-agent
```

### 方式一：用打包好的程序（给不想装 Python 的人）

1. 运行 `python build.py`（或双击 `build.bat`），产物在 `dist/XXT-Review-Agent.exe`
2. 把 exe 和 `使用说明.txt` 一起发给对方
3. 双击 exe，浏览器会自动打开 `http://127.0.0.1:8765`

> 打包后首次运行会在 exe 旁边创建 `data/` 存放题库。请放在桌面、文档等有写权限的目录，**不要放 `C:\Program Files`**。

### 方式二：源码一键启动

```bash
# Windows
start.bat

# macOS / Linux
chmod +x start.sh && ./start.sh
```

启动器会自动检查 Python 版本、缺什么依赖就装什么。

### 方式三：手动运行

```bash
pip install -r requirements.txt
python agent.py
```

然后打开 <http://127.0.0.1:8765>。

可选环境变量：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `XXT_HOST` | `127.0.0.1` | 监听地址，改成 `0.0.0.0` 可局域网访问 |
| `XXT_PORT` | `8765` | 监听端口，被占用会自动往后找空闲端口 |
| `XXT_NO_BROWSER` | 未设置 | 设为 `1` 则不自动打开浏览器 |

---

## 使用流程

**第 1 步 · 连接学习通**

推荐点「**一键登录学习通**」：程序会用系统自带的 Edge 打开登录页，你正常登录后它会自动捕获 Cookie 并连上，**不需要按 F12**。如果一键登录失败，页面里还保留了手动粘贴 Cookie 的备用方式。

Cookie 只在校验时使用，且只保存在进程内存；浏览器窗口在登录成功后会自动关闭。

**第 2 步 · 抓取题目**

选择课程，勾选要抓的来源（章节测验 / 独立作业 / 考试回顾 / 课程资料），点「开始抓取」。日志会实时显示每个任务点的处理结果。

**第 3 步 · 开始复习**

选题数和范围，点「开始复习」。选择题点选项，填空/简答在输入框作答，提交后立刻判分。

**第 4 步 · 看记录、按记忆曲线复习**

「题库概览」看已做统计和完整答题记录，「错题本」只抽答错过的题。
统计卡里的「**今日待复习**」会列出到期和逾期的题，点一下直接开练；也可以在复习页勾选「只练今天该复习的」。
答对后间隔逐次拉长（1/3/7/15/30/60 天），答错则打回，第二天重新出现。点「查看答案」同样按没答对处理。

---

## AI 解析配置

进「开始复习」页的 **AI 解析接口设置**，填三项：

- **接口地址**：填到 `/v1` 为止，例如 `https://api.deepseek.com/v1`
- **模型名**：按服务商文档填，例如 `deepseek-chat`
- **API Key**：只保存在进程内存，不写盘、不上传

保存后做题时点「AI 解析」即可。解析结果按题缓存在本地 SQLite，同一题再点直接读缓存；点「重新生成」可强制刷新。调用产生的费用由你填的账户承担。

这同一份配置也会被「智能组卷」复用：配置后 Agent 用 Function Calling 输出检索计划；不配置也能用（走本地关键词扩展，完全离线）。

---

## 智能组卷是怎么工作的

「智能组卷」是这套工具里最接近 Agent 的一块，流程如下：

```
输入复习主题
   ↓
[规划] 大模型 Function Calling → build_search_plan(queries, qtype, difficulty)
       （未配置模型时降级为本地同义扩展 + 拆词）
   ↓
[检索] 每个检索词对题库做一路召回（本地向量索引，TF-IDF 余弦相似度）
   ↓
[融合] 同题取最高分，按题干去重；按难度偏好加权排序
   ↓
[输出] 一份试卷 → 点一下直接进入复习页开练
```

**为什么不用向量数据库**：题库通常只有几百到几千题，中文字符 n-gram + TF-IDF 的稀疏向量足够区分题目，且能直接存进 SQLite。这样打包后的单文件 exe 体积不变，也不需要联网或下载模型。索引有签名校验，题库增删改后下次访问自动增量重建。

主要接口：

| 接口 | 用途 |
| --- | --- |
| `GET /api/rag/status` | 索引状态（已索引题数、引擎、构建时间） |
| `POST /api/rag/rebuild` | 手动重建索引 |
| `GET /api/rag/search?q=` | 语义搜题 |
| `GET /api/rag/similar/<id>` | 找某题的相似题 |
| `POST /api/rag/paper` | 按主题生成试卷（含检索计划与降级提示） |

---

## 项目结构

```
xxt-review-agent/
├── agent.py              # Flask 服务 + 抓取解析 + SQLite + 全部接口
├── templates/
│   └── index.html        # 单页界面（原生 HTML/CSS/JS，无前端依赖）
├── requirements.txt      # Python 依赖
├── start.py              # 一键启动器（检查依赖并启动）
├── start.bat / start.sh  # Windows / Unix 入口
├── build.py              # PyInstaller 打包脚本
├── build.bat             # Windows 打包入口
├── 使用说明.txt          # 给最终用户的操作说明
├── LICENSE
└── data/                 # 运行时生成，不纳入版本控制
    ├── questions.db      # 题库 + 答题记录 + 复习计划 + AI 解析缓存
    ├── images/           # 题目配图
    └── materials/        # 下载的课程资料
```

**技术栈**：Python 3 · Flask · SQLite · requests · BeautifulSoup(lxml) · 原生前端 · 本地 TF-IDF 向量检索 · OpenAI 兼容 Function Calling。

数据库核心表：`questions`（题目）、`reviews`（每次作答）、`spaced`（间隔重复计划）、`explanations`（AI 解析缓存）、`materials`（资料文本）、`rag_index` / `rag_meta`（向量索引与 IDF）。

---

## 数据与隐私

- 所有数据在本地 `data/` 目录，不上传到任何服务器
- Cookie 仅存于进程内存，重启即失效，不写日志、不写文件
- 模型 API Key 同样只存内存
- `data/` 已在 `.gitignore` 中，**不会**随仓库提交
- 想备份或迁移：直接复制整个 `data/` 文件夹

---

## 已知限制

- 学习通页面结构与加密字体经常调整，解析规则可能需要跟随维护
- 填空题、简答题的答案位置与选择题不同，部分题可能抓不到答案（界面会提示「未抓取到答案」，此时可先用 AI 解析辅助理解）
- 考试只尝试**可回顾**的场次，进行中的考试不会触碰
- 课程需要有对应入口（如「自测」「作业」「资料」）才能抓到内容
- 交叉验证基于样例页面，建议先用一两门课试抓，确认无误再批量抓取

---

## 常见问题

**抓取失败 / 入库 0 题？**
先确认这门课你本人账号能看到已批阅的作业或可回顾的考试。抓取日志会写明具体卡在哪一步（无权限、未找到附件参数、页面结构异常等）。

**Cookie 失效？**
点「一键登录学习通」重新登录一次最快；工具不会保存 Cookie，重启后本来就需要重新连接。

**端口被占用？**
会自动往后找空闲端口，注意看启动窗口显示的实际地址。

**打包后的 exe 被杀毒软件拦截？**
PyInstaller 产物常见误报，添加信任或改用源码方式运行。

**AI 解析报错？**
多半是接口地址或模型名不对。地址要填到 `/v1`，不要带 `/chat/completions`。

---

## 免责声明

本项目仅供**个人学习与复习**使用。

- 仅抓取使用者本人账号有权查看、且已批阅或可回顾的内容
- 不提供自动答题、代刷、替考等能力，也不抓取进行中的考试
- 请遵守学习通服务条款与所在学校的规定
- Cookie 属于账号凭证，请勿分享给他人或提交到公开仓库 / Issue
- 使用本工具产生的任何后果由使用者自行承担

---

## License

[MIT](LICENSE)
