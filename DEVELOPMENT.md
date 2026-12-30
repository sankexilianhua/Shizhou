# 拾周 · 开发交接与验收指南

更新：2026-12-30 ｜ Windows x64 试用包 0.1.1 ｜ Python 3.8 + PyQt5 + SQLite

**接手先读**：拾周是单用户、本机优先的日程与复盘工具。一个主窗口、一张可独立选日期的桌面贴，共用同一个 `Store`。SQLite 是记录的权威来源，Markdown 是单向导出，AI 只生成候选稿。没有云同步、账户系统、开机注册或常驻服务。普通功能离线可用。

## 1. 五分钟定位改动

| 想改什么 | 先看哪里 | 一起检查 |
| --- | --- | --- |
| 启动、单实例、首次导入 | `启动拾周.bat` → `start.pyw` → `app.run`、`prepare_user_data`、`import_legacy_data` | `tests/test_startup.py`，安装版及源码版路径不同 |
| 主界面、日周月、托盘 | `app.py` 的 `Planner.change/refresh/planner/calendar_grid/install_tray` | `Desk.render`、跨午夜 `rollover`、日期与筛选是否误联动 |
| 任务行、勾选、放弃、折叠 | `Planner.task_rows/toggle/skip/refresh_lists`、`TaskFold` | `store.py` 的 `tasks/toggle/skip_day/_sync`；不要只改显示文本 |
| 贴边、固定、日期选择 | `app.py` 的 `Desk`，重点 `select_day/pick_day/place/expand/fold` | 主窗口与桌面贴的交互复用、窄屏、缩放、滚动位置 |
| 新建编辑、分类、标签、外观 | `ui.py` 的 `Editor`、`Settings`、`ListScroll`、`STYLE`、`icon` | `Store.save/save_settings`、`project_name`、`classify`；安装图标是单独的 `shizhou.ico` |
| 数据库、旧库升级、汇总 | `store.py` 的 `Store.__init__`、`tasks`、`draft`、`span` | `tests/test_store.py`；涉及历史日期必须覆盖旧数据和改期场景 |
| 设置、导出与密钥 | `preferences.py` 的 `Preferences`、`atomic_write`、`chat_endpoint`、`windows_crypto` | `Store.export_notes/export_all`、冲突提示、DPAPI 加解密 |
| AI 预览和生成 | `Planner.reviews/ai_review` → `review.py` 的 `ReviewDialog` → `run_request/generate` | `tests/test_review.py`；网络用模拟对象，不发真实日记 |
| 安装与分发 | `package.py` → PyInstaller 目录包 → `installer.nsi` → NSIS 安装包 | 版本号、快捷方式、升级、卸载、数据隔离，见第 5 节 |

以下示例假设仓库目录名为 `Shizhou`，从它的**上一级目录**执行。不要把 `build` 下生成的 `.spec` 或 `dist` 下的程序当作源码。用户操作详见[使用指南](docs/GUIDE.md)。

## 2. 业务规则与回归场景

