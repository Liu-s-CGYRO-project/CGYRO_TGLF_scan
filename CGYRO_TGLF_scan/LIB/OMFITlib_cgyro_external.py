"""External CGYRO diagnostics. Only plain references are saved in RUN_DB.

No OMFIT file owner, reader, memmap, payload copy or derived array is attached
to the project. Data are read from the chosen host-visible directory on demand.
Binary layouts follow cgyro_write_initdata/timedata and pygacode.cgyro.data.
"""
from builtins import (OSError, ValueError, all, any, dict, enumerate, float, int, len,
                      divmod, list, max, min, open, range, set, sorted, str, tuple, zip)
from contextlib import contextmanager
from pathlib import Path
import hashlib
import json
import math
import re
import socket
import uuid
import numpy as np

REGISTRY = '__EXTERNAL_NL__'
FIELDS = ('phi', 'apar', 'bpar')
_DIAGNOSTICS = ('out.cgyro.time',) + tuple(
    prefix + '.cgyro.' + stem for prefix in ('bin', 'out')
    for stem in ('geo', 'ky_flux', 'kxky_phi', 'kxky_apar', 'kxky_bpar'))


def generated_input(path):
    """Parse numeric generated cards, never execute input expressions."""
    card = {}
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        parts = line.split('#', 1)[0].split()
        if not parts:
            continue
        if len(parts) != 2 or not re.fullmatch(r'[A-Z][A-Z0-9_]*', parts[1]):
            raise ValueError('无法解析 input.cgyro.gen：' + line[:100])
        value = float(parts[0].replace('D', 'E').replace('d', 'e'))
        if not math.isfinite(value) or parts[1] in card:
            raise ValueError('生成卡含重复或非有限参数：' + parts[1])
        card[parts[1]] = value
    return card


def stamp(path):
    stat = Path(path).stat()
    return [int(stat.st_size), int(stat.st_mtime_ns)]


