"""TGYRO plot selection, adapted from the supplied CGYRO_99948 reference."""
from builtins import (FileNotFoundError, ValueError, bool, float, getattr, int, isinstance, len, range, set)
# Iteration selection for TGYRO plots.
import operator
import re
from pathlib import Path

import numpy as np


def native_residuals(output):
    """Read TGYRO's reported global residual by saved iteration number."""
    count = output['rho'].shape[0]
    directory = getattr(output, 'filename', None) or getattr(output, 'dir', None)
    if not directory:
        raise FileNotFoundError('This output has no TGYRO directory containing out.tgyro.residual.')
    path = Path(directory) / 'out.tgyro.residual'
    residual = np.full(count, np.nan)
    seen = set()
    with path.open(encoding='ascii', errors='replace') as stream:
        for line in stream:
            match = re.match(r'^\s*ITERATION\s*\*?\s*:\s*(\d+)\s+(\S+)', line, re.I)
            if not match:
                continue
            step = int(match[1])
            if step >= count:
                continue  # only rows present in the profile/flux history can be plotted
            if step in seen:
                raise ValueError(f'Duplicate iteration {step} in {path}.')
            seen.add(step)
            try:
                value = float(match[2].upper().replace('D', 'E'))
            except ValueError:
                continue  # e.g. a Fortran overflow field of asterisks
            if np.isfinite(value) and value >= 0:
                residual[step] = value
    if not np.isfinite(residual).any():
        raise ValueError(f'No finite global residual for a saved iteration in {path}.')
    return residual


def plot_iteration(output, settings, requested=None, residual=None):
    """An explicit script argument takes precedence over the module's plot setting."""
    count = output['rho'].shape[0]
    if not count:
        raise ValueError('This TGYRO run has no saved iterations.')
    if requested is not None:
        if isinstance(requested, (bool, np.bool_)):
            raise ValueError('Iteration must be an integer, not a logical switch')
        return range(count)[operator.index(requested)]
    if not settings.get('plot_minimum_residual', False):
        return count - 1
    if residual is None:
        residual = native_residuals(output)
    # Choose the latest of equal printed minima. Iteration zero is a valid state.
    return count - 1 - int(np.nanargmin(residual[::-1]))


def residual_history(output, settings):
    """Use the same scale for the selected point and the residual-history curve."""
    try:
        residual = native_residuals(output)
    except (FileNotFoundError, ValueError):
        if settings.get('plot_minimum_residual', False):
            raise
        residual = np.asarray(output['convergence'])
        return residual, plot_iteration(output, settings), 'OMFIT convergence'
    return residual, plot_iteration(output, settings, residual=residual), 'Global residual'


def saved_profile(output, step, final_profile=None):
    """Numbered filenames carry iteration IDs. Collection positions need not match."""
    numbered = f'input.gacode.{step}'
    last = step == output['rho'].shape[0] - 1
    directory = getattr(output, 'filename', None) or getattr(output, 'dir', None)
    for name in ([numbered, 'input.gacode.new'] if last else [numbered]):
        for key in ('profiles_evolution', 'input_gacode_evolution'):
            if key in output:
                for profile in output[key].values():
                    filename = getattr(profile, 'filename', None)
                    if filename and Path(filename).name == name:
                        return profile
        if directory and (Path(directory) / name).is_file():
            from omfit_classes.omfit_gapy import OMFITinputgacode

            return OMFITinputgacode(str(Path(directory) / name))
    return final_profile if last else None


def profile_curve(output, step, profile, native_key, gacode_key, scale=1.0, coordinate='rho'):
    """Return one snapshot in input.gacode units, or its recorded solver-grid values."""
    if profile is None:
        return output[coordinate][step], output[native_key][step] * scale
    if coordinate == 'r/a':
        rmin = np.asarray(profile['rmin'])
        x = rmin / rmin.max()
    elif coordinate == 'rho':
        x = profile['rho']
    else:
        raise ValueError(f'Unsupported TGYRO profile coordinate {coordinate!r}')
    return x, profile[gacode_key]


def ion_flux_keys(output, channel, index):
    """Use exactly one complete pair for each thermal ion, preferring iN_tur."""
    for pair in ((f'{channel}_i{index}_tur', f'{channel}_i{index}_neo'),
                 (f'{channel}_i_tur{index}', f'{channel}_i_neo{index}')):
        if pair[0] in output and pair[1] in output:
            return pair
    raise ValueError(f'Missing {channel} turbulent/neoclassical flux for thermal ion {index}.')


def power_exchange_keys(species):
    """TGYRO writes the opposite-sign electron transfer in the [-] columns."""
    suffix = '[-]' if species == 'e' else ''
    return 'p_exch' + suffix, 'p_expwd' + suffix
