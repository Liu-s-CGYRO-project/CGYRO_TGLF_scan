"""Run an explicit TGLF plan and publish into native per-dimension branches."""
from OMFITlib_gui_api import task_action
from builtins import all, dict, enumerate, float, int, isinstance, len, list, range, str, zip
import copy
import itertools
import math
import uuid
import numpy as np
from datetime import datetime, timezone
from OMFITlib_tglf_workbench import checked_point_count, clone, get, parameter_value, validate_width_search
from OMFITlib_tglf_records import publish_point
from OMFITlib_tglf_parameters import sync_thermal_scan, validate_flux_species

defaultVars(plan=None, project_root=None)
if not plan or not plan.get('sources', None):
    raise ValueError('TGLF scan plan is empty')

# Do this before UQ sampling, Cartesian products, duplicate() or record writes.
checked_point_count(plan['mode'], plan['sources'], plan['axes'], plan.get('samples', 0), plan.get('presets', ()))
uq_combinations = None
if plan['mode'] == 'uq':
    import chaospy as cp
    distribution = cp.J(*(cp.Normal(item['mean'], item['std']) for item in plan['uq']))
    samples = np.asarray(distribution.sample(plan['samples'], plan['sampling'])).reshape(len(plan['uq']), -1)
    uq_combinations = [dict(zip([item['name'] for item in plan['uq']], values)) for values in samples.T]

# Resolve and validate every private input before any job can be submitted.
project = project_root
if project is None:
    raise ValueError('Project root is required')
prepared = []
baselines = {}
for source in plan['sources']:
    original = get(project, source['path'])
    if original is None:
        raise ValueError('Input no longer exists: ' + source['label'])
    # Relative scans use each selected radius's own baseline, as in the native
    # OMFIT scan GUI. Absolute lists/ranges remain identical across inputs.
    axes = source.get('axes', plan['axes'])
    combinations = uq_combinations if plan['mode'] == 'uq' else (
        dict(zip([axis['name'] for axis in axes], values))
        for values in itertools.product(*(axis['values'] for axis in axes)))
    baseline = clone(original)
    baseline.pop('rho', None)
    baseline.update(source['parameters'])
    baseline.setdefault('NS', 2)
    baseline['USE_TRANSPORT_MODEL'] = True
    baselines[tuple(source['path'])] = baseline
    variants = (((preset, {}) for preset in plan['presets']) if plan['mode'] == 'preset'
                else ((None, scan_values) for scan_values in combinations))
    for preset, scan_values in variants:
        candidate = clone(baseline)
        if preset is not None:
            candidate.update(source['preset_parameters'][preset['key']])
        for name, value in scan_values.items():
            candidate[name] = parameter_value(name, value, candidate[name])
        if plan['single_Ti']:
            sync_thermal_scan(candidate, baseline, scan_values, source.get('thermal_ions', []))
        if int(candidate['NS']) < 1 or float(candidate['NS']) != int(candidate['NS']):
            raise ValueError('NS must be a positive integer')
        validate_width_search(candidate)
        prepared.append((source, dict(scan_values), candidate, preset))

run_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S') + '_' + uuid.uuid4().hex[:8]
record = OMFITtree()
record.update(dict(id=run_id, created=datetime.now(timezone.utc).isoformat(), status='running',
                   mode=plan['mode'], plan=copy.deepcopy(plan), points=OMFITtree(),
                   runtime=copy.deepcopy(root['TGLF']['SETTINGS']['REMOTE_SETUP'])))
for index, (source, values, candidate, preset) in enumerate(prepared, 1):
    point = OMFITtree()
    point.update(dict(label=source['label'], source=list(source['path']), parameters=values,
                      status='prepared', input=candidate))
    if preset is not None:
        point.update(dict(preset_key=preset['key'], preset_label=preset['label']))
    record['points']['p{:06d}'.format(index)] = point
root.setdefault('_workbench_runs', OMFITtree())[run_id] = record
project['SETTINGS']['WORKBENCH']['tglf']['result_run'] = run_id
outputs = OMFITtree()
record['outputs'] = outputs
submission_error = None
try:
    task_action(root['TGLF']['SCRIPTS']['runTGLFbatch'],
        inputTGLF=[point['input'] for point in record['points'].values()],
        runIDs=list(record['points'].keys()), results=outputs,
        parallel=plan['parallel'], enforce_constraints=False, continue_on_error=True)
except BaseException as exc:
    submission_error = exc
    record['error'] = str(exc)
finally:
    failures = []
    for key, point in record['points'].items():
        result = outputs.get(key, None)
        if result is None or (hasattr(result, 'get') and result.get('_load_error', None)):
            message = result.get('_load_error', 'No result returned') if result is not None else str(submission_error or 'No result returned')
            point.update(dict(status='failed', error=message))
            if result is not None:
                point['diagnostics'] = result
            failures.append(key)
            continue
        try:
            data = result['gbflux']['data']
            labels = validate_flux_species(data, point['input']['NS'])
            fluxes = []
            for label, species in zip(labels, data):
                values = [float(species[name]) for name in ('Gam/Gam_GB', 'Q/Q_GB', 'Pi/Pi_GB')]
                if not all(math.isfinite(value) for value in values):
                    raise ValueError('Non-finite TGLF flux')
                fluxes.append(dict(species=label, particle=values[0], heat=values[1], momentum=values[2]))
            source = prepared[int(key[1:]) - 1][0]
            publish_point(root, record, key, source, result, OMFITtree,
                          baseline=baselines[tuple(source['path'])])
            point.update(dict(status='complete', fluxes=fluxes))
        except Exception as exc:
            point.update(dict(status='failed', error=str(exc), diagnostics=result))
            failures.append(key)
    final_status = 'complete' if not failures else ('failed' if len(failures) == len(prepared) else 'partial')
    if isinstance(submission_error, KeyboardInterrupt):
        final_status = 'cancelled'
    elif submission_error is not None and not failures:
        final_status = 'failed'
    record.update(dict(status=final_status, failed=failures,
                       finished=datetime.now(timezone.utc).isoformat()))
    record.pop('outputs', None)  # Each outcome is now owned by its corresponding point.
    if submission_error is not None:
        raise submission_error
    if failures:
        raise RuntimeError('TGLF: {} / {} points failed; see TGLF results and records ({})\n{}: {}'.format(
            len(failures), len(prepared), run_id, failures[0], record['points'][failures[0]]['error']))
    print('TGLF: {} points saved to native {} result branches; record {}'.format(len(prepared), plan['mode'], run_id))
