<div align="center">
  <img src="docs/images/icon.png" width="76" alt="拾周图标">
  <h1>拾周 · Shizhou</h1>
  <p>在桌面边上勾掉今天的事，周末翻回这一周。</p>
  <p>
    <a href="https://github.com/sankexilianhua/Shizhou/releases/tag/v0.1.2"><img alt="试用版 0.1.2" src="https://img.shields.io/badge/preview-v0.1.2-18745E?style=flat-square"></a>
    <img alt="Windows x64" src="https://img.shields.io/badge/Windows-x64-2468A2?style=flat-square">
    <img alt="Python + PyQt5" src="https://img.shields.io/badge/Python-PyQt5-465A72?style=flat-square">
    <img alt="SQLite 本地存储" src="https://img.shields.io/badge/storage-SQLite-49685B?style=flat-square">
  </p>
  <p>
    <a href="https://github.com/sankexilianhua/Shizhou/releases/download/v0.1.2/Shizhou-Setup-0.1.2-x64.exe"><strong>下载 Windows 安装包（EXE）</strong></a> ·
    <a href="https://github.com/sankexilianhua/Shizhou/releases/download/v0.1.2/Shizhou-0.1.2-Windows-x64.zip">ZIP 备用下载</a> ·
    <a href="docs/GUIDE.md">使用指南</a> ·
    <a href="DEVELOPMENT.md">开发文档</a>
  </p>
</div>

拾周是一款 Windows 桌面日程与周记工具。主窗口把一周的日程、待办和随手记放在一起。平时只留一张桌面贴，到了写周记的时候，再把每天做过的事和当时的想法一起翻出来。**无需注册，日常使用可以断网。**

![拾周主窗口：上方是周一至周日的日程，下方是分组待办和本周随手记](docs/images/week.png)

## 📌 不离开手头的工作

**[0.1.2 更新](CHANGELOG.md)** · 桌面贴收起后变成小羊铃铛，可以随手拖到屏幕任意位置。贴到左边或右边，它就侧身探出来。松手后铃铛会轻轻晃动，闪一下星光，不发出声音。

<p align="center"><img src="docs/images/bell.gif" width="468" alt="小羊铃铛左贴边、自由悬浮和右贴边的轻摆动效"><br><sub>动效放大演示，省略了实际约 12 秒的静置间隔。</sub></p>

周历和月历的待办数现在包含未完成的子任务。把鼠标停在日期上，就能按父子层级查看明细。翻到其他日期后，点「日」「周」「月」就能回到今天、本周或本月。

<table>
  <tr>
    <td width="42%" align="center"><img src="docs/images/desk.png" width="360" alt="拾周桌面贴：日期切换、分类筛选、今日日程和待办进度"></td>
    <td valign="middle">
      <h3>可自由拖动的桌面贴</h3>
      <p>悬停或点击铃铛展开，移开鼠标立即收起。点「固定」保持展开，点「隐藏」收回铃铛。拖动铃铛或面板顶部调整位置，重启后仍保留。</p>
      <p><b>随时切日期。</b>点顶部日期看看明天，顺手添一条日程。主窗口仍停在刚才那一周。</p>
      <p><b>分清两种进度。</b>「整理访谈报告」的 1/2 表示两个子任务已完成一个；「睡前读书」的已过 4/7 天表示今天是计划的第四天。</p>
      <p><b>直接勾选。</b>完成项会变灰并加删除线，主窗口同步更新。收起一组子任务，进度仍然可见。</p>
    </td>
  </tr>
</table>

<p align="center"><sub>主窗口和桌面贴截图均来自拾周 0.1.2，使用同一组演示记录，分别展示任务组展开和收起时的样子。</sub></p>

## 🗓️ 从计划到周记

| 想做的事 | 在拾周里怎么做 |
| --- | --- |
| 安排一周 | 在日、周、月视图间切换，按工作、学习、生活分类。工作可以自定义标签，把常用的三个固定到桌面贴。 |
| 连续做一件事 | 只设一次起止日期，每天独立勾选。漏做的日期合并提醒，改期也能回看原计划。放弃只作用于当天，确认后不可撤销。 |
| 记下一个念头 | 按 `Ctrl+N` 写随手记，拾周按关键词建议分类，也可以自己改。`Ctrl+E` 新建日程，`Ctrl+T` 新建任务。 |
| 回顾这段时间 | 打开「日记与复盘」，左边看本地汇总，右边写自己的总结。日、周、月、半年和年度分别保存，可导出 Markdown。 |

## 📦 安装与升级

1. 下载上方 **EXE**，双击即可离线安装，无需另装 Python。若选 ZIP，请先解压并运行里面的 `拾周-Setup.exe`，它不是免安装版。
2. 选择安装目录，按需勾选「创建桌面快捷方式」。安装完成后，从桌面或开始菜单打开拾周。
3. 首次使用选「开始使用」。从源码版迁移时，请先备份并退出旧版，再选「导入旧数据」，指定原来的 `data` 文件夹。

> 当前为**未签名试用版**，请从本仓库的 [Releases](https://github.com/sankexilianhua/Shizhou/releases/tag/v0.1.2) 下载并核对 SHA-256。GitHub 自动生成的 `Source code` 是源码，不是安装包。

**升级前**，先在侧栏点「备份数据」，再从系统托盘选择「退出拾周」。原位升级沿用安装目录；如需换盘，请先卸载再重新安装。卸载保留个人数据。

## 🔐 数据与隐私

- **本机保存**：安装版数据在 `%LOCALAPPDATA%\Shizhou`，源码版在仓库的 `data` 目录。两者不会自动同步。数据库、备份和 Markdown 没有额外加密，请自行保管。
- **备份与导出**：备份只包含数据库，不含设置和密钥。随手记、日记与复盘可分别指定 Markdown 导出目录，外部编辑不会写回拾周。
- **可选 AI 复盘**：不配置也能使用本地汇总。配置兼容 Chat Completions 的接口后，可先删改材料，点击「确认发送并生成」才会发给所选服务商。初稿只有在点击「追加到右侧」后才会写入，不会替换原文。密钥由 Windows DPAPI 保护。

## 🛠️ 从源码运行

以下命令在 Windows PowerShell 中执行，使用与 0.1.2 构建环境一致的 Python 3.8 x64。普通用户只需下载安装包。

```powershell
git clone https://github.com/sankexilianhua/Shizhou.git
cd Shizhou
py -3.8 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B start.pyw
```

[开发与测试](DEVELOPMENT.md) · [报告问题](https://github.com/sankexilianhua/Shizhou/issues) · [项目源码许可](LICENSE) · [第三方组件](docs/THIRD_PARTY.md)

反馈问题时，请附上拾周版本、Windows 版本和复现步骤。请勿提交真实日记、数据库、设置文件或 API Key。
