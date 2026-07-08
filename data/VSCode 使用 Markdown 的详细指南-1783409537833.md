## VSCode 使用 Markdown 的详细指南





### 一、下载与安装 VSCode





#### 1.1 下载



VSCode 官方下载地址为：https://code.visualstudio.com/ 。在该页面，您可以看到针对不同操作系统的下载选项：

- **Windows**：点击 “Download for Windows”，通常会下载一个 `.exe` 后缀的安装文件。若在官网下载过程中遇到下载缓慢或无法下载等问题，可尝试修改下载链接。比如原链接为 `https://az764295.vo.msecnd.net/stable/d045a5eda657f4d7b676dedbfa7aab8207f8a075/VSCodeUserSetup-x64-1.72.2.exe`，将其中的 `az764295.vo.msecnd.net` 替换为 `vscode.cdn.azure.cn`，即 `https://vscode.cdn.azure.cn/stable/d045a5eda657f4d7b676dedbfa7aab8207f8a075/VSCodeUserSetup-x64-1.72.2.exe`，这样可能就能正常下载。 **【优化建议：版本号过时，当前版本可能已经更新到更高。建议删除具体版本号，或说明下载最新稳定版。】**
- **macOS**：点击 “Download for Mac”，下载的是一个 `.dmg` 文件。
- **Linux**：点击 “Linux” 下的 “Download” 按钮。VSCode 支持多种 Linux 发行版，建议优先选择您发行版对应的安装包（如 `.deb` for Debian/Ubuntu, `.rpm` for Fedora/RHEL），这通常能通过包管理器便捷安装和更新。如果需要通用版本，也可下载 `.tar.gz` 压缩包进行手动解压安装。 **【优化建议：补充 Linux 包管理器安装方式，`.tar.gz` 不够通用】**



#### 1.2 安装



**Windows 系统安装步骤：**

1. **运行安装程序**：下载完成后，找到下载的 `VSCodeSetup-x64.exe`（或类似名称的 exe 文件），双击运行。
2. **许可协议**：在安装向导中，阅读并接受 Microsoft 软件许可条款，勾选 “我同意此协议”，点击 “下一步”。
3. **选择目标位置**：默认安装在 `C:\Users\<你的用户名>\AppData\Local\Programs\Microsoft Visual Studio Code` 目录下，若想安装在其他位置，点击 “浏览” 选择新路径，然后点击 “下一步”。
4. **选择开始菜单文件夹**：确认无误后点击 “下一步”。
5. **选择附加任务**：建议勾选 “添加 PATH（重启后生效）”，这将方便您在命令行中直接使用 VSCode。确认设置后点击 “下一步”。
6. **准备安装**：点击 “安装” 按钮。
7. **正在安装**：等待安装过程完成，这可能需要几分钟。
8. **完成安装**：取消 “运行 Visual Studio Code”（也可勾选直接运行），点击 “完成” 关闭安装向导。

**macOS 系统安装步骤：**

1. **解压下载的文件**：下载完成 `.dmg` 文件后，双击打开，将 “Visual Studio Code” 图标拖到 “Applications” 文件夹。
2. **启动 Visual Studio Code**：在 “Applications” 文件夹中找到 VSCode 并打开。

**Linux 系统安装步骤（以常见的解压安装方式为例）：**

1. **打开终端**。
2. **解压文件**：使用 `cd` 命令导航到包含 VSCode 下载文件的目录，然后使用 `tar` 命令解压文件。例如，若文件名为 `code-stable-x64-*.tar.gz`，使用命令 `tar -xvzf [实际下载的文件名]` （请注意文件名中的版本号会随时间变化，需使用实际下载的文件名）。 **【优化建议：版本号过时，替换为通用文件名指引】**
3. **移动 Visual Studio Code 到合适的位置**：为方便访问，可将解压后的文件夹移动到 `/usr/local/bin` 或其他偏好位置。



### 二、安装 Markdown 相关插件





#### 2.1 安装 Markdown Preview Enhanced



1. **打开 VSCode 扩展面板**：点击 VSCode 左侧活动栏中的方块图标（Extensions），或使用快捷键 `Ctrl+Shift+X`（Windows/Linux）、`Cmd+Shift+X`（macOS）。
2. **搜索并安装**：在搜索框中输入 “Markdown Preview Enhanced”。找到该插件后，点击 “Install” 按钮，等待安装完成，安装后插件名称旁会显示 “Enabled”。
3. **另一种安装方式（通过命令面板）**：
   - 打开命令面板：使用快捷键 `Ctrl+Shift+P`（Windows/Linux）或 `Cmd+Shift+P`（macOS）。
   - 输入 “Extensions: Install Extension” 并回车。
   - 在弹出的搜索框中输入 “Markdown Preview Enhanced”，选择插件后按 “Enter” 安装。



#### 2.2 安装 Markdown All in One



同样可通过上述两种方式安装 Markdown All in One 插件：

1. **方式一**：在扩展面板搜索框中输入 “Markdown All in One”，找到插件后点击 “Install”。
2. **方式二**：在命令面板输入 “Extensions: Install Extension” 回车，再在搜索框中输入 “Markdown All in One” 并回车安装。
3. **通过插件安装命令（可选）**：`ext install yzhang.markdown-all-in-one`。安装完成后，VSCode 会具备更多 Markdown 相关功能，如键盘快捷键、自动生成目录、自动预览等。 **【优化建议：修正插件ID中的空格】**



### 三、在 VSCode 中可视化打开 md 文件



打开 VSCode，点击左上角 “文件”->“打开文件”，选择要打开的 Markdown 文件（`.md` 后缀），或直接在资源管理器中右键点击 Markdown 文件，选择 “使用 Visual Studio Code 打开”。

打开 Markdown 文件后：

- 若安装了 Markdown Preview Enhanced 插件，可通过点击工作区右上角的预览按钮，或在编辑界面右键选择相关选项，开启更丰富的 Markdown 预览功能。 **【优化建议：简化表述】**
- 若安装了 Markdown All in One 插件，编写 Markdown 文件时，点击文件编辑区域右上角的 “同步预览” 图标（一般为两个重叠方块的图标），可实现编辑区与预览区同步显示，方便对照编辑和查看效果。

------