"""TGLF input selection and explicit scan plans, without running a solver."""
from builtins import abs, all, any, bool, dict, enumerate, float, int, isinstance, len, list, max, min, next, range, set, sorted, str, tuple
from collections import OrderedDict
from OMFITlib_tglf_presets import PAPER_PRESETS
import copy
import math

# OMFIT removes its library importer when GUI scripts return. Resolve this
# dependency while loading the module so button callbacks keep the function.
from OMFITlib_tglf_multi_data import profile_digest
from OMFITlib_tglf_records import legacy_converted_input, radial_input_paths, radial_thermal_ions
from OMFITlib_tglf_parameters import COMMON, INTEGERS as INPUT_INTEGERS, current_thermal_ions, logical_parameter, numeric_parameters, parameter_values, scalar
from OMFITlib_transfer_presets import JET_FUEL_MODE, JET_FUEL_RULE, SCHEMES, tglf_thermal_ions

PROFILE_PATH = ('TGLF_scan', 'TGYRO', 'PROFILES_GEN', 'OUTPUTS', 'input.gacode')
SEED_PATH = ('TGLF_scan', 'TGYRO', 'INPUTS', 'input.tglf')
RADII = [index / 100.0 for index in range(1, 100)]
MAX_SCAN_POINTS = 10000  # Total private cards, including all selected sources.


def checked_point_count(mode, sources, axes, samples=0, presets=()):
    """Recount actual axes, including plans supplied directly to a task."""
    total = 0
    for source in sources:
        if mode == 'preset':
            count = len(presets)
        elif mode == 'uq':
            count = parameter_value('样本数', samples, 1)
        else:
            count = math.prod(len(axis['values']) for axis in source.get('axes', axes))
        if count < 1:
            raise ValueError('TGLF 扫描没有有效计算点')
        total += count
        if total > MAX_SCAN_POINTS:
            raise ValueError('TGLF 任务总数超过 {} 点，包含所有输入和扫描组合，请缩小范围或分批运行。'.format(MAX_SCAN_POINTS))
    return total

MODES = OrderedDict([('原始参数', 'single'), ('预设扫描', 'preset'), ('一维参数扫描', '1d'),
                     ('二维参数扫描', '2d'), ('三维参数扫描', '3d'), ('不确定度扫描（UQ）', 'uq')])
# Model switches from the bundled OMFIT TGYRO/TGLFinputGUI.
_sat0 = dict(ALPHA_QUENCH=0., SAT_RULE=0, ALPHA_ZF=0., NKY=12, KYGRID_MODEL=1,
             NBASIS_MAX=4, NMODES=4, UNITS='GYRO', XNU_MODEL=2, WDIA_TRAPPED=0., USE_AVE_ION_GRID=False)
_sat1 = dict(_sat0, SAT_RULE=1, ALPHA_ZF=1.)
_sat2 = dict(_sat1, SAT_RULE=2, KYGRID_MODEL=4, NBASIS_MAX=6, UNITS='CGYRO',
             XNU_MODEL=3, WDIA_TRAPPED=1., USE_AVE_ION_GRID=True)
SCENARIO_FIELDS = tuple(_sat0)
SCENARIOS = OrderedDict([
    ('input', ('沿用当前设置', {})),
    ('custom', ('自定义', {})),
    ('quench', ('Quench · SAT0', dict(_sat0, ALPHA_QUENCH=1.))),
    ('sat0', ('常规 · SAT0', _sat0)),
    ('sat1', ('常规 · SAT1', _sat1)),
    ('sat2', ('常规 · SAT2', _sat2)),
    ('jet', ('JET · SAT2', dict(_sat2, NKY=17, NMODES=5))),
    ('st', ('ST', dict(_sat1, KYGRID_MODEL=4))),
    ('iter', ('ITER', dict(_sat1, NKY=20, KYGRID_MODEL=4))),
])
SCENARIOS.update(PAPER_PRESETS)
USER_SCENARIO_PREFIX = 'user:'
DEFAULT_SCAN_PRESETS = ('kim_jet', 'di_siena_iter', 'najlaoui_jet')
INTEGERS = INPUT_INTEGERS | {'并发任务数', 'UQ 参数数', '样本数', '扫描点数'}
POSITIVE = {'NS', 'NKY', 'NMODES', 'NBASIS_MAX', 'NXGRID', 'NWIDTH', 'WIDTH'}


