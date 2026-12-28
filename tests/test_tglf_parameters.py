"""Partial input catalogs, offline help, and selected-field scan execution."""
import copy
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np
from omfit_mapping import OMFITMapping, treeify
from test_project import CgyroInput, UI

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'CGYRO_TGLF_scan/LIB'))
from OMFITlib_tglf_parameters import FIELDS, MANAGED, parameter_catalog, parameter_values
from OMFITlib_gui_controls import parameter_matches
from OMFITlib_tglf_parameter_help import parameter_help
from OMFITlib_tglf_workbench import (apply_scenario, generation_overrides, initialize, parameter_overrides,
                                    parameter_value, plan, save_preset, scan_parameter_names, scenario_choices)
from OMFITlib_tglf_workbench_ui import TGLFWorkbench


class UnreadResults(dict):
    def __getitem__(self, key):
        raise AssertionError('Parameter UI must not resolve results')

    def items(self):
        raise AssertionError('Parameter UI must not enumerate results')

    def values(self):
        raise AssertionError('Parameter UI must not enumerate results')

    def __iter__(self):
        raise AssertionError('Parameter UI must not enumerate results')


class TGLFParametersTest(unittest.TestCase):
    def setUp(self):
        self.source = dict(NS=2, RLTS_1=4., ZS_1=-1., ZS_2=1.)
        self.root = dict(SETTINGS={'WORKBENCH': {}}, TGLF_scan={
            'TGLF': {'FILES': {'input.tglf': self.source}, 'SETTINGS': {'REMOTE_SETUP': {}}, 'SCRIPTS': {}}})
        self.settings, _ = initialize(self.root)
        self.settings.update(dict(source='current', mode='1d', parameter1='BETAE',
                                  value_mode1='list', values1=[0., .01]))

    def workbench(self):
        ui = UI(self.root)
        view = SimpleNamespace(root=self.root, actions=SimpleNamespace(factory=dict), ui=ui,
                               prefix="root['SETTINGS']['WORKBENCH']", label=Mock(), cgyro_checkbox=Mock())
        return TGLFWorkbench(view), ui

    def execute(self, prepared):
        captured = []
        def batch(**kwargs):
            captured.extend(copy.deepcopy(kwargs['inputTGLF']))
            for key, card in zip(kwargs['runIDs'], kwargs['inputTGLF']):
                rows = [('elec', 1., 2., 3.)] + [('ion' + str(i), 1., 2., 3.) for i in range(1, int(card['NS']))]
                kwargs['results'][key] = {'gbflux': {'data': np.array(
                    rows, dtype=[('species', 'U12'), ('Gam/Gam_GB', float),
                                                  ('Q/Q_GB', float), ('Pi/Pi_GB', float)])}}
        self.root['TGLF_scan']['TGLF']['SCRIPTS']['runTGLFbatch'] = SimpleNamespace(run=batch)
        script = REPO / 'CGYRO_TGLF_scan/TGLF_scan/SCRIPTS/run_workbench.py'
        namespace = dict(root=self.root['TGLF_scan'], project_root=self.root, plan=prepared,
                         defaultVars=lambda **kwargs: None, OMFITtree=dict, print=lambda *a: None)
        exec(compile(script.read_text(encoding='utf-8'), str(script), 'exec'), namespace)
        return captured

    def test_scan_bound_counts_sources_products_presets_and_uq_before_staging(self):
        self.settings.update(mode='3d', parameter2='XNUE', parameter3='ALPHA_E', parallel=2)
        for i in '123':
            self.settings.update({'value_mode' + i: 'range', 'scan_start' + i: .001,
                                  'scan_end' + i: 1., 'scan_count' + i: 1000})
        with self.assertRaisesRegex(ValueError, '任务总数'):
            plan(self.root, self.settings)
        self.settings.update(mode='2d', scan_count1=100, scan_count2=100)
        prepared = plan(self.root, self.settings)
        self.assertEqual(prepared['total'], 10000)
        # A stale or hand-edited preview must not bypass the execution check.
        prepared['sources'][0]['axes'][0]['values'].append(10.)
        with patch('OMFITlib_tglf_workbench.clone', side_effect=AssertionError('input staged')):
            with self.assertRaisesRegex(ValueError, '任务总数'):
                self.execute(prepared)
        self.root['TGLF_scan']['input.tglf'] = {.3: dict(self.source), .5: dict(self.source)}
        self.settings.update(source='radial', radius_mode='all')
        with self.assertRaisesRegex(ValueError, '任务总数'):
            plan(self.root, self.settings)
        self.settings.update(mode='uq', samples=5001, uq_count=1, uq={'0':dict(name='BETAE', mean=.1, std=.02)})
        with self.assertRaisesRegex(ValueError, '任务总数'):
            plan(self.root, self.settings)
        self.settings.update(mode='preset')
        with patch('OMFITlib_tglf_workbench.MAX_SCAN_POINTS', 5):
            with self.assertRaisesRegex(ValueError, '任务总数'):
                plan(self.root, self.settings)
        self.assertNotIn('_workbench_runs', self.root['TGLF_scan'])

    def test_omitted_fields_available_and_current_values_win(self):
        self.source.update(dict(BETAE=.025, SAT_RULE=3, FUTURE_FIELD=2.5, USE_BPER=np.bool_(True)))
        before = copy.deepcopy(self.source)
        values = parameter_values(self.source)
        for name in ('XNUE', 'VEXB_SHEAR', 'RLNS_2', 'TAUS_2', 'Q_LOC', 'SHAPE_S_COS6', 'FT_MODEL_SA'):
            self.assertIn(name, values)
        self.assertEqual(values['BETAE'], .025)
        self.assertEqual(values['FUTURE_FIELD'], 2.5)
        self.assertIs(values['USE_BPER'], True)
        self.assertEqual(self.source, before)

    def test_scan_submits_each_literature_preset_on_each_original_card(self):
        self.root['TGLF_scan']['input.tglf'] = {
            .3: dict(self.source, NS=3, ZS_3=8.4, WIDTH_MIN=.6, UNITS='GYRO', TAUS_2=1.3),
            .5: dict(self.source, NS=6, ZS_6=1., WIDTH_MIN=.7, UNITS='CGYRO', TAUS_2=1.6)}
        cards = self.root['TGLF_scan']['input.tglf']
        self.root['TGLF_scan']['TGYRO'] = {'INPUTS': {'input.tglf': dict(self.source)}}
        before = copy.deepcopy(cards)
        self.settings.update(source='radial', mode='preset', radius_mode='all', single_Ti=True)
        self.settings['parameters']['BETAE'] = dict(enabled=True, value=.9)
        self.assertEqual(generation_overrides(self.root, self.settings), {})
        prepared = plan(self.root, self.settings)
        self.assertEqual((prepared['points_per_input'], prepared['total']), (3, 6))
        self.assertFalse(prepared['single_Ti'])
        self.assertEqual([p['label'] for p in prepared['presets']], ['Kim（JET）', 'Di Siena（ITER）', 'Najlaoui（JET）'])
        actual = self.execute(prepared)
        for index, source in enumerate(prepared['sources']):
            original = cards[source['rho']]
            kim, siena, najlaoui = actual[3*index:3*index+3]
            self.assertEqual([(c['FILTER'], c['KYGRID_MODEL']) for c in (kim, siena, najlaoui)],
                             [(2., 4), (-.1, 4), (-1.5, 1)])
            self.assertEqual([c['WIDTH_MIN'] for c in (kim, siena, najlaoui)], [original['WIDTH_MIN'], -.3, -.3])
            self.assertEqual([c['UNITS'] for c in (kim, siena, najlaoui)], [original['UNITS'], 'CGYRO', 'CGYRO'])
            for card in (kim, siena, najlaoui):
                self.assertNotIn('BETAE', card)
                for field in ('NS', 'TAUS_2', 'RLTS_1', 'ZS_' + str(original['NS'])):
                    self.assertEqual(card[field], original[field])
        self.assertEqual(cards, before)
        self.settings['mode'] = 'single'
        self.assertEqual(plan(self.root, self.settings)['sources'][0]['parameters']['BETAE'], .9)

    def test_saved_preset_snapshot_empty_selection_and_per_input_validation(self):
        self.settings.update(mode='preset', scan_presets={})
        initialize(self.root)
        with self.assertRaisesRegex(ValueError, '至少一个'):
            plan(self.root, self.settings)
        name = "A/B, 'v2'"
        self.settings['presets'][name] = dict(FILTER=-.5, UNITS='GYRO')
        self.settings['scan_presets']['user:' + name] = True
        prepared = plan(self.root, self.settings)
        self.settings['presets'][name]['FILTER'] = 11.
        del self.settings['presets'][name]
        card, = self.execute(prepared)
        self.assertEqual((card['FILTER'], card['UNITS']), (-.5, 'GYRO'))
        self.assertEqual(prepared['presets'][0]['label'], '我的预设 · ' + name)
        self.settings['presets'][name] = dict(NS=4)
        with self.assertRaisesRegex(ValueError, '我的预设.*NS'):
            plan(self.root, self.settings)

    def test_catalog_excludes_managed_non_scalars_and_inactive_species(self):
        self.source.update(dict(RLTS_3=9., rho=.4, __metadata=4, array=np.array([1., 2.]),
                                UNITS='CGYRO', USE_TRANSPORT_MODEL=True))
        values = parameter_values(self.source)
        for name in ('NS', 'USE_TRANSPORT_MODEL', 'rho', '__metadata', 'array', 'RLTS_3', 'UNITS'):
            self.assertNotIn(name, values)
        self.source['NS'] = 3
        self.assertEqual(parameter_values(self.source)['RLTS_3'], 9.)

    def test_newer_explicit_species_not_silently_dropped(self):
        self.source.update(dict(NS=8, RLTS_8=7.5))
        values = parameter_values(self.source)
        self.assertEqual(values['RLTS_8'], 7.5)
        self.assertNotIn('RLNS_8', values)  # Native catalog only verifies species 1..7.

    def test_catalog_covers_every_official_parser_field_with_matching_default(self):
        snapshot = json.loads((REPO / 'tests/fixtures/tglf_defaults.json').read_text(encoding='utf-8-sig'))
        expected = {name: (text == '.true.' if text in ('.true.', '.false.') else
                          text if name == 'UNITS' else float(text))
                    for name, text in snapshot['defaults'].items()}
        actual = parameter_values({'NS': 7})
        actual.update({name: FIELDS[name][0] for name in MANAGED})
        actual['UNITS'] = 'GYRO'
        self.assertEqual(len(expected), 177)
        self.assertEqual(actual, expected)

    def test_omitted_ns_uses_native_default_without_changing_source(self):
        del self.source['NS']
        self.settings.update(mode='single', single_Ti=True)
        before = dict(self.source)
        values = parameter_values(self.source)
        self.assertIn('RLTS_2', values)
        self.assertNotIn('RLTS_3', values)
        inputs = self.execute(plan(self.root, self.settings))
        self.assertEqual(inputs[0]['NS'], 2)
        self.assertEqual(self.source, before)

    def test_temperature_scans_use_initial_temperature_source_types_and_explicit_axes(self):
        self.source.update(NS=5, TAUS_2=1., TAUS_3=1., TAUS_4=8., TAUS_5=1.,
                           ZS_3=4., ZS_4=7., ZS_5=1., RLTS_2=2., RLTS_3=3., RLTS_4=2., RLTS_5=2.)
        report = dict(options={'particle_mode': 'all'}, local_inputs={'input.tglf_1':
                      dict(rho=.5, thermal_ions=[2, 3, 4])})
        self.root['Transfer_tool'] = {'OUTPUTS': {'Profiles_gen': {'input.tglf_1': self.source},
                                                  'Particle_processing': report}}
        initialize(self.root)
        self.settings.update(source='transfer', mode='1d', parameter1='RLTS_2', values1=[5.], single_Ti=True)
        actual, = self.execute(plan(self.root, self.settings))
        self.assertEqual([actual['RLTS_' + str(i)] for i in range(2, 6)], [5., 5., 2., 2.])
        self.settings.update(mode='2d', parameter2='RLTS_3', value_mode2='list', values2=[7.])
        actual, = self.execute(plan(self.root, self.settings))
        self.assertEqual([actual['RLTS_' + str(i)] for i in range(2, 6)], [5., 7., 2., 2.])
        self.settings.update(source='current', mode='1d')
        actual, = self.execute(plan(self.root, self.settings))
        self.assertEqual([actual['RLTS_' + str(i)] for i in range(2, 6)], [5., 3., 2., 2.])

    def test_search_crosses_group_boundaries_and_matches_chinese_and_plain_names(self):
        catalog = parameter_catalog(self.source)
        rows = [(name, spec[1], spec[2], name == 'SAT_RULE') for name, spec in catalog.items()]
        self.assertEqual(parameter_matches(rows, 'common', ' q_loc '), ['Q_LOC'])
        self.assertEqual(parameter_matches(rows, 'common', '安全因子 绝对'), ['Q_LOC'])
        self.assertEqual(parameter_matches(rows, 'common', ''), ['SAT_RULE'])
        self.assertEqual(parameter_matches(rows, 'all', 'not_a_parameter'), [])
        self.settings.update(parameter_group='common', search='Q_LOC')
        workbench, ui = self.workbench()
        workbench.parameters()
        self.assertEqual(set(self.parameter_controls(ui)), {'Q_LOC'})

    def test_width_min_signed_value_survives_edit_preset_scan_and_submission(self):
        workbench, _ = self.workbench()
        self.settings['parameters']['WIDTH_MIN'] = dict(enabled=False, value=-.3)
        workbench.edit_parameter('WIDTH_MIN', .3)
        self.assertEqual(parameter_overrides(self.settings, self.source)['WIDTH_MIN'], -.3)
        save_preset(self.settings, self.source, 'signed width')
        self.assertEqual(self.settings['presets']['signed width']['WIDTH_MIN'], -.3)
        self.settings.update(parameter1='WIDTH_MIN', values1=[-.3, .3])
        inputs = self.execute(plan(self.root, self.settings))
        self.assertEqual([row['WIDTH_MIN'] for row in inputs], [-.3, .3])
        self.assertIn('符号不能丢弃', parameter_help('WIDTH_MIN'))

    def test_width_min_zero_is_checked_after_scan_and_find_width_are_combined(self):
        self.settings.update(mode='single')
        self.settings['parameters'].update(WIDTH_MIN=dict(enabled=True, value=0),
                                           FIND_WIDTH=dict(enabled=True, value=False))
        inputs = self.execute(plan(self.root, self.settings))
        self.assertEqual(inputs[0]['WIDTH_MIN'], 0)
        self.assertFalse(inputs[0]['FIND_WIDTH'])
        prior_runs = set(self.root['TGLF_scan']['_workbench_runs'])
        self.settings.update(mode='1d', parameter1='FIND_WIDTH', values1=[False, True])
        with self.assertRaisesRegex(ValueError, 'log10'):
            self.execute(plan(self.root, self.settings))
        self.assertEqual(set(self.root['TGLF_scan']['_workbench_runs']), prior_runs)
        self.assertEqual(parameter_value('NBASIS_MIN', 0, 2), 0)
        with self.assertRaisesRegex(ValueError, 'NBASIS_MIN'):
            parameter_value('NBASIS_MIN', -2, 2)

    def test_one_dimensional_scan_materializes_only_the_selected_default(self):
        before = copy.deepcopy(self.source)
        prepared = plan(self.root, self.settings)
        self.assertEqual(prepared['sources'][0]['parameters'], {'BETAE': 0.})
        inputs = self.execute(prepared)
        self.assertEqual([row['BETAE'] for row in inputs], [0., .01])
        for row in inputs:
            self.assertNotIn('NKY', row)
            self.assertNotIn('Q_LOC', row)
        self.assertEqual(self.source, before)
        record = self.root['TGLF_scan']['_workbench_runs'][self.settings['result_run']]
        self.assertEqual(record['status'], 'complete')
        self.assertEqual(len(record['points']), 2)

    def test_two_dimensional_integer_and_boolean_scan(self):
        self.settings.update(dict(mode='2d', parameter1='B_MODEL_SA', values1=[0, 1],
                                  parameter2='USE_BPAR', value_mode2='list', values2=[False, True]))
        inputs = self.execute(plan(self.root, self.settings))
        self.assertEqual([(row['B_MODEL_SA'], row['USE_BPAR']) for row in inputs],
                         [(0, False), (0, True), (1, False), (1, True)])
        self.assertTrue(all(type(row['B_MODEL_SA']) is int and type(row['USE_BPAR']) is bool for row in inputs))

    def test_boolean_zero_one_range_reaches_submission_as_logicals(self):
        self.settings.update(parameter1='USE_BPER', value_mode1='range',
                             scan_start1=0, scan_end1=1, scan_count1=2)
        # Includes omitted defaults and older cards storing logicals as 0/1.
        for original in (None, False, True, np.bool_(False), 0, 1):
            with self.subTest(original=original):
                if original is not None:
                    self.source['USE_BPER'] = original
                before = copy.deepcopy(self.source)
                prepared = plan(self.root, self.settings)
                inputs = self.execute(prepared)
                self.assertEqual(prepared['axes'][0]['values'], [False, True])
                self.assertIs(inputs[0]['USE_BPER'], False)
                self.assertIs(inputs[1]['USE_BPER'], True)
                self.assertEqual(self.source, before)

    def test_boolean_aliases_and_numpy_values_use_declared_types(self):
        logicals = [name for name, spec in FIELDS.items() if isinstance(spec[0], bool)]
        for name in logicals + ['FUTURE_LOGICAL']:
            for value, expected in ((0, False), (1, True), (np.float64(0), False),
                                    (np.float64(1), True), ('0.0', False), ('1d0', True),
                                    ('F', False), ('T', True), ('.false.', False),
                                    ('.true.', True), (False, False), (True, True)):
                with self.subTest(name=name, value=value):
                    reference = False if name == 'FUTURE_LOGICAL' else 0
                    self.assertIs(parameter_value(name, value, reference), expected)
            for invalid in (2, -1, .5, float('nan'), float('inf'), 'maybe'):
                with self.subTest(name=name, invalid=invalid), self.assertRaisesRegex(ValueError, '0/1'):
                    parameter_value(name, invalid, False)
        self.assertIs(type(parameter_value('SAT_RULE', 1, 0)), int)
        self.assertIs(type(parameter_value('BETAE', 1, 0.)), float)

    def test_three_dimensional_boolean_ranges_lists_and_saved_settings(self):
        self.source.update(USE_BPER=1, USE_BPAR=0)
        self.settings.update(mode='3d', parameter1='SAT_RULE', values1=[0, 1],
                             parameter2='USE_BPER', value_mode2='range',
                             scan_start2=1, scan_end2=0, scan_count2=2,
                             parameter3='USE_BPAR', value_mode3='list', values3=[0., 1.])
        reopened = json.loads(json.dumps(self.settings))
        inputs = self.execute(plan(self.root, reopened))
        self.assertEqual([(row['SAT_RULE'], row['USE_BPER'], row['USE_BPAR']) for row in inputs],
                         [(s, p, b) for s in (0, 1) for p in (True, False) for b in (False, True)])
        self.assertTrue(all(type(row['SAT_RULE']) is int and type(row['USE_BPER']) is bool
                            and type(row['USE_BPAR']) is bool for row in inputs))

    def test_invalid_boolean_scan_is_rejected_before_submission(self):
        self.source['USE_BPER'] = 1
        self.settings.update(parameter1='USE_BPER', value_mode1='range',
                             scan_start1=0, scan_end1=1, scan_count1=3)
        with self.assertRaisesRegex(ValueError, '0/1'):
            plan(self.root, self.settings)
        self.settings.update(value_mode1='factor', scan_count1=2)
        with self.assertRaisesRegex(ValueError, '不支持原值倍数'):
            plan(self.root, self.settings)
        self.settings.update(value_mode1='list', values1=[0, 'F'])
        with self.assertRaisesRegex(ValueError, '扫描值重复'):
            plan(self.root, self.settings)
        self.settings.update(mode='uq', uq_count=1, uq={'0': {'name': 'USE_BPER', 'mean': .5, 'std': .1}})
        with self.assertRaises(ValueError):
            plan(self.root, self.settings)
        self.assertFalse(self.root['TGLF_scan'].get('_workbench_runs'))

    def test_boolean_scan_ui_explains_numeric_mapping(self):
        self.settings.update(parameter1='USE_BPER', value_mode1='range')
        workbench, _ = self.workbench()
        workbench.scan_settings()
        messages = ' '.join(str(call.args) for call in workbench.view.label.call_args_list)
        self.assertIn('0 → F，1 → T', messages)

    def test_two_boolean_axes_repair_saved_multiplier_and_submit_twenty_points(self):
        self.root['TGLF_scan']['input.tglf'] = {
            rho: dict(self.source, USE_BPAR=False, USE_MHD_RULE=False)
            for rho in (.5, .5875, .675, .7625, .85)}
        self.settings.update(source='radial', radius_mode='all', mode='2d',
                             parameter1='USE_BPAR', value_mode1='range',
                             scan_start1=0, scan_end1=1, scan_count1=2,
                             parameter2='USE_MHD_RULE', value_mode2='factor',
                             scan_start2=0, scan_end2=1, scan_count2=2)
        before = copy.deepcopy(self.root['TGLF_scan']['input.tglf'])
        workbench, _ = self.workbench()
        self.assertEqual(self.settings['value_mode2'], 'range')
        workbench.scan_settings()
        prepared = plan(self.root, self.settings)
        self.assertEqual(prepared['total'], 20)
        inputs = self.execute(prepared)
        for index in range(0, 20, 4):
            self.assertEqual([(row['USE_BPAR'], row['USE_MHD_RULE']) for row in inputs[index:index+4]],
                             [(False, False), (False, True), (True, False), (True, True)])
        self.assertTrue(all(type(row['USE_BPAR']) is bool and type(row['USE_MHD_RULE']) is bool for row in inputs))
        self.assertEqual(self.root['TGLF_scan']['input.tglf'], before)

    def test_each_new_boolean_axis_resets_numeric_values_without_changing_other_axes(self):
        self.settings.update(mode='3d', parameter1='SAT_RULE', value_mode1='list', values1=[1, 3],
                             parameter2='BETAE', value_mode2='range', scan_start2=4, scan_end2=9, scan_count2=5,
                             parameter3='XNUE', value_mode3='list', values3=[.1, .2, .3])
        workbench, _ = self.workbench()
        self.settings['parameter2'] = 'USE_MHD_RULE'
        workbench.scan_parameter_changed(2, 'BETAE')
        self.assertEqual([self.settings['scan_' + key + '2'] for key in ('start', 'end', 'count')], [0, 1, 2])
        self.settings['parameter3'] = 'USE_BPER'
        workbench.scan_parameter_changed(3, 'XNUE')
        self.assertEqual(self.settings['value_mode3'], 'list')
        self.assertEqual(self.settings['values3'], [0, 1])
        self.assertEqual(self.settings['values1'], [1, 3])
        self.assertEqual(self.settings['value_mode1'], 'list')
        self.assertEqual(plan(self.root, self.settings)['total'], 8)

    def test_logical_axis_refresh_and_same_parameter_keep_explicit_subsets(self):
        self.settings.update(mode='3d', parameter1='USE_BPAR', value_mode1='range',
                             scan_start1=1, scan_end1=0, scan_count1=2,
                             parameter2='USE_MHD_RULE', value_mode2='list', values2=[1],
                             parameter3='USE_BPER', value_mode3='range',
                             scan_start3=0, scan_end3=0, scan_count3=1)
        workbench, _ = self.workbench()
        for index in (1, 2, 3):
            workbench.scan_parameter_changed(index, self.settings['parameter' + str(index)])
        workbench.load_selection()
        workbench.scan_settings()
        self.root['SETTINGS']['WORKBENCH']['tglf'] = json.loads(json.dumps(self.settings))
        reopened, _ = self.workbench()
        prepared = plan(self.root, reopened.settings)
        self.assertEqual([axis['values'] for axis in prepared['axes']], [[True, False], [True], [False]])
        reopened.settings['values2'] = [.5]
        reopened.load_selection()
        with self.assertRaisesRegex(ValueError, '0/1'):
            plan(self.root, reopened.settings)

    def test_dimension_switch_prepares_new_boolean_axes_and_preserves_numeric_factor(self):
        self.settings.update(mode='1d', parameter1='RLTS_1', value_mode1='factor',
                             scan_start1=.5, scan_end1=1.5, scan_count1=3,
                             parameter2='USE_MHD_RULE', value_mode2='factor',
                             parameter3='USE_BPER', value_mode3='factor')
        workbench, _ = self.workbench()
        self.assertEqual(self.settings['value_mode2'], 'factor')  # Inactive axis is not edited.
        self.settings['mode'] = '2d'
        workbench.load_selection()
        self.assertEqual(self.settings['value_mode2'], 'range')
        self.assertEqual(self.settings['value_mode3'], 'factor')
        self.settings['mode'] = '3d'
        workbench.load_selection()
        self.assertEqual([axis['values'] for axis in plan(self.root, self.settings)['axes']],
                         [[2., 4., 6.], [False, True], [False, True]])

    def test_uq_seeds_omitted_field_but_not_all_defaults(self):
        self.settings.update(dict(mode='uq', uq_count=1, samples=2, uq={'0': {'name': 'XNUE', 'mean': .1, 'std': .02}}))
        prepared = plan(self.root, self.settings)
        self.assertEqual(prepared['sources'][0]['parameters'], {'XNUE': 0.})
        fake_cp = SimpleNamespace(Normal=Mock(), J=lambda *a: SimpleNamespace(sample=lambda *a: [[.08, .12]]))
        with patch.dict(sys.modules, {'chaospy': fake_cp}):
            inputs = self.execute(prepared)
        self.assertEqual([row['XNUE'] for row in inputs], [.08, .12])
        self.assertTrue(all('NKY' not in row for row in inputs))

    def test_relative_scan_keeps_each_radius_baseline(self):
        self.root['TGLF_scan']['input.tglf'] = {.3: dict(self.source, RLTS_1=4.), .5: dict(self.source, RLTS_1=6.)}
        self.settings.update(dict(source='radial', radius_mode='all', parameter1='RLTS_1',
                                  value_mode1='factor', scan_start1=.5, scan_end1=1.5, scan_count1=3))
        prepared = plan(self.root, self.settings)
        self.assertEqual([source['axes'][0]['values'] for source in prepared['sources']], [[2., 4., 6.], [3., 6., 9.]])
        self.assertTrue(all(not source['parameters'] for source in prepared['sources']))

    def test_scanned_fixed_override_cannot_change_relative_baseline_or_generation(self):
        self.settings['parameters']['RLTS_1'] = dict(enabled=True, value=20.)
        self.root['TGLF_scan']['input.tglf'] = {.3: dict(self.source, RLTS_1=4.), .5: dict(self.source, RLTS_1=6.)}
        self.settings.update(dict(source='radial', radius_mode='all', parameter1='RLTS_1',
                                  value_mode1='factor', scan_start1=.5, scan_end1=1.5, scan_count1=3))
        prepared = plan(self.root, self.settings)
        self.assertEqual([source['axes'][0]['values'] for source in prepared['sources']], [[2., 4., 6.], [3., 6., 9.]])
        self.root['Transfer_tool'] = dict(TEMPLATES={'input.tglf': self.source})
        self.assertNotIn('RLTS_1', generation_overrides(self.root, self.settings))
        self.assertEqual(self.settings['parameters']['RLTS_1'], dict(enabled=True, value=20.))
        self.settings['mode'] = 'single'
        self.assertEqual(parameter_overrides(self.settings, self.source), {'RLTS_1': 20.})

    def test_invalid_dormant_fixed_value_does_not_block_sat_rule_scan(self):
        self.settings.update(parameter1='SAT_RULE', values1=[0, 1, 2, 3])
        self.settings['parameters']['SAT_RULE'] = dict(enabled=True, value='invalid old edit')
        inputs = self.execute(plan(self.root, self.settings))
        self.assertEqual([row['SAT_RULE'] for row in inputs], [0, 1, 2, 3])
        self.assertTrue(all(type(row['SAT_RULE']) is int for row in inputs))

    def test_scan_values_override_manual_value_without_overwriting_input(self):
        self.settings['parameters']['BETAE'] = dict(enabled=True, value=.02)
        inputs = self.execute(plan(self.root, self.settings))
        self.assertEqual([row['BETAE'] for row in inputs], [0., .01])
        self.assertNotIn('BETAE', self.source)

    def test_single_run_does_not_apply_displayed_defaults(self):
        self.settings['mode'] = 'single'
        workbench, _ = self.workbench()
        self.settings['parameter_group'] = 'all'
        workbench.parameters()
        self.assertFalse(parameter_overrides(self.settings, self.source))
        inputs = self.execute(plan(self.root, self.settings))
        self.assertEqual(inputs, [dict(self.source, USE_TRANSPORT_MODEL=True)])

    def test_invalid_integer_nonfinite_and_inactive_species_rejected(self):
        for name, value, reference in [('B_MODEL_SA', 1.5, 1), ('FT_MODEL_SA', .5, 1),
                                       ('BETAE', float('nan'), 0.), ('USE_BPAR', 2, False)]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                parameter_value(name, value, reference)
        for name in ('RLTS_3', 'NS', 'USE_TRANSPORT_MODEL', 'MADE_UP'):
            self.settings['parameter1'] = name
            with self.subTest(name=name), self.assertRaises(ValueError):
                plan(self.root, self.settings)

    def test_default_zero_factor_scan_requires_explicit_values(self):
        self.settings['value_mode1'] = 'factor'
        with self.assertRaisesRegex(ValueError, '原值为 0'):
            plan(self.root, self.settings)

    def test_saved_settings_reopen_and_native_mapping(self):
        self.settings['parameters']['XNUE'] = dict(enabled=True, value=.08)
        reopened = treeify(json.loads(json.dumps(self.root)), OMFITMapping)
        settings, _ = initialize(reopened, OMFITMapping)
        prepared = plan(reopened, settings)
        self.assertEqual(prepared['sources'][0]['parameters'], {'XNUE': .08, 'BETAE': 0.})
        self.assertEqual(prepared['axes'][0]['values'], [0., .01])

    def test_help_contains_meaning_normalization_conditions_and_source(self):
        for name in parameter_catalog(dict(NS=7)):
            with self.subTest(name=name):
                text = parameter_help(name)
                self.assertIn('含义：', text)
                self.assertIn('单位 / 归一化：', text)
                self.assertIn('适用条件：', text)
                self.assertIn('https://gacode.io/tglf/', text)
                self.assertNotIn('本目录未核对', text)
        self.assertIn('−a·d(ln T_s)/dr', parameter_help('RLTS_2'))
        self.assertIn('高 ky', parameter_help('NKY'))
        self.assertIn('已标为弃用', parameter_help('VPAR_SHEAR_MODEL'))

    def test_help_distinguishes_current_default_and_unknown(self):
        self.assertIn('当前输入值：3', parameter_help('SAT_RULE', {'SAT_RULE': 3}))
        self.assertIn('官方解析器默认参考值：0', parameter_help('SAT_RULE', {}))
        self.assertIn('归一化约定', parameter_help('UNITS', {'UNITS': 'CGYRO'}))
        self.assertIn('当前输入值：0.0', parameter_help('BETAE', {'BETAE': 0.}))
        self.assertIn('未核对', parameter_help('FUTURE_FIELD', {'FUTURE_FIELD': 5.}))

    def test_scan_dropdowns_and_parameter_page_do_not_read_outputs(self):
        self.root['TGLF_scan']['RUN_DB'] = UnreadResults(old=UnreadResults())
        workbench, ui = self.workbench()
        before = copy.deepcopy(self.source)
        workbench.scan_settings()
        axis = next(event for event in ui.events if event[0] == 'ComboBox' and event[1][0].endswith("['parameter1']"))
        self.assertIn('BETAE', axis[1][1])
        self.assertIn('RLTS_2', axis[1][1])
        self.assertIn('电子 beta', axis[2]['help'])
        self.settings['parameter_group'] = 'field'
        ui.events.clear()
        workbench.parameters()
        fields = [event for event in ui.events if event[0] in ('Entry', 'ComboBox') and "['parameters']" in event[1][0]]
        self.assertTrue(any("['XNUE']" in event[1][0] for event in fields))
        self.assertFalse(any("['Q_LOC']" in event[1][0] for event in fields))
        self.assertTrue(all(event[2]['updateGUI'] is False for event in fields))
        self.assertTrue(all('适用条件：' in event[2]['help'] for event in fields))
        self.assertEqual(self.source, before)

    def test_numeric_codes_are_entries_and_callback_applies_only_edited_parameter(self):
        workbench, ui = self.workbench()
        for name in ('SAT_RULE', 'KYGRID_MODEL'):
            workbench.parameter_field(name, self.source, name)
        sat, grid = [event for event in ui.events if event[0] == 'Entry']
        self.assertFalse(any(event[0] == 'ComboBox' for event in ui.events))
        self.assertFalse(sat[2]['updateGUI'])
        self.assertFalse(grid[2]['updateGUI'])
        self.settings['parameters']['SAT_RULE']['value'] = 3
        sat[2]['postcommand']()
        self.assertEqual(parameter_overrides(self.settings, self.source), {'SAT_RULE': 3})
        self.assertNotIn('SAT_RULE', self.source)

    def parameter_controls(self, ui):
        return {event[1][0].split("['parameters'][", 1)[1].split(']', 1)[0].strip("'\""): event
                for event in ui.events if event[0] in ('Entry', 'ComboBox') and "['parameters']" in event[1][0]}

    def test_all_numeric_controls_use_entries_boolean_controls_keep_choices(self):
        self.settings.update(mode='single', parameter_group='all')
        self.source['USE_BPER'] = np.bool_(True)
        workbench, ui = self.workbench()
        workbench.parameters()
        controls = self.parameter_controls(ui)
        self.assertEqual(set(controls), set(parameter_values(self.source)))
        for name, value in parameter_values(self.source).items():
            with self.subTest(name=name):
                self.assertEqual(controls[name][0], 'ComboBox' if isinstance(value, bool) else 'Entry')
                self.assertFalse(controls[name][2]['updateGUI'])
        ui.events.clear()
        workbench.parameter_field('USE_BPER', self.source, 'USE_BPER')
        self.assertEqual(self.parameter_controls(ui)['USE_BPER'][0], 'ComboBox')

    def test_scan_axes_lock_both_parameter_entries_and_restore_after_axis_change(self):
        self.root['TGLF_scan']['RUN_DB'] = UnreadResults(old=UnreadResults())
        self.settings.update(mode='2d', parameter1='SAT_RULE', parameter2='USE_BPER', parameter_group='all')
        self.settings['parameters']['SAT_RULE'] = dict(enabled=True, value=3)
        workbench, ui = self.workbench()
        workbench.parameters()
        controls = self.parameter_controls(ui)
        self.assertNotIn('SAT_RULE', controls)
        self.assertNotIn('USE_BPER', controls)
        self.assertIn('KYGRID_MODEL', controls)
        self.assertTrue(any('SAT_RULE' in call.args[0] and '由扫描设置控制' in call.args[0]
                            for call in workbench.view.label.call_args_list))
        ui.events.clear()
        workbench.parameter_field('SAT_RULE', self.source, 'SAT_RULE')
        self.assertFalse(self.parameter_controls(ui))
        self.settings.update(mode='1d', parameter1='KYGRID_MODEL')
        workbench.parameters()
        controls = self.parameter_controls(ui)
        self.assertIn('SAT_RULE', controls)
        self.assertIn('USE_BPER', controls)  # The dormant second axis is not active.
        self.assertNotIn('KYGRID_MODEL', controls)
        self.assertEqual(self.settings['parameters']['SAT_RULE'], dict(enabled=True, value=3))
        self.assertEqual(parameter_overrides(self.settings, self.source), {'SAT_RULE': 3})

    def test_uq_locks_only_active_parameters_and_count_is_validated(self):
        self.settings.update(mode='uq', uq_count=1, parameter_group='all',
                             uq={'0': {'name': 'XNUE', 'mean': .1, 'std': .02},
                                 '1': {'name': 'BETAE', 'mean': .01, 'std': .002}})
        workbench, ui = self.workbench()
        workbench.scan_settings()
        count = next(event for event in ui.events if event[0] == 'Entry' and event[1][0].endswith("['uq_count']"))
        self.assertTrue(count[2]['updateGUI'])
        ui.events.clear()
        workbench.parameters()
        controls = self.parameter_controls(ui)
        self.assertNotIn('XNUE', controls)
        self.assertIn('BETAE', controls)
        self.settings['uq_count'] = 2
        ui.events.clear()
        workbench.parameters()
        self.assertNotIn('BETAE', self.parameter_controls(ui))
        for invalid in (0, 6, 1.5, True, None, float('nan')):
            with self.subTest(count=invalid):
                self.settings['uq_count'] = invalid
                workbench.view.label.reset_mock()
                workbench.scan_settings()  # A draft invalid entry must not crash Tk.
                self.assertTrue(workbench.view.label.called)
                with self.assertRaises(ValueError):
                    plan(self.root, self.settings)

    def test_scan_ownership_survives_save_reopen_without_resolving_results(self):
        self.settings.update(parameter1='SAT_RULE', values1=[1, 3])
        self.settings['parameters']['SAT_RULE'] = dict(enabled=True, value=2)
        reopened = treeify(json.loads(json.dumps(self.root)), OMFITMapping)
        reopened['TGLF_scan']['RUN_DB'] = UnreadResults()
        settings, _ = initialize(reopened, OMFITMapping)
        self.assertEqual(scan_parameter_names(settings), {'SAT_RULE'})
        inputs = self.execute(plan(reopened, settings))
        self.assertEqual([row['SAT_RULE'] for row in inputs], [1, 3])
        settings['mode'] = 'single'
        self.assertEqual(parameter_overrides(settings, self.source), {'SAT_RULE': 2})

    def test_builtin_preset_available_on_parameter_page_preserves_scan_axes(self):
        self.settings.update(parameter1='SAT_RULE', values1=[0, 1])
        workbench, ui = self.workbench()
        workbench.parameters()
        preset = next(event for event in ui.events if event[0] == 'ComboBox' and event[1][0].endswith("['scenario']"))
        self.assertTrue({'sat0', 'sat1', 'sat2', 'jet', 'st', 'iter'} <= set(preset[1][1].values()))
        self.settings['scenario'] = 'jet'
        preset[2]['postcommand']()
        inputs = self.execute(plan(self.root, self.settings))
        self.assertEqual([row['SAT_RULE'] for row in inputs], [0, 1])
        self.assertTrue(all(row['NKY'] == 17 and row['UNITS'] == 'CGYRO' for row in inputs))
        self.assertEqual(self.source, dict(NS=2, RLTS_1=4., ZS_1=-1., ZS_2=1.))

    def test_paper_presets_write_exact_model_switches_and_keep_each_species_card(self):
        common = dict(NMODES=6, NKY=19, NBASIS_MIN=2, NBASIS_MAX=6, SAT_RULE=2,
                      USE_BPER=True, USE_BPAR=False, USE_AVE_ION_GRID=True,
                      ALPHA_E=1., ALPHA_QUENCH=0., ALPHA_MACH=0.)
        cards = dict(common, UNITS='CGYRO', XNU_MODEL=3, WIDTH_MIN=-.3, WIDTH=3.,
                     WDIA_TRAPPED=1., USE_MHD_RULE=True, ALPHA_ZF=-1.)
        cases = [('Di Siena（ITER）', dict(cards, KYGRID_MODEL=4, FILTER=-.1)),
                 ('Kim（JET）', dict(common, GEOMETRY_FLAG=1, KYGRID_MODEL=4, FILTER=2.)),
                 ('Najlaoui（JET）', dict(cards, KYGRID_MODEL=1, FILTER=-1.5))]
        # Real input sources can disagree on both the species and unlisted switches.
        profiles = {}
        for index, ns in enumerate((2, 3, 4, 6), 1):
            card = dict(NS=ns, UNITS='GYRO', WIDTH_MIN=.02 * index, ALPHA_ZF=.7,
                        GEOMETRY_FLAG=2, XNU_MODEL=1, USE_MHD_RULE=False, RMAJ_LOC=3. + index)
            for i in range(1, ns + 1):
                for key, value in dict(ZS=-1. if i == 1 else float(i - 1), MASS=.01 * i,
                                       AS=.5 / i, TAUS=.2 * i, RLNS=2. + i, RLTS=5. - i).items():
                    card[key + '_' + str(i)] = value
            profiles['input.tglf_' + str(index)] = card
        original = copy.deepcopy(profiles)
        report = dict(local_inputs={name: dict(rho=index / 10.) for index, name in enumerate(profiles, 1)})
        self.root['Transfer_tool'] = {'OUTPUTS': {'Profiles_gen': profiles, 'Particle_processing': report},
                                      'TEMPLATES': {'input.tglf': self.source}}
        settings, rows = initialize(self.root)
        settings.update(source='transfer', mode='single')
        settings['selected'].update({row['key']: True for row in rows if row['group'] == 'transfer'})
        choices = scenario_choices(settings)
        for label, expected in cases:
            with self.subTest(preset=label):
                settings['scenario'] = choices[label]
                apply_scenario(settings, self.source)
                self.assertEqual(generation_overrides(self.root, settings), expected)
                submitted = self.execute(plan(self.root, settings))
                self.assertEqual(len(submitted), len(original))
                for candidate, source in zip(submitted, original.values()):
                    self.assertEqual(candidate, dict(source, USE_TRANSPORT_MODEL=True, **expected))
                    for key, value in expected.items():
                        self.assertIs(type(candidate[key]), type(value), key)
                self.assertEqual(profiles, original)
        settings['scenario'] = 'input'
        apply_scenario(settings, self.source)
        self.assertEqual(generation_overrides(self.root, settings), {})

    def test_paper_presets_reach_generation_seed_and_all_radial_cards(self):
        script = REPO / 'CGYRO_TGLF_scan/TGLF_scan/SCRIPTS/generate_tglf_inputs.py'
        code = compile(script.read_text(encoding='utf-8'), str(script), 'exec')
        seed = dict(self.source, UNITS='GYRO', WIDTH_MIN=.12)
        radii = [index / 100. for index in range(1, 100)]
        def localdump(path):
            index = int(Path(path).parent.name[4:])
            return CgyroInput(NS=3, RMIN_LOC=index / 100., RMAJ_LOC=3., Q_LOC=1.5,
                              RLTS_1=3., RLNS_1=1., AS_3=index / 1000., FILTER=99., WIDTH_MIN=.45)
        with tempfile.TemporaryDirectory() as base, patch.dict('os.environ', SHELL='/bin/bash'):
            for scenario in ('di_siena_iter', 'kim_jet', 'najlaoui_jet'):
                with self.subTest(scenario=scenario):
                    remote = dict(serverPicker='localhost', server='localhost', scheduler='local')
                    module = dict(INPUTS={'input.tglf': seed}, SETTINGS={'REMOTE_SETUP': remote})
                    self.root['TGLF_scan']['TGYRO'] = module
                    self.settings.update(scenario=scenario, mode='single')
                    apply_scenario(self.settings, seed)
                    expected = generation_overrides(self.root, self.settings)
                    def prepare(root, inputs, workdir, **kwargs):
                        sent = next(card for card, name in inputs if name == 'input.tglf')
                        self.assertEqual(sent, dict(seed, USE_TRANSPORT_MODEL=True, **expected))
                        Path(workdir).mkdir(parents=True)
                        (Path(workdir) / 'input_generation.exit').write_text('0')
                        return 0
                    env = dict(root=self.root['TGLF_scan'], profile={}, seed=seed, input_text='', radii=radii,
                               coordinate='rho', include_ions='all', profile_digest='fixture', source={},
                               environment='', command='tgyro -t . -n 99', parameters=expected,
                               OMFITworkDir=lambda root: base, OMFITx=SimpleNamespace(executable=prepare),
                               OMFITgacode=localdump, OMFITascii=Mock(), OMFITtree=dict,
                               defaultVars=lambda **kwargs: None, print=lambda *args: None)
                    exec(code, env)
                    generated = self.root['TGLF_scan']['input.tglf']
                    self.assertEqual(set(generated), set(radii))
                    for i, rho in enumerate(radii, 1):
                        raw = localdump('TGLF' + str(i) + '/out.tglf.localdump')
                        self.assertEqual(generated[rho], dict(raw, USE_TRANSPORT_MODEL=True, **expected))

    def test_switch_paper_preset_after_reopening_preserves_edits_and_scan_values(self):
        self.settings.update(scenario='di_siena_iter', mode='single')
        apply_scenario(self.settings, self.source)
        workbench, _ = self.workbench()
        self.settings['parameters']['WIDTH_MIN']['value'] = .125
        workbench.edit_parameter('WIDTH_MIN', .3)
        self.settings['units_override'] = 'GYRO'
        workbench.mark_custom(field='UNITS')
        reopened = treeify(json.loads(json.dumps(self.root)), OMFITMapping)
        settings, _ = initialize(reopened, OMFITMapping)
        settings.update(dict(scenario='kim_jet', mode='1d', parameter1='FILTER', values1=[.5, 1.5]))
        apply_scenario(settings, self.source, OMFITMapping)
        inputs = self.execute(plan(reopened, settings))
        self.assertEqual([row['FILTER'] for row in inputs], [.5, 1.5])
        for row in inputs:
            self.assertEqual((row['WIDTH_MIN'], row['UNITS']), (.125, 'GYRO'))
            self.assertNotIn('XNU_MODEL', row)
        save_preset(settings, self.source, '扫描中的预设', OMFITMapping)
        self.assertNotIn('FILTER', settings['presets']['扫描中的预设'])
        settings['scenario'] = 'sat1'
        apply_scenario(settings, self.source, OMFITMapping)
        settings['mode'] = 'single'
        self.assertNotIn('FILTER', parameter_overrides(settings, self.source))

    def test_switch_from_old_project_preset_to_kim_recovers_input_units_and_collision_model(self):
        self.settings.update(mode='single', scenario='sat2')
        apply_scenario(self.settings, self.source)
        self.settings['parameters']['Q_LOC'] = dict(enabled=True, value=1.75)
        del self.settings['preset_fields']  # Previous releases stored the scenario and override flags.
        self.source.update(UNITS='GYRO', XNU_MODEL=2, NS=3, ZS_3=6.)
        settings, _ = initialize(self.root)
        settings['scenario'] = 'kim_jet'
        apply_scenario(settings, self.source)
        candidate, = self.execute(plan(self.root, settings))
        self.assertEqual([candidate[k] for k in ('UNITS', 'XNU_MODEL', 'Q_LOC', 'NS', 'ZS_3')],
                         ['GYRO', 2, 1.75, 3, 6.])

    def test_saved_preset_is_small_independent_patch_not_an_input_snapshot(self):
        self.root['TGLF_scan']['RUN_DB'] = UnreadResults(old=UnreadResults())
        self.settings.update(parameter1='SAT_RULE', units_override='CGYRO')
        self.settings['parameters'].update(SAT_RULE=dict(enabled=True, value=3),
            NKY=dict(enabled=True, value=24), USE_BPER=dict(enabled=True, value=True),
            RLTS_1=dict(enabled=False, value=99.))
        save_preset(self.settings, self.source, '  我的方案  ')
        self.assertEqual(self.settings['presets']['我的方案'], dict(NKY=24, USE_BPER=True, UNITS='CGYRO'))
        self.settings['parameters']['NKY']['value'] = 12
        self.source['RLTS_1'] = 8.
        self.settings['parameters']['BETAE'] = dict(enabled=True, value=.1)
        apply_scenario(self.settings, self.source)
        self.assertEqual(parameter_overrides(self.settings, self.source), dict(NKY=24, USE_BPER=True, UNITS='CGYRO'))
        self.assertEqual(self.source['RLTS_1'], 8.)
        self.assertEqual(self.settings['presets']['我的方案']['NKY'], 24)

    def test_user_preset_save_reopen_and_builtin_name_do_not_collide(self):
        self.settings.update(mode='single', scenario='sat2')
        apply_scenario(self.settings, self.source)
        self.settings['parameters']['NKY']['value'] = 32
        save_preset(self.settings, self.source, 'sat2')
        reopened = treeify(json.loads(json.dumps(self.root)), OMFITMapping)
        settings, _ = initialize(reopened, OMFITMapping)
        choices = scenario_choices(settings)
        self.assertEqual(choices['常规 · SAT2'], 'sat2')
        self.assertEqual(choices['我的预设 · sat2'], 'user:sat2')
        settings['scenario'] = 'sat1'
        apply_scenario(settings, self.source, OMFITMapping)
        settings['scenario'] = 'user:sat2'
        apply_scenario(settings, self.source, OMFITMapping)
        inputs = self.execute(plan(reopened, settings))
        self.assertEqual(inputs[0]['NKY'], 32)
        self.assertEqual(inputs[0]['SAT_RULE'], 2)
        self.assertEqual(inputs[0]['UNITS'], 'CGYRO')
        settings['scenario'] = 'input'
        apply_scenario(settings, self.source, OMFITMapping)
        self.assertFalse(parameter_overrides(settings, self.source))
        self.assertIn('sat2', settings['presets'])

    def test_invalid_preset_does_not_half_apply_or_replace_saved_values(self):
        self.settings['parameters']['NKY'] = dict(enabled=True, value=24)
        save_preset(self.settings, self.source, '有效')
        saved = copy.deepcopy(self.settings['presets'])
        self.settings['parameters']['NKY']['value'] = 1.5
        with self.assertRaises(ValueError):
            save_preset(self.settings, self.source, '有效')
        self.assertEqual(self.settings['presets'], saved)
        self.settings['presets']['其他物种'] = dict(NKY=32, RLTS_3=5.)
        self.settings['scenario'] = 'user:其他物种'
        before = copy.deepcopy(self.settings['parameters'])
        with self.assertRaisesRegex(ValueError, 'RLTS_3'):
            apply_scenario(self.settings, self.source)
        self.assertEqual(self.settings['parameters'], before)
        self.assertEqual(self.settings['units_override'], '')

    def test_save_cancel_replace_and_delete_preserve_current_input_and_other_presets(self):
        workbench, _ = self.workbench()
        self.settings['parameters']['NKY'] = dict(enabled=True, value=24)
        save_preset(self.settings, self.source, '方案 A')
        save_preset(self.settings, self.source, '方案 B')
        self.settings['parameters']['NKY']['value'] = 32
        module = 'OMFITlib_tglf_workbench_ui.'
        with patch(module + 'simpledialog.askstring', return_value=None):
            workbench.save_current_preset(self.source, None)
        with patch(module + 'simpledialog.askstring', return_value='方案 A'), \
                patch(module + 'messagebox.askyesno', return_value=False):
            workbench.save_current_preset(self.source, None)
        self.assertEqual(self.settings['presets']['方案 A']['NKY'], 24)
        with patch(module + 'simpledialog.askstring', return_value='方案 A'), \
                patch(module + 'messagebox.askyesno', return_value=True):
            workbench.save_current_preset(self.source, None)
        self.assertEqual(self.settings['presets']['方案 A']['NKY'], 32)
        with patch(module + 'messagebox.askyesno', return_value=True):
            workbench.delete_preset('方案 A', None)
        self.assertEqual(self.settings['presets'], {'方案 B': {'NKY': 24}})
        self.assertEqual(parameter_overrides(self.settings, self.source), {'NKY': 32})
        self.assertNotIn('NKY', self.source)


if __name__ == '__main__':
    unittest.main(verbosity=2)
