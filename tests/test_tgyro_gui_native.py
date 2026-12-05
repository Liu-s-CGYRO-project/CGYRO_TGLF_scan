"""Exercise the TGYRO paper-preset button with native OMFIT Tk controls."""
from pathlib import Path
import unittest
from unittest.mock import patch

import test_gui_open_native as native
import test_tglf_legacy_ui as legacy
from OMFITlib_tglf_presets import PAPER_PRESETS


SOURCE = native.SOURCE


class NativeTgyroPresetTest(unittest.TestCase):
    def test_apply_and_reopen_preserve_paper_switches(self):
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
        host.tree['SETTINGS']['TGLF_PAPER_PRESET']['chosen'] = 'najlaoui_jet'
        source = (Path(__file__).resolve().parents[1] /
                  'CGYRO_TGLF_scan/TGLF_scan/TGYRO/GUIS/TGLFinputGUI.py').read_text(encoding='utf-8')
        def render(ui):
            ns = dict(root=host.tree, OMFITx=ui, SortedDict=dict, is_int=lambda value: isinstance(value, int))
            ns['defaultVars'] = lambda **kw: [ns.setdefault(key, value) for key, value in kw.items()]
            exec(compile(source, 'TGLFinputGUI.py', 'exec'), ns)
        host.render(render)
        host.invoke(host.button(host.owner.top, '应用文献预设 / 恢复').invoke)
        host.drain(300)
        host.render(render)
        for key, value in PAPER_PRESETS['najlaoui_jet'][1].items():
            self.assertEqual(host.tree['INPUTS']['input.tglf'][key], value, key)
        self.assertEqual(host.tree['INPUTS']['input.tgyro']['TGYRO_TGLF_REVISION'], 0)
        self.assertEqual(host.errors, [])


if __name__ == '__main__':
    unittest.main()
