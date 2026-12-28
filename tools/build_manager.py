"""Build independent Linux and native OMFIT manager packages from registered files."""
import argparse
import hashlib
import gzip
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import zipfile
from omfit_help import validate_module_help, validate_module_settings
from build_project import validate_gui_fonts, validate_library_imports

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'OMFITtemplates'
sys.path.insert(0, str(MODULE / 'LIB'))
from OMFITlib_template_archive import json_bytes, parse_json, parse_tree, tree_bytes
from OMFITlib_template_manager_update import package_names
from OMFITlib_template_service import new_file
from OMFITlib_template_versions import MANAGER_VERSION
from OMFITlib_template_incremental import FORMAT, _verify_tree, manifest_name, validate_manifest

README = '''# OMFIT 模板管理器 {version}

旧管理器先安装不带字库的 1.10.9 下载修复补丁，重开后再安装当前管理器。当前版本只携带代码，完整字体首次使用单独下载并缓存。管理器继续使用 omfit-manager/v2/ 发布入口，由 1.10.9 及更新版本读取。更新请求沿用已有 GitHub 登录，限额提示区分匿名出口与账号。

这是独立的管理器发行包，不附带计算工程、案例或结果。已有模板库和代理偏好沿用用户配置目录。

1.10.41 配套工程 1.24.85。在线更新当前工程时，独立 TGYRO_GACODE 的 load_remote 仅在匹配原版时更新，参与预览、回滚和撤销。定制回收脚本保留并在预览中提示。请先升级并重开管理器，再更新工程。

1.10.40 配套工程 1.24.79，在线“更新当前工程”同时更新已存在的顶层 TGYRO_GACODE 的指定绘图、预设界面和依赖库，纳入预览、GUI 刷新、回滚和撤销。保留其输入、结果、设置和本地运行脚本。先更新并重开管理器，再更新工程，无需另行执行 TGYRO 脚本。

1.10.39 配套工程 1.24.64，更新、撤销及回滚调用读取库自身的缓存清理接口，让已经打开过的延迟结果入口使用对应版本。只处理内存缓存，不解析结果文件；未验证原生版本信息移到“设置与记录 → 开窗诊断”。

1.10.38 配套工程 1.24.58，将 CGYRO 旧结果浏览链接升级为会话内共享的轻量入口；加载工程时不再逐条导入完整读取库，结果仍按所选点读取。更新和撤销会清空相关运行时缓存，保存后重开继续生效。

1.10.37 增加“设置与记录 → 开窗诊断”，显示原生刷新拦截计数和版本信息；更新目录校验失败的回退原因在窗口内可见。原生版本提示每个 Tk 会话只显示一次，不阻断操作，不读取工程或联网。已有源码快照缺可靠 Git 版本绑定，不据此承诺整个 OMFIT 发行版兼容。配套工程 1.24.56。

1.10.36 修复 OMFIT 内打开管理器时额外刷新整棵工程树造成的阻塞；保留数据变更通知。重开复用已生效字体，空列表提示等待真实宽度后换行，关闭或开窗失败时清理入口回调。配套工程 1.24.54。

1.10.35 强制模板 asset.digest 校验，自更新将清单锚点保存在独立的 XDG_CONFIG_HOME 并在激活/重启时验证，不在开窗联网。无锚点旧更新目录须从可信原目录启动新版后重新下载（必要时先用完整包）；原工程与旧安装保留。支持 OMFIT_TEMPLATE_PROXY=direct、system 或 http://HOST:PORT。配套工程 1.24.49。

1.10.34 使用独立的 Tk 回调辅助库，解绑时只移除确认归属的事件脚本，保留同一事件的其他回调和无法识别的 Tcl 包装；兼容重复清理和已销毁控件。配套工程 1.24.47。

1.10.33 将标签换行、表格宽度和提示排版合并到各自的短定时器，避免在 Tk 开窗的同步排版中反复改变控件尺寸。关闭控件取消其定时器；兼容 Python 3.9，解绑只移除自己注册的回调。配套工程 1.24.45。

1.10.32 在保留数据的更新事务中，将已识别的旧 CGYRO 结果浏览链接替换为现有延迟读取入口。更新后保存工程，使新链接在重开时生效；仅处理索引元数据，保留结果 ID、文件及摘要，支持回滚。配套工程 1.24.39。

1.10.31 缩小字体窗口的刷新和校验边界，保留数据更新只校验实际采用的文件，Windows 更新保持精确 ZIP 文件名。配套工程 1.24.34。

1.10.30 保留 TGLF 原生一维、二维、三维及谱结果分支，不再迁入 RUN_DB；旧 RUN_DB 保留兼容读取。配套工程 1.24.33。

1.10.29 启动先显示窗口，不等待字体下载；自动模板列表和版本检查在后台进行，完整源码校验留给明确更新操作。
1.10.28 支持文件级结果清单与固定浏览入口的校验和迁移，配套工程 1.24.18。保留数据更新不展开结果数组，继续验证文件所有权和原输入身份。

1.10.26 为后台任务增加独立取消和代次校验，修复迟到结果、登录消息阻塞、回调异常后不再轮询，以及 Abort 后忙碌状态不释放。已完成的发布或安装会报告真实结果，取消后不再自动启动后续操作。配套工程为 1.24.11。

1.10.25 支持工程 1.24.10 的可展开结果引用。迁移仅验证固定的 data 表达式，不执行表达式或复制结果；更新工程前需同步此管理器。

1.10.24 减少重复窗口字体遍历和临时字体创建，保留新控件、字号、主题和热更新处理。

1.10.23 修复版本说明的换行显示；保留工程的半径 / 离子分组归档，配套工程为 1.24.0。更新代码后，可用工程整理脚本合并现有目录。

1.10.22 保留 RUN_DB v4 的完整布局，正确加载原生延迟元数据，防止旧扫描被误分类。配套工程 1.23.0 将 CGYRO 结果统一放在 RUN_DB，按完整参数坐标与 ky 追加和更新。安装包不含计算结果或字体载荷。

1.10.21 让旧归档迁移器识别并核对 __RESULT_REF__，避免把正常索引误放入 LEGACY_UNCLASSIFIED；迁移只保留引用，原始文件仍归结果池所有。先更新管理器，再更新工程 1.22.38。沿用字体回调修复和完整字体资源，安装包仍小于 1 MB。完成静态、安装包与隔离元数据检查，未启动真实 OMFIT GUI。

1.10.19 修复旧扫描归档保留名包含斜杠而使更新失败：转义名称、避免重名覆盖、报告原路径与保留位置；预览和应用前检查新树键，文件路径元数据保持普通映射。先升级管理器再重新预览工程更新。仅完成静态与安装包校验，未执行真实迁移。

1.10.18 支持在 OMFIT Command box 四行安装并打开管理器，再预览、更新当前工程。独立旧模块自动迁入总模块，旧 CGYRO/TGLF 扫描按半径、离子和参数组重新归类；重复历史与身份不明的原节点保留，清单和 MIGRATION_LOG 记录来源。仅完成静态校验，未执行实际旧工程迁移。

1.10.17 修复发布模板页复选框仍使用原生蓝色方框的问题，与计算工程共用白底空框、黑色勾和灰色禁用图标。该选项继续使用原有布尔变量和发布逻辑；按解释器、主题和字号缓存图标，保留原有字体、布局及有效选择。

1.10.16 将输入框、可编辑下拉框和只读下拉框统一为相同的文字区域高度、边框与垂直留白，取消重复上下 padding；原生校验样式变化后重新应用几何规则，校验颜色保留。版本说明和更新预览等多行提示继续按独立文字行排版。默认界面字号为 11 pt，设置与记录页的“字体管理”可调整 9–18 pt 并保存，同时显示 Tk 实际生效字体。完整 Noto Sans CJK SC 字体继续使用独立资源包和共享缓存，代码更新不重复携带字库；离线 ZIP 导入、原始字体和完整 SIL OFL 1.1 许可保留。

## Linux 桌面

解压到一个新目录，进入目录后运行 `bash start_manager.sh`。
需要 Python 3.9+ 和 Tk；指定解释器时使用：

```bash
OMFIT_TEMPLATE_PYTHON=/path/to/python bash start_manager.sh
```

需要安装应用菜单入口时，运行 `bash install_desktop.sh`；无需 sudo。

## OMFIT 内使用

选择 OMFIT 的 `Import module...`，导入同版本的 `.omfit.zip`，模块位置选择 `OMFITtemplates`。
已有同名模块时确认替换管理模块，保存工程，关闭旧管理器窗口并重新打开。
也可从解压目录加载 `OMFITtemplates/OMFITsave.txt`。这个模块包只包含管理器。

## 下载进度

连接与校验阶段显示活动进度，下载阶段按实际字节显示百分比及已下载 / 总大小。
小模板也按网络块更新；完成后填满，取消或失败时停止动画。
模板校验成功后明确显示“模板校验完成”及版本，并提示可点击“预览变更”；
完成文字保留到下一步操作，本地和缓存模板同样适用。

## 模板更新

在 OMFIT 内打开：预览后点击“更新当前工程”，直接修改当前内存中的模块并刷新现有界面。
案例、结果和用户设置按所选策略保留，不需要保存中间 ZIP 或重新加载工程；照常保存即可。
支持“撤销本次更新”。外部独立管理器保持生成新工程 ZIP 的流程。

## 自动连接与更新检查

启动后自动连接上次 GitHub 仓库，并独立后台检查管理器更新。
当前版本及检查结果显示在标题下方；安装仍由用户选择。保留手动重试入口。
选择本地或共享模板库后记住选择，离线时仍可使用已下载的模板。

## 排序和独立更新

版本列表默认按实际发布时间从新到旧排列，搜索框右侧可切换版本号排序。
版本页可通过“作者”下拉框筛选，再组合关键词搜索与版本排序。
空列表提示分行显示，随包中文字体和说明行距适配 Linux 桌面。
数字版本按数值比较（1.10.0 在 1.9.0 前），旧日期版本保留在历史序列中。
右上角“检查管理器更新”显示当前和最新稳定版本，使用当前代理配置。
更新源固定为 Liu-s-CGYRO-project/CGYRO_TGLF_scan 的独立管理器 Release。
优先显示文件级增量更新：比较本地 SHA-256，只下载变更文件，在界面内安装并重新打开。
OMFIT 内只替换管理器模块；正常保存工程以保留更新。Linux 原启动入口会自动进入新版。
1.10.1 修复增量安装的版本不匹配提示，旧版可直接在界面内安装修复。
1.10.2 修复“预览变更”的输入文件解析越界；安装后拉取工程 1.11.2。
1.10.3 捕获 GitHub 响应读取中途的连接重置，只读请求最多尝试三次并支持取消。
离线更新使用 OMFIT 模块安装包；发布与上传不会自动重复。
1.10.4 的模板选择列表排除独立管理器包，涵盖 GitHub、本地和共享库及下载缓存。
管理器通过“检查管理器更新”升级，完整工程模板仍可正常选择。
1.10.7 的工程预览比较实际代码和设置内容，相同内容不再列为更新；没有变更时显示“无需更新”。
代码比较忽略临时路径和对象编号，不强制解析输入文件，案例与结果继续按所选策略保留。
取消或校验失败保留当前版本；完整安装包下载继续作为兼容入口。
1.6.0 及更早版本需先完整安装一次 1.7.0，之后可使用增量流程。
原安装目录保留，运行 bash start_manager.sh --no-update-redirect 可返回原目录版本。
计算工程继续通过“更新 / 切换”页预览和生成新工程。

默认公共 GitHub 代理使用“手动 HTTP 代理”，主机 47.102.120.146，端口 18889，用户名和密码留空。
已移除 SSH 隧道与脚本入口，旧 SSH 配置自动迁移到公共代理。
点击“登录 GitHub”时自动检测 gh，缺少时下载官方 Linux 包，校验后安装到用户目录并打开登录。
无需 sudo 或配置 PATH，进度在窗口底部显示，可取消。
路径标签、下拉框、按钮与表格按字体尺寸布局，较窄窗口自动换行。
窗口标题为 OMFIT Template Manager，版本及检查结果显示在标题下方。
未登录时整个发布页置灰；授权完成后自动读取 GitHub 登录名，作者 ID 只读。
账号切换或登录失效后清除旧发布准备信息。
公开版本检查与下载不需要 GitHub 登录；私有仓库和发布仍使用各自的 GitHub 账号。
'''


