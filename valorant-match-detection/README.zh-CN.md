# Rise：无畏契约对局检测（Windows）

[English](README.md) | **中文**

这个文件夹是 Derrick 负责的 Rise 部分：一个 Windows 小程序，根据电脑本身的信号判断是否正在进行无畏契约（VALORANT）对局。它每 30 分钟提醒你起身站 2 分钟，但只在对局之间提醒。它和本仓库其余部分的 macOS 应用是分开的。

完整计划见 [MVP.md](MVP.md)（英文）。本页是给使用国服客户端（无畏契约）的队友的测试指南。

## 需要你做什么

Derrick 的电脑已经验证过流量读数，但自从无畏契约最近一次更新后，他的游戏一直崩溃，所以需要第二台电脑来完成游戏测试。你需要：

1. 安装 Python，并在你的电脑上检查 Rise（约 15 分钟，不用开游戏）。
2. 针对你的电脑校准 Rise（约 5 分钟，打一局）。
3. 在 Rise 运行时正常打至少 3 局（1 到 2 小时），它提醒时就站起来。
4. 把 `logs` 文件夹和几句备注发给 Derrick。

## Rise 会做什么、不会做什么

Rise 只读取 Windows 本来就有的数据：

- 游戏每秒收发多少网络流量（Windows 事件跟踪；需要管理员权限）；
- 游戏是否在运行（进程名），以及它的 CPU 和磁盘占用；
- 距离你上次碰键盘或鼠标过了多少秒（只是一个数字，从不记录按了哪些键）。

它从不读取或修改游戏内存，不注入代码，不挂钩键盘或鼠标，不截屏或录音，也不和游戏通信。它记录的内容都保存在你电脑上的 `logs` 文件夹里，直到你自己发出去。

> **请先看：** Derrick 在运行 Rise 的校准步骤时，游戏崩溃了两次。他认为是无畏契约最近一次更新导致的：以前的一个游戏版本也这样崩溃过，后来更新才修好。这一点还没有确认，所以下面的步骤从轻到重排列。如果 Rise 运行时游戏崩溃，或反作弊（ACE）出现任何警告，**请停下来告诉 Derrick**，不要重试。

## 1. 安装 Python 和 psutil（只需一次）

1. 从 <https://www.python.org/downloads/> 下载 Python 3.11 或更新版本。安装时**勾选 "Add python.exe to PATH"**，再点 Install Now。
2. 打开一个新的命令提示符（按 Windows 键，输入 `cmd`，回车），检查：

   ```bat
   python --version
   ```

   应显示 Python 3.11 或更高。
3. 安装 Rise 唯一需要的库：

   ```bat
   python -m pip install psutil
   ```

   如果很慢，可以用镜像：`python -m pip install psutil -i https://pypi.tuna.tsinghua.edu.cn/simple`

## 2. 获取代码

- **最简单：** 下载 <https://github.com/q96710590-cyber/Ent303_Rise/archive/refs/heads/valorant-match-detection.zip>，解压，打开里面的 `valorant-match-detection` 文件夹。
- **用 git：** `git clone -b valorant-match-detection https://github.com/q96710590-cyber/Ent303_Rise.git`
- **如果 GitHub 很慢或打不开：** 让 Derrick 把文件夹打包发给你。

下面所有命令都在**位于 `valorant-match-detection` 文件夹的命令提示符**里输入：在文件资源管理器里打开该文件夹，点击地址栏，输入 `cmd`，回车。

## 3. 在你的电脑上检查 Rise（不开游戏，不需要管理员）

1. 运行测试，最后一行应显示 `OK`：

   ```bat
   python -m unittest discover tests
   ```

2. 用快速练习模式启动 Rise：

   ```bat
   python rise.py --simulate --fast
   ```

   - 控制台会列出 Rise 的快捷键。以 **WARNING** 开头的行表示该快捷键已被其他程序占用：告诉 Derrick，或在 `config.json` 里换一个（例如 `"ctrl+alt+j"`）。也请确认它们不和你自己的无畏契约键位冲突。
   - 30 秒后，屏幕顶部会出现一个小框："Time to stand up"（该站起来了）。点 **I'm up**（我起来了）：会倒计时 12 秒，然后显示 "Done"（完成）。
   - 试试这些键：**Ctrl+Alt+U**（我起来了；没有小框时按它会开始一次休息，回来后再按一次）、**Ctrl+Alt+S**（假装对局开始，小框会隐藏）、**Ctrl+Alt+T**（测试小框）。
   - 小框显示时，在另一个窗口（比如记事本）里打字。输入应该一直留在那个窗口里：Rise 绝不能抢走键盘。
3. 在控制台按 **Ctrl+C** 停止。

## 4. 确认游戏的进程名（只需一次）

启动无畏契约。打开任务管理器（Ctrl+Shift+Esc），进入**详细信息**选项卡，找到 `VALORANT-Win64-Shipping.exe` 和 `VALORANT.exe`。如果你电脑上的名字不同，把它们写进 `config.json` 的 `"game_process_names"`，并告诉 Derrick。

