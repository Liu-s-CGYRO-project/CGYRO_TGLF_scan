当前源码为工程 **1.24.82**、模板管理器 **1.10.40**。

1.24.82 修复 TGYRO 开窗的 `KeyError: GEOMETRY_FLAG`：OMFIT 注入的 NumPy `all` 会误判生成器形式的预设匹配，现明确使用 Python 内置 `all`。回归在 pylab 注入的库命名空间中运行，覆盖缺字段、不同值、三套预设和原生控件操作。

TGYRO 保持原工程英文页面、原生下拉框和按钮。已有 `TGLF revision` 中可选择 **Kim (JET)**、**Di Siena (ITER)**、**Najlaoui (JET)**；Individual run / Compare runs 保留 **Plot minimum-Convergence iteration**。1.24.81 修复计算回收或切换 case 后，未关闭窗口的预设回调修改旧输入对象的问题：选择时解析当前输入、创建独立工作卡，预设状态随输入归档，下拉框按当前卡的实际参数显示；已有 SAT3 自定义卡保留显式 ALPHA_ZF / ALPHA_MACH。

独立 `TGYRO_GACODE` 沿用管理器 **1.10.40** 的在线“更新当前工程”：拉取 **1.24.82** 后更新，完成后关闭并重开 TGYRO 窗口。更新不改写历史计算结果；曾以错误参数运行的案例需要按正确预设重新计算。配套 `omfit-tgyro-update-1.24.82.py` 仅供离线备用。

单变量收敛扫描增加可独立勾选的高分辨率参考，默认 `N_ENERGY=24、N_XI=48`。原有基准和单变量取值保留；相同配置只计算一次，各方向绘图自动叠加匹配的参考曲线。[使用说明](CGYRO_TGLF_scan/DOCS/SCAN_VALUES.md)

TGLF 一维、二维、三维扫描的每个轴选到 USE_BPER 等逻辑参数时，自动准备 0/1 两点，写卡时转换为 F/T。逻辑轴不再显示“原值倍数”；旧工程遗留的倍数设置会自动改为实际值范围，已明确设置的范围或列表保留。

在 **CGYRO 扫描 → 结果与记录 → 结果内容 → 准线性 / 非线性输运** 选择新版运行记录与网格，或添加外部非线性目录引用。非线性数据留在原目录，工程只保存少量元数据。[输运绘图说明](CGYRO_TGLF_scan/DOCS/CGYRO_TRANSPORT.md)

在 **运行与环境 → 安装路径** 可填写安装根目录或包含多套安装的公共目录。自动检测按目录内的文件识别程序，每次只列出本次找到的安装。

在 **项目概览 → 结果管理 → 清空全部结果…**，旧操作日志中残留的 `running` 不再阻止清空。若仍有活动任务，提示会列出具体作业和状态。[结果管理说明](CGYRO_TGLF_scan/DOCS/TASK_CLEANUP.md)

在 **TGLF 扫描 → 输入与扫描 → 扫描设置 → 计算方式 → 预设扫描**，可以为同一批半径多选预设。每个输入单独应用每套预设，结果按预设名称对比。

在 **TGLF 扫描 → 计算参数 → 参数预设** 可选择 **Kim（JET）**、**Di Siena（ITER）** 或 **Najlaoui（JET）**。三个预设均沿用实际输入的粒子组成。[预设参数对照](CGYRO_TGLF_scan/DOCS/TGLF_PARAMETERS.md)

Transfer_tool 的所有处理方案在生成各半径的 CGYRO 和 TGLF 局部输入时默认使用 `profiles_gen -qn`，单方案与批量生成均适用。

在 **输入与方案 → 处理方案** 选择 **快氢同位素并入主离子＋等效热杂质**，每个半径会生成 JET 96482 的三物种 CGYRO 和 TGLF 输入。在 **TGLF 扫描 → 输入准备** 选择 **Transfer_tool 生成的半径输入** 和 **处理方案**，即可选半径运行。每张卡均记录归并前后的准中性残差、Zeff、离子压力和压力梯度。[处理方法与使用说明](TRANSFER_PARTICLES_REFERENCE.md)

**1.24.64 修正（2026-11-04）：** 更新、撤销和回滚后，已有延迟结果入口切换到对应版本的读取代码；只清理内存缓存，不读取结果文件。续算等待面板保留当前中文字体；未验证原生版本信息移入管理器“开窗诊断”，缺标准 timing 文件的提示说明如何补收。

