"""Transient QL/NL spectra from explicit RUN_DB coordinates and external paths."""
from builtins import (KeyError, OSError, ValueError, all, any, dict, enumerate, float, int,
                      len, list, min, next, range, set, sorted, str, tuple, zip)
from collections import OrderedDict
from pathlib import Path
import hashlib
import json
import re
import numpy as np
from OMFITlib_cgyro_archive import result_file, RUN_CONTROL_PARAMETERS
from OMFITlib_cgyro_result_index import select_result, selected_result
from OMFITlib_cgyro_scan_view import _cached_configurations
from OMFITlib_cgyro_external import Diagnostics, generated_input, open_reference
from OMFITlib_plot_window import fit_figure_window

SPECIES_KEYS = ('Z', 'MASS', 'DENS', 'TEMP', 'DLNNDR', 'DLNTDR', 'SDLNNDR', 'SDLNTDR')
# These differences are reported with the pair. All other generated parameters
# (including unknown new physics parameters) must agree, not just ion mass.
PAIR_NUMERICS = set(RUN_CONTROL_PARAMETERS) | set(('NONLINEAR_FLAG', 'KY', 'N_TOROIDAL',
    'N_RADIAL', 'N_THETA', 'N_ENERGY', 'N_XI', 'E_MAX', 'BOX_SIZE', 'L_X', 'DELTA_T',
    'DELTA_T_METHOD', 'ERROR_TOL', 'FREQ_TOL', 'HIPREC_FLAG', 'AMP', 'AMP0', 'ZF_TEST_MODE',
    'NUP_RADIAL', 'NUP_THETA', 'NUP_ALPHA', 'UP_RADIAL', 'UP_THETA', 'UP_ALPHA',
    'ALPHA_POLY', 'E_FIX', 'CONSTANT_STREAM_FLAG', 'N_WAVE', 'PRINT_FIELDS_FLAG'))


def _diagnostic_control(key):
    return key.startswith(('FULL_T_', 'TRIAD_', 'MPIIO_'))


def species_signature(card, index):
    return {key: card[key + '_' + str(index + 1)] for key in SPECIES_KEYS if key + '_' + str(index + 1) in card}


def pair_cards(linear, nonlinear):
    """Return an unambiguous species permutation and explicit numerical deltas."""
    if linear['N_SPECIES'] != nonlinear['N_SPECIES']:
        raise ValueError('QL/NL 物种数不一致')
    ns = int(linear['N_SPECIES'])
    mapping = []
    for i in range(ns):
        first = species_signature(linear, i)
        candidates = [j for j in range(ns) if _same_mapping(first, species_signature(nonlinear, j))]
        if len(candidates) != 1 or candidates[0] in mapping:
            raise ValueError('QL/NL 物种 {} 的组成、温度或梯度不同，或物种身份不唯一'.format(i + 1))
        mapping.append(candidates[0])
    differences, numerics = [], []
    for key in sorted(set(linear) | set(nonlinear)):
        if any(re.fullmatch(base + r'_\d+', key) for base in SPECIES_KEYS):
            continue
        left, right = linear.get(key, None), nonlinear.get(key, None)
        if left is not None and right is not None and np.isclose(left, right, rtol=1e-9, atol=1e-12):
            continue
        delta = '{}: {} → {}'.format(key, left, right)
        if key in PAIR_NUMERICS or _diagnostic_control(key):
            numerics.append(delta)
        else:
            differences.append(delta)
    if differences:
        raise ValueError('QL/NL 物理输入不匹配：' + '；'.join(differences[:12]))
    return mapping, numerics


def _same_mapping(first, second):
    return set(first) == set(second) and all(np.isclose(first[k], second[k], rtol=1e-9, atol=1e-12) for k in first)