def get(root, path, default=None):
    node = root
    for key in path:
        if not hasattr(node, 'get') or key not in node:
            return default
        node = node[key]
    return node


def clone(value):
    return value.duplicate() if hasattr(value, 'duplicate') else copy.deepcopy(value)


def fully_failed(record):
    """A failed submission with any usable point must remain in the result list."""
    return record.get('status', '') == 'failed' and not any(
        point.get('status', '') == 'complete' for point in record.get('points', {}).values())


def generation_seed(root):
    seed = get(root, SEED_PATH)
    if seed is None:
        seed = get(root, ('Transfer_tool', 'TEMPLATES', 'input.tglf'))
    return seed


def parameter_value(name, value, original):
    value, original = scalar(value), scalar(original)
    if logical_parameter(name, original):
        text = str(value).strip().lower()
        if text in ('t', '.t.', 'true', '.true.'):
            return True
        if text in ('f', '.f.', 'false', '.false.'):
            return False
        try:
            number = float(text.replace('d', 'e'))
        except (TypeError, ValueError, OverflowError):
            number = None
        if number in (0.0, 1.0):
            return number == 1.0
        raise ValueError(name + ' 是逻辑参数，只接受 0/1 或 False/True（F/T）')
    if isinstance(value, bool):
        raise ValueError(name + ' 需要数值')
    try:
        number = float(str(value).strip().replace('D', 'e').replace('d', 'e'))
    except (TypeError, ValueError, OverflowError):
        raise ValueError(name + ' 需要数值')
    if not math.isfinite(number):
        raise ValueError(name + ' 需要有限数值')
    if name in INTEGERS:
        if int(number) != number:
            raise ValueError(name + ' 需要整数')
        number = int(number)
    if (name in POSITIVE or name.startswith(('MASS_', 'TAUS_'))) and number <= 0:
        raise ValueError(name + ' 必须大于 0')
    if name == 'NBASIS_MIN' and number < 0:
        raise ValueError('NBASIS_MIN 必须大于或等于 0')
    return number


def validate_width_search(source):
    """Validate the effective point, after fixed values and scan axes combine.

    tglf_max uses abs(WIDTH_MIN) in log space. Its sign is a SAT2/3
    electromagnetic-search switch, so never normalize it on the user's behalf.
    A disabled search does not use WIDTH_MIN at all.
    """
    searching = parameter_value('FIND_WIDTH', source.get('FIND_WIDTH', True), True)
    if searching and parameter_value('WIDTH_MIN', source.get('WIDTH_MIN', 0.3), 0.3) == 0:
        raise ValueError('FIND_WIDTH=True 时 WIDTH_MIN 不能为 0：宽度搜索使用 log10(abs(WIDTH_MIN))；可使用非零负值。')


def uq_parameter_count(settings):
    count = parameter_value('UQ 参数数', settings['uq_count'], 1)
    if not 1 <= count <= 5:
        raise ValueError('UQ 参数数范围是 1–5')
    return count


def scan_parameter_names(settings):
    """Active axes only; no input/result access or scan-point construction."""
    mode = settings.get('mode', 'single')
    if mode in ('1d', '2d', '3d'):
        return {settings.get('parameter' + str(index), '')
                for index in range(1, int(mode[0]) + 1)} - {''}
    if mode == 'uq':
        try:
            count = uq_parameter_count(settings)
        except ValueError:
            return set()  # Invalid draft count is diagnosed by the scan page/plan.
        return {settings.get('uq', {}).get(str(index), {}).get('name', '')
                for index in range(count)} - {''}
    return set()


