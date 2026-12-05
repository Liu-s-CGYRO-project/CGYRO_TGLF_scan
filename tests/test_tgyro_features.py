"""Native residual identity, selected plotted arrays and TGYRO paper switches."""
import copy
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import matplotlib.pyplot as plt
from OMFITlib_tgyro_plot_selection import (native_residuals, plot_iteration, residual_history,
                                          saved_profile, profile_curve)
from OMFITlib_tglf_presets import PAPER_PRESETS, apply_tgyro_preset
from OMFITlib_tglf_workbench import SCENARIOS
import test_tglf_legacy_ui as legacy

BASE = Path(__file__).resolve().parents[1] / 'CGYRO_TGLF_scan/TGLF_scan/TGYRO'


class Output(dict):
    pass


class TgyroFeatures(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(plt.close, 'all')
        self.output = self.make_output('a', [3, 0.1, 0.1, 1])

    def make_output(self, name, residuals):
        directory = Path(self.temp.name) / name
        directory.mkdir()
        (directory / 'out.tgyro.residual').write_text('\n'.join(
            ' ITERATION : {} {}'.format(i, value) for i, value in enumerate(residuals)), encoding='ascii')
        output = Output(rho=np.tile([0.2, 0.5, 0.8], (len(residuals), 1)),
                        convergence=np.arange(len(residuals)))
        output.filename = str(directory)
        for key in ('te', 'ti1', 'ne', 'w0', 'a/Lte', 'a/Lti1', 'a/Lne', 'a*gamma_e/cs'):
            output[key] = np.arange(len(residuals) * 3).reshape(-1, 3) + 1.
        return output

    def test_native_minimum_latest_tie_not_omfit_sum(self):
        self.assertEqual(plot_iteration(self.output, {'plot_minimum_residual': True}), 2)
        self.assertEqual(plot_iteration(self.output, {}), 3)
        self.assertEqual(plot_iteration(self.output, {'plot_minimum_residual': True}, 1), 1)
        self.assertEqual(plot_iteration(self.output, {}, -1), 3)
        with self.assertRaises(ValueError):
            plot_iteration(self.output, {}, True)

    def test_invalid_missing_duplicate_and_out_of_range(self):
        path = Path(self.output.filename) / 'out.tgyro.residual'
        path.write_text('ITERATION * : 0 NaN\nITERATION : 1 ********\nITERATION : 2 2D-3\nITERATION : 9 0')
        self.assertEqual(plot_iteration(self.output, {'plot_minimum_residual': True}), 2)
        path.write_text('ITERATION : 0 0\nITERATION : 0 1')
        with self.assertRaises(ValueError):
            native_residuals(self.output)
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            plot_iteration(self.output, {'plot_minimum_residual': True})
        self.assertEqual(residual_history(self.output, {})[2], 'OMFIT convergence')

    def test_zero_iteration_is_valid(self):
        output = self.make_output('zero', [0])
        self.assertEqual(plot_iteration(output, {'plot_minimum_residual': True}), 0)

    def test_profile_filenames_not_collection_positions(self):
        two = SimpleNamespace(filename='/case/input.gacode.2')
        final = SimpleNamespace(filename='/case/input.gacode.new')
        self.output['profiles_evolution'] = {0: final, 1: two}
        self.assertIs(saved_profile(self.output, 2, final), two)
        self.assertIsNone(saved_profile(self.output, 1, final))
        x, y = profile_curve(self.output, 1, None, 'te', 'Te')
        np.testing.assert_array_equal(y, self.output['te'][1])

    def test_compare_each_run_uses_same_iteration_for_profiles_and_gradients(self):
        other = self.make_output('b', [9, 0.01, 8, 7])
        profile = dict(rho=np.array([.2, .5, .8]), rmin=np.array([.2, .5, .8]),
                       Te=np.ones(3), Ti_1=np.ones(3), ne=np.ones(3), omega0=np.ones(3), q=np.ones(3))
        root = dict(SETTINGS={'plot_minimum_residual': True}, RUN_DB={
            name: dict(PROFILES_GEN={'input.gacode': profile}, OUTPUTS={'output': output})
            for name, output in [('a', self.output), ('b', other)]})
        ns = dict(root=root, scratch={'plot_runids': ['a', 'b']}, np=np, plt=plt,
                  scipy=SimpleNamespace(constants=SimpleNamespace(e=1, m_p=1)),
                  deriv=lambda x, y: np.gradient(y, x))
        ns['defaultVars'] = lambda **kw: ns.update(kw)
        source = (BASE / 'PLOTS/plotTGYROcomparison_profiles.py').read_text(encoding='utf-8')
        exec(compile(source, 'compare', 'exec'), ns)
        for axis_index, key in [(0, 'te'), (4, 'a/Lte')]:
            lines = plt.gcf().axes[axis_index].lines
            for name, output, step in [('a', self.output, 2), ('b', other, 1)]:
                line = next(line for line in lines if line.get_label().startswith(name + ' (it'))
                np.testing.assert_array_equal(line.get_ydata(), output[key][step])
        self.assertNotIn('eflux_i_neo', self.output)

    def test_presets_match_workbench_and_keep_species(self):
        original = dict(NS=6, ZS_1=-1, AS_2=.8, FILTER=.5, ALPHA_ZF=9., KYGRID_MODEL=7)
        for name, (label, values) in PAPER_PRESETS.items():
            settings, card, tgyro = {}, original.copy(), {'TGYRO_TGLF_REVISION': 3}
            apply_tgyro_preset(settings, card, tgyro, name)
            self.assertEqual(SCENARIOS[name], (label, values))
            self.assertTrue(all(card[k] == v for k, v in values.items()))
            self.assertEqual((card['NS'], card['AS_2']), (6, .8))
            self.assertEqual(tgyro['TGYRO_TGLF_REVISION'], 0)
            apply_tgyro_preset(settings, card, tgyro, 'input')
            self.assertEqual(card, original)
            self.assertEqual(tgyro['TGYRO_TGLF_REVISION'], 3)

    def test_switch_releases_old_fields_preserves_edits(self):
        settings, card, tgyro = {}, {'WIDTH': 2, 'FILTER': 1}, {}
        apply_tgyro_preset(settings, card, tgyro, 'najlaoui_jet')
        card['WIDTH'] = 4
        apply_tgyro_preset(settings, card, tgyro, 'kim_jet')
        self.assertEqual(card['WIDTH'], 4)
        self.assertNotIn('ALPHA_ZF', card)
        self.assertEqual(card['FILTER'], 2)

    def test_submission_stages_the_preset_card_for_all_radii(self):
        import os
        import sys
        class Card(dict):
            def sort(self, **kwargs):
                pass
        card = Card(NS=6, AS_2=.8)
        tgyro = Card(TGYRO_PED_MODEL=0)
        settings = dict(PHYSICS=dict(Turb_Model='TGLF', radial_distribution='user', n_rad=3),
                        REMOTE_SETUP=dict(workDir='/tmp/test-only'))
        apply_tgyro_preset(settings, card, tgyro, 'najlaoui_jet')
        ns = dict(root=dict(INPUTS={'input.tgyro': tgyro, 'input.tglf': card}, SETTINGS=settings),
                  input_gacode={'IONS': {1: ['D'], 2: ['Be']}}, SortedDict=dict, os=os)
        ns['defaultVars'] = lambda **kw: ns.update(kw)
        # Execute the real staging path up to (and excluding) restart/submission.
        source = (BASE / 'SCRIPTS/runTGYRObase.py').read_text(encoding='utf-8').split('# if restarting upload')[0]
        with patch.dict(sys.modules, {'OMFITlib_general': SimpleNamespace(setup_radii=lambda value: None)}):
            exec(compile(source, 'TGYRO input staging', 'exec'), ns)
        staged = next(obj for obj, name in ns['inputs'] if name == os.path.join('TGLF1', 'input.tglf'))
        self.assertIs(staged, card)
        self.assertEqual(staged['KYGRID_MODEL'], 1)
        self.assertEqual(staged['FILTER'], -1.5)
        self.assertEqual(staged['NS'], 6)
        self.assertIn('seq 2 3', ns['cp_script'])
        self.assertEqual(tgyro['TGYRO_TGLF_REVISION'], 0)

    def test_paper_preset_survives_gui_reopen(self):
        root = dict(INPUTS={'input.tglf': {}, 'input.tgyro': {}}, SETTINGS={})
        apply_tgyro_preset(root['SETTINGS'], root['INPUTS']['input.tglf'], root['INPUTS']['input.tgyro'], 'najlaoui_jet')
        runner = legacy.LegacyBoundaries()
        for unused in range(2):
            runner.run_gui('TGYRO/GUIS/TGLFinputGUI.py', root, SortedDict=dict)
        for key, value in PAPER_PRESETS['najlaoui_jet'][1].items():
            self.assertEqual(root['INPUTS']['input.tglf'][key], value, key)


if __name__ == '__main__':
    unittest.main()