def spectrum_groups(module, entry):
    """Group every non-ky coordinate, including linked and hidden grid axes."""
    points, choices, problems = _cached_configurations(entry, entry['tasks'])
    groups = OrderedDict()
    varying = [key for key, values in choices.items() if len(values) > 1]
    for point, values in points.items():
        try:
            binding = select_result(module, entry, point)
            binding['point'] = str(point)
            reader = selected_result(module, binding)
            found = False
            for name in ('bin.cgyro.ky_flux', 'out.cgyro.ky_flux'):
                try:
                    found = Path(result_file(reader, name)).is_file()
                except (OSError, ValueError):
                    continue
                if found:
                    break
            if not found:
                continue
            coordinates = dict(values)
            raw = json.dumps(coordinates, sort_keys=True, separators=(',', ':'))
            key = hashlib.sha256(raw.encode('utf-8')).hexdigest()
            label = ', '.join('{}={:.9g}'.format(k, coordinates[k]) for k in varying if k in coordinates) or '当前网格'
            group = groups.setdefault(key, dict(label=label, coordinates=coordinates, bindings=[]))
            group['bindings'].append(binding)
        except (KeyError, OSError, ValueError) as exc:
            problems.append('{}：{}'.format(point, exc))
    return groups, problems


def selected_card(module, bindings):
    if not bindings:
        raise ValueError('请先选择有准线性通量诊断的网格')
    result = selected_result(module, bindings[0])
    return generated_input(result_file(result, 'input.cgyro.gen'))


def linear_spectrum(module, bindings, species, channel, field, tail):
    """Read only selected immutable owners, never latest_output or ancestry."""
    samples, windows, first = [], [], None
    for binding in bindings:
        result = selected_result(module, binding)
        data = Diagnostics(lookup=lambda name, result=result: result_file(result, name))
        if data.card['NONLINEAR_FLAG'] != 0 or data.nk != 1 or data.ky[0] <= 0:
            raise ValueError('准线性权重需要单个正 ky 的线性结果')
        if first is None:
            first = data.card
        mapping, _ = pair_cards(first, data.card)
        values, window = data.flux(channel, mapping[species], field, tail=tail)
        samples.append((float(data.ky[0]), float(values[0])))
        windows.append(dict(point=binding['point'], window=window,
                            result_id=binding.get('result_id', 'legacy')))
    samples.sort()
    if not samples or len({ky for ky, _ in samples}) != len(samples):
        raise ValueError('该网格含重复 ky 或没有可读取的权重，请检查完整计算点索引')
    return dict(ky=np.array([v[0] for v in samples]), weight=np.array([v[1] for v in samples]),
                card=first, windows=windows)


def reconstruct(linear_ky, weights, nonlinear_ky, phi_power):
    """CGYRO local standard flux: 2 |ky rho_s| W <sum_kx |phi|^2> / rho^2.

    cgyro_flux.F90 divides linear raw moments by 2*sign(ky*rho)*phi_norm,
    and multiplies nonlinear moments by ky*rho/rho**2. All field-resolved
    weights share the phi normalization. Values are per saved ky bin; neither
    side is multiplied or divided by a bin width. No extrapolation or ky=0.
    """
    x = np.asarray(linear_ky, dtype=float)
    y = np.asarray(nonlinear_ky, dtype=float)
    if len(x) < 2 or np.any(np.diff(x) <= 0):
        raise ValueError('QL/NL 重构至少需要两个不同的线性 ky')
    mask = (y > 0) & (y >= x[0]) & (y <= x[-1])
    if not np.any(mask):
        raise ValueError('QL/NL 没有重叠的正 ky 范围')
    reconstructed = np.full(y.shape, np.nan)
    reconstructed[mask] = 2 * np.abs(y[mask]) * np.interp(y[mask], x, weights) * np.asarray(phi_power)[mask]
    return reconstructed