def parameter_overrides(settings, source):
    values = parameter_values(source)
    scanned = scan_parameter_names(settings)
    result = {}
    for name, item in settings['parameters'].items():
        # Keep dormant edits for a later single run, but never use them as a
        # hidden baseline for a currently scanned input (including generation).
        if name in scanned or not item.get('enabled', False):
            continue
        if name not in values:
            raise ValueError('当前输入不支持参数 ' + name)
        result[name] = parameter_value(name, item['value'], values[name])
    units = str(settings.get('units_override', '') or '')
    if units:
        if units not in ('GYRO', 'CGYRO'):
            raise ValueError('UNITS 请选择 GYRO 或 CGYRO')
        result['UNITS'] = units
    return result


def scenario_choices(settings):
    choices = OrderedDict((item[0], key) for key, item in SCENARIOS.items())
    choices.update(('我的预设 · ' + name, USER_SCENARIO_PREFIX + name)
                   for name in settings['presets'])
    return choices


def scan_preset_choices(settings):
    choices = OrderedDict((SCENARIOS[key][0], key) for key in DEFAULT_SCAN_PRESETS)
    choices.update((label, key) for label, key in scenario_choices(settings).items()
                   if key not in ('input', 'custom'))
    return choices


def preset_overrides(settings, chosen, source):
    values = (settings['presets'][chosen[len(USER_SCENARIO_PREFIX):]]
              if chosen.startswith(USER_SCENARIO_PREFIX) else SCENARIOS[chosen][1])
    draft = dict(parameters={name: dict(enabled=True, value=value) for name, value in values.items()
                             if name != 'UNITS'}, units_override=values.get('UNITS', ''))
    return parameter_overrides(draft, source)


def apply_scenario(settings, source, factory=dict):
    chosen = settings['scenario']
    if chosen == 'custom':
        return
    checked = preset_overrides(settings, chosen, source)
    # Release switches from the previous preset. An explicit edit made since
    # selecting it belongs to the user until a new preset sets that field.
    release = set(settings['preset_fields'])
    if chosen == 'input':
        release.update(SCENARIO_FIELDS)
    if chosen.startswith(USER_SCENARIO_PREFIX):
        release.update(settings['parameters'])
        release.add('UNITS')
    for name in release.intersection(settings['parameters']):
        settings['parameters'][name]['enabled'] = False
    settings['preset_fields'] = list(checked)
    if 'UNITS' in checked or 'UNITS' in release:
        settings['units_override'] = checked.pop('UNITS', '')
    for name, value in checked.items():
        settings['parameters'].setdefault(name, factory()).update(dict(enabled=True, value=value))


def save_preset(settings, source, name, factory=dict):
    name = str(name).strip()
    if not name:
        raise ValueError('请填写预设名称')
    # Store explicit fixed-value edits only: no profile snapshot, result data,
    # inherited radius-dependent values, or current scan-axis values.
    values = factory()
    values.update(parameter_overrides(settings, source))
    settings['presets'][name] = values
    settings['scenario'] = USER_SCENARIO_PREFIX + name
    # Saving takes a snapshot. A dormant scan-axis override still belongs to
    # the previous preset and must be released on the next selection.
    settings['preset_fields'] = sorted(set(settings['preset_fields']).union(values))


def generation_overrides(root, settings):
    seed = generation_seed(root)
    if seed is None:
        raise ValueError('缺少 TGLF 种子输入')
    if settings.get('mode', 'single') == 'preset':
        # Prepare a common physical input. Each preset is applied at submission.
        return {}
    reference = dict(seed)
    # Existing local inputs supply the type of profile-derived parameters the
    # user may have edited on the full parameter page.
    rows = [row for row in input_rows(root) if row['group'] == 'radial']
    if rows:
        reference.update(get(root, rows[0]['path']))
    return parameter_overrides(settings, reference)