**此前的 1.24.63：** `KY_ONLY` 单一配置只需勾选即可绘图，不再显示旧归档占位值；同一案例存在不同网格或其他独立配置时，才显示对应筛选项。曲线按所选索引中的完整坐标和物理结果引用读取，保留带符号的 ky；已记录的按 ky 缩放时间步不会被误列为独立扫描轴。

一维及多维扫描统一通过索引定位所选结果，避免同坐标的其他输入版本被误用；切换案例会清除不再显示的筛选条件。CGYRO / TGLF 频谱、通量和状态绘图共用数值选择解析，清空选择保持为空，错误值明确提示，不再回退为读取全部结果。跨模型对比复用本次绘图所选案例的目录视图，列表与勾选继续仅读轻量元数据。

等待窗口将长轮询命令收起，显示当前作业的排队 / 运行数量及原生动态进度条，保留停止按钮。进度条表示正在等待，不代表模拟完成百分比；离开队列后仍需核验输出。

绘图选项按所选运行记录、半径、离子和固定参数过滤实际结果引用，只有基准、尚无变化点的方向不会出现；筛选不解析全库结果。

在 CGYRO 对比中先选择 T 等离子，再在下方 N_ENERGY、N_RADIAL 等扫描选项旁勾选 **convergence_test**。选中后普通选项暂时停用，只展开和绘制收敛方向；取消后恢复普通选项及原取值。绘图顶部按 N_RADIAL、N_THETA、N_ENERGY、N_XI、E_MAX 等方向分标签页，每个方向独立一张图，启用波动指标时采用 2×2 布局。切换只刷新当前参数选择区；绘图仅读取勾选方向及匹配基准。

本版保留 1.24.58 的轻量结果链接加载机制。功能、原生 Tk 局部刷新及发布检查的范围见 [验证记录](VALIDATION.md)，未将本地测试宿主当作太原当前 OMFIT 工程的现场验证。

已有工程可从模板管理器 **1.10.40** 刷新版本列表，选择工程 **1.24.80**，在“更新／切换”中保留当前输入、结果和设置。更新后关闭旧总控及 Transfer_tool 窗口，重新打开并保存工程。`omfit-update-1.24.80.py` 也是可用的更新入口。