| 功能 | 验收时应看到的行为 |
| --- | --- |
| 日程与日期 | 主窗口提供日、周、月视图。日视图和桌面贴能勾选、撤销日程，周/月和复盘同步。工作、学习、生活是分类，工作标签另算。快捷键 `Ctrl+E/T/N` 分别新建日程、任务、随手记。 |
| 桌面贴 | 屏幕右侧贴边，移出延时折叠，可固定或隐藏。点日期、前后一天或回今天，筛选不丢；新增使用贴上选中日期，不改变主窗口日期。停在今天时跨午夜自动翻天，回看其他日期不跳转。桌面贴只在今天显示漏做提醒。 |
| 持续待办 | 起止都计入，每个计划日单独完成或撤销。例：1 至 5 日，今天 3 日，即使只勾一天，时间进度也为 **3 / 5**；切到 5 日仍是 3 / 5。开始前为 0，到期后封顶，不用完成率代替。 |
| 改期与漏做 | 改期保存历次区间，重叠日期沿用结果；移出当前计划的日期标为「原计划」，只读、不催。漏做合并为一条，能打开最早未处理日；今天也有计划时勾选只作用于今天。到期后仍提醒，不能每天复制一条任务。 |
| 父子任务 | 只支持两级；父行可新增子项，默认继承日期、分类、标签。日期相同的子项跟随父项改期，独立改期的子项保留自己的计划。删除父项级联删除子项。区分单日父项和跨日父项，改联动前先看 `_sync` 的两个分支。 |
| 完成与放弃 | 完成项默认灰显加删除线，可撤销或收起。父项勾选联动子项，子项全部完成反馈父项。放弃须确认，默认取消；确认后仅该日不可撤销，灰叉加删除线，不算完成、不再提醒。父项放弃保留当日已完成子项；子项已放弃时不能整组勾选。 |
| 折叠与滚动 | 展开箭头醒目，收起保留进度，各入口共享状态，重启仍保留；新增子项自动展开。勾选后通过 `refresh_lists` 保存并恢复各列表位置，不要用裸 `refresh` 替代。 |
| 工作标签 | 名称 1–12 个可见字符，排除重复和保留名。编辑器临时新标签在保存记录时创建，取消不落库。唯一匹配可自动选用，多匹配手选；改名同步、删除不删记录。贴上默认最近新增三个或手动固定三个，其余可从菜单筛选。 |
| 随手记和复盘 | 随手记按关键词建议分类，允许手动改。日、周、月、半年、年各有独立正文，周一开周，半年按 1–6、7–12 月分段。高层汇总摘录相邻下一级正文，按起始日归档。左侧汇总只读，右侧正文改动即保存。 |
| AI 复盘 | 配置 HTTPS Chat Completions 兼容接口、模型 ID 和 Key。先显示目标与可删改材料，只有点「确认发送并生成」才联网。工作线程请求，队列与 Qt 定时器回传。结果可编辑；仅点「追加到右侧」才写回，不覆盖原稿。取消、失败、余额不足都不能改原文。 |

## 3. 数据模型与边界

- `items` 存 `task/event/note`。日期使用 ISO `YYYY-MM-DD`；`end_day` 为空按单日处理。`parent` 外键级联删除。日程使用 `done`，持续任务不能只读 `items.done` 来判断某天的状态。
- `task_checks(item, day, checked_on, inherited)`：`day` 是计划日，`checked_on` 是实际勾选日。补勾过去的任务时两者可以不同。`task_skips` 单独记录放弃，`task_history` 记录改期前区间，`collapsed_tasks` 保存组折叠状态。
- `Store.tasks()` 生成展示数据：`target` 是本行操作日期，`day_done/skipped/historical` 是当日状态，`missed_days` 为漏做日期；`elapsed_days/total_days` 是时间进度，`completed_days` 和 `child_done/child_count` 是另两种计数。视图层不要另算一套。
- `projects` 管标签，`desk_shortcuts` 按槽位引用标签 ID。`journals` 的主键是 `(period, start)`。`draft()` 按实际完成日统计无子项的任务，分别列待办、放弃、日程、随手记；不要把计划自动算作成果。
- 旧库在 `Store.__init__` 中按现有表和列增量迁移，含旧版整体完成记录转每日记录。新增迁移须可重复打开，保留用户数据；测试空库、旧库和升级后再次启动。禁止用删库重建来修迁移。

| 使用方式 | 程序位置 | 数据根目录 |
| --- | --- | --- |
| 源码 | `Shizhou\start.pyw` | `Shizhou\data` |
| 安装版 | 默认 `%LOCALAPPDATA%\Programs\Shizhou\Shizhou.exe`，可自选目录 | `%LOCALAPPDATA%\Shizhou`（不随程序移动） |