def _transfer_rows(root):
    prefix = ('Transfer_tool', 'OUTPUTS')
    outputs = get(root, prefix, {})
    report = outputs.get('Particle_processing', {})
    options = report.get('options', {})
    label = next((label for label, preset in SCHEMES.values()
                  if all(options.get(k, None) == v for k, v in preset.items())), '')
    sets = [('', label, ('Profiles_gen',), outputs.get('Profiles_gen', {}), report)]
    for scheme, group in outputs.get('CGYRO_schemes', {}).items():
        sets.append((scheme, group.get('label', scheme), ('CGYRO_schemes', scheme, 'tglf_inputs'),
                     group.get('tglf_inputs', {}), group.get('particle_record', {})))
    rows = []
    for scheme, caption, path, cards, report in sets:
        metadata = report.get('local_inputs', {})
        historical = report.get('options', {}).get('particle_mode', '') == JET_FUEL_MODE
        names = [name for name in cards.keys() if str(name).startswith('input.tglf_') and str(name)[11:].isdigit()]
        for name in sorted(names, key=lambda n: int(str(n)[11:])):
            info = metadata.get(name, {})
            if historical and info.get('equivalent', {}).get('rule', '') != JET_FUEL_RULE:
                continue  # Older JET runs stored the unmodified full-species TGLF card.
            nr, rho = int(str(name)[11:]), info.get('rho', None)
            label = 'nr={}'.format(nr) + (' · rho={:g}'.format(float(rho)) if rho is not None else '')
            key = 'transfer:' + (scheme + ':' if scheme else '') + str(nr)
            rows.append(dict(key=key, group='transfer', scheme=scheme, scheme_label=caption,
                             thermal_ions=tglf_thermal_ions(report, info),
                             label=(caption + ' · ' if caption else '') + label, radius_label=label,
                             path=prefix + path + (name,), nr=nr, rho=rho))
    return rows


def input_rows(root):
    rows = []
    path = ('TGLF_scan', 'TGLF', 'FILES', 'input.tglf')
    if get(root, path) is not None:
        rows.append(dict(key='current', group='current', label='当前 / 导入的 TGLF 文件', path=path))
    rows.extend(_transfer_rows(root))
    paths = radial_input_paths(root.get('TGLF_scan', {}))
    coordinate = get(root, ('TGLF_scan', '_local_input_generation', 'coordinate'), '半径')
    for radius in sorted(paths, key=float):
        rows.append(dict(key='radial:' + str(radius), group='radial', label=coordinate + '=' + str(radius),
                         path=('TGLF_scan',) + paths[radius], rho=radius, coordinate=coordinate))
    path = ('Transfer_tool', 'Transfer_file', 'input.tglf')
    if get(root, path) is not None:
        rows.append(dict(key='local', group='local', label='局部互转的 TGLF 文件', path=path))
    return rows


