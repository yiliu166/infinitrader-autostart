# 无限易定时启动

每个工作日到点，自动打开无限易、登录、把策略加载起来并运行。周六、周日不启动。

客户安装包默认早上 08:30，安装时可以改。这个仓库里开发用的计划任务是工作日 20:30。

下载包和安装包里都没有账号、密码。安装向导里这两项是空的，你填自己的就行。

不会装、不会用，直接加微信，备注「定时启动」。

## 下载

最新安装包在这里：

https://github.com/yiliu166/infinitrader-autostart/releases/latest

普通电脑直接下 `infinitrader-autostart-setup.exe`。  
想自己改脚本，再下 `infinitrader-autostart.zip`。

## 安装界面长这样

账号、密码是空的。路径默认指向 `autoupdate.exe`，如果这台电脑不是这个位置，改成真实路径。启动时间默认 08:30，可以改。

![安装时填写账号和路径](docs/安装填写账号.png)

## 怎么装（推荐安装包）

1. 下载 `infinitrader-autostart-setup.exe`，双击打开。
2. 填你自己的无限易账号和密码。
3. 核对 `autoupdate.exe` 路径。常见位置是  
   `C:\Program Files\InfiniTrader_WxyAllProgramBetaX64\autoupdate.exe`  
   不对就点浏览，选中这个文件。注意选的是 `autoupdate.exe`，不是 `InfiniTrader.exe`。
4. 启动时间默认 08:30，想改就改。只在工作日启动。
5. 装完后保持电脑开机，并且已经登录 Windows。到点就会自己开软件、登录、运行策略。

账号密码只存在你这台电脑上，不会上传。

## 不用安装包、自己部署

把整个文件夹拷到无限易安装目录附近即可，`auto_start\v2`、`tools\v2` 都可以。

1. 安装 Python 3.11 或 3.12，勾选 Add to PATH。
2. 双击 `setup.bat`。
3. 按提示填账号密码，选要不要先试跑、要不要登记计划任务。

云服务器还要注意：账号保持登录，远程桌面要选「断开」不要「注销」，关掉锁屏和睡眠。

## 周末会不会自己打开？

不会。计划任务只在周一到周五跑。就算手动点到周末，默认也会直接跳过。

想周末试一次，双击 `test_run.bat`。

## 装好之后怎么确认

打开「任务计划程序」，找到 `InfiniAutoStartV2`。能看到下次运行时间，就说明已经登记上了。

到点没起来，先看安装目录里的日志。安装包默认装在：

`C:\Users\你的用户名\AppData\Local\InfiniAutoStartV2`

## 注意

- 电脑要开机，并且已经登录 Windows。锁屏、睡眠后可能点不到界面。
- 路径必须指向 `autoupdate.exe`。
- 不要把填好账号密码的 `config.json` 发回公开仓库。
- 第一次跑完，最好看一眼策略是不是真的运行起来了。

## 加微信

装不上、到点没启动、登录失败，扫下面这个码。备注「定时启动」，我看到就回。

微信号：`qscl16`

![微信二维码](docs/微信.png)

也可以在本仓库提 Issue：https://github.com/yiliu166/infinitrader-autostart/issues

---

# 给会折腾的人看

下面是原来的技术说明，路径、校准、退出码都在这里。

## 快速部署（新机器 / 云服务器）

把整个 `v2` 文件夹拷到无限易安装目录下即可，**放哪层子目录都行**（`auto_start\v2`、`tools\v2` 都可以，脚本按自身位置定位，不依赖文件夹名）。然后：

| 步骤 | 操作 |
| --- | --- |
| 1 | 安装 **Python 3.11 或 3.12**（勾选 Add to PATH） |
| 2 | **双击 `install.bat`**（在 `auto_start` 目录）或 **`setup.bat`**（在 `v2` 目录） |
| 3 | 按提示填账号密码，选是否试跑、是否注册计划任务 |

向导会自动：探测 Python、探测 `autoupdate.exe`、生成/更新 `config.json`、可选试跑、注册 `InfiniAutoStartV2` 计划任务。

**云上额外注意**：账号保持登录、RDP 选「断开」不要「注销」、关掉锁屏和睡眠。

| 常用脚本 | 作用 |
| --- | --- |
| `setup.bat` | 一键部署向导 |
| `test_run.bat` | 立刻完整试跑（周末也会跑，跑完自动关窗口） |
| `register_task.bat` | 仅注册/更新计划任务（需管理员） |
| `uninstall.bat` | 删除计划任务 |
| `open_cmd.bat` | 打开已定位到本目录的命令行（2012 R2 用） |