def plot_transport(root, notebook):
    view = root['SETTINGS']['WORKBENCH']['cgyro_result_view']
    module = root['CGYRO_scan']
    kind = view['transport_kind']
    channel, species, field = int(view['transport_channel']), int(view['transport_species']), int(view['transport_field'])
    label = ('Particle', 'Heat', 'Momentum')[channel]
    linear = None
    if kind in ('ql', 'pair'):
        linear = linear_spectrum(module, view.get('transport_bindings', []), species, channel, field,
                                 float(view.get('tail_fraction', .02)))
    provenance = []
    if kind == 'ql':
        x, curves, ylabel = linear['ky'], [(linear['weight'], 'QL weight')], label + ' QL weight'
        provenance = ['{}: t={}…{}, owner={}'.format(w['point'], w['window'][0], w['window'][1], w['result_id'])
                      for w in linear['windows']]
    else:
        data = open_reference(module, view['transport_external'])
        start, end = view.get('transport_start', ''), view.get('transport_end', '')
        tail = float(view.get('transport_tail', .5))
        x = data.ky
        if kind == 'power':
            name = view['transport_power_field']
            surface = data.capabilities()[0].get('surface', False)
            power, window = data.power(name, start, end, tail, surface=surface)
            curves, ylabel = [(power, name)], r'Field power / $\rho_*^2$'
            provenance.append('flux-surface average' if surface else 'saved theta closest to zero')
        elif kind == 'flux':
            flux, window = data.flux(channel, species, field, start, end, tail)
            curves, ylabel = [(flux, 'NL')], label + ' flux / GB (per ky bin)'
        elif kind == 'pair':
            mapping, differences = pair_cards(linear['card'], data.card)
            # Use exactly the same available physical-time samples for power
            # and flux, even when one interrupted diagnostic ends earlier.
            caps = data.capabilities()[0]
            if not caps.get('pair', False):
                raise ValueError('该案例没有完整 θ 的 phi 诊断与通量，无法作 QL/NL 重构')
            common_end = min(caps['flux'][1], caps['phi'][1])
            end = common_end if end in (None, '') else end
            flux, window = data.flux(channel, mapping[species], field, start, end, tail)
            power, power_window = data.power('phi', window[0], window[1], tail, surface=True)
            if power_window != window:
                raise ValueError('场与通量的平均时间样本不同')
            ql = reconstruct(linear['ky'], linear['weight'], x, power)
            curves, ylabel = [(flux, 'NL'), (ql, 'QL reconstructed')], label + ' flux / GB (per ky bin)'
            provenance.extend(differences)
            provenance.extend('{}: t={}…{}, owner={}'.format(w['point'], w['window'][0], w['window'][1], w['result_id'])
                              for w in linear['windows'])
        else:
            raise ValueError('未知输运绘图内容')
        provenance.extend([data.directory, 'NL time {}…{} ({} samples)'.format(*window)])
        open_reference(module, view['transport_external'])  # Check the whole snapshot again after reading.
    # Validate/read first; an invalid pair must not leave an empty notebook.
    nb = notebook(0, 'CGYRO transport')
    fig, axes = nb.subplots(1, 2 if kind == 'pair' else 1, figsize=(12 if kind == 'pair' else 8, 5.2), label=label)
    axis = axes[0] if kind == 'pair' else axes
    for values, name in curves:
        axis.plot(x, values, marker='o', label=name)
    axis.set_xlabel(r'$k_y\rho_s$')
    axis.set_ylabel(ylabel)
    axis.grid(True, alpha=.25)
    axis.legend()
    if kind == 'pair':
        ratio = np.full(x.shape, np.nan)
        np.divide(curves[1][0], curves[0][0], out=ratio, where=curves[0][0] != 0)
        axes[1].plot(x, ratio, marker='o')
        axes[1].axhline(1., color='gray', linestyle='--')
        axes[1].set_xlabel(r'$k_y\rho_s$')
        axes[1].set_ylabel('QL / NL (signed)')
        axes[1].grid(True, alpha=.25)
    context = view.get('transport_context_label', '') if kind in ('ql', 'pair') else ''
    title = '{} | species {} | field {}'.format(label, species + 1, 'sum' if field == -1 else field + 1)
    if context:
        title += '\n' + context
    if kind != 'ql':
        title += '\nNL t={:.6g}…{:.6g}'.format(window[0], window[1])
    fig.suptitle(title)
    fig.tight_layout(rect=(0, 0, 1, .87))
    fit_figure_window(fig)
    # Provenance stays on the transient figure, not QLW / OUTPUTS / RUN_DB.
    fig.cgyro_transport_provenance = provenance
    print('\n'.join(provenance))
    return fig