def build(directory):
    directory = Path(directory).expanduser().resolve()
    validate_gui_fonts()
    validate_library_imports(parse_tree((MODULE / 'OMFITsave.txt').read_bytes()), MODULE)
    validate_module_help((MODULE / 'help.rst').read_bytes(), 'OMFITtemplates/help.rst')
    validate_module_settings((MODULE / 'SettingsNamelist.txt').read_bytes(), 'OMFITtemplates/SettingsNamelist.txt')
    selected = {'OMFITsave.txt', 'SettingsNamelist.txt', 'help.rst'}
    for row in parse_tree((MODULE / 'OMFITsave.txt').read_bytes()):
        if row.ref:
            path = (MODULE / row.ref).resolve()
            if MODULE.resolve() not in path.parents or not path.is_file() or path.is_symlink():
                raise ValueError('Invalid manager reference: ' + row.ref)
            selected.add(path.relative_to(MODULE).as_posix())
    payload = {'OMFITtemplates/' + name: (MODULE / name).read_bytes().replace(b'\r\n', b'\n')
               for name in sorted(selected)}
    # Existing v1 installers require MODULE.version at this exact path. Keep
    # their descriptor, but point native OMFIT at clean settings so it never
    # sees the legacy version field and never rewrites help.rst.
    native_settings = 'OMFITtemplates/SettingsOMFIT.txt'
    legacy_settings = 'OMFITtemplates/SettingsNamelist.txt'
    payload[native_settings] = payload[legacy_settings]
    descriptor = parse_json(payload[legacy_settings])
    descriptor['MODULE']['version'] = MANAGER_VERSION
    payload[legacy_settings] = json_bytes(descriptor)
    rows = parse_tree(payload['OMFITtemplates/OMFITsave.txt'])
    settings_rows = [row for row in rows if row.keys == ('SETTINGS',) and row.kind == 'OMFITsettings']
    if len(settings_rows) != 1 or settings_rows[0].ref != 'SettingsNamelist.txt':
        raise ValueError('Manager settings registration changed; review updater compatibility')
    settings_rows[0].fields[2] = './SettingsOMFIT.txt'
    payload['OMFITtemplates/OMFITsave.txt'] = tree_bytes(rows)
    payload['README.md'] = README.format(version=MANAGER_VERSION).encode('utf-8')
    payload['start_manager.sh'] = (b'#!/bin/sh\nset -eu\n'
        b'task_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)\n'
        b'exec sh "$task_dir/OMFITtemplates/start_manager.sh" "$@"\n')
    payload['install_desktop.sh'] = (b'#!/bin/sh\nset -eu\n'
        b'task_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)\n'
        b'exec "${OMFIT_TEMPLATE_PYTHON:-python3}" "$task_dir/OMFITtemplates/install_desktop.py" "$@"\n')
    checksums = {name: hashlib.sha256(data).hexdigest() for name, data in payload.items()}
    payload['SHA256SUMS.json'] = (json.dumps(checksums, indent=2) + '\n').encode()
    names = package_names(MANAGER_VERSION)
    linux = directory / names['linux']
    prefix = linux.name[:-7]
    with new_file(linux) as temporary:
        with tarfile.open(temporary, 'w:gz') as archive:
            for name, data in sorted(payload.items()):
                info = tarfile.TarInfo(prefix + '/' + name)
                info.size = len(data)
                info.mode = 0o755 if name.endswith('.sh') else 0o644
                archive.addfile(info, io.BytesIO(data))
    module = directory / names['omfit']
    first = 'OMFITtemplates/OMFITsave.txt'
    with new_file(module) as temporary:
        with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name in [first] + sorted(name for name in payload if name.startswith('OMFITtemplates/') and name != first):
                info = zipfile.ZipInfo(name)
                info.create_system = 3
                info.external_attr = (0o100755 if name.endswith('.sh') else 0o100644) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, payload[name])
        with zipfile.ZipFile(temporary) as archive:
            assert archive.namelist()[0] == first
            assert archive.testzip() is None
            for name in archive.namelist():
                assert archive.read(name) == payload[name]
    incremental = directory / 'incremental'
    incremental.mkdir(parents=True, exist_ok=True)
    manifest = dict(format=FORMAT, version=MANAGER_VERSION, files={})
    for name, data in sorted(payload.items()):
        digest = hashlib.sha256(data).hexdigest()
        asset = 'omfit-file-' + digest + '.gz'
        manifest['files'][name] = dict(size=len(data), sha256=digest, asset=asset,
                                      mode=0o755 if name.endswith('.sh') else 0o644)
        destination = incremental / asset
        if not destination.exists():
            with new_file(destination) as temporary:
                temporary.write_bytes(gzip.compress(data, mtime=0))
    validate_manifest(manifest, MANAGER_VERSION)
    # Validate the actual artifact metadata/registered tree, not just the
    # manifest syntax. These are static file checks; no GUI or code execution.
    with tempfile.TemporaryDirectory(prefix='.verify-manager-', dir=directory) as temporary:
        stage = Path(temporary)
        for name, data in payload.items():
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        _verify_tree(stage, manifest)
    legacy_identity = parse_json(payload[legacy_settings])['MODULE']
    if legacy_identity.get('ID') != 'OMFITtemplates' or legacy_identity.get('version') != MANAGER_VERSION:
        raise ValueError('Old manager installers would reject the package descriptor')
    validate_module_settings(payload[native_settings], native_settings)
    registered = parse_tree(payload['OMFITtemplates/OMFITsave.txt'])
    if any(row.ref == 'SettingsNamelist.txt' for row in registered):
        raise ValueError('Legacy update descriptor must not be loaded by OMFIT')
    with new_file(incremental / manifest_name(MANAGER_VERSION)) as temporary:
        temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return dict(version=MANAGER_VERSION, files=sum(name.startswith('OMFITtemplates/') for name in payload),
        incremental=str(incremental), legacy_installer_descriptor_checked=True, native_settings_checked=True, packages=[
        dict(path=str(path), bytes=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        for path in (linux, module)])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'dist')
    args = parser.parse_args()
    print(json.dumps(build(args.output_dir), ensure_ascii=False, indent=2))