手动测试：`python infini_launcher.py --force`（`--force` 忽略周末跳过）。

## 周末会不会自动启动？

**不会。** 两层保护：

1. **计划任务**只注册周一～周五（客户安装包默认 08:30，开发机默认 20:30）。
2. **脚本运行时**若 `config.json` 里 `skip_weekends: true`（默认），周六日直接退出，退出码 **11**，写一行日志「周末跳过」。

若要在周末手动试跑，双击 `test_run.bat` 或加参数 `--force`。

## 一、为什么不是「纯抓按钮句柄」

在运行中的 InfiniTrader 上实测过一轮，结论决定了这套方案的形态：

| 探测项 | 结果 |
| --- | --- |
| 界面框架 | MFC（`mfc120.dll`），有真实 Win32 控件句柄体系 |
| 主窗子控件 | 只有 16 个：`CMENUBARVIEW`、`CSTATUSBARVIEW`、`CDockPaneWnd`、`PagePaneWnd`、`CDockWnd` |
| PythonGO 面板 | `CDockWnd`，窗口标题 `PythonGO x64`，**稳定可锚定** |
| 面板内的按钮 | `CDockWnd` 下**没有任何子控件**，实例管理 / 全选 / 加载 / 运行全是自绘 |
| UI Automation | 整棵树只有 9 个 Pane，**一个按钮都没暴露** |
| 主菜单 | `GetMenu()` 返回 NULL，自绘菜单，走不了 `WM_COMMAND` 菜单 ID |
| 配置后门 | `dat/StrategyEngine.xml`、`InfiniConfig.ini` 里没有自动加载 / 自动运行开关 |

所以主面板上的按钮**没有句柄可抓**。但登录窗和实例管理弹窗是独立对话框，
MFC 对话框通常有真实的 `Edit` / `Button` 控件，脚本会在运行时自动探测，
探到就走纯句柄，探不到才退到坐标。

## 二、三级回退

每一次点击都按下面的顺序尝试，每级点完都做状态校验，通过才继续：

| 级别 | 手段 | 依赖 |
| --- | --- | --- |
| L1 | 找到真实控件句柄，发 `BM_CLICK` / `WM_SETTEXT` | 零坐标、零焦点、零鼠标 |
| L2 | `PostMessage` 打到宿主句柄的**客户区相对坐标** | 只依赖偏移量，不动物理鼠标、不要求窗口置顶 |
| L3 | `SetCursorPos` + 真实点击 | 和旧版一样，仅兜底 |

L2 相比旧版模拟鼠标的收益：

- 不移动物理光标，你在旁边动鼠标不会打断它
- 不要求窗口在前台、不怕被其它窗口遮挡
- 坐标相对 `CDockWnd` 面板的客户区，窗口移动、其它面板改宽度都不影响
- 偏移量按 96 DPI 基准存，运行时乘窗口实际缩放，本地 150% 和云上 100% 共用同一份数值

顺带修掉的旧版老毛病：

- **窗口锚定改成按 PID 反查**，不再用标题包含匹配，`WinWait "无限易"` 误命中 Cursor 窗口这类问题不会再有
- **只在窗口最小化时才 Restore**，对已最大化的窗口调 `SW_RESTORE` 会退出最大化，旧版登录后坐标全偏就是这个原因
- **等的是状态变化不是固定 sleep**，弹窗提前出来就提前继续，全程轮询 `CTIPDLG` 错误弹窗做 fail-fast

## 三、文件清单

| 文件 | 作用 |
| --- | --- |
| `setup.bat` / `setup.ps1` | **一键部署向导**（推荐新机器第一步） |
| `config.example.json` | 配置模板，无敏感信息，可复制为 `config.json` |
| `infini_launcher.py` | 主流程，也是唯一入口 |
| `winctl.py` | Win32 封装层，只依赖标准库 ctypes（截图可选 Pillow） |
| `config.json` | 全部可调项，换环境只改这一个文件 |
| `start_v2.bat` | 计划任务入口，自动定位 Python |
| `test_run.bat` | 手动完整试跑（含周末 bypass） |
| `uninstall.bat` | 删除计划任务 |
| `open_cmd.bat` | 双击打开已定位到本目录的命令行（给没有「在终端中打开」的系统用） |
| `register_task.bat` | 双击注册工作日计划任务（会要管理员权限） |
| `register_task_v2.ps1` | 注册 `InfiniAutoStartV2` 计划任务 |
| `logs/run_*.log` | 每次运行一份，含完整控件树 dump |
| `logs/shot_*.png` | 失败现场和运行后的截图 |
| `auto_start_v2.log` | 每次运行一行的汇总结果 |
| `bat_v2.log` | bat 层的日志（和上面分开，因为编码不同） |