def initialize(root, factory=dict):
    settings = root['SETTINGS']['WORKBENCH'].setdefault('tglf', factory())
    physics = get(root, ('TGLF_scan', 'TGLF', 'SETTINGS', 'PHYSICS'), {})
    defaults = dict(mode='single', parameter1=physics.get('scanParameter', 'RLTS_1'),
                    parameter2=physics.get('scanParameter2D', 'XNUE'), parameter3='BETAE',
                    values1=[], values2=[], values3=[],
                    parallel=physics.get('parallelScan', 3), single_Ti=physics.get('single_Ti', False),
                    uq_count=1, samples=15, sampling='L', parameter_group='all', search='',
                    page='scan', scan_page='input', show_failed_runs=False)
    coordinate = 'rho' if get(root, ('TGLF_scan', 'TGYRO', 'INPUTS', 'input.tgyro', 'TGYRO_USE_RHO'), 1) else 'r/a'
    try:
        native_radius = float(get(root, ('TGLF_scan', 'SETTINGS', 'PHYSICS', 'rho'), 0.5))
        if not math.isfinite(native_radius) or not 0 < native_radius < 1:
            native_radius = 0.5
    except (TypeError, ValueError):
        native_radius = 0.5
    defaults.update(dict(profile_file='', profile_coordinate=coordinate, radius_start=0.2,
                         radius_end=0.8, radius_step=0.05, radius_values=[0.3, 0.5, 0.7],
                         radius=native_radius,
                         scenario='input', units_override=''))
    for index in (1, 2, 3):
        key = 'scanParameter' if index == 1 else 'scanParameter' + str(index) + 'D'
        try:
            has_values = len(settings.get('values' + str(index), [])) > 0
        except TypeError:
            has_values = False
        defaults.update({
            'value_mode' + str(index): 'list' if has_values else 'factor',
            'scan_start' + str(index): physics.get(key + 'Min', 0.5),
            'scan_end' + str(index): physics.get(key + 'Max', 1.5),
            'scan_count' + str(index): physics.get(key + 'Steps', 5),
        })
    defaults['include_ions'] = get(root, ('TGLF_scan', 'TGYRO', 'SETTINGS', 'PHYSICS', 'INCLUDE_IONS'), 'thermal')
    for key, value in defaults.items():
        settings.setdefault(key, value)
    for key in ('selected', 'parameters', 'uq', 'presets'):
        settings.setdefault(key, factory())
    if 'scan_presets' not in settings:
        flags = factory()
        flags.update({key: True for key in DEFAULT_SCAN_PRESETS})
        settings['scan_presets'] = flags
    if 'preset_fields' not in settings:
        # Restore field ownership when opening a project saved by an older release.
        scenario = settings['scenario']
        prior = (settings['presets'].get(scenario[len(USER_SCENARIO_PREFIX):], {})
                 if scenario.startswith(USER_SCENARIO_PREFIX) else SCENARIOS.get(scenario, ('', {}))[1])
        settings['preset_fields'] = list(prior)
    rows = input_rows(root)
    settings.setdefault('source', 'radial')
    # An unavailable saved choice stays visible as a missing input, never switches silently.
    settings.setdefault('transfer_scheme', next((row['scheme'] for row in rows if row['group'] == 'transfer'), ''))
    seen_schemes = set()
    for row in rows:
        default_selected = True
        if row['group'] == 'transfer':
            default_selected = row['scheme'] not in seen_schemes
            seen_schemes.add(row['scheme'])
        settings['selected'].setdefault(row['key'], default_selected)
    if settings.get('radius_choice_version', 0) < 2:
        radial = [row for row in rows if row['group'] == 'radial']
        chosen = [row['rho'] for row in radial if settings['selected'].get(row['key'], False)]
        # Preserve explicit subsets, but replace the old automatic "all" default
        # with one visible radius. Selecting all is now a deliberate choice.
        if settings.get('radius_mode', None) not in ('range', 'list', 'single'):
            settings['radius_mode'] = 'list' if radial and len(chosen) != len(radial) else 'single'
            if settings['radius_mode'] == 'list':
                settings['radius_values'] = chosen
        if radial and settings['radius_mode'] == 'single':
            settings['radius'] = min(radial, key=lambda row: abs(float(row['rho']) - float(settings['radius'])))['rho']
        settings['radius_choice_version'] = 2
    return settings, rows


def source_rows(rows, settings):
    return [row for row in rows if row['group'] == settings['source']
            and (row['group'] != 'transfer' or row['scheme'] == settings.get('transfer_scheme', ''))]


def selected_rows(root, settings, rows=None):
    rows = source_rows(input_rows(root) if rows is None else rows, settings)
    if settings['source'] == 'radial':
        return select_radii(rows, settings)
    return [row for row in rows if settings['selected'].get(row['key'], False)]


def select_radii(rows, settings):
    if not rows or settings['radius_mode'] == 'all':
        return rows
    if settings['radius_mode'] == 'single':
        wanted = [parameter_value('半径', settings['radius'], 0.0)]
    elif settings['radius_mode'] == 'range':
        start, end, step = [parameter_value('半径', settings[key], 0.0)
                            for key in ('radius_start', 'radius_end', 'radius_step')]
        if not 0 < start <= end < 1 or step <= 0:
            raise ValueError('半径范围需满足 0 < 起始 ≤ 结束 < 1，间隔大于 0')
        count = int(math.floor((end - start) / step + 1e-8)) + 1
        if count > len(rows):
            raise ValueError('半径间隔小于已有输入的间隔，请调整范围或间隔')
        wanted = [start + index * step for index in range(count)]
    elif settings['radius_mode'] == 'list':
        wanted = scan_values('半径', settings['radius_values'], 0.0)
    else:
        raise ValueError('请选择半径范围')
    selected = []
    for radius in wanted:
        matches = [row for row in rows if abs(float(row['rho']) - radius) < 1e-8]
        if len(matches) != 1:
            raise ValueError('没有半径 {:g} 的 input.tglf，请使用已生成的半径值'.format(radius))
        if matches[0] in selected:
            raise ValueError('半径列表包含重复值')
        selected.append(matches[0])
    return selected