File 菜单源码补丁遇到不可解析或不支持的原生实现时，统一报告原因并保持文件不变；回归工具单独标识环境不支持，不把零用例当作通过。原生版本兼容信息现在只在管理器“开窗诊断”中显示；现有已测源码快照及版本证据限制见 [维护指南](MAINTAINER_GUIDE.md#原生-gui-验证记录与提示)。

管理器“设置与记录 → 开窗诊断”可查看拦截计数，更新目录校验失败的回退原因同时显示在窗口和日志。结果点选择器新增“所选点参数…”，只读取选中点的输入身份索引，不解析结果文件。超长归档路径的修复边界与拒绝条件见 [存储说明](CGYRO_TGLF_scan/DOCS/RESULT_STORAGE.md)。

已有收敛扫描改进：方向标题简写为 `N_RADIAL · 区间`，帮助保留完整术语；NE 自动范围改为基准上下取值。

在“单变量收敛扫描”修改上方基准并回车，下方勾选“随基准更新”的对应输入框原位更新，例如 NE16 → `[12, 16, 20]`、NXI48 → `[32, 48, 64]`、NR24 → `[18, 24, 36]`。手填某组取值并回车后，该方向切为手动，基准再变仍保留手填列表；重新勾选会按当前基准恢复自动范围。模式和列表随工程保存，额外固定项独立保留。

联动只更新对应的现有控件，保留其他方向未提交的文字及当前标签，不触发主树或整窗刷新，也不读取结果。已有列表不会在开窗或切换标签时重新生成；修改后需重新预览计划。这些是初始对照范围，不自动判定计算已经收敛。完整规则见 [扫描取值说明](CGYRO_TGLF_scan/DOCS/SCAN_VALUES.md)。

模板管理器复用总控的开窗刷新边界，限制原生入口在只读开窗后的主树遍历，保留真实数据变更通知。已生效字体不再在重开时强制重复注册和整窗重设；空列表提示等待表格实际宽度后排版，避免挤成窄列。后台版本查询继续支持切页和关闭。

旧长归档的物理键可能是 `16/0.1`，而请求坐标保存为 `16.0/0.10`。修复入口现在按入库规则比较数字值，轴名与路径结构仍严格匹配；保留原逻辑坐标、物理前缀和结果文件引用，冲突预检及异常回滚保持。独立附件 [repair_cgyro_save_paths.py](https://github.com/Liu-s-CGYRO-project/CGYRO_TGLF_scan/releases/download/omfit/tdxy-liu/cgyro-tglf/1.24.80/repair_cgyro_save_paths.py) 从同一源码生成，兼容 1.24.52、1.24.53 的旧归档 API。更新后显式运行 `OMFIT['CGYRO_TGLF_scan']['SCRIPTS']['repair_cgyro_archive_paths'].run()`，再另存工程；无需重新计算或收集。

原生源码宿主和合成索引验证了开窗事件边界、保存与重载；未在太原完整用户工程中现场计时。验证范围见 [验证记录](VALIDATION.md)。

发行附件另含 [remove_cgyro_timing_debug.py](https://github.com/Liu-s-CGYRO-project/CGYRO_TGLF_scan/releases/download/omfit/tdxy-liu/cgyro-tglf/1.24.80/remove_cgyro_timing_debug.py)，用于生成移除定制诊断的两份候选源码；安装需要由维护者编译、验证并备份。源码另附可选的原生 OMFIT File 菜单和 pygacode HIPREC 修复工具；模板更新不会自动安装这些环境修复。安装范围、备份和重启要求见 [OMFIT 兼容说明](OMFIT_COMPATIBILITY.md)。

constant 固定值独立保存；计算参数页和“本页沿用输入值”保留该值，提交副本使用同一固定值。保持局部刷新，不读取结果库。223 项相关回归通过，新增 constant 用例另在本地 Linux/Tk 通过；完整 Linux 开窗验证仍受本机显示环境限制。更新后保存工程、关闭旧总控再重开；此前已被覆盖的值需重新填写并回车。详见 [验证记录](VALIDATION.md)。
重试等待支持退出并保持界面响应，保留原作业身份；纯操作日志与输入备份分别清理，不触碰结果文件和未完成任务。Tk 解绑只移除确认归属的回调，保留其他事件处理。16 套件、278 项相关回归通过，9 项 Tk 用例另在本地 Ubuntu 复测通过。未在太原当前 OMFIT 会话实测，单次远程查询仍受现有超时控制。更新后保存工程，关闭旧总控再打开。详见 [验证记录](VALIDATION.md)。

已有工程可下载本版 [仅更新代码脚本](https://github.com/Liu-s-CGYRO-project/CGYRO_TGLF_scan/releases/download/omfit/tdxy-liu/cgyro-tglf/1.24.80/omfit-update-1.24.80.py)，上传到运行 OMFIT 的服务器执行，保留输入、结果和设置。若旧会话已经无响应，先重新启动 OMFIT，打开原工程后先不要双击总控，在 Command Box 执行更新脚本，再打开总控。无需重新收集或整理全部结果。任务删除见 [任务管理说明](CGYRO_TGLF_scan/DOCS/TASK_CLEANUP.md)。按作业号恢复见 [恢复说明](CGYRO_TGLF_scan/DOCS/JOB_RECOVERY.md)。需要额外整理旧归档时，使用 [更新与整理脚本](https://github.com/Liu-s-CGYRO-project/CGYRO_TGLF_scan/releases/download/omfit/tdxy-liu/cgyro-tglf/1.24.80/omfit-maintain-1.24.80.py)，步骤见 [Command Box 整理说明](COMMAND_BOX_COMPACTION.md)。

标签页不再使用某一时刻测到的固定高度：当前页随内容自然伸展，隐藏页不撑大窗口，返回时复用已建控件。根滚动区仍由既有局部布局器更新；不重建整个 GUI、不读取结果。192 项回归以及太原 Python 3.9/Linux Tk 的 6 项交叉验证通过，包括快速切页、延迟内容增高/缩短、滚动到底部、参数搜索清空和缩放重开。更新后关闭旧总控再打开，无需重新收集结果。目标环境使用独立原生控件测试宿主，完整用户工程仍需更新后确认；详见 [验证记录](VALIDATION.md)。

清空参数搜索只恢复所选分组和当前页参数行，搜索框、参考输入、外层标签及其他设置保留，不读取结果或整理归档。CGYRO 目录按原生解析器的 247 项核对，199 项可在参数页编辑；HIPREC_FLAG 同时放在常用设置和输出选项，设 1 后写入运行副本。其余 48 项仍由 ky、线性单模或离子配置流程管理。用户 tmp 启动阈值为 200 GiB，运行可超出，不增加自动清理。详见 [参数说明](CGYRO_TGLF_scan/DOCS/SCAN_VALUES.md) 和 [验证记录](VALIDATION.md)。

若同步后仍显示“取消中，待 Slurm 确认”，并保存了 `sacct: unrecognized option '--array'`，更新到本版、重开总控后先同步再收集即可继续核验原作业。状态查询只在明确拒绝此选项时回退，兼容合并数组记录；连接、权限与记账失败继续保留原状态并显示原因。同步不读取或整理计算结果，也不提交作业。199 项相关回归及 2 项原生导入边界验证通过，现场集群仍需更新后验证；详见 [取消与收集说明](CGYRO_TGLF_scan/DOCS/CANCEL_RESUME.md) 和 [验证记录](VALIDATION.md)。

在“CGYRO → 输入与扫描 → 扫描设置 → 扫描内容”选择 **单变量收敛扫描**，填写公共基准及各检查方向的取值，预览后使用原有按钮批量提交。共享配置只计算一次，结果仍按完整坐标归档到 RUN_DB，每份作业保留按作业号恢复入口。已有结果的复用查询同一物理案例各方向的轻量索引，以完整参数身份核对匹配点。整数参数不再继承上一参数的小数，切换方式保留手填列表，默认范围使用整数间隔；操作只刷新当前区域。用法见 [扫描设置说明](CGYRO_TGLF_scan/DOCS/SCAN_VALUES.md)。406 项相关回归及 3 项原生边界验证通过，并完成 Linux/Tk 交叉验证；未运行真实集群求解器，详细边界见 [验证记录](VALIDATION.md)。

操作与 .old 风险见 [归档去重说明](CGYRO_TGLF_scan/DOCS/RESULT_STORAGE.md)，取消与续算见 [操作说明](CGYRO_TGLF_scan/DOCS/CANCEL_RESUME.md)。历史修订见 [完整版本记录](https://github.com/Liu-s-CGYRO-project/CGYRO_TGLF_scan/blob/main/RELEASE_HISTORY.md)。

## 在 OMFIT Command box 首次部署

在旧工程的 Command box 中执行以下四行，先下载、校验并打开模板管理器：

```python
import urllib.request as u
p = u.build_opener(u.ProxyHandler({'https': 'http://47.102.120.146:18889'}))
b = p.open('https://github.com/Liu-s-CGYRO-project/CGYRO_TGLF_scan/releases/latest/download/omfit-manager-bootstrap.py', timeout=30).read(131072)
exec(compile(b, 'omfit-manager-bootstrap.py', 'exec'), {'OMFIT': OMFIT})
```

先将管理器升级至 1.10.40 并重新打开，再选择最新 CGYRO / TGLF 工程版本 → 拉取并使用 → 保留当前案例和设置 → 预览变更 → 更新当前工程。预览会列出模块迁入、归档重新分类及待核对的节点；完成后照常保存 OMFIT 工程。管理器脚本只安装管理模块，工程替换在预览后由用户执行。

完整说明见 [首次部署与迁移](CGYRO_TGLF_scan/DOCS/FIRST_DEPLOY.md)。正在运行或尚未收集的旧 CGYRO 作业需要先完成收集，之后再迁移模块。下面保留已保存 ZIP 的终端部署方式。

## 两条命令首次部署

先在 OMFIT 把旧工程保存成自包含 ZIP。在运行 OMFIT 的 Linux 终端中，用其 Python 3.9+ 环境执行：

```sh
curl -fL --retry 3 --proxy http://47.102.120.146:18889 https://github.com/Liu-s-CGYRO-project/CGYRO_TGLF_scan/releases/latest/download/omfit-deploy.py -o omfit-deploy.py
python3 omfit-deploy.py '/路径/旧工程.zip'
```

自动识别已有 CGYRO_TGLF_scan，或独立的 CGYRO_scan、TGLF_scan、Transfer_tool。原 ZIP 保留，生成新工程与 .deploy.json 报告；在 OMFIT 打开打印出的新 ZIP 即可。输入 / 结果 / 设置保留，代码与依赖使用新版。若只想全新部署，第二行改为 `python3 omfit-deploy.py --new`。预览、离线模式、网络选择和范围见 [首次部署与迁移](CGYRO_TGLF_scan/DOCS/FIRST_DEPLOY.md)。

# CGYRO / TGLF OMFIT Project

用于 Linux 桌面的 OMFIT 工程，包含已审计、修复和整理的 CGYRO/TGLF 工具，以及项目内置的 **OMFIT GitHub 模板管理器**。

当前工程源码为 **1.24.80**，管理器为 **1.10.40**。分发包仅包含代码、输入模板和默认设置，计算前请导入自己的输入并配置求解器环境。项目专用支持库随工程保存，不依赖私人 Python 路径；兼容范围见 [OMFIT 兼容说明](OMFIT_COMPATIBILITY.md)。

运行与环境 → 选择服务器和队列 → **自动检测** → 核对“服务器能力”和资源草稿 → **应用到整个工程**。检测结果只用于原服务器和隧道；队列查询失败时保留资源设置并显示未知。内存值用于展示，不推算求解器需求；账户 / QOS 配额及实时空闲资源仍由调度器决定。v3 检查点验证通过后可调整 MPI / OpenMP 资源继续计算。

管理器在 OMFIT 内更新当前工程的代码，保留案例、结果和设置；常规更新不调用整个工程的加载或保存。更新后照常另存工程。历史管理器修订已保存在上述完整版本记录。

## 在 OMFIT 打开

发布后可从 [Releases](https://github.com/Liu-s-CGYRO-project/CGYRO_TGLF_scan/releases) 下载 `CGYRO_TGLF_scan_code_only_1.24.80.zip`，在 OMFIT 中打开。

也可直接加载本仓库的工程入口：

```python
OMFIT.load('/absolute/path/CGYRO_TGLF_scan/OMFITsave.txt')
```

`OMFIT.load` 会切换当前工程，请先保存已有工作。工程提供两个顶层模块：

- `CGYRO_TGLF_scan`：扫描、转换及 CGYRO/TGLF 对比绘图。
- `OMFITtemplates`：GitHub 模板版本管理。

打开默认总控页，选择 **模板与 GitHub** 即可进入管理器；也可以打开 `OMFITtemplates → GUIS → main`。管理器已预填本仓库地址。

如果只想把管理器加入已有计算工程，在该工程的 OMFIT 命令框执行：

```python
OMFIT['OMFITtemplates'] = OMFITmodule('/absolute/path/CGYRO_TGLF_scan/OMFITtemplates/OMFITsave.txt')
OMFIT['OMFITtemplates']['GUIS']['main'].run()
```

这两条命令只添加管理模块，不替换已有 CGYRO/TGLF 数据。添加后保存自己的工程即可长期使用。

## Project 总控与流程依赖

默认入口为 `CGYRO_TGLF_scan → GUIS → main`，也可以执行：

```python
OMFIT['CGYRO_TGLF_scan']['GUIS']['main'].run()
```

工作页面包括概览、运行与环境、Transfer tool、CGYRO、TGLF 计算与扫描、绘图对比、模板与 GitHub。多 input.gacode 入口位于 TGLF 工作台。常用参数在总控页设置；原模块的完整设置页通过对应按钮打开。

1. **Transfer → CGYRO**：运行 Transfer_tool 后自动读取本轮全部 `input.cgyro_N`。在 CGYRO 页勾选 `nr/rho` 和“原始/H/D/T”主离子方案，再设置 1–3 个物理参数轴；它们自动组成计算案例。已有完整 `input.cgyro` 也可直接载入，作为一个输入案例使用。比较不同转换方案时，先在“输入与方案”点“展开批量方案”，勾选并生成输入，再到 CGYRO 页使用“Transfer_tool 批量方案”输入来源；详细步骤见 [转换方案扫描与比较](TRANSFER_PARTICLES_REFERENCE.md#转换方案扫描与比较)。
2. **TGLF 输入选择**：在“TGLF 计算与扫描”选择当前文件、Transfer_tool 输入或已生成的半径输入。显式导入或传入新的单文件时，程序先把旧输入与关联结果独立保存在输入历史，再安装新输入；参数不混合，也不自动运行。内容相同的输入保留当前结果，不重复归档。工程 1.17 起已取消独立的输入差异确认页。
   生成或选择半径不会替换已有单文件输入；径向扫描使用局部副本。旧工程未处理的输入候选在打开工作台时转为“保留当前输入”，候选继续保存在历史中。
3. **Transfer 内部生成**：在“输入与方案”载入剖面，设置 rho 或 r/a、起止半径和点数，点击“运行 Transfer_tool”。程序按原 command box 1 同步离子数量、质量与电荷，随后调用 main.py 连续完成 TGYRO 和局部输入生成。无需分别点击 TGYRO 与 profiles_gen。已有 input.tglf / input.tgyro 沿用；缺少时从内置种子复制。点“展开种子输入”可编辑或更换 Transfer_tool 使用的种子。显式导入不同的 TGLF 种子会保存旧种子及其 TGYRO 结果，然后清除当前旧输出，等待用户再次运行。生成结果按本次半径重建，旧输出归档，失败时恢复原输出。
   在“局部互转”选择 TGLF → CGYRO 或 CGYRO → TGLF，TGLF 方向自动识别 localdump。在“文件与绘图”选择半径或局部互转文件，即可查看和编辑相应输入。
4. **计算与收集**：可以仅生成 CGYRO 扫描输入，也可以运行。每个点使用 `p000001` 形式的任务编号；参数、半径、离子方案、任务表及实际结果统一记录在 `RUN_DB/结果名/案例`，服务器目录固定为 `runs/<运行标识>/<任务编号>`。同一结果名、输入、半径与离子下，不同参数扫描并存；相同有序参数轴（含联动参数）按全部参数坐标和 ky 合并，新增坐标追加，仅同坐标点更新。失败或未完整收集时保留旧结果，其他扫描与案例不变。只有已提交或执行过的运行才允许收集。多剖面 TGLF 必须先生成匹配当前输入和参数的局部输入，之后才能运行。
   CGYRO 的“扫描设置”可选一个 **constant 固定参数**，每次填写一个数值，并与“计算参数”共用同一项设置。例如扫描 `N_THETA`，固定 `BETAE_UNIT=0.0001`，原始离子结果保存到 `RUN_DB/结果名/nr=1_rho=0.33_BETAE_UNIT=0.0001/N_THETA`；H/D/T 保留相应离子子分支。不同固定值分开保存，列表和绘图图例显示该值；续算沿用所选结果的固定值。选择“不启用”使用原归档布局，同一参数不能同时作为 constant 和扫描轴或联动参数。
5. **运行配置**：选择模块与 OMFIT 服务器，使用“同步 OMFIT 连接配置”填入服务器、隧道和工作目录，再设置命令。CGYRO 直接显示当前提交器读取的配置。检查仅确认本地设置和输入依赖，不代表已验证目标机器上的求解器或资源。
6. **结果与历史**：在“绘图与对比 → CGYRO 扫描结果浏览”选择结果记录并点击“查看当前数值表”。表格列出任务、全部扫描参数、ky、末段平均 omega/gamma、相对波动，并标记当前筛选范围的最大 gamma；二维参数先选择 ky，三维参数再选择第三轴切片。也可直接在数据树展开 `RUN_DB/结果名/案例/__SCANS__/扫描键/tasks` 查看各组坐标，实际输出保存在同一案例的公开扫描分支；顶部 `__TASKS__` 仅是最近扫描的兼容视图。跨案例或 CGYRO/TGLF 对比继续使用原对比页。

上述流程约束由总控入口及其点击回调执行；直接在 OMFIT 命令行运行旧脚本仍属于高级用法。旧 TGLF 批处理的并行数、时限和通用运行设置自动化仍待后续统一，本次未改动其科学模型和求解算法。

## 多份 input.gacode 的 TGLF 计算

在总控页选择 **TGLF 多 input.gacode**，也可运行 `CGYRO_TGLF_scan → GUIS → TGLF_multi`。原比较页仍保留快捷按钮。

1. **文件与案例**：多选 `input.gacode`，或选目录递归导入。不同文件夹中的同名文件按独立案例保存。填写共用半径（例如 `0.3, 0.5, 0.7`）；单个案例的半径可覆盖共用值。坐标明确选择 `rho` 或 `r/a`。
2. **计算设置**：设定 SAT_RULE、NKY、NMODES、电磁开关及离子选择。案例的“此案例参数”支持 `SAT_RULE=2; NKY=24`，优先于共用设置。“复制为新案例”可对同一份剖面运行不同模型参数，不复制历史结果。
3. **执行环境**：默认本机 Linux。环境初始化中可填写 `source /path/to/gacode/shared/bin/gacode_setup` 等命令；需要能运行已安装的 TGYRO 和 TGLF。远程模式复用嵌套 TGYRO / TGLF 模块的服务器配置，顺序、同步执行；本页不自动提交排队任务，应使用已分配的计算节点。TGYRO / TGLF 命令支持按本地安装修改。
4. **运行与结果**：可以先“生成输入”，查看 `TGLF_CASES` 中的 localdump 和实际 `input.tglf`，再“运行已生成输入”；也可“生成并运行”。更改半径或物理参数后需要重新生成输入。失败项可重试，完成项会跳过；准备阶段失败则重新生成。
5. **比较**：每个案例选择一条运行记录，勾选参与对比，叠加显示各自 ky 网格上的频率和增长率。界面同时显示逐物种粒子/热通量。数值为各案例原始 TGLF 归一化单位；不同剖面的归一化参考量可能不同，物理单位比较需另行转换。

输入转换使用 TGYRO 的 `-t` 测试模式和 `out.tglf.localdump`，指定半径使用 `DIR ... X=...`；`TGYRO_USE_RHO` 与所选坐标对应。单半径时会加入一个范围内的辅助转换点，最终 TGLF 计算只覆盖请求半径。参考 [TGYRO 命令源码](https://github.com/gafusion/gacode/blob/master/tgyro/bin/tgyro) 和 [TGYRO 参数说明](https://gafusion.github.io/doc/tgyro/tgyro_list.html)。

案例保存于 `CGYRO_TGLF_scan['TGLF_CASES']`，包含导入文件副本、SHA-256、实际输入、转换/运行命令与日志、各次尝试及结果。每次生成创建新记录，每次重试使用新目录；不会替换现有扫描的 `FILES` / `scanResults`。保存当前 OMFIT 工程即可保存这些案例。更新模板时选择保留当前案例与结果；发布包不包含此数据分支的内容。

## GitHub 模板管理

默认使用“手动 HTTP 代理”：主机 `47.102.120.146`，端口 `18889`，用户名和密码留空。也可选择“系统代理”读取环境代理，或“不使用代理”。旧版 SSH 模式自动迁移到公共 HTTP 代理，并清除旧代理认证与脚本路径；已保存的手动、系统和直连配置保留。

在“GitHub 版本 → 代理设置”编辑网络配置，点击“测试连接”验证 HTTPS。版本检查、拉取、发布、管理器更新及 gh 安装使用当前代理。手动代理密码仅留在当前窗口，不写入偏好或工程；外部浏览器使用自身网络设置。

部署时可设置 `OMFIT_TEMPLATE_PROXY=direct`、`system` 或 `http://HOST:PORT`。它在每个窗口启动时优先于已保存的网络偏好，窗口打开后仍可手动修改当前连接；未设置时沿用已保存偏好或上述公共代理。该变量不接受账号密码；认证代理可选 `system`，并使用标准代理环境变量。终端显式 `--network` / `--proxy-host` / `--proxy-port` 优先于此变量。

点击“登录 GitHub”会自动检测 gh：已有命令直接使用，缺少时按当前 Linux 架构下载 [GitHub CLI 官方稳定版](https://github.com/cli/cli/releases/latest)，核对大小和 SHA-256，安装到 `${XDG_DATA_HOME:-$HOME/.local/share}/omfit-template-manager/tools/bin/gh`。无需 sudo、pip 或更改 PATH。界面显示进度，可取消；失败时清理临时文件，重新点击登录即可重试。安装后自动打开官方 gh 登录流程，用户完成浏览器授权后，管理器自动读取 GitHub 当前账号并启用发布页；已有登录时点击“连接仓库”也会同步账号。授权流程见 [gh auth login](https://cli.github.com/manual/gh_auth_login)。公开模板的浏览和下载无需安装 gh 或登录。发布页（包括准备本地模板包）在未登录时禁用，作者 ID 使用 GitHub 验证返回的登录名并设为只读；账号变化或凭据失效后清除原发布计划。

终端诊断可运行 `python3 OMFITtemplates/launch.py github-probe`，默认使用公共代理且不读取 GitHub 凭据。可用 `--network system` / `--network direct` 切换网络方式，或 `--network manual --proxy-host HOST --proxy-port PORT` 指定 HTTP 代理。

已有 `gh` 和登录终端按用户 PATH 查找，属于用户信任的本机配置；自动安装的摘要验证仅覆盖下载包，不认证任意 PATH 中的可执行文件，也不防御同用户权限的本地进程篡改。请使用可信 PATH。GitHub 模板拉取必须取得附件 `asset.digest` 中的 SHA-256，正文摘要仅附加核对；缺失时拒绝下载或使用缓存，请发布者重新发布带摘要的附件。


私有库读取和发布分别需要 Contents 读、写权限；公开库可匿名读取，但可能遇到 API 限流。

1. 连接仓库，选择开发者和版本，点击“拉取并使用”。
2. 选择保留当前案例、结果和设置，或切换到模板示例与模板设置。
3. 在 OMFIT 内预览后点击“更新当前工程”，直接更新内存中的模块并刷新界面；外部管理器继续选择当前 ZIP 并生成新工程。
4. 开发者准备模板包，核对文件清单、仓库与账号，再发布不可覆盖的新版本。

模板包含 CGYRO_TGLF_scan 与 OMFITtemplates，不带结果。更新时保留当前案例和设置，预览后应用；赋值或界面刷新失败会回退本次节点修改。

如果总控页因旧版本报错而无法打开，可以从工程树直接打开 `OMFITtemplates → GUIS → main`，或在 OMFIT 命令窗口执行 `OMFIT['OMFITtemplates']['GUIS']['main'].run()`。桌面无法联网时，将 Release 的 `.omfittpl.zip` 传到 Linux，在“更新 / 切换”的模板包位置选择本地文件；内置管理器直接更新当前工程，外部管理器生成新 ZIP。

Git 仓库保存可审查的源码；OMFIT 管理器通过 Release 附件分发模板。界面不会自动把附件内源码提交到 Git，源码改动仍通过正常的 commit / push 流程同步。

## 从源码生成工程 ZIP

```sh
python3 tools/build_project.py
```

输出到 `dist/CGYRO_TGLF_scan_code_only_1.24.80.zip`（版本号来自 `PROJECT_CONTENTS.json`）。构建仅收录 `OMFITsave.txt` 引用的代码、设置与输入模板，校验所有引用，并拒绝混入非空计算数据分支。`OMFITsave.txt` 固定为 ZIP 第一个条目，兼容原生 OMFIT 的入口定位规则。

独立模板界面可执行 `sh OMFITtemplates/start_manager.sh`；OMFIT 内使用时复用 OMFIT 自己的 Python 和 Tk。

## 验证和范围

管理器需要 Python 3.9+ 与 Tk；比较绘图还需要 OMFIT 的 NumPy / Matplotlib 等依赖。详见 [验证记录](VALIDATION.md) 和 [管理器完整说明](OMFITtemplates/help.rst)。

此版本未运行求解器，也未在完整 OMFIT 安装中完成整机验收。随附模块原有的作者、许可与依赖说明保留；本仓库不包含 OMFIT 框架本体。

## 管理器增量更新

右上角“检查管理器更新”会显示需下载的文件、压缩后体积和复用文件数。点击“安装增量更新并重新打开”即可，无需手动解压或 Import module。公开更新无需 GitHub 登录，使用当前代理。

文件清单和每个压缩附件都校验 GitHub 提供的 SHA-256，解压后再校验文件内容。未改变的文件按校验值复用，支持跨版本更新。所有文件在独立版本目录组装，校验完成后才切换；取消、校验失败或本地文件在预览后变化时保留当前版本。

安装时把 API 已验证的原始清单保存在该版本目录，并把其 SHA-256、预期版本和来源身份原子记录到 `${XDG_CONFIG_HOME:-$HOME/.config}/omfit-template-manager/update-anchors`，按更新目录分开保存。锚点必须在 `XDG_DATA_HOME` 和安装目录之外；配置重叠时拒绝安装或激活。激活、导入 OMFIT 管理模块及下次启动重定向均按此锚点核验，不把安装目录里的收据当作权威，也不在开窗时访问 API。

没有锚点的旧安装不能自动获得信任：从可信原目录启动新版管理器（必要时用完整包），重新“检查管理器更新 → 安装增量更新”即可建立锚点；旧目录和工程结果保留。此校验可发现数据目录内的文件、收据和清单被一起替换；不能防御同时拥有配置目录和启动器写权限的同用户进程。部署时应将配置与数据的写入权限分开。

在 OMFIT 内只替换 OMFITtemplates，保留原设置并补全新增项，然后重新打开管理器。其他模块和内存中的计算结果不动，不调用整个工程的保存或加载。请正常保存 OMFIT 工程以持久保留更新；新版界面打开失败会恢复原管理模块。

独立 Linux 版在用户 XDG 数据目录保存完整的新版本与启动指针，原安装目录保留。切换前使用当前 Python 隔离检查完整 GUI；启动失败恢复原指针。原启动脚本会自动打开新版本。需要回到原目录版本时，可执行 `bash start_manager.sh --no-update-redirect`。

旧管理器如无增量入口，先通过完整包升级；工程更新使用“更新 / 切换”，预览后应用到当前工程。

TGLF 参数分类、扫描取值与默认参考说明见 [TGLF 参数与扫描](CGYRO_TGLF_scan/DOCS/TGLF_PARAMETERS.md)。