## 四、首次部署

**推荐**：直接双击 `setup.bat`（或上一级 `install.bat`），按向导走完。

### 手动部署（本地）

1. 确认 Python 可用（脚本本身只用 ctypes，Pillow 只影响截图）：

```powershell
python -c "import ctypes; print('ok')"
python -m pip install pillow
```

2. 复制 `config.example.json` 为 `config.json`，改 `exe_path`、`account`、`password`（`exe_path` 留空或不存在时会自动探测）。
3. 手动跑一遍完整流程：

```powershell
cd auto_start\v2
python infini_launcher.py --force
```

4. 成功后注册计划任务（管理员 PowerShell）：

```powershell
powershell -ExecutionPolicy Bypass -File .\register_task_v2.ps1 -RemoveOld
```

### 腾讯云 / Windows Server 2012 R2

**拷文件不等于会自动跑。** 必须改 `config.json`、云上装 Python、手动试跑成功，再注册计划任务，之后才是每个**工作日**触发。

#### 1. 把 `v2` 整个目录拷到云上

推荐放到软件安装目录旁边：

`C:\Program Files\InfiniTrader_WxyAllProgramBetaX64\auto_start\v2\`

`__pycache__` 可以不拷。本地已经校准过的 `config.json` **要一起拷**（里面的偏移量带走），到云上只改路径那两行。公开下载包里没有这份带密码的配置，需要你自己填。

#### 2. 云上没有「在终端中打开」时怎么进这个目录

2012 R2 的资源管理器没有这个菜单。任选一种：

- **最省事**：双击同目录下的 `open_cmd.bat`，会弹出已经 `cd` 到该文件夹的命令行。
- 点一下资源管理器**地址栏**（显示路径的那一行），输入 `cmd` 回车。
- 按住 **Shift** 再右键文件夹空白处，选「在此处打开命令窗口」。
- `Win+R` 输入 `cmd` 回车，然后：

```bat
cd /d "C:\Program Files\InfiniTrader_WxyAllProgramBetaX64\auto_start\v2"
```

#### 3. 新机器必改 `config.json`（记事本打开即可）

**`exe_path` 必须改成这台机器上真实的 `autoupdate.exe` 路径。** 从别的电脑拷来的配置里如果是 `D:\...`，在新机器上不存在，脚本会自动向上查找安装目录，但建议手动改准。

把这两项改成云上的值，其它（密码、偏移、`click_main_select_all`）跟本地走：

```json
"environment": "cloud",
"exe_path": "C:\\Program Files\\InfiniTrader_WxyAllProgramBetaX64\\autoupdate.exe"
```

注意：路径里的反斜杠必须写成 `\\`。必须指向 `autoupdate.exe`，不要改成 `InfiniTrader.exe`。

`click_main_select_all` 保持 `false`（云上加载后已经全选，再点会取消勾选）。

#### 4. 云上必须单独装 Python

脚本跑在云服务器自己的 Python 上，不能用你笔记本的。

- 装 **Python 3.11 或 3.12**（不要 3.13，官方已不再支持 Server 2012 R2）。
- 安装勾选 **Add python.exe to PATH**。
- 装完在刚才那个命令行里验证：

```bat
python --version
python -c "import ctypes; print('ok')"
```

如果提示不是内部或外部命令，打开 `start_v2.bat`，把第一处 `set "PY_OVERRIDE="` 改成实际路径，例如：

```bat
set "PY_OVERRIDE=C:\Python311\python.exe"
```

Pillow 可选，只影响失败时截图：`python -m pip install pillow`

#### 5. 先手动跑通，再注册定时任务

见下一节「定时启动」。

## 定时启动

拷文件**不会**自动跑。必须注册一次 Windows 计划任务。本地和云上各做一遍。

**最省事**：双击 `register_task.bat`（会要管理员权限），它会：

- 注册任务 `InfiniAutoStartV2`
- 每个**工作日**跑 `start_v2.bat`
- 顺带禁用旧的 AHK 任务 `InfiniAutoStart`，避免两套一起杀进程

命令行方式（管理员）：

```bat
powershell -ExecutionPolicy Bypass -File .\register_task_v2.ps1 -DisableOld
```

改时间，例如改成 20:25：

```bat
powershell -ExecutionPolicy Bypass -File .\register_task_v2.ps1 -At 20:25 -DisableOld
```

不必等到点，立刻试一次：

```bat
schtasks /Run /TN InfiniAutoStartV2
```

或打开 `taskschd.msc` → 找到 `InfiniAutoStartV2` → 右键「运行」。

确认任务在：`Win+R` → `taskschd.msc` → 任务计划程序库 → `InfiniAutoStartV2`。

触发条件是「用户已登录」，所以云上账号要**保持登录**，关 RDP 选「断开」不要「注销」。

#### 6. 云上比本地更要命的几条

| 项目 | 要求 |
| --- | --- |
| 登录会话 | 计划任务是「用户已登录时」才会点界面。账号必须**保持登录**，不要注销 |
| 关 RDP | 点「断开连接」，不要「注销」。断开后会话还在，注销就没桌面了 |
| 锁屏 / 屏保 | 关掉自动锁屏、屏保、睡眠。锁屏后 L3 物理鼠标点不到 |
| 旧任务 | 确认 `InfiniAutoStart`（AHK 那套）已禁用 |
| 缩放 | v2 偏移已按 96 DPI 归一化，100% / 150% 可以共用；第一次仍建议看运行后截图确认点对了 |
| 偏移不准 | 手动登录进主界面后跑 `python infini_launcher.py --calibrate` |

RDP 断开导致界面自动化失效时，在**仍连着的**会话里以管理员运行（把 `1` 换成你的会话号，`query user` 可查）：

```bat
query user
tscon 1 /dest:console
```

这样会话会落到控制台，不挂在 RDP 上。

## 五、校准偏移

`config.json` 里 `panel_offsets` 的初值是从 2026-06 的整屏坐标反推的，
而 `dat/Layout.xml` 之后改过，**建议先校准一次**。

```powershell
# 先手动把软件启动好、登录进主界面
python infini_launcher.py --calibrate
```

分两段，按屏幕提示走：

1. 第一段在 PythonGO 面板上：鼠标移到「实例管理」按 `F1`，再移到「运行」按 `F1`。
2. 第二段：手动点开实例管理弹窗，回到控制台按回车，然后对「全选」「加载」各按一次 `F1`。

任意一项按 `Esc` 可以跳过、保留原值。结果自动写回 `config.json`。

记录的是**相对宿主窗口客户区、除掉 DPI 缩放之后**的设计坐标，所以换机器换缩放都通用。

### 登录窗必须单独校准

登录窗是**自绘的，一个原生 Edit 控件都没有**（日志会写「找到 0 个 Edit」），
所以只能靠坐标点。而且它的内部布局不是按窗口尺寸线性缩放的，
本地量的值换台机器可能就偏了。

**软件停在登录界面**（不要登录），然后：

```powershell
python infini_launcher.py --calibrate-login
```

依次把鼠标移到「账号框」「密码框」「登录按钮」上各按一次 `F1`（移过去按键即可，不用点击）。

登录流程（已实测登录窗无原生 Edit，Clear 也不可靠）：

1. **`post_password`（主路径）** —— 只点密码框填密码，**不碰账号框**。软件勾了「保存账号」时用这个。
2. 失败且配了 `account` → `post_account_tab` 兜底重填账号（仅纠错用）
3. 仍失败 → 物理鼠标兜底

`account` 不是每次都会写入，只有密码登录失败时才用来纠正账号被污染的情况。
建议仍填上正确账号作兜底，但日常跑通后不会动软件里已保存的账号。

只想看控件树不改任何东西：

```powershell
python infini_launcher.py --probe
```

想跳过启动、直接对已经开着的软件跑后续步骤（调试用）：

```powershell
python infini_launcher.py --no-launch
```

## 六、配置项

| 键 | 说明 |
| --- | --- |
| `skip_weekends` | 默认 `true`，周六日不启动；计划任务已是工作日，此项防手动触发 |
| `exe_path` | **必须指向 `autoupdate.exe`**，不存在时会自动探测常见安装路径 |
| `account` | 兜底用登录账号，正常只填密码；密码登录失败时才重填纠正，**建议填** |
| `password` | 登录密码 |
| `kill_processes` | 启动前强制结束的残留进程 |
| `click_main_select_all` | 点完加载后是否还点主界面「全选」。**默认 `false`** |
| `allow_physical_mouse` | 是否允许 L3 物理鼠标兜底，无人值守建议保持 `true` |
| `timeouts.login_verify` | 每种登录方式提交后，等「面板出现或结算单弹出」的时间，默认 25。登录窗如果已经关掉，不再重填密码，改按 `panel_ready` 继续等，并扫描全部 `InfiniTrader.exe` |
| `timeouts.panel_layout` | 冷启动后面板被挤成窄条时，等到客户区能包住「实例管理」「运行」的最长时间，默认 180。面板一开始就够宽会立刻继续 |
| `timeouts.post_load_settle` | 实例管理弹窗关掉后、点运行前再等几秒，默认 2。太短会出现「部分实例未能成功创建」 |
| `timeouts.settlement_wait` | 结算单出现前轮询前的短暂等待，默认 2 |
| `timeouts.settlement_appear` | 轮询找第一张结算单的最长时间，默认 8；模拟盘没有会立刻跳过 |
| `timeouts.settlement_next` | `settlement_count` 大于 1 时，上一张确认后等下一张的最长时间，默认 20。单账户不会用到 |
| `settlement_count` | 登录后要确认几张结算单。单账户保持 `1`。登录两个期货账户的那台改成 `2`，每个账户各确认一次，不用另配账号密码 |
| `settlement_offsets` | 结算单「确定」的位置。`confirm_ratio` 按窗口宽高比例，`confirm_from_bottom_right` 按距右下角像素，两个点都会试 |
| `panel_offsets` | 相对 PythonGO 面板客户区的偏移，96 DPI 基准 |
| `popup_offsets` | 相对实例管理弹窗客户区的偏移，`null` = 只走控件句柄 |
| `login_offsets` | 相对登录窗客户区的偏移，只在探不到 Edit 控件时用 |
| `keep_runs` | logs 目录保留最近多少次运行，超出自动清理 |

### 关于 `click_main_select_all`

这一项是唯一一个**填错会静默失败**的开关，单独说明：

- 云上实测「加载」之后实例已经自动全选，再点「全选」会**取消勾选**，结果一个策略都不运行
- 本地旧版流程里是需要点的

默认给的是 `false`（云上验证过的行为）。第一次跑完请看 `logs/shot_*_after_run.png`
这张运行后截图，确认实例真的跑起来了；如果发现全都没勾选，就把这项改成 `true`。

## 七、退出码

| 码 | 含义 | 一般原因 |
| --- | --- | --- |
| 0 | 全部完成 | |
| 1 | 配置或路径错误 | `exe_path` 不存在、`password` 没填 |
| 2 | 启动 autoupdate.exe 失败 | 权限或路径问题 |
| 3 | 超时未等到窗口 | 软件没起来，或起来了但没窗口 |
| 4 | 软件弹出错误对话框 | `CTIPDLG`，多半是上次崩溃残留或数据损坏 |
| 5 | 登录失败 | 密码错、密码框没识别到 |
| 6 | 未找到 PythonGO 面板 | 面板被关掉了、软件还没加载完，或结算单确认后主界面没建起来 |
| 7 | 实例管理弹窗未出现 | `panel_offsets.instance_manager` 没校准 |
| 8 | 加载实例未完成 | 弹窗一直没关闭，`popup_offsets` 没校准 |
| 9 | 点击运行失败 | `panel_offsets.run` 没校准 |
| 10 | 未预期的异常 | 看 run log 里的 traceback |
| 11 | 周末跳过 | 正常，`skip_weekends=true` 且今天是周六/日 |
| 100 / 101 | bat 层错误 | 找不到 Python / 找不到脚本 |

## 八、排错

先看 `auto_start_v2.log` 定位是哪次运行、什么退出码，再翻对应的
`logs/run_<时间戳>.log`。里面有每一步的完整控件树 dump，包含每个控件的
class、文本、位置、句柄，基本不用复现现场就能判断问题。

几个高频情况：

- **日志里反复出现 `L2 放弃：目标点落在宿主客户区之外`**
  偏移量已经失效（面板尺寸或布局变了），跑 `--calibrate` 重新校准。
  若同时看到面板客户区只有几十像素宽（例如 `82x1047`），物理点击的屏幕 x 又超过 1920，
  这是冷启动布局还没展开，见下一条。

- **点「实例管理」失败，面板贴在屏幕右缘、只有大约 80 像素宽**
  新机器第一次启动时，行情图会先占满中间，把 PythonGO 停靠条挤成窄条。
  「实例管理」在客户区 x=111，「运行」在 x=280，窄条里这两点都点不着，
  算出来的屏幕坐标会落到屏幕外面，弹窗不会出现。
  固定再多等 20 秒也不够：日志里这 20 秒前后宽度可以完全一样，布局往往更晚才恢复。
  关掉再开能成功，是因为退出时已经展开的布局被保存了，第二次一开始就是宽的。
  脚本会先等到面板比这两个按钮更宽再点，最长 `timeouts.panel_layout` 秒（默认 180）。
  超时后宽度仍不变时，手动把 PythonGO 面板拉宽到能看见「运行」，关掉软件后再跑。

- **`L1 校验未通过，降级重试` 后 L2 成功**
  正常，说明这一步没有真实控件，走坐标是预期路径。

- **登录一直失败 / 密码被打进了账号框**
  登录窗是自绘的，`找到 0 个 Edit` 是正常现象，只能靠坐标。
  坐标偏了就会点到账号框，`Ctrl+A` 会把保存的账号覆盖成密码。
  解决：先在界面上把账号手工改回来，再跑 `--calibrate-login` 校准，
  并确认 `config.json` 里 `account` 填了正确账号（有它就能自愈）。

- **实例管理弹窗打不开**
  确认 `panel_offsets.instance_manager` 校准过，且主窗是最大化状态。
  脚本会自动最大化，但如果软件启动时被别的程序改了窗口状态，看 dump 里的面板 rect。

- **日志写「登录窗仍在=False」，接着报密码没写进去，但软件其实已经进主界面了**
  云上常见：密码一通过，登录窗先关掉，主界面要过一会儿才出来，而且经常换到**另一个**
  `InfiniTrader.exe`。旧逻辑只盯登录那个 PID，25 秒内看不到 `PythonGO` 面板就当登录失败退出，
  软件自己还在加载。现在登录窗关掉之后会改扫全部进程，再等 `panel_ready`（默认 120 秒）。
  日志里若出现「界面进程从 PID x 切到 PID y」，就是切到了新进程。

- **实盘登录后卡在结算单 / 报「登录失败」但其实登录成功了**
  实盘的顺序是：密码正确 → 弹结算单（`CSETTLEMENTVIEW`）→ 点「确定」之后才建主界面和
  PythonGO 面板，而且这期间**登录窗一直还在**。所以脚本把「结算单弹出来了」也算登录成功，
  弹出后先等几秒再按确认，然后接着等面板。模拟盘没有这张单，会自动跳过。

  登录两个期货账户的电脑，每个账户各弹一张结算单，确认完第一张才会出第二张。
  那台机器把 `settlement_count` 改成 `2`，其它电脑保持 `1`。账号密码仍是软件登录用的那一组，
  不用为第二个期货账户再填一套。单账户不会多等下一张。

  结算单是自绘的，没有原生按钮，脚本按「误点风险从低到高」依次试：
  控件句柄 → 消息回车 → 消息点击「确定」→ 真实回车 → 物理点击「确定」，
  哪一步窗口消失就停。「确定」右边是「取消」，所以零坐标的手段一定排在坐标点击前面。

  如果日志里出现 `所有方式都没能关掉结算单`，把 `logs/run_*.log` 里「结算单」那段 dump
  和 `shot_*_settlement_stuck.png` 拿出来，按实际按钮位置调 `settlement_offsets.confirm_ratio`。
  如果日志里根本没识别出结算单，从顶层窗 dump 里找到它的类名，加进 `infini_launcher.py`
  的 `SETTLEMENT_CLASSES`。

- **加载后立刻运行，提示「部分实例未能成功创建」**
  弹窗关掉只说明加载指令发出去了，策略进程和依赖库还在后台创建。脚本会在点运行前再等
  `timeouts.post_load_settle` 秒（默认 2）。仍不够就把这项调大。

- **两个计划任务同时触发**
  v1 和 v2 都会先杀进程再启动，同时跑会互相打架。
  确认 v2 可用后务必禁用旧的 `InfiniAutoStart`。