def radial_input_issues(root, settings):
    if settings.get('profile_changed', False):
        return ['剖面已更换，请重新生成输入文件']
    metadata = get(root, ('TGLF_scan', '_local_input_generation'), {})
    if metadata and (metadata.get('coordinate', None) != settings['profile_coordinate']
                     or metadata.get('include_ions', None) != settings['include_ions']):
        return ['坐标或离子选项已变化，请重新生成半径输入']
    if metadata.get('profile_digest', None):
        profile = get(root, PROFILE_PATH)
        if profile is None or profile_digest(profile) != metadata['profile_digest']:
            return ['input.gacode 已变化，请重新生成半径输入']
    return []


def scan_values(name, values, original):
    if isinstance(values, (str, bytes)):
        raise ValueError(name + ' 扫描值请填列表，例如 [0.5, 1, 1.5]')
    try:
        values = list(values)
    except TypeError:
        raise ValueError(name + ' 扫描值请填列表')
    if not values:
        raise ValueError(name + ' 没有扫描值')
    if len(values) > MAX_SCAN_POINTS:
        raise ValueError('TGLF 取值列表超过 {} 点，请分批运行。'.format(MAX_SCAN_POINTS))
    parsed = [parameter_value(name, value, original) for value in values]
    if len(set(parsed)) != len(parsed):
        raise ValueError(name + ' 扫描值重复')
    return parsed


def axis_values(settings, index, name, original):
    suffix = str(index)
    mode = settings.get('value_mode' + suffix, 'list')
    if mode == 'list':
        return scan_values(name, settings['values' + suffix], original)
    if mode not in ('range', 'factor'):
        raise ValueError('请选择扫描取值方式')
    if mode == 'factor' and logical_parameter(name, original):
        raise ValueError(name + ' 是逻辑参数，不支持原值倍数；请用 0/1 的实际值范围或取值列表')
    start = parameter_value('扫描起点', settings['scan_start' + suffix], 0.0)
    end = parameter_value('扫描终点', settings['scan_end' + suffix], 0.0)
    count = parameter_value('扫描点数', settings['scan_count' + suffix], 1)
    if not 1 <= count <= MAX_SCAN_POINTS:
        raise ValueError('扫描点数需在 1–{} 之间'.format(MAX_SCAN_POINTS))
    if mode == 'factor':
        if float(original) == 0:
            raise ValueError(name + ' 原值为 0，请使用实际值范围或取值列表')
        start, end = start * float(original), end * float(original)
    values = [start] if count == 1 else [start + (end - start) * i / (count - 1) for i in range(count)]
    return scan_values(name, values, original)


