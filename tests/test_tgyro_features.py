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
from OMFITlib_tglf_presets import (PAPER_PRESETS, apply_tgyro_preset, TGYRO_REVISIONS,
                                  TGYRO_MODEL_FIELDS, tgyro_preset_values, tgyro_revision_choice, select_tgyro_revision, revised_tgyro_inputs)
from OMFITlib_tglf_workbench import SCENARIOS
import test_tglf_legacy_ui as legacy

BASE = Path(__file__).resolve().parents[1] / 'CGYRO_TGLF_scan/TGLF_scan/TGYRO'


class Output(dict):
    pass


class InputCard(dict):
    """OMFIT input properties travel with a saved/copied card, not SETTINGS."""
    def __init__(self, **values):
        super().__init__(values)
        self.OMFITproperties = {}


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
        self.assertEqual(card['WIDTH'], 1.65)
        self.assertEqual(card['ALPHA_ZF'], 1.)
        self.assertEqual(card['FILTER'], 2)
        apply_tgyro_preset(settings, card, tgyro, 'input')
        self.assertEqual(card['WIDTH'], 4)

    def test_kim_keeps_original_controls_and_defaults_through_gui_and_staging(self):
        expected = dict(GEOMETRY_FLAG=1, USE_BPER=True, USE_BPAR=False, SAT_RULE=2,
                        KYGRID_MODEL=4, NMODES=6, NBASIS_MIN=2, NBASIS_MAX=6, NKY=19,
                        ALPHA_MACH=0., ALPHA_E=1., ALPHA_QUENCH=0., FILTER=2.,
                        USE_AVE_ION_GRID=True)
        self.assertEqual(PAPER_PRESETS['kim_jet'][1], expected)
        plasma = dict(NS=3, ZS_1=-1., ZS_2=1., ZS_3=8.4, AS_2=.91,
                      TAUS_2=1.3, RLTS_1=2.4, BETAE=.03, XNUE=.02, ZEFF=1.6,
                      DEBYE=.001, VEXB_SHEAR=.2, Q_LOC=1.4, SIGN_BT=-1, SIGN_IT=-1,
                      RMIN_LOC=.5, SHAPE_COS0=.02)
        extras = dict(XNU_MODEL=3, XNU_FACTOR=1., WIDTH_MIN=-.3, WIDTH=3.,
                      WDIA_TRAPPED=1., USE_TRANSPORT_MODEL=True, USE_MHD_RULE=True,
                      USE_BISECTION=True, UNITS='CGYRO', NXGRID=16, NN_MAX_ERROR=-1.,
                      IFLUX=True, IBRANCH=-1, DEBYE_FACTOR=1., ALPHA_ZF=-1., ALPHA_P=1.,
                      ADIABATIC_ELEC=False)
        defaults = dict(XNU_MODEL=2, XNU_FACTOR=1., WIDTH_MIN=.3, WIDTH=1.65,
                        WDIA_TRAPPED=0., USE_TRANSPORT_MODEL=True, USE_MHD_RULE=True,
                        USE_BISECTION=True, UNITS='CGYRO', NXGRID=16, NN_MAX_ERROR=-1.,
                        IFLUX=True, IBRANCH=-1, DEBYE_FACTOR=1., ALPHA_ZF=1., ALPHA_P=1.,
                        ADIABATIC_ELEC=False)
        root = dict(INPUTS={'input.tglf': InputCard(**dict(plasma, **extras)),
                            'input.tgyro': InputCard(TGYRO_TGLF_REVISION=0)}, SETTINGS={})
        before = copy.deepcopy(root['INPUTS'])
        working, tgyro = revised_tgyro_inputs(root['SETTINGS'], root['INPUTS']['input.tglf'],
                                               root['INPUTS']['input.tgyro'], 'kim_jet')
        self.assertEqual(root['INPUTS'], before)
        root['INPUTS'] = {'input.tglf': working, 'input.tgyro': tgyro}
        for unused in range(3):
            ui, _ = legacy.LegacyBoundaries().run_gui('TGYRO/GUIS/TGLFinputGUI.py', root, SortedDict=dict)
            self.assertEqual(dict(working), dict(plasma, **defaults, **expected))
            self.assertTrue(set(before['input.tglf']).issubset(working))
            self.assertEqual(root['SETTINGS']['TGLF_REVISION_CHOICE'], 'kim_jet')
            locations = [args[0] for kind, args, _ in ui.events if kind in ('Entry', 'ComboBox')]
            for name in ('ALPHA_ZF', 'XNU_MODEL', 'WDIA_TRAPPED', 'UNITS'):
                self.assertIn("root['INPUTS']['input.tglf'][%r]" % name, locations)
        # Native defaults and paper overrides must both reach TGLF1 and every
        # radius; opening the form must not alter this submitted configuration.
        self.stage_input(root, working)
        restored, _ = revised_tgyro_inputs(root['SETTINGS'], working, tgyro, 0)
        self.assertEqual(dict(restored), dict(before['input.tglf']))

    def test_paper_switches_reset_defaults_and_manual_edits_display_custom(self):
        settings = dict(PHYSICS=dict(Customized_TGLF_input=True))
        original = dict(NS=6, AS_2=.8, Q_LOC=1.7, WIDTH=7, FILTER=.5, NXGRID=64)
        card, tgyro = InputCard(**original), InputCard(TGYRO_TGLF_REVISION=0)
        for selected in ('di_siena_iter', 'kim_jet', 'najlaoui_jet', 'kim_jet'):
            select_tgyro_revision(settings, card, tgyro, selected)
            expected = tgyro_preset_values(selected, card)
            self.assertEqual({k: card[k] for k in card if k in TGYRO_MODEL_FIELDS}, expected)
            self.assertEqual(card['NXGRID'], 16)
            self.assertIn('WIDTH', card)
            self.assertEqual(card['NS'], 6)
            self.assertEqual(card['Q_LOC'], 1.7)
            self.assertEqual(tgyro_revision_choice(settings, tgyro, card), selected)
        card['ALPHA_ZF'] = -1.
        self.assertEqual(tgyro_revision_choice(settings, tgyro, card), 0)
        before = dict(card)
        legacy.LegacyBoundaries().run_gui('TGYRO/GUIS/TGLFinputGUI.py',
            dict(INPUTS={'input.tglf': card, 'input.tgyro': tgyro}, SETTINGS=settings), SortedDict=dict)
        self.assertEqual(card['ALPHA_ZF'], before['ALPHA_ZF'])

    def test_12483_removed_fields_return_with_defaults_on_reselection(self):
        paper = PAPER_PRESETS['kim_jet'][1]
        card = InputCard(**dict(NS=3, AS_2=.91, **paper))
        card.OMFITproperties['tglf_paper_preset'] = dict(
            chosen='kim_jet', applied=copy.deepcopy(paper), original={},
            removed=dict(WIDTH=3., WIDTH_MIN=-.3, XNU_MODEL=3, WDIA_TRAPPED=1.,
                         ALPHA_ZF=-1., UNITS='CGYRO', NXGRID=64))
        before = copy.deepcopy(card)
        updated, _ = revised_tgyro_inputs({}, card, InputCard(TGYRO_TGLF_REVISION=0), 'kim_jet')
        for key, expected in dict(WIDTH=1.65, WIDTH_MIN=.3, XNU_MODEL=2, WDIA_TRAPPED=0.,
                                 ALPHA_ZF=1., UNITS='CGYRO', NXGRID=16).items():
            self.assertEqual(updated[key], expected, key)
        self.assertEqual(card, before)
        self.assertEqual(card.OMFITproperties, before.OMFITproperties)
        self.assertEqual(updated['NS'], 3)
        self.assertEqual(updated['AS_2'], .91)
        self.assertNotIn('removed', updated.OMFITproperties['tglf_paper_preset'])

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

    def stage_input(self, root, expected):
        import os
        import sys
        # Only sort() is required by the original staging script.
        class Card(InputCard):
            def sort(self, **kwargs):
                pass
        staged_card = Card(**expected)
        root['INPUTS']['input.tglf'] = staged_card
        root['INPUTS']['input.tgyro']['TGYRO_PED_MODEL'] = 0
        root['SETTINGS']['PHYSICS'].update(Turb_Model='TGLF', radial_distribution='user', n_rad=3)
        root['SETTINGS']['REMOTE_SETUP'] = dict(workDir='/tmp/test-only')
        ns = dict(root=root, input_gacode={'IONS': {1: ['D'], 2: ['Be']}}, SortedDict=dict, os=os)
        ns['defaultVars'] = lambda **kw: ns.update(kw)
        source = (BASE / 'SCRIPTS/runTGYRObase.py').read_text('utf-8').split('# if restarting upload')[0]
        with patch.dict(sys.modules, {'OMFITlib_general': SimpleNamespace(setup_radii=lambda value: None)}):
            exec(compile(source, 'TGYRO input staging', 'exec'), ns)
        staged = next(obj for obj, name in ns['inputs'] if name == os.path.join('TGLF1', 'input.tglf'))
        self.assertEqual(dict(staged), dict(expected))
        self.assertIn('seq 2 3', ns['cp_script'])

    def test_paper_preset_survives_gui_reopen(self):
        root = dict(INPUTS={'input.tglf': {}, 'input.tgyro': {}}, SETTINGS={})
        apply_tgyro_preset(root['SETTINGS'], root['INPUTS']['input.tglf'], root['INPUTS']['input.tgyro'], 'najlaoui_jet')
        runner = legacy.LegacyBoundaries()
        for unused in range(2):
            runner.run_gui('TGYRO/GUIS/TGLFinputGUI.py', root, SortedDict=dict)
        for key, value in PAPER_PRESETS['najlaoui_jet'][1].items():
            self.assertEqual(root['INPUTS']['input.tglf'][key], value, key)

    def test_revision_dropdown_switching_and_saved_selection(self):
        settings, card, tgyro = {}, dict(NS=6, AS_2=.8, WIDTH=2., FILTER=.5), {}
        for chosen in ('najlaoui_jet', 'kim_jet', 'di_siena_iter'):
            select_tgyro_revision(settings, card, tgyro, chosen)
            self.assertEqual(tgyro_revision_choice(settings, tgyro), chosen)
            self.assertEqual(tgyro['TGYRO_TGLF_REVISION'], 0)
            self.assertEqual(card['NS'], 6)
            self.assertEqual(card['AS_2'], .8)
        # Upgrade from the old GUI after selecting Restore but before Apply.
        settings['TGLF_PAPER_PRESET']['chosen'] = 'input'
        self.assertEqual(tgyro_revision_choice(settings, tgyro), 'di_siena_iter')
        card['WIDTH'] = 4.  # A manual edit is not lost on leaving the preset.
        select_tgyro_revision(settings, card, tgyro, 3)
        self.assertEqual(tgyro_revision_choice(settings, tgyro), 3)
        self.assertEqual(tgyro['TGYRO_TGLF_REVISION'], 3)
        self.assertEqual(card, dict(NS=6, AS_2=.8, WIDTH=4., FILTER=.5))
        before = copy.deepcopy((settings, card, tgyro))
        with self.assertRaises(ValueError):
            select_tgyro_revision(settings, card, tgyro, 'invalid')
        self.assertEqual((settings, card, tgyro), before)

    def test_open_window_callback_edits_current_inputs_after_collection(self):
        root = dict(INPUTS={'input.tglf': InputCard(SAT_RULE=2),
                            'input.tgyro': InputCard(TGYRO_TGLF_REVISION=0)},
                    SETTINGS={'PHYSICS': {'Customized_TGLF_input': True}})
        _, namespace = legacy.LegacyBoundaries().run_gui('TGYRO/GUIS/TGLFinputGUI.py', root, SortedDict=dict)
        old_inputs = root['INPUTS']
        before = copy.deepcopy(old_inputs)
        # A completed job replaces INPUTS without destroying the open window.
        root['INPUTS'] = {'input.tglf': InputCard(**PAPER_PRESETS['di_siena_iter'][1]),
                          'input.tgyro': InputCard(TGYRO_TGLF_REVISION=0)}
        collected = root['INPUTS']['input.tglf']
        root['SETTINGS']['TGLF_REVISION_CHOICE'] = 'najlaoui_jet'
        namespace['select_revision']()
        self.assertEqual(old_inputs, before)
        self.assertEqual(collected['FILTER'], -.1)
        self.assertIsNot(root['INPUTS']['input.tglf'], collected)
        self.assertEqual(root['INPUTS']['input.tglf']['FILTER'], -1.5)
        self.assertEqual(root['INPUTS']['input.tglf']['KYGRID_MODEL'], 1)
        # Disabling Customize uses the same current-input boundary.
        root['SETTINGS']['PHYSICS']['Customized_TGLF_input'] = False
        namespace['customize_tglf']()
        self.assertEqual(root['INPUTS']['input.tglf']['FILTER'], -.1)
        self.assertFalse(root['SETTINGS']['PHYSICS']['Customized_TGLF_input'])
        self.assertEqual(old_inputs, before)

    def test_case_switch_does_not_borrow_preset_or_restore_values(self):
        settings = {}
        first, first_tgyro = InputCard(WIDTH=2, FILTER=.5), InputCard(TGYRO_TGLF_REVISION=3)
        select_tgyro_revision(settings, first, first_tgyro, 'najlaoui_jet')
        saved = copy.deepcopy(first)
        second, second_tgyro = InputCard(SAT_RULE=3, WIDTH=7, FILTER=9), InputCard(TGYRO_TGLF_REVISION=0)
        self.assertEqual(tgyro_revision_choice(settings, second_tgyro, second), 0)
        self.assertFalse(settings['TGLF_PAPER_PRESET'])
        select_tgyro_revision(settings, second, second_tgyro, 'kim_jet')
        select_tgyro_revision(settings, second, second_tgyro, 0)
        self.assertEqual(second, dict(SAT_RULE=3, WIDTH=7, FILTER=9))
        # Loading the first case restores its own provenance, even if SETTINGS
        # last described a different case. Its saved baseline remains private.
        first = copy.deepcopy(saved)
        self.assertEqual(tgyro_revision_choice(settings, first_tgyro, first), 'najlaoui_jet')
        select_tgyro_revision(settings, first, first_tgyro, 0)
        self.assertEqual(first, dict(WIDTH=2, FILTER=.5))
        self.assertEqual(saved['FILTER'], -1.5)

    def test_legacy_case_display_uses_card_and_preserves_custom_sat3(self):
        settings, unrelated, tgyro = {}, InputCard(), InputCard(TGYRO_TGLF_REVISION=0)
        select_tgyro_revision(settings, unrelated, tgyro, 'najlaoui_jet')
        card = InputCard(**PAPER_PRESETS['di_siena_iter'][1])
        root = dict(INPUTS={'input.tglf': card, 'input.tgyro': tgyro}, SETTINGS=settings)
        before = dict(card)
        legacy.LegacyBoundaries().run_gui('TGYRO/GUIS/TGLFinputGUI.py', root, SortedDict=dict)
        self.assertEqual(settings['TGLF_REVISION_CHOICE'], 'di_siena_iter')
        self.assertEqual({key: card[key] for key in before}, before)
        card['SAT_RULE'] = 3
        legacy.LegacyBoundaries().run_gui('TGYRO/GUIS/TGLFinputGUI.py', root, SortedDict=dict)
        self.assertEqual(settings['TGLF_REVISION_CHOICE'], 0)
        self.assertEqual(card['SAT_RULE'], 3)
        self.assertEqual(card['ALPHA_ZF'], -1.)
        # The uploaded archive also contains SAT3 variants without provenance.
        root['INPUTS']['input.tglf'] = InputCard(**dict(card))
        root['INPUTS']['input.tglf']['ALPHA_MACH'] = .25
        legacy.LegacyBoundaries().run_gui('TGYRO/GUIS/TGLFinputGUI.py', root, SortedDict=dict)
        self.assertEqual(settings['TGLF_REVISION_CHOICE'], 0)
        self.assertEqual(root['INPUTS']['input.tglf']['ALPHA_ZF'], -1.)
        self.assertEqual(root['INPUTS']['input.tglf']['ALPHA_MACH'], .25)

    def test_reloading_paper_after_scenario_mode_preserves_submission(self):
        for chosen in PAPER_PRESETS:
            with self.subTest(paper=chosen):
                card, tg = revised_tgyro_inputs({}, InputCard(NS=3), InputCard(DIR={'TGLF1': 1}), chosen)
                saved = {'input.tglf': card, 'input.tgyro': tg}
                root = dict(SETTINGS=dict(EXPERIMENT=dict(runid='saved'),
                                          PHYSICS=dict(Customized_TGLF_input=False)),
                            RUN_DB={'saved': dict(INPUTS=saved)})
                ns = dict(root=root, scratch={}, copy=copy)
                path = BASE / 'SCRIPTS/reloadTGYRO.py'
                exec(compile(path.read_text('utf-8'), str(path), 'exec'), ns)
                before = copy.deepcopy(saved)
                for _ in range(2):
                    _, ui = legacy.LegacyBoundaries().run_gui('TGYRO/GUIS/TGLFinputGUI.py', root, SortedDict=dict)
                    self.assertTrue(root['SETTINGS']['PHYSICS']['Customized_TGLF_input'])
                    self.assertEqual(root['SETTINGS']['TGLF_REVISION_CHOICE'], chosen)
                    self.assertEqual(root['INPUTS'], before)
                self.stage_input(root, before['input.tglf'])
                self.assertEqual(saved, before)

    def test_builtin_jet_scenario_keeps_its_declared_grid(self):
        card = dict(SAT_RULE=2, ALPHA_QUENCH=0., ALPHA_ZF=1., NKY=17, KYGRID_MODEL=4,
                    NBASIS_MAX=6, NMODES=5, UNITS='CGYRO', XNU_MODEL=3, WDIA_TRAPPED=1.,
                    USE_AVE_ION_GRID=True)
        root = dict(INPUTS={'input.tglf': card, 'input.tgyro': {'TGYRO_TGLF_REVISION': 0}},
                    SETTINGS={'PHYSICS': {'Customized_TGLF_input': False}})
        legacy.LegacyBoundaries().run_gui('TGYRO/GUIS/TGLFinputGUI.py', root, SortedDict=dict)
        self.assertEqual((card['NKY'], card['NMODES']), (17, 5))
        self.assertFalse(root['SETTINGS']['PHYSICS']['Customized_TGLF_input'])

    def test_a_missing_first_radius_card_cannot_archive_another_run(self):
        import os
        import re
        import glob
        from unittest.mock import Mock
        local = Path(self.temp.name) / 'download'
        first = local / 'TGLF1'
        first.mkdir(parents=True)
        (local / 'TGLF2').mkdir()
        (local / 'TGLF2/input.tglf').write_text('FILTER=9')
        old = InputCard(FILTER=-1.5)
        reset = Mock()
        root = dict(SETTINGS=dict(EXPERIMENT=dict(runid='B'), PHYSICS=dict(Turb_Model='TGLF'),
                    REMOTE_SETUP=dict(server='fixture', tunnel='', workDir='remote'),
                    SETUP=dict(workDir=str(local)), DEPENDENCIES=dict(input_gacode='fixture')),
                    SCRIPTS={'reset': reset}, INPUTS={'input.tglf': old}, OUTPUTS={'output': 'A'})
        def parse(path):
            if Path(path).name == 'input.tgyro.gen':
                return InputCard(DIR={'TGLF1': 1, 'TGLF2': 1})
            value = float(Path(path).read_text().split('=')[1])
            return InputCard(FILTER=value)
        ns = dict(root=root, OMFITx=Mock(), OMFITtgyro=lambda path: 'B', OMFITgacode=parse,
                  parseLocation=lambda location: [], glob=glob, re=re, os=os,
                  copy=copy, evalExpr=lambda v: v, OMFITtree=dict, PROFILES_GEN=dict(OUTPUTS={}))
        ns['defaultVars'] = lambda **kw: [ns.setdefault(k, v) for k, v in kw.items()]
        path = BASE / 'SCRIPTS/load_remote.py'
        script = compile(path.read_text('utf-8'), str(path), 'exec')
        for content in (None, '', 'FILTER=bad'):
            if content is not None:
                (first / 'input.tglf').write_text(content)
            with self.assertRaises(ValueError):
                exec(script, ns)
            reset.runNoGUI.assert_not_called()
            self.assertIs(root['INPUTS']['input.tglf'], old)
            self.assertEqual(root['OUTPUTS']['output'], 'A')
        (first / 'input.tglf').write_text('FILTER=2')
        exec(script, ns)
        path = BASE / 'SCRIPTS/saveTGYRO.py'
        exec(compile(path.read_text('utf-8'), str(path), 'exec'), ns)
        self.assertEqual(root['RUN_DB']['B']['INPUTS']['input.tglf']['FILTER'], 2)
        self.assertEqual(old['FILTER'], -1.5)

    def test_compare_fluxes_uses_each_ion_once_and_correct_exchange_sign(self):
        class Notebook:
            def __init__(self, *args):
                self.panels = {}
            def subplots(self, *args, label, **kw):
                fig, axes = plt.subplots(*args, **kw)
                self.panels[label] = axes
                return fig, axes

        runs = {}
        for label, residuals in [('DBe', [3., .1, 2.]), ('legacy', [.2, .3, .5])]:
            output = self.make_output(label, residuals)
            values = np.arange(1., 10.).reshape(3, 3)
            for key in ('eflux_e', 'eflux_i', 'pflux_e', 'mflux'):
                for component in ('target', 'tot'):
                    output[key + '_' + component] = values
            for channel in ('eflux', 'pflux', 'mflux'):
                for kind in ('tur', 'neo'):
                    output[f'{channel}_e_{kind}'] = values
                    output[f'{channel}_i1_{kind}'] = values
                    output[f'{channel}_i_{kind}2'] = values * 3
                    if label == 'DBe':
                        output[f'{channel}_i2_{kind}'] = values * 2
            for key in ('p_e_tot', 'p_i_tot', 'p_e_aux', 'p_i_aux', 'p_e_fus', 'p_i_fus',
                        'p_brem', 'p_line', 'p_sync', 'p_exch', 'p_expwd'):
                output[key] = values
            output['p_exch[-]'] = output['p_expwd[-]'] = -values
            output['Q_GB'] = output['Pi_GB'] = output['Gamma_GB'] = np.ones_like(values)
            runs[label] = dict(OUTPUTS=dict(output=output),
                INPUTS={'input.tgyro': dict(LOC_N_ION=3, TGYRO_THERM_FLAG1=1,
                        TGYRO_THERM_FLAG2=1, TGYRO_THERM_FLAG3=0)},
                PROFILES_GEN={'input.gacode': {'IONS': {1: ['D'], 2: ['Be'], 3: ['fast']}}})
        root = dict(RUN_DB=runs, SETTINGS=dict(plot_minimum_residual=True, EXPERIMENT={'runid': 'DBe'}),
                    INPUTS=runs['DBe']['INPUTS'], OUTPUTS=runs['DBe']['OUTPUTS'])
        ns = dict(root=root, scratch={'plot_runids': list(runs)}, FigureNotebook=Notebook,
                  PROFILES_GEN=dict(OUTPUTS=runs['DBe']['PROFILES_GEN']), np=np, gb=False,
                  cornernote=lambda *args, **kw: None, default_matplotlib_line_cycle=['k', 'b'])
        ns['defaultVars'] = lambda **kw: [ns.setdefault(k, v) for k, v in kw.items()]
        for name in ('plotTGYROfluxes2', 'plotTGYROcomparison_fluxes'):
            path = BASE / ('PLOTS/' + name + '.py')
            ns['nit'] = None
            exec(compile(path.read_text('utf-8'), str(path), 'exec'), ns)
            if name == 'plotTGYROfluxes2':
                single = ns['fn'].panels
        compared = ns['fn'].panels
        def curve(ax, label):
            matches = [line for line in ax.lines if line.get_label() == label]
            self.assertEqual(len(matches), 1, label)
            return matches[0].get_ydata()
        for title in ('Ion Energy', 'Ion Particle', 'Ion Momentum'):
            for kind in ('Turb', 'Neo'):
                np.testing.assert_equal(curve(compared[title], 'DBe (it 1) ' + kind + '(Be)'), [8, 10, 12])
                np.testing.assert_equal(curve(compared[title], 'legacy (it 0) ' + kind + '(Be)'), [3, 6, 9])
        np.testing.assert_equal(curve(single['Energy'][1, 1], 'Turb(Be)'), [8, 10, 12])
        for title, species, column, sign in [('Electron Power Flow', 'e', 0, -1), ('Ion Power Flow', 'i', 1, 1)]:
            for kind in ('Col Exc', 'Tur Exc'):
                series = curve(compared[title], f'DBe (it 1) {kind}({species})')
                np.testing.assert_equal(series, sign * np.array([4, 5, 6]))
                np.testing.assert_equal(series, curve(single['Power Flow'][1, column],
                                                      f"{kind}({'D' if column else 'e'})"))

    def test_preset_matching_in_omfit_pylab_namespace(self):
        # OMFIT's library loader copies its pylab-populated script namespace
        # before executing the LIB file. A normal Python import misses this.
        namespace = {}
        exec('from pylab import *', namespace)
        path = BASE.parents[1] / 'LIB/OMFITlib_tglf_presets.py'
        exec(compile(path.read_text(encoding='utf-8'), str(path), 'exec'), namespace)
        choose = namespace['tgyro_revision_choice']
        for name, (_, values) in PAPER_PRESETS.items():
            with self.subTest(preset=name):
                card = InputCard(**values)
                original = dict(card)
                settings = dict(PHYSICS=dict(Customized_TGLF_input=True))
                self.assertEqual(choose(settings, {'TGYRO_TGLF_REVISION': 0}, card), name)
                self.assertEqual(card, original)
                self.assertEqual(card.OMFITproperties['tglf_paper_preset']['applied'], values)
                # A missing or changed switch must not match, even when all
                # the other switches agree. Opening a case never fills it in.
                for key in values:
                    for change in ('missing', 'different'):
                        changed = InputCard(**values)
                        if change == 'missing':
                            del changed[key]
                        else:
                            changed[key] = '__different__'
                        before = dict(changed)
                        self.assertEqual(choose(settings, {'TGYRO_TGLF_REVISION': 0}, changed), 0,
                                         (name, key, change))
                        self.assertEqual(changed, before)
                        self.assertEqual(changed.OMFITproperties, {})

        settings = dict(PHYSICS=dict(Customized_TGLF_input=True))
        self.assertEqual(choose(settings, {'TGYRO_TGLF_REVISION': 0}, InputCard()), 0)

    def test_preset_edit_duplicates_backing_files_before_modifying(self):
        import json
        class FileCard(InputCard):
            counter = 0
            def __init__(self, path, **values):
                super().__init__(**values)
                self.filename = str(path)
            def save(self):
                Path(self.filename).write_text(json.dumps(self), encoding='utf-8')
            def duplicate(self):
                FileCard.counter += 1
                value = FileCard(Path(self.filename).with_name(str(FileCard.counter) + '.input'), **self)
                value.OMFITproperties = self.OMFITproperties.copy()
                value.save()
                return value
        card = FileCard(Path(self.temp.name) / 'input.tglf', WIDTH=2., FILTER=2.)
        tgyro = FileCard(Path(self.temp.name) / 'input.tgyro', TGYRO_TGLF_REVISION=0)
        card.save(); tgyro.save()
        before = Path(card.filename).read_bytes()
        settings = {}
        working, revision = revised_tgyro_inputs(settings, card, tgyro, 'di_siena_iter')
        working.save(); revision.save()
        self.assertNotEqual(working.filename, card.filename)
        self.assertNotEqual(revision.filename, tgyro.filename)
        self.assertEqual(Path(card.filename).read_bytes(), before)
        archived = copy.deepcopy(working)
        old_state = copy.deepcopy(archived.OMFITproperties)
        changed, _ = revised_tgyro_inputs(settings, working, revision, 'najlaoui_jet')
        changed.save()
        self.assertEqual(json.loads(Path(archived.filename).read_text())['FILTER'], -.1)
        self.assertEqual(archived.OMFITproperties, old_state)
        self.assertEqual(json.loads(Path(changed.filename).read_text())['FILTER'], -1.5)

    def test_tgyro_ui_is_english_and_has_only_the_two_requested_additions(self):
        import ast
        for path in BASE.rglob('*'):
            if path.is_file() and path.parent.name == 'GUIS':
                text = path.read_text(encoding='utf-8-sig')
                self.assertFalse(any('\u3400' <= c <= '\u9fff' for c in text), path)
                self.assertNotIn('adapt(OMFITx)', text, path)  # Native English reset buttons.
        root = dict(INPUTS={'input.tglf': {'SAT_RULE': 2}, 'input.tgyro': {}},
                    SETTINGS={'PHYSICS': {'Customized_TGLF_input': True}})
        ui, _ = legacy.LegacyBoundaries().run_gui('TGYRO/GUIS/TGLFinputGUI.py', root, SortedDict=dict)
        revisions = [(args, kw) for kind, args, kw in ui.events
                     if kind == 'ComboBox' and args[1] == TGYRO_REVISIONS]
        self.assertEqual(len(revisions), 1)
        self.assertEqual(revisions[0][0][2], 'TGLF revision')
        self.assertFalse(any(kind == 'Button' for kind, args, kw in ui.events))
        for name in ('ALPHA_QUENCH', 'SAT_RULE', 'KYGRID_MODEL', 'XNU_MODEL', 'WDIA_TRAPPED'):
            self.assertTrue(any(kind == 'ComboBox' and args[0] == "root['INPUTS']['input.tglf'][%r]" % name
                                for kind, args, kw in ui.events), name)
        tree = ast.parse((BASE / 'GUIS/Plotgui.py').read_text(encoding='utf-8'))
        checks = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                  and isinstance(node.func, ast.Attribute) and node.func.attr == 'CheckBox'
                  and 'plot_minimum_residual' in ast.unparse(node.args[0])]
        self.assertEqual(len(checks), 2)
        self.assertTrue(all(ast.literal_eval(node.args[1]) == 'Plot minimum-Convergence iteration' for node in checks))


if __name__ == '__main__':
    unittest.main()
