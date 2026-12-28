"""Offline update for the independent TGYRO_GACODE in an existing project.

Build with build_maintenance_commandbox.py --tgyro-only. The native template
transaction updates reviewed GUI/plot/library code and a matching stock
retrieval task only. No project archive,
input, result, settings, other TGYRO module or solver is modified.
"""
from builtins import RuntimeError, ValueError, dict, globals, len, list, print, repr, set, str
import base64
import hashlib
from pathlib import Path
import tempfile
import zipfile

PACKAGE = None  # Filled by build_maintenance_commandbox.py.
PAYLOAD = None  # Filled by build_maintenance_commandbox.py.
RUN_MAINTENANCE = True  # Filled by build_maintenance_commandbox.py.
TARGET_MODULE = 'TGYRO_GACODE'
PLOTS = {'plotTGYROprofiles2', 'plotTGYROfluxes2', 'plotTGYROcomparison_profiles',
         'plotTGYROcomparison_fluxes', 'plotTGYROsummary', 'plotTGYROconvergence2',
         'plotTGYROcomparison_residual', 'plotDeviation', 'plotEXPcomparison_profiles'}


def verified_bytes():
    if PACKAGE is None or PAYLOAD is None:
        raise RuntimeError('Use the generated standalone TGYRO update script')
    data = base64.b85decode(PAYLOAD)
    if len(data) != PACKAGE['bytes'] or hashlib.sha256(data).hexdigest() != PACKAGE['sha256']:
        raise ValueError('TGYRO package integrity check failed; project unchanged')
    return data


def tgyro_code_project(code, destination, archive_api, include_loader=False):
    """Remap only reviewed code rows from the verified, result-free build."""
    rows, files = [], {}
    prefix = ('CGYRO_TGLF_scan', 'TGLF_scan', 'TGYRO')
    with archive_api.Project(code) as source:
        for row in source.rows:
            if row.keys[:len(prefix)] != prefix:
                continue
            tail = row.keys[len(prefix):]
            keep = (not tail or
                    (include_loader and tail in (('SCRIPTS',), ('SCRIPTS', 'load_remote'))) or
                    (tail[0] == 'LIB' and (len(tail) == 1 or tail[-1] != 'OMFITlib_general')) or
                    (tail[0] == 'GUIS' and (len(tail) == 1 or tail[-1] in {'Plotgui', 'TGLFinputGUI'})) or
                    (tail[0] == 'PLOTS' and (len(tail) == 1 or tail[-1] in PLOTS)))
            if not keep:
                continue
            fields = list(row.fields)
            fields[0] = ''.join('[' + repr(key) + ']' for key in (TARGET_MODULE,) + tail)
            if row.ref:
                name = TARGET_MODULE + '/' + '/'.join(tail[:-1]) + '/' + Path(row.ref).name
                fields[2] = './' + name
                files[name] = source.read(row.ref)
            rows.append(archive_api.Row(archive_api.SEPARATOR.join(fields)))
    if not rows or not files:
        raise ValueError('No reviewed TGYRO code in this build')
    with zipfile.ZipFile(destination, 'x', compression=zipfile.ZIP_DEFLATED) as output:
        output.writestr('OMFITsave.txt', archive_api.tree_bytes(rows))
        for name, data in files.items():
            output.writestr(name, data)
    return destination


def install(omfit):
    from omfit_classes.omfit_base import OMFITtree
    from omfit_classes import OMFITx

    if TARGET_MODULE not in omfit:
        raise ValueError('Open the project containing ' + TARGET_MODULE + ' first')
    data = verified_bytes()
    with tempfile.TemporaryDirectory(prefix='omfit-tgyro-update-') as temporary:
        directory = Path(temporary)
        code = directory / 'code.zip'
        code.write_bytes(data)
        with zipfile.ZipFile(code) as archive:
            if archive.testzip() is not None:
                raise ValueError('TGYRO package CRC failed')
        incoming = OMFITtree(str(code), quiet=True, developerMode=False)
        manager = incoming['OMFITtemplates']
        context = dict(root=manager)
        archive_api = manager['LIB']['OMFITlib_template_archive'].importCode(_relLoc=context)
        service = manager['LIB']['OMFITlib_template_service'].importCode(_relLoc=context)
        live = manager['LIB']['OMFITlib_template_live'].importCode(_relLoc=context)
        session_api = manager['LIB']['OMFITlib_template_session'].importCode(_relLoc=context)
        scripts = omfit[TARGET_MODULE].get('SCRIPTS', {})
        existing = scripts.get('load_remote', None)
        include_loader = live.stock_tgyro_loader(existing)
        if existing is not None and not include_loader:
            candidate = incoming['CGYRO_TGLF_scan']['TGLF_scan']['TGYRO']['SCRIPTS']['load_remote']
            if not live.same_content(existing, candidate):
                print('Custom load_remote retained. Review its input checks before collecting results.')
        project = tgyro_code_project(code, directory / 'tgyro.zip', archive_api, include_loader)
        template = service.publish(str(project), str(directory / 'library'), dict(
            id='tgyro-gacode', name='TGYRO plotting and TGLF presets', author='tdxy-liu',
            version=PACKAGE['version'], description='Code update for independent TGYRO_GACODE'),
            [TARGET_MODULE], include_examples=False)
        prepared = live.Prepared(str(template), data_policy='keep', settings_policy='keep')
        session = session_api.OMFITSession(omfit, tree_factory=OMFITtree, gui_api=OMFITx)
        plan = session.preview_live(prepared)
        # Retain every local script not explicitly included in this update.
        plan.operations = [op for op in plan.operations if op['new'] is not session_api.MISSING]
        result = session.apply_live(plan)
    print(TARGET_MODULE + ' updated to ' + PACKAGE['version'] + '. Inputs, results and settings retained.')
    print('Close and reopen its GUI. Save As to a NEW project ZIP to retain the update.')
    return result


if 'OMFIT' in globals():
    _tgyro_update_report = install(globals()['OMFIT'])
elif __name__ == '__main__':
    raise RuntimeError('Run this generated script in the OMFIT Command Box')