def plan(root, settings):
    if settings['source'] == 'current' and legacy_converted_input(root['TGLF_scan']):
        raise ValueError('旧记录的局部互转结果占用了当前输入，请重新导入 TGLF 文件或选择局部互转文件。')
    if settings['source'] == 'radial':
        issues = radial_input_issues(root, settings)
        if issues:
            raise ValueError('；'.join(issues))
    rows = selected_rows(root, settings)
    if not rows:
        raise ValueError('请选择至少一个 TGLF 输入')
    radii = {}
    for row in rows:
        if row['group'] != 'transfer':
            continue
        if row.get('rho', None) is None:
            raise ValueError(row['label'] + ' 缺少半径元数据，无法确定原生结果位置；请重新生成 Transfer_tool 输入。')
        radius = parameter_value('半径', row['rho'], 0.)
        if radius in radii:
            raise ValueError('Transfer_tool 输入半径重复：{} 和 {}。原生扫描按半径保存，请分次选择不同输入方案。'.format(
                radii[radius], row['label']))
        radii[radius] = row['label']
    mode = settings['mode']
    if mode not in MODES.values():
        raise ValueError('请选择计算方式')
    parallel = parameter_value('并发任务数', settings['parallel'], 1)
    if parallel < 1:
        raise ValueError('并发任务数必须大于 0')
    sources, axes, uq = [], [], []
    presets = []
    if mode == 'preset':
        presets = [dict(key=key, label=label) for label, key in scan_preset_choices(settings).items()
                   if settings['scan_presets'].get(key, False)]
        if not presets:
            raise ValueError('请在扫描设置中勾选至少一个 TGLF 预设')
    for row in rows:
        source = get(root, row['path'])
        parameter_value('NS', source.get('NS', 2), 2)
        if mode == 'preset':
            overrides = {}
            for preset in presets:
                try:
                    fixed = preset_overrides(settings, preset['key'], source)
                    validate_width_search(dict(source, **fixed))
                except ValueError as exc:
                    raise ValueError('{} · {}：{}'.format(row['label'], preset['label'], exc)) from exc
                overrides[preset['key']] = fixed
            sources.append(dict(row, parameters={}, axes=[], preset_parameters=overrides))
            continue
        if row['group'] == 'radial' and settings['single_Ti']:
            row['thermal_ions'] = radial_thermal_ions(root['TGLF_scan'], source)
        elif row['group'] == 'current' and settings['single_Ti']:
            row['thermal_ions'] = current_thermal_ions(root['TGLF_scan']['TGLF'], source)
        values = parameter_values(source)
        parameters = parameter_overrides(settings, source)
        values.update(parameters)
        names = [settings['parameter' + str(index)] for index in range(1, int(mode[0]) + 1)] if mode in ('1d', '2d', '3d') else []
        if len(names) != len(set(names)):
            raise ValueError('扫描参数不能重复')
        axes = []
        for index, name in enumerate(names, 1):
            if name not in values or name == 'NS':
                raise ValueError(row['label'] + ' 缺少扫描参数 ' + name + '，或该参数不可扫描')
            axes.append(dict(name=name, values=axis_values(settings, index, name, values[name])))
            # Materialize only a selected, omitted field. The execution script
            # needs its type/baseline; unselected solver defaults stay omitted.
            if name not in source:
                parameters.setdefault(name, values[name])
        if mode == 'uq':
            count = uq_parameter_count(settings)
            uq = []
            for index in range(count):
                item = settings['uq'].get(str(index), {})
                name = str(item.get('name', ''))
                if name not in values or logical_parameter(name, values[name]) or name in INTEGERS:
                    raise ValueError('UQ 请选择连续数值参数：' + name)
                mean = parameter_value(name, item.get('mean', None), float(values[name]))
                std = parameter_value('标准差', item.get('std', None), 0.0)
                if std <= 0:
                    raise ValueError(name + ' 标准差必须大于 0')
                uq.append(dict(name=name, mean=mean, std=std))
                if name not in source:
                    parameters.setdefault(name, values[name])
            if len({item['name'] for item in uq}) != len(uq):
                raise ValueError('UQ 参数不能重复')
        sources.append(dict(row, parameters=parameters, axes=copy.deepcopy(axes)))
    samples = parameter_value('样本数', settings['samples'], 1) if mode == 'uq' else 0
    if mode == 'uq' and samples < 1:
        raise ValueError('样本数必须大于 0')
    if mode == 'uq' and settings['sampling'] not in ('L', 'M'):
        raise ValueError('请选择采样方法')
    total = checked_point_count(mode, sources, axes, samples, presets)
    points = total // len(sources)
    prepared = dict(mode=mode, sources=sources, axes=axes, uq=uq, samples=samples,
                    sampling=settings['sampling'], parallel=parallel, single_Ti=mode != 'preset' and bool(settings['single_Ti']),
                    points_per_input=points, total=total)
    if mode == 'preset':
        prepared['presets'] = presets
    return prepared