## 5. 先不开 Rise 打一局

**不运行 Rise**，正常打一局。这样能确认你的游戏本身是稳定的，之后如果崩溃，就能判断是不是 Rise 的问题。如果这一步游戏就崩溃了，那不是 Rise 的原因：告诉 Derrick 并停止测试。

## 6. 针对你的电脑校准 Rise（管理员，打一局）

不同的电脑和网络，流量水平不一样，所以 Rise 要测量你的。

1. 启动无畏契约，停留在菜单（大厅）。
2. 在 Rise 文件夹的命令提示符里运行下面这行。Windows 会问"你要允许此应用对你的设备进行更改吗？"，点**是**。会打开一个标题以"管理员"开头的黑色新窗口，Rise 在里面运行。

   ```bat
   run_rise_admin.bat --calibrate
   ```

3. 按窗口里的提示操作：
   - 停留在菜单，**不要排队**，在 Rise 的窗口里按**回车**。它会测量 60 秒。
   - 然后排一局（死斗 Deathmatch 就可以）。**进入对局、角色出生后**，按 **Ctrl+Alt+M**（不用切出游戏）。它会测量 120 秒的对局，请继续正常打。
4. Rise 会显示两个新的阈值，并保存到 `config.json`。如果它警告两个水平太接近，请确认当时确实在对局中，再试一次。

## 7. 正式测试（管理员，3 局以上）

1. **开始打之前**，正常启动 Rise。和之前一样，在 Windows 的提示里点**是**：

   ```bat
   run_rise_admin.bat
   ```

2. **显示测试（在菜单里做）：** 把无畏契约设为**全屏**（Fullscreen），按 **Ctrl+Alt+T**。屏幕顶部应出现 "Test prompt"（测试提示）小框，持续 5 秒，同时游戏正常运行。如果小框没出现，或游戏最小化了，把无畏契约改成**窗口化全屏**（Windowed Fullscreen）再试。记下哪种可以。
3. **打 3 局或以上的非排位（Unrated）或快速模式（Swiftplay）。** 其中至少有一段较长时间是阵亡后观战。按你平时的习惯排队。
4. **Rise 提醒你站起来时**（大约每 30 分钟一次，在对局之间），请一定站起来。点 **I'm up** 或按 **Ctrl+Alt+U**。如果站着的时候对局开始了，就坐下来打：小框会自动隐藏。
5. 每局**结算界面出现时，按 Ctrl+Alt+M**。这样我们就知道对局真正结束的时间。
6. 每当小框在不合适的时候出现（比如对局中），**按 Ctrl+Alt+X**。
7. **要离开座位**（吃饭、接电话）？离开时按 **Ctrl+Alt+U**，小框会显示 "On a break"（休息中）；回来时再按一次。（如果站立提醒已经在显示，离开时按两次。）
8. 结束时，在 Rise 的窗口里按 **Ctrl+C**。直接关闭窗口也可以。

## 8. 把结果发给 Derrick

1. 在 Rise 文件夹里打开 `logs`，最新的文件夹就是这次的记录。在里面新建 `notes.txt`，写几句：
   - 站立提醒出现的时机合适吗？
   - 站起来有没有影响你排队？
   - 测试小框在全屏下能显示吗，还是只在窗口化全屏下才能显示？
   - 游戏有没有崩溃、卡顿或其他异常？
2. 右键整个 `logs` 文件夹，选择**发送到 > 压缩(zipped)文件夹**，把压缩包发给 Derrick。

日志里只有数字：每秒流量、CPU 和磁盘占用、空闲秒数，以及 Rise 自己的事件。没有截图、按键、聊天记录或窗口标题。

## 快捷键

| 按键 | 作用 |
| --- | --- |
| Ctrl+Alt+U | 我起来了。没有小框时会开始一次休息；回来后再按一次 |
| Ctrl+Alt+X | 时机不对：小框在不合适的时候出现了 |
| Ctrl+Alt+M | 一局刚结束（在结算界面按） |
| Ctrl+Alt+T | 显示测试小框 5 秒 |
| Ctrl+Alt+S | 仅练习模式（`--simulate`）：假装对局开始或结束 |

## 遇到问题

| 你看到的 | 怎么做 |
| --- | --- |
| `'python' 不是内部或外部命令` | 重新安装 Python 并勾选 "Add python.exe to PATH"，然后打开新的命令提示符 |
| Rise 提示 "no per-process traffic" 或 "Access is denied" | 没有以管理员身份启动：请用 `run_rise_admin.bat` |
| 快捷键 **WARNING** | 其他程序占用了这个键：在 `config.json` 里换一个 |
| Rise 运行时游戏崩溃 | 停止 Rise（Ctrl+C），记下时间和当时的步骤，**不要重试**，把 `logs` 文件夹发给 Derrick |
| 反作弊（ACE）出现任何警告 | 立即停止 Rise 并告诉 Derrick |
| 其他异常 | Ctrl+C 会完全停止 Rise。把 Rise 窗口拍照，连同 `logs` 文件夹发给 Derrick |