class Diagnostics:
    """A short-lived reader; binary time slices are memory mapped read-only."""
    def __init__(self, directory=None, lookup=None):
        self.directory = str(directory or '')
        self.lookup = lookup or (lambda name: str(Path(self.directory) / name))
        self.card = generated_input(self.file('input.cgyro.gen'))
        grid = np.loadtxt(self.file('out.cgyro.grids'), dtype=float).ravel()
        if len(grid) < 11 or not np.all(np.isfinite(grid)):
            raise ValueError('CGYRO 网格文件无效')
        self.nk, self.ns, self.nf, self.nx, self.nth, ne, nxi, box = [int(x) for x in grid[:8]]
        self.ntheta = int(grid[10])
        if (min(self.nk, self.ns, self.nf, self.nx, self.nth, ne, nxi, box, self.ntheta) < 1 or self.nf > 3
                or self.nth % self.ntheta or np.any(grid[:8] != np.floor(grid[:8]))):
            raise ValueError('CGYRO 网格维度无效')
        if any(self.card[key] != value for key, value in
               [('N_SPECIES', self.ns), ('N_FIELD', self.nf), ('N_RADIAL', self.nx), ('N_THETA', self.nth)]):
            raise ValueError('生成卡与输出网格不一致')
        mark = 11 + self.nx + self.nth + ne + nxi + self.nth * (self.nx // box)
        self.ky = grid[mark:mark + self.nk]
        if len(self.ky) != self.nk or (self.nk > 1 and np.any(np.diff(self.ky) <= 0)):
            raise ValueError('ky 网格无效')
        self.theta = grid[11 + self.nx:11 + self.nx + self.nth]
        time = np.loadtxt(self.file('out.cgyro.time'), ndmin=2)
        self.t = time[:, 0]
        if time.shape[1] != 4 or not len(self.t) or not np.all(np.isfinite(self.t)) or np.any(np.diff(self.t) <= 0):
            raise ValueError('时间序列重复、倒退或损坏；请先整理对应续算输出')
        self.dtype = np.dtype('float64' if self.card['HIPREC_FLAG'] else 'float32')
        self.nmoment = 3 + int(self.card.get('EXCH_FLAG', 0))
        if self.nmoment not in (3, 4):
            raise ValueError('不支持的 CGYRO 通量矩维度')
        self.rho = None
        eq = self.optional('out.cgyro.equilibrium')
        if eq is not None:
            values = np.loadtxt(eq).ravel()
            # CGYRO equilibrium: 13 scalars, 8 sine shape and 14 cosine shape
            # entries precede rho. This is the native pygacode getgrid layout.
            if len(values) > 35 and math.isfinite(values[35]) and values[35] != 0:
                self.rho = float(values[35])

    def file(self, name):
        path = self.lookup(name)
        if not Path(path).is_file():
            raise ValueError('缺少结果文件：' + name)
        return path

    def optional(self, name):
        try:
            return self.file(name)
        except (OSError, ValueError):
            return None

    def stream(self, stem, shape):
        binary = self.optional('bin.cgyro.' + stem)
        text = self.optional('out.cgyro.' + stem) if binary is None else None
        if binary is None and text is None:
            raise ValueError('缺少 CGYRO 诊断：' + stem)
        if binary is not None:
            count = Path(binary).stat().st_size // self.dtype.itemsize
            if Path(binary).stat().st_size % self.dtype.itemsize:
                raise ValueError('诊断文件未写完：' + stem)
        else:
            # ASCII exports are supported with a bounded read. Large native
            # diagnostics must remain binary so a plot cannot exhaust RAM.
            if Path(text).stat().st_size > 64 * 1024 ** 2:
                raise ValueError('ASCII 诊断超过 64 MiB，请使用原始二进制诊断：' + stem)
            count = np.fromfile(text, dtype=float, sep=' ').size
        stride = int(np.prod(shape))
        samples, remainder = divmod(count, stride)
        if remainder or samples < 1 or samples > len(self.t):
            raise ValueError('诊断维度/时间记录不一致：' + stem)
        return binary or text, binary is not None, samples

    @contextmanager
    def array(self, stem, shape):
        path, binary, samples = self.stream(stem, shape)
        before = stamp(path)
        values = np.memmap(path, mode='r', dtype=self.dtype) if binary else np.fromfile(path, dtype=float, sep=' ')
        try:
            yield values.reshape(tuple(shape) + (samples,), order='F'), self.t[:samples]
            if stamp(path) != before:
                raise ValueError('绘图期间诊断文件改变，请刷新外部案例后重试')
        finally:
            if binary:
                values._mmap.close()

    def capabilities(self):
        available, errors = {}, {}
        specs = {'flux': ('ky_flux', (self.ns, self.nmoment, self.nf, self.nk))}
        specs.update({field: ('kxky_' + field, (2, self.nx, self.ntheta, self.nk)) for field in FIELDS[:self.nf]})
        for key, (stem, shape) in specs.items():
            try:
                _, _, samples = self.stream(stem, shape)
                if samples < 2:
                    raise ValueError('平均至少需要两个时间样本')
                available[key] = [float(self.t[0]), float(self.t[samples - 1]), samples]
            except (OSError, ValueError) as exc:
                errors[key] = str(exc)
        if any(field in available for field in FIELDS):
            if self.rho is None:
                for field in FIELDS:
                    if field in available:
                        available.pop(field)
                        errors[field] = '缺少有效 rho，无法归一化场功率'
                return available, errors
            try:
                self.surface_weights()
                available['surface'] = True
                if self.card.get('GLOBAL_FLAG', 0) != 0:
                    raise ValueError('QL 重构需要局部卡及有效 rho 归一化')
                if 'flux' in available and 'phi' in available:
                    available['pair'] = True
            except (OSError, ValueError) as exc:
                errors['pair'] = str(exc)
        return available, errors

    def surface_weights(self):
        if self.ntheta != self.nth:
            raise ValueError('QL 重构需要完整 θ 场输出（THETA_PLOT=N_THETA）；当前可绘制保存 θ 处的场功率谱')
        path = self.optional('bin.cgyro.geo')
        geo = (np.fromfile(path, dtype=self.dtype) if path else
               np.loadtxt(self.file('out.cgyro.geo')).ravel())
        if geo.size % self.nth or geo.size < 3 * self.nth:
            raise ValueError('几何权重文件无效')
        geo = geo.reshape((self.nth, -1), order='F')
        if not np.allclose(geo[:, 0], self.theta, rtol=1e-5, atol=1e-6):
            raise ValueError('场与几何 θ 网格不一致')
        w = (geo[:, 1] if self.card['CONSTANT_STREAM_FLAG'] == 0 else np.ones(self.nth)) / geo[:, 2]
        if not np.all(np.isfinite(w)) or np.any(w <= 0):
            raise ValueError('几何权重不是有限正数')
        return w / w.sum()

    def flux(self, channel=1, species=0, field=-1, start=None, end=None, tail=.5):
        if channel not in (0, 1, 2) or not 0 <= species < self.ns or not -1 <= field < self.nf:
            raise ValueError('通量、物种或场选择超出当前案例范围')
        with self.array('ky_flux', (self.ns, self.nmoment, self.nf, self.nk)) as (data, times):
            indices, weights, window = time_weights(times, start, end, tail)
            values = np.zeros((self.nf, self.nk))
            for it, wt in zip(indices, weights):
                values += wt * np.asarray(data[species, channel, :, :, it], dtype=float)
            values = values.sum(axis=0) if field == -1 else values[field]
            if not np.all(np.isfinite(values)):
                raise ValueError('所选通量包含非有限值')
            return values, window

    def power(self, field='phi', start=None, end=None, tail=.5, surface=False):
        if field not in FIELDS[:self.nf]:
            raise ValueError('所选场没有参与本案例计算')
        angular = self.surface_weights() if surface else None
        if self.rho is None:
            raise ValueError('缺少有效的 rho 场归一化')
        with self.array('kxky_' + field, (2, self.nx, self.ntheta, self.nk)) as (data, times):
            indices, weights, window = time_weights(times, start, end, tail)
            power = np.zeros(self.nk)
            # One ky and one saved time at a time: no full 4D array, no sum of
            # amplitudes before squaring, and no phi/Apar/Bpar mixing.
            itheta = 0 if self.ntheta == 1 else int(np.argmin(abs(self.theta[::self.nth // self.ntheta])))
            for it, wt in zip(indices, weights):
                for ik in range(self.nk):
                    tile = np.array(data[:, :, :, ik, it] if surface else data[:, :, itheta, ik, it], dtype=float)
                    squared = np.sum(tile ** 2, axis=0)
                    value = np.sum(squared * angular[None, :]) if surface else squared.sum()
                    power[ik] += wt * value / self.rho ** 2
            if not np.all(np.isfinite(power)):
                raise ValueError('所选场功率包含非有限值')
            return power, window


def time_weights(times, start=None, end=None, tail=.5):
    """Trapezoidal physical-time mean; expose the actual included samples."""
    times = np.asarray(times, dtype=float)
    if len(times) < 2 or not 0 < float(tail) <= 1:
        raise ValueError('平均需要至少两个样本，末段比例应在 (0, 1]')
    hi = float(times[-1] if end in (None, '') else end)
    lo = float(hi - (hi - times[0]) * float(tail) if start in (None, '') else start)
    if not math.isfinite(lo + hi) or lo < times[0] or hi > times[-1] or lo >= hi:
        raise ValueError('平均时间范围超出该诊断已有时间范围')
    indices = np.flatnonzero((times >= lo) & (times <= hi))
    if len(indices) < 2:
        if start not in (None, ''):
            raise ValueError('所选时间范围内不足两个样本')
        indices = np.flatnonzero(times <= hi)[-2:]
    if len(indices) < 2:
        raise ValueError('平均时间范围内不足两个样本')
    t = times[indices]
    w = np.zeros(len(t))
    dt = np.diff(t) / 2
    w[:-1] += dt
    w[1:] += dt
    return indices, w / w.sum(), [float(t[0]), float(t[-1]), len(t)]


def references(module):
    return module.get('RUN_DB', {}).get(REGISTRY, {})


def _diagnostic_stamps(path):
    """Include both binary and text names so newly preferred files are detected."""
    return {name: stamp(path / name) for name in _DIAGNOSTICS if (path / name).is_file()}


def inspect_reference(directory, label=''):
    directory = str(Path(directory).expanduser().resolve())
    data = Diagnostics(directory)
    if data.card['NONLINEAR_FLAG'] != 1:
        raise ValueError('请选择 NONLINEAR_FLAG=1 的非线性结果目录')
    capabilities, problems = data.capabilities()
    if not any(key in capabilities for key in ('flux', 'phi', 'apar', 'bpar')):
        raise ValueError('目录中没有可绘制的诊断：' + '；'.join(problems.values()))
    headers = {name: hashlib.sha256(Path(data.file(name)).read_bytes()).hexdigest()
               for name in ('input.cgyro.gen', 'out.cgyro.grids', 'out.cgyro.equilibrium')}
    files = _diagnostic_stamps(Path(directory))
    return dict(schema=1, path=directory, host=socket.gethostname(), label=label or Path(directory).name,
                headers=headers, files=files, capabilities=capabilities, problems=problems,
                species=[{key: data.card[key + '_' + str(i + 1)] for key in
                          ('Z', 'MASS', 'DENS', 'TEMP', 'DLNNDR', 'DLNTDR')} for i in range(data.ns)],
                nfield=data.nf, time=[float(data.t[0]), float(data.t[-1])])


def register(module, directory, label='', replace=None):
    record = inspect_reference(directory, label)
    saved = references(module)
    if replace is not None:
        if replace not in saved or saved[replace]['headers'] != record['headers']:
            raise ValueError('重新定位的目录与原案例输入/网格不一致，请作为新案例登记')
        key = replace
    else:
        existing = [key for key, item in saved.items() if item['path'] == record['path']]
        if existing:
            if saved[existing[0]]['headers'] != record['headers']:
                raise ValueError('该目录已被另一案例覆盖，请先移除旧引用')
            key = existing[0]
        else:
            key = uuid.uuid4().hex
    # One plain-tree replacement after all validation. Never call store_result.
    updated = dict(saved)
    updated[key] = record
    module.setdefault('RUN_DB', {})[REGISTRY] = updated
    return key


def open_reference(module, key):
    record = references(module).get(key, None)
    if record is None:
        raise ValueError('非线性引用已移除，请重新选择')
    path = Path(record['path'])
    if not path.is_dir():
        raise ValueError('外部目录不可访问，请重新定位：' + str(path))
    for name, digest in record['headers'].items():
        if hashlib.sha256((path / name).read_bytes()).hexdigest() != digest:
            raise ValueError('外部案例输入/网格已改变，请作为新案例登记')
    if _diagnostic_stamps(path) != dict(record['files']):
        raise ValueError('外部诊断已更新，请点击“刷新外部案例”后绘图')
    # A new binary file arriving between this check and a later read must
    # not redirect the reader away from the registered text diagnostic.
    registered = set(record['files']) | set(record['headers'])
    def lookup(name):
        if name not in registered:
            raise ValueError('外部诊断未登记，请刷新外部案例')
        return str(path / name)
    return Diagnostics(str(path), lookup=lookup)


def remove(module, key):
    saved = dict(references(module))
    saved.pop(key, None)
    module.setdefault('RUN_DB', {})[REGISTRY] = saved
