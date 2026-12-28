"""Exercise the original English TGYRO controls and revision dropdown."""
from pathlib import Path
import copy
import sys
from types import ModuleType
import unittest
from unittest.mock import patch

import test_gui_open_native as native
import test_tglf_legacy_ui as legacy
from OMFITlib_tglf_presets import PAPER_PRESETS, TGYRO_REVISIONS, TGYRO_MODEL_FIELDS, tgyro_preset_values


SOURCE = native.SOURCE


class NativeTgyroPresetTest(unittest.TestCase):
    def test_revision_selection_and_reopen_preserve_paper_switches(self):
        source = patch.object(native, "SOURCE", SOURCE)
        source.start()
        self.addCleanup(source.stop)
        case = native.NativeOpenTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        host = case.host
        root = dict(INPUTS={'input.tglf': {'SAT_RULE': 2}, 'input.tgyro': {'TGYRO_TGLF_REVISION': 0}},
                    SETTINGS={'PHYSICS': {'Customized_TGLF_input': True}})
        # Initialize native entry defaults through the isolated control recorder.
        legacy.LegacyBoundaries().run_gui('TGYRO/GUIS/TGLFinputGUI.py', root, SortedDict=dict)
        host.tree.update(root)
        host.api._eval = lambda loc: ([eval(path, host.api.__dict__) for path in loc]
                                       if isinstance(loc, list) else eval(loc, host.api.__dict__))
        host.api.repr_eval = lambda loc, preentry=None, collect=False: repr(
            preentry(host.api._eval(loc)) if preentry else host.api._eval(loc))
        source = (Path(__file__).resolve().parents[1] /
                  'CGYRO_TGLF_scan/TGLF_scan/TGYRO/GUIS/TGLFinputGUI.py').read_text(encoding='utf-8')
        controls = {}
        native_combo = host.api.ComboBox
        native_entry = host.api.Entry

        def combo(location, *args, **kwargs):
            widget = native_combo(location, *args, **kwargs)
            controls[str(location)] = widget
            return widget

        def entry(location, *args, **kwargs):
            widget = native_entry(location, *args, **kwargs)
            controls[str(location)] = widget
            return widget

        host.api.ComboBox = combo
        host.api.Entry = entry
        # Match the native LIB loader, including pylab's shadowed builtins.
        # Keep this module installed throughout callbacks and GUI rebuilds.
        presets = ModuleType('OMFITlib_tglf_presets')
        exec('from pylab import *', presets.__dict__)
        preset_path = (Path(__file__).resolve().parents[1] /
                       'CGYRO_TGLF_scan/LIB/OMFITlib_tglf_presets.py')
        exec(compile(preset_path.read_text(encoding='utf-8'), str(preset_path), 'exec'), presets.__dict__)
        loaded = patch.dict(sys.modules, {'OMFITlib_tglf_presets': presets})
        loaded.start()
        self.addCleanup(loaded.stop)
        def render(ui):
            controls.clear()
            ns = dict(root=host.tree, OMFITx=ui, SortedDict=dict, is_int=lambda value: isinstance(value, int))
            ns['defaultVars'] = lambda **kw: [ns.setdefault(key, value) for key, value in kw.items()]
            exec(compile(source, 'TGLFinputGUI.py', 'exec'), ns)
        host.render(render, adapt=lambda api: api)
        revision_path = "root['SETTINGS']['TGLF_REVISION_CHOICE']"
        self.assertEqual(tuple(controls[revision_path]['values']), tuple(TGYRO_REVISIONS))
        # Load a legacy Siena card with no Kim-only GEOMETRY_FLAG/provenance.
        # 1.24.81 raised KeyError here under the actual OMFIT namespace.
        host.tree['SETTINGS']['PHYSICS']['Customized_TGLF_input'] = False
        host.tree['INPUTS']['input.tglf'] = dict(PAPER_PRESETS['di_siena_iter'][1])
        host.render(render, adapt=lambda api: api)
        self.assertEqual(controls[revision_path].get(), 'Di Siena (ITER)')
        self.assertNotIn('GEOMETRY_FLAG', host.tree['INPUTS']['input.tglf'])
        for label, chosen in TGYRO_REVISIONS.items():
            if chosen not in PAPER_PRESETS:
                continue
            controls[revision_path].set(label)
            host.invoke(lambda: controls[revision_path].event_generate('<<ComboboxSelected>>'))
            host.drain(120)
            host.render(render, adapt=lambda api: api)
            for key, value in PAPER_PRESETS[chosen][1].items():
                self.assertEqual(host.tree['INPUTS']['input.tglf'][key], value, (chosen, key))
            current = host.tree['INPUTS']['input.tglf']
            self.assertEqual({k: current[k] for k in current if k in TGYRO_MODEL_FIELDS},
                             tgyro_preset_values(chosen, current))
            for key in ('ALPHA_ZF', 'UNITS', 'XNU_MODEL', 'WDIA_TRAPPED'):
                widget = controls["root['INPUTS']['input.tglf'][%r]" % key]
                self.assertTrue(widget.winfo_exists(), (chosen, key))
            if chosen == 'kim_jet':
                self.assertEqual(current['ALPHA_ZF'], 1.)
                self.assertEqual(current['XNU_MODEL'], 2)
                self.assertEqual(current['WDIA_TRAPPED'], 0.)
                self.assertEqual(current['UNITS'], 'CGYRO')
            self.assertEqual(controls[revision_path].get(), label)
            self.assertEqual(host.tree['INPUTS']['input.tgyro']['TGYRO_TGLF_REVISION'], 0)
        for name in ('ALPHA_QUENCH', 'SAT_RULE', 'KYGRID_MODEL', 'XNU_MODEL', 'WDIA_TRAPPED'):
            self.assertIn("root['INPUTS']['input.tglf'][%r]" % name, controls)
        # The same open widget must target cards replaced by load_remote or
        # reloadTGYRO. A manual re-render here would conceal the stale callback.
        previous = host.tree['INPUTS']
        previous_values = copy.deepcopy(previous)
        host.tree['INPUTS'] = copy.deepcopy(previous)
        host.tree['INPUTS']['input.tglf'].update(PAPER_PRESETS['di_siena_iter'][1])
        loaded = host.tree['INPUTS']['input.tglf']
        controls[revision_path].set('Najlaoui (JET)')
        host.invoke(lambda: controls[revision_path].event_generate('<<ComboboxSelected>>'))
        host.drain(120)
        self.assertEqual(previous, previous_values)
        self.assertEqual(loaded['FILTER'], -.1)
        self.assertEqual(host.tree['INPUTS']['input.tglf']['FILTER'], -1.5)
        self.assertEqual(host.tree['INPUTS']['input.tglf']['KYGRID_MODEL'], 1)
        # A native numeric revision is still selected with the same control.
        controls[revision_path].set('2 - Quench rule (2009)')
        host.invoke(lambda: controls[revision_path].event_generate('<<ComboboxSelected>>'))
        host.drain(120)
        self.assertEqual(host.tree['INPUTS']['input.tgyro']['TGYRO_TGLF_REVISION'], 2)
        self.assertEqual(host.tree['INPUTS']['input.tglf']['ALPHA_QUENCH'], 1.0)
        for widget in host.descendants(host.owner.top):
            if 'text' in widget.keys():
                self.assertFalse(any('\u3400' <= c <= '\u9fff' for c in str(widget['text'])))
        self.assertEqual(host.errors, [])


if __name__ == '__main__':
    unittest.main()