数据根目录下有 `shizhou.sqlite3`、`settings.json` 和手动备份目录 `backups`。`app.lock` 和按数据路径区分的本地通信通道实现单实例，再启动唤起旧窗口。关窗口有托盘时只是隐藏，升级前必须从托盘退出。

首次启动安装版可选择从可信旧 `data` 文件夹导入。先退出源码版并备份。只读打开旧库，用 SQLite 在线备份复制到临时目录，校验后落盘，复制设置但不搬走原件或历史备份。已有库不再显示向导，不做双向同步或自动合并。误选新建后不要直接覆盖数据库，应先分别备份两边，确认保留方案。

**隐私底线**：SQLite 和 Markdown 未额外加密；备份只含数据库，不含设置、导出目录中的文件或密钥。设置内仅密钥用 Windows DPAPI 保护，跨设备或账户可能需重填。切换接口需移除或重新输入密钥。不要打印请求头、密钥、正文或真实设置，不要在测试中用真实服务。导入后核对旧导出路径，避免两个版本写同一份 Markdown。独立导出目录可留空；文件头校验不符视为外部编辑，保留文件并报错，不回写数据库。

## 4. 开发与测试

以下均为 PowerShell。测试依赖仓库旁的 `.tmp`；界面测试使用 Qt 离屏模式，数据库为内存或临时副本。人工验收只在单独副本上做，不能操作正在使用的源码版或安装版数据。用安装了依赖的 Python 执行；下方最后一行仅在已建打包环境时使用。

```powershell
New-Item -ItemType Directory -Force .tmp | Out-Null
$env:TEMP = $env:TMP = (Resolve-Path .tmp).Path
py -3.8 -B -m unittest discover -s Shizhou/tests
Shizhou\build\venv\Scripts\python.exe -B -m unittest discover -s Shizhou/tests
```

聚焦某个文件可在末尾加 `-p test_startup.py -v`。`test_tasks_ui.py` 管界面与跨视图，`test_store.py` 管数据与迁移，`test_review.py` 管 AI 及密钥，`test_startup.py` 管初始导入和失败重试。测试通过不等于真实桌面交互验收。

新建人工验收副本时，只复制 `*.py`、`start.pyw`、`启动拾周.bat`、`tests` 中的源码和必要文档，使用全新目录和合成记录。不要复制 `data`、`backups`、导出目录、缓存或构建目录。若测安装版，优先用干净的 Windows 测试账户或虚拟机，别让测试指向当前用户的 `%LOCALAPPDATA%\Shizhou`。

## 5. 重建 Windows 安装包

已验证的构建组合：Python 3.8.8 x64、PyQt5 5.15.11、Qt 5.15.2、PyQt5-sip 12.15.0、pywin32 308、PyInstaller 6.16.0、NSIS 3.13。请将 NSIS 便携版解压至 `Shizhou\build\nsis-3.13`，确保其中有 `makensis.exe`。虚拟环境不要跨机复制。

```powershell
New-Item -ItemType Directory -Force Shizhou\build\tmp | Out-Null
$env:TEMP = $env:TMP = (Resolve-Path Shizhou\build\tmp).Path
$env:PIP_CACHE_DIR = Join-Path $PWD 'Shizhou\build\pip-cache'
py -3.8 -m venv Shizhou\build\venv
Shizhou\build\venv\Scripts\python.exe -m pip install PyQt5==5.15.11 PyQt5-Qt5==5.15.2 PyQt5-sip==12.15.0 pywin32==308 pyinstaller==6.16.0
Shizhou\build\venv\Scripts\python.exe -B Shizhou\package.py
```

1. 更新 `installer.nsi` 中的 `VERSION`，同步本文件。`package.py` 从 `start.pyw` 收集依赖，指定 `shizhou.ico`、无控制台、目录模式。`build\dist\Shizhou` 会重建，不要把个人文件放进去。只复制其中的 EXE 不能独立运行。
2. 脚本检查载荷并生成逐文件卸载清单 `build\uninstall-files.nsh`，再编译中文安装向导。只分发 `Shizhou\dist\拾周-Setup.exe`，不需要 ZIP。仅修改向导且载荷和卸载清单均未变时，可直接执行 `Shizhou\build\nsis-3.13\makensis.exe /INPUTCHARSET UTF8 Shizhou\installer.nsi`。
3. 测试时加 `/DSMOKE`（放在脚本路径前），输出不压缩的 `build\smoke-setup.exe`，默认安装在其旁的 `smoke-app-011`，两种快捷方式均写在测试目录，不读写正式卸载注册表。可用 `/S /D=D:\Apps\Shizhou-Smoke-Test` 静默测试，`/D=` 放最后。测试进程环境变量 `SHIZHOU_TEST_PREVIOUS` 模拟已有安装路径，`SHIZHOU_TEST_DESKTOP` 为 `0` / `1` 模拟取消 / 勾选，未设时跟随默认值。**测试安装路径隔离不代表运行数据隔离**，启动测试程序前仍须为子进程单独设置临时 `LOCALAPPDATA`。不要分发此变体。
4. 发布前用干净账户验证安装、桌面/开始菜单、首次新建与导入、托盘退出、重复启动、覆盖升级和卸载保留数据。核对签名、第三方依赖分发许可及随附说明，再决定对外发布。当前包未签名，仅供试用。

### 0.1.1 安装向导约定

- 欢迎 → 选择目录 → 安装选项 → 安装 → 完成（可立即启动）。当前用户安装，无需管理员权限。开始菜单入口必装，桌面快捷方式首次默认勾选，升级默认跟随现有图标，可取消或恢复。
- `ValidateDirectory` 在离开目录页和写文件前各检查一次，防止静默安装绕过校验。首次选择新目录或空目录，拒绝数据根目录和无关非空目录。遇到旧版，从 HKCU 的卸载项 `InstallLocation` 读取路径并原地升级；换盘先退出、卸载、重装，避免两份卸载程序争用同一组快捷方式和注册表项。卸载仅按清单删除，绝不递归清空用户选择的目录。

## 6. 验收记录与后续交接

| 状态 | 范围 |
| --- | --- |
| 已独立验收 | 2026-12-29 的 **R3 快照**五项主流程通过；该结论不自动延伸到后续版本。 |
| 0.1.0 开发自测 | 源码环境和打包虚拟环境各通过 57 项测试。另用同一程序载荷的隔离安装脚本验证安装、快捷方式目标、离屏启动建表、三次重复启动、运行中阻止升级、退出后覆盖升级及卸载保留测试文件。 |
| 0.1.1 开发自测 | 2026-12-29 仅更改 NSIS 和文档，复用 0.1.0 程序载荷。打包环境 57 项测试通过。隔离静默安装验证默认位置、空目录、多层新目录（中文及空格）、快捷方式目标和可选状态、拒绝非空目录及跨目录升级、原位升级、卸载保留额外文件。 |
| 未正式验收 | R3 之后的自定义标签、桌面贴新增日程及任意日期、持续任务与放弃、AI 复盘、旧数据导入和安装版等，仍待最终整体独立验收。未在干净用户桌面逐项点验正式安装向导、系统快捷方式、卸载入口，也未用真实日记调用服务。 |

功能范围确认后，再提供最终隔离副本做一次整体独立验收，不操作正式数据。每次修改在这里记录日期、行为变化、测试范围与结果、尚未验证的项目；保持「实现」「开发自测」「独立验收」三种状态分开。

### 2026-12-30 · GitHub 发布准备

0.1.1 程序及安装脚本未改动，打包环境复跑 57 项测试通过。`docs/images` 中的两张窗口截图来自内存数据库的演示记录。发布时将同一个离线安装程序以 EXE 和单文件 ZIP 两种形式附在 `v0.1.1` Release，不把二进制、个人配置、导出或数据库加入源码历史。更新版本时同步检查首页、使用指南和发布附件的文件名与校验值。
