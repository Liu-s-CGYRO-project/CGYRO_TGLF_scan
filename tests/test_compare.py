"""Executable regression of the refactored modules with real Matplotlib and fake OMFIT boundaries."""
import ast
import copy
import importlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
import warnings
from unittest.mock import patch
from contextlib import nullcontext

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.backend_bases import MouseEvent
import numpy as np

BASE = Path(__file__).resolve().parent
_PREVIEW_TMP = tempfile.TemporaryDirectory()
PREVIEWS = Path(_PREVIEW_TMP.name)
PROJECT = BASE.parent
MODULE = PROJECT/'CGYRO_TGLF_scan'
sys.path.insert(0, str(MODULE/'LIB'))
modules = {name: importlib.import_module('OMFITlib_compare_'+name) for name in
           ('state','widgets','cases','ui','core','series','flux','style','spectra','tglf','dispatch','status',
            'cgyro_selection','cgyro_data','cgyro_eigen','cgyro_render','cgyro_export','cgyro')}
state, core, series = (modules[k] for k in ('state','core','series'))


def fixture(mode='CGYRO_vs_TGLF'):
    ky = np.array([.1,.2,.4,.8])
    times = np.arange(20)
    def cg_curve(value, shift):
        return {'lin': {str(k): {'n_time': len(times), 'kyrhos': k,
                'freq': {'omega': [np.full(20, value*(k-.4)+shift)],
                         'gamma': [np.full(20, value*k-.25)]},
                'input.cgyro.gen': {'N_SPECIES':2,'DENS_1':1.,'MASS_1':1.,'Z_1':1.}}
                for k in ky}}
    def tg_curve(value, shift):
        return {'eigenvalue_spectrum': {'ky': ky.copy(), 'freq(1)': value*(ky-.4)+shift,
                                       'gamma(1)': value*ky-.2},
                'fluxes': {'Gam/Gam_GB': np.array([value,2*value]), 'Q/Q_GB':np.array([2*value,3*value])}}
    cg = {'runid':'run', 'nr_selected':['nr=2'], 'selected_paras':{'A':[1.,2.]}}
    tg = {'spectra_mode':'1D', 'rho_selected':[.3], 'rho_pair_flags': {'nr=2':{'0.3':True}},
          'selected_paras': {'A':[1.]}}
    physics = {'compare_mode':mode, 'CGYRO_vs_TGLF':{'CGYRO':copy.deepcopy(cg),'TGLF':copy.deepcopy(tg)},
               'TGLF_vs_CGYRO':{'CGYRO':dict(copy.deepcopy(cg),rho_pair_cfg={'0.3':{'nr_selected':['nr=2','nr=10']}}),
                               'TGLF':copy.deepcopy(tg)},
               'TGLF_vs_TGLF':{'TGLF':copy.deepcopy(tg)},
               'CGYRO_vs_CGYRO':{'runid':'run','nr_CGYRO':['nr=2'], 'selected_paras':{'A':[1.,2.]},
                                 'ave_window':1.,'divide_by_ky':False,'error_filter':False}}
    root = {'SETTINGS':{'PHYSICS':physics},
            'CGYRO_scan':{'RUN_DB': {'run': {'nr=10': {'A': {v:cg_curve(v,.2) for v in (1.,2.)}},
                                                'nr=2': {'A': {v:cg_curve(v,.1) for v in (1.,2.)}}}}},
            'TGLF_scan': {
                'scanResults_spectra': {rho: {'A':{v:tg_curve(v,rho) for v in (1.,2.)}} for rho in (.3,.5)},
                'scanResults2D_spectra': {.3: {'A+B': {1.: {2.:tg_curve(1.,.3)},3.:{4.:tg_curve(3.,.3)}}}},
                'scanResults': {.3:{'A':{v:tg_curve(v,.3) for v in (1.,2.)}}},
                'scanResults2D': {.3:{'A+B':{1.:{2.:tg_curve(1.,.3)},3.:{4.:tg_curve(3.,.3)}}}},
            }, 'PLOTS': {}}
    state.initialize_settings(root)
    return root


class FakeUI:
    """Honor native widget return values and each CompoundGUI's local tab scope."""
    def __init__(self, root):
        self.root, self.events = root, []
        self.tab = 'Header'
        self._aux = {}
        self.OMFITaux = {}
        self.children = {}
        # A real module carries its registered child script even without data.
        root.setdefault('GUIS', {}).setdefault('Compare_controls', 'Compare_controls')

    def _ensure(self, path, default):
        if isinstance(path, list):
            for p,v in zip(path,default): self._ensure(p,v)
            return
        node = ast.parse(path,mode='eval').body
        keys = []
        while isinstance(node,ast.Subscript):
            keys.insert(0,ast.literal_eval(node.slice))
            node = node.value
        assert isinstance(node,ast.Name) and node.id == 'root', path
        target=self.root
        for key in keys[:-1]:
            target=target[key]  # Missing intermediate paths fail just like bound OMFIT widgets.
        target.setdefault(keys[-1],copy.deepcopy(default))

    def same_row(self):
        return nullcontext()

    def CompoundGUI(self, source, **kwargs):
        self.events.append((self.tab, 'CompoundGUI', (source,), kwargs))
        if 'comparison' in kwargs:
            child = FakeUI(self.root)
            self.children[kwargs['mode']] = child
            pane = kwargs['comparison']
            pane.ui = child
            pane.render_controls(kwargs['mode'], open_templates=kwargs.get('open_templates'))

    def __getattr__(self, name):
        if name.startswith('_'):
            raise AttributeError(name)
        def call(*args, **kwargs):
            if name=='Tab': self.tab=args[0]
            if name in ('Entry','CheckBox','ComboBox'):
                self._ensure(args[0],kwargs.get('default'))
            self.events.append((self.tab,name,args,kwargs))
            # OMFIT CheckBox returns a control sequence; Label returns its
            # widget, whose row can be hidden by compatibility entry scripts.
            widget = SimpleNamespace(master=SimpleNamespace(pack_forget=lambda: None))
            return [widget] if name == 'CheckBox' else widget
        return call


class Notebook:
    figures=[]
    def __init__(self,*args,**kwargs):
        self.name=args[-1] if args else ''
    def subplots(self,*args,**kwargs):
        label=kwargs.pop('label','')
        fig,ax=plt.subplots(*args,**kwargs)
        fig.set_label(label)
        self.figures.append(fig)
        return fig,ax


class RefactorTest(unittest.TestCase):
    def setUp(self):
        Notebook.figures=[]
        for module in modules.values(): module.FigureNotebook=Notebook
        self.root=fixture()

    def tearDown(self):
        plt.close('all')

    def render(self, root=None):
        root = root or self.root
        ui=FakeUI(root)
        app=modules['ui'].ComparisonUI(root,ui)
        app.render()
        mode = root['SETTINGS']['PHYSICS']['compare_mode']
        return app.panes[state.MODES.index(mode)], ui.children[mode]

    def test_import_graph_and_python39_syntax(self):
        for path in (MODULE/'LIB').glob('OMFITlib_compare_*.py'):
            source=path.read_text(encoding='utf-8')
            ast.parse(source,feature_version=(3,9))
            compile(source,str(path),'exec')
            self.assertNotIn('from numpy import *',source)

    def test_four_modes_have_same_ordered_tabs(self):
        for mode in state.MODES:
            root = fixture(mode)
            ui = FakeUI(root)
            app = modules['ui'].ComparisonUI(root, ui)
            app.render()
            self.assertEqual([args[0] for _,name,args,_ in ui.events if name=='Tab'],
                             ['CGYRO / TGLF', 'CGYRO 对比', 'TGLF 对比', 'TGLF / CGYRO', '全局样式', ''])
            self.assertEqual(set(ui.children), set(state.MODES))
            for child in ui.children.values():
                tabs=[args[0] for _,name,args,_ in child.events if name=='Tab']
                self.assertEqual(tabs,['案例选择','绘图设置','导出与检查',''])
                self.assertTrue(any(tab=='' and name=='Button' and args[0]=='绘制所选数据'
                                    for tab,name,args,_ in child.events))
            self.assertFalse(state.selection_check(root)['errors'])

    def test_empty_project_panel_is_actionable(self):
        root={'SETTINGS':{'PHYSICS':{}}}
        for mode in state.MODES:
            root['SETTINGS']['PHYSICS']['compare_mode']=mode
            self.render(root)
            self.assertTrue(state.selection_check(root)['errors'])

    def test_selection_identity_survives_insert_reorder_delete(self):
        record={'nr_flag':{'0':True,'1':False}}
        state.sync_flags(record,'nr_flag',['nr=2','nr=10'])
        flags=state.sync_flags(record,'nr_flag',['nr=1','nr=10','nr=2'])
        self.assertEqual(state.selected_items(flags,['nr=1','nr=10','nr=2']),['nr=2'])
        self.assertFalse(any(state.sync_flags(record,'nr_flag',['nr=1','nr=10']).values()))

    def test_legacy_selected_keys_migrate_before_new_sort(self):
        record={'nr_flag':{'0':True}, 'nr_CGYRO':['nr=10']}
        flags=state.sync_flags(record,'nr_flag',['nr=2','nr=10'],'nr_CGYRO')
        self.assertEqual(state.selected_items(flags,['nr=2','nr=10']),['nr=10'])

    def test_source_switch_retains_independent_selections(self):
        record={'selected_paras':{'A':[0.,1.]}}
        state.activate_source(record,'1D')
        state.activate_source(record,'2D')
        self.assertNotIn('selected_paras',record)
        record['selected_paras_2d']={'A+B':{'para1_values':[2.],'para2_values':[3.]}}
        state.activate_source(record,'1D')
        self.assertEqual(record['selected_paras'],{'A':[0.,1.]})
        state.activate_source(record,'2D')
        self.assertIn('A+B',record['selected_paras_2d'])

    def test_zero_selection_and_partial_2d_validation(self):
        self.assertTrue(state.has_values(0.))
        self.assertFalse(state.has_values({'para1_values':[1.], 'para2_values':[]}))

    def test_quoted_keys_safe_gui_path(self):
        root={'SETTINGS':{'PHYSICS':{}}}
        key="a'\"\\]run"
        path=state.dict_path("root['SETTINGS']['PHYSICS']",key)
        FakeUI(root)._ensure(path,False)
        self.assertIn(key,root['SETTINGS']['PHYSICS'])

    def test_gui_never_mutates_result_tree(self):
        before=copy.deepcopy(self.root['CGYRO_scan'])
        order=list(self.root['CGYRO_scan']['RUN_DB']['run'])
        self.render()
        self.assertEqual(list(self.root['CGYRO_scan']['RUN_DB']['run']),order)
        np.testing.assert_equal(self.root['CGYRO_scan'],before)

    def test_invalid_average_and_transform_stop_before_plot(self):
        settings=self.root['SETTINGS']['PHYSICS']['CGYRO_vs_TGLF']['plot']
        for invalid in (0,-1,1.1,float('nan'),'bad'):
            settings['ave_window']=invalid
            self.assertTrue(state.selection_check(self.root)['errors'])
        settings['ave_window']=.02
        settings.update(divide_by_ky=True,divide_by_ky2=True)
        with self.assertRaises(ValueError): modules['dispatch'].run_plot(self.root)
        self.assertFalse(Notebook.figures)

    def test_ragged_2d_defaults_include_all_branches(self):
        root=fixture('TGLF_vs_TGLF')
        tg=root['SETTINGS']['PHYSICS']['TGLF_vs_TGLF']['TGLF']
        tg.update(spectra_mode='2D',selected_paras_2d={'A+B':{'para1_values':[1.,3.],'para2_values':[2.,4.]}})
        app,ui=self.render(root)
        tg['selected_paras_2d']={}
        self.render(root)
        np.testing.assert_equal(tg['selected_paras_2d']['A+B']['para2_values'],[2.,4.])

    def test_explicit_empty_2d_axis_is_not_all_values(self):
        self.assertEqual(core.get_2d_scan_values({1.:{2.:{}}},{'para1_values':[], 'para2_values':[2.]}),([], [2.]))

    def test_empty_1d_flux_and_status_selections_never_read_all_points(self):
        root = fixture('TGLF_vs_TGLF')
        ctx = core.build_context(root)
        ctx['tglf_state']['selected_paras'] = {'A': []}
        with patch.object(modules['tglf'], 'extract_flux_components', side_effect=AssertionError('unselected flux read')):
            modules['tglf'].plot_tglf_flux_1d(Notebook(), root, ctx)
        self.assertFalse(Notebook.figures)
        root = fixture('CGYRO_vs_CGYRO')
        ctx = core.build_context(root)
        ctx['mode_state']['selected_paras'] = {'A': []}
        with patch.object(modules['status'], '_read_cgyro_status_code', side_effect=AssertionError('unselected status read')):
            modules['status'].plot_cgyro_output_status(root, ctx)
        self.assertEqual(len(Notebook.figures), 1)  # Explicit no-data diagnostic, no curves.
        self.assertFalse(Notebook.figures[0].axes[0].lines)
        self.assertIn('No selected CGYRO scan data', Notebook.figures[0].axes[0].texts[0].get_text())

    def test_numeric_selection_text_is_consistent_and_never_silently_truncated(self):
        from OMFITlib_compare_options import parse_float_list_text
        for parse in (parse_float_list_text, core.parse_float_list_text, core.to_float_list):
            for text in ('[1., 2.]', '[1. 2.]', '1, 2', '1 2', [1, 2]):
                self.assertEqual(parse(text), [1., 2.])
            for text in ('1, typo2', '[1,2', '[1, nan]', [1, float('inf')], {1: 2}):
                with self.assertRaises(ValueError, msg=str(text)):
                    parse(text)
        root = fixture('TGLF_vs_TGLF')
        record = root['SETTINGS']['PHYSICS']['TGLF_vs_TGLF']['TGLF']
        record['selected_paras']['A'] = '1, typo2'
        with patch.object(series, 'collect_tglf_series', side_effect=AssertionError('invalid selection read data')):
            report = state.selection_check(root)
            self.assertTrue(any('A' in error for error in report['errors']))
            with self.assertRaises(ValueError):
                modules['dispatch'].run_plot(root)

    def test_tglf_text_selection_reads_the_same_point_for_spectra_and_flux(self):
        root = fixture('TGLF_vs_TGLF')
        ctx = core.build_context(root)
        selected = {'A': '[2.]'}
        curves = series.collect_tglf_curves(.3, selected, root, ctx)
        self.assertEqual([curve['value'] for curve in curves], [2.])
        ctx['tglf_state']['selected_paras'] = selected
        with patch.object(modules['tglf'], 'extract_flux_components', wraps=modules['tglf'].extract_flux_components) as read:
            modules['tglf'].plot_tglf_flux_1d(Notebook(), root, ctx)
            self.assertEqual(read.call_count, 1)
            self.assertIs(read.call_args.args[0], root['TGLF_scan']['scanResults'][.3]['A'][2.])
        parsed = dict(ky=np.array([.1, .2]), values=np.ones((1, 1, 2)), species_labels=['ion'], field_labels=['phi'])
        with patch.object(modules['flux'], '_extract_flux_spectrum_quantity', return_value=parsed) as read:
            flux = modules['flux'].collect_tglf_flux_spectrum_curves(.3, selected, root, 'Q', ctx)
            self.assertEqual(read.call_count, 1)
            self.assertIs(read.call_args.args[0].result, root['TGLF_scan']['scanResults_spectra'][.3]['A'][2.])
            self.assertEqual(len(flux['curves'][(0, 0)]), 1)

    def test_cgyro_text_selection_and_invalid_values_match_all_plot_entrypoints(self):
        root = fixture()
        selected = {'A': '[2.]'}
        curves = series.collect_cgyro_curves('nr=2', [.3], 'run', root['CGYRO_scan']['RUN_DB'],
                                             selected, root, core.build_context(root))
        self.assertEqual([curve['value'] for curve in curves], [2.])
        for mode in ('CGYRO_vs_CGYRO', 'CGYRO_vs_TGLF'):
            root = fixture(mode)
            record = root['SETTINGS']['PHYSICS'][mode]
            cg = record if mode == 'CGYRO_vs_CGYRO' else record['CGYRO']
            cg['selected_paras'] = {'A': '1, typo2'}
            with patch.object(series, 'collect_cgyro_series', side_effect=AssertionError('invalid selection read data')):
                self.assertTrue(any('A' in error for error in state.selection_check(root)['errors']))
                with self.assertRaises(ValueError):
                    modules['dispatch'].run_plot(root)

    def test_explicit_tglf_pairs_preserve_both_coordinates(self):
        ctx = core.build_context(self.root)
        ctx['tglf_state'] = {'spectra_mode': '2D'}
        pairs = [(1., 2.), (3., 4.)]
        curves = series.collect_tglf_curves(.3, {'A+B': pairs}, self.root, ctx)
        self.assertEqual([curve['value'] for curve in curves], pairs)
        self.assertEqual(series._parse_tglf_2d_value_pair((1., 1.)), (1., 1.))
        self.assertEqual(series._parse_tglf_2d_value_pair('[1, 1]'), (1., 1.))
        for value in ([(1.,)], [(1., 2., 3.)], [(1., float('nan'))]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                series.collect_tglf_curves(.3, {'A+B': value}, self.root, ctx)

    def test_cross_model_and_status_reads_do_not_visit_other_runs(self):
        class UnselectedRun(dict):
            def items(self):
                raise AssertionError('visited another run')
        for mode in ('CGYRO_vs_TGLF', 'TGLF_vs_CGYRO'):
            root = fixture(mode)
            root['CGYRO_scan']['RUN_DB']['other'] = UnselectedRun()
            ctx = core.build_context(root)
            pages = list(modules['dispatch'].collect_comparison_pages(root, ctx))
            self.assertTrue(pages[0][1])
            with patch.object(series, 'catalog_runs', side_effect=AssertionError('repeated catalog per curve')):
                self.assertEqual(len(series.collect_cgyro_series(root, ctx, 'run', 'nr=2', 'A', 1.)[0]), 4)
            with patch.object(modules['status'], '_read_cgyro_status_code', return_value=0) as read:
                curves = modules['status']._collect_cgyro_output_status_curves(root, {}, 'run', 'nr=2', 'A', [1.])
                self.assertEqual(len(curves), 1)
                self.assertEqual(read.call_count, 4)

    def test_numeric_key_resolution_is_unambiguous(self):
        self.assertEqual(core.resolve_key({'1.00000':{}},1.),'1.00000')
        self.assertEqual(core.resolve_key({'1.0':{},'1.00':{}},1.), '1.0')
        with self.assertRaises(ValueError): core.resolve_key({'1.00':{},'1.000':{}},1.)

    def test_cgyro_raw_spectra_preserve_negative_gamma(self):
        ctx=core.build_context(self.root)
        result=series.collect_cgyro_series(self.root,ctx,'run','nr=2','A',1.)
        np.testing.assert_allclose(result[2],[-.15,-.05,.15,.55])
        np.testing.assert_allclose(result[3:],np.zeros((2,4)),atol=1e-14)

    def test_invalid_cgyro_samples_are_reported(self):
        node=self.root['CGYRO_scan']['RUN_DB']['run']['nr=2']['A'][1.]['lin']['0.1']
        node['n_time']=25
        ctx=core.build_context(self.root)
        data=series.collect_cgyro_series(self.root,ctx,'run','nr=2','A',1.)
        self.assertEqual(len(data[0]),3)
        self.assertIn('n_time',ctx['_diagnostics'][0])

    def test_tail_stats_zero_and_negative_means(self):
        out=core._tail_frequency_stats([-1.,1.],[-1.,-3.])
        self.assertTrue(np.isinf(out[0][2]))
        self.assertEqual(out[1],(-2.,1.,.5))
        self.assertEqual(core._tail_frequency_stats([0.,0.],[0.,0.]),[(0.,0.,0.),(0.,0.,0.)])

    def test_tglf_labels_are_unique_across_radii_parameters(self):
        curves=series.collect_tglf_curves([.3,.5],{'A':[1.]},self.root,core.build_context(self.root))
        self.assertEqual(len(set(c['label'] for c in curves)),2)
        self.assertTrue(all('rho=' in c['label'] and 'A=' in c['label'] for c in curves))
        self.assertTrue(all(not c['show_error'] for c in curves))

    def test_mismatched_spectrum_lengths_are_not_truncated(self):
        node=self.root['TGLF_scan']['scanResults_spectra'][.3]['A'][1.]['eigenvalue_spectrum']
        node['gamma(1)']=np.array([1.])
        ctx=core.build_context(self.root)
        self.assertEqual(len(series.collect_tglf_series(self.root,ctx,.3,'A',1.)[0]),0)
        self.assertIn('维度不一致',ctx['_diagnostics'][0])

    def test_two_dimensional_only_and_optional_second_mode(self):
        ctx=core.build_context(self.root)
        ctx['tglf_state']={'spectra_mode':'2D'}
        curves=series.collect_tglf_curves(.3,{'A+B':{'para1_values':[1.],'para2_values':[2.]}},self.root,ctx)
        self.assertEqual(len(curves),1)
        self.assertEqual(len(series.collect_tglf_series(self.root,ctx,.3,'A+B',(1.,2.),mode_idx=2)[0]),0)

    def test_reverse_mode_reads_every_selected_radius(self):
        root=fixture('TGLF_vs_CGYRO')
        self.render(root)
        pages=list(modules['dispatch'].collect_comparison_pages(root,core.build_context(root)))
        self.assertEqual({c['nr'] for c in pages[0][1]},{'nr=2','nr=10'})

    def automatic_radius_fixture(self, mode='CGYRO_vs_TGLF'):
        root = fixture(mode)
        run = root['CGYRO_scan']['RUN_DB']['run']
        keys = ['nr=2__rho=0.3__ion=BASE', 'nr=10__rho=0.5__ion=T']
        for old, new in zip(('nr=2', 'nr=10'), keys):
            run[new] = run.pop(old)
        selected = root['SETTINGS']['PHYSICS'][mode]
        selected['CGYRO'].update(nr_selected=keys)
        selected['CGYRO'].pop('rho_pair_cfg', None)
        selected['TGLF'].pop('rho_pair_flags', None)
        selected['TGLF']['rho_selected'] = [.3, .5]
        ui = FakeUI(root)
        app = modules['ui'].ComparisonUI(root, ui)
        return root, selected, keys, app, ui

    def test_same_radius_automatically_pairs_without_matrix_or_result_read(self):
        root, selected, keys, app, ui = self.automatic_radius_fixture()
        with patch.object(core, 'cgyro_frequency_stats', side_effect=AssertionError('result read')):
            app.render_mode_cgyro_vs_tglf(selected)
        self.assertEqual(selected['radius_pairing'], 'auto')
        self.assertEqual(selected['TGLF']['rho_pair_flags'], {keys[0]: {'0.3': True}, keys[1]: {'0.5': True}})
        self.assertFalse(any(name == 'CheckBox' and 'rho_pair_flags' in args[0] for _, name, args, _ in ui.events))
        pairs, _, _, _ = series.read_settings(root, core.build_context(root), 'CGYRO_vs_TGLF')
        self.assertEqual(pairs, {keys[0]: [.3], keys[1]: [.5]})
        self.assertFalse(state.selection_check(root)['errors'])

    def test_radius_matching_accepts_roundoff_but_never_index_or_nearest_radius(self):
        self.assertTrue(state.same_radius('0.58750000', .5875))
        self.assertTrue(state.same_radius('0.33333333', 1. / 3))
        self.assertFalse(state.same_radius('unknown', .5))
        self.assertFalse(state.same_radius('nr=1', 1.))
        self.assertFalse(state.same_radius('0.5', .50001))
        self.assertFalse(state.same_radius('nan', float('nan')))

    def test_legacy_radius_uses_saved_metadata_not_input_ordinal(self):
        root, selected, keys, app, ui = self.automatic_radius_fixture()
        self.assertEqual(app._case_radius('nr=1', {'nr=1': {'__INFO__': {'rho': .5}}}), .5)
        self.assertIsNone(app._case_radius('nr=1', {'nr=1': {}}))
        self.assertEqual(app._case_radius('nr=1__rho=0.3__ion=T', {}), '0.3')

    def test_missing_and_ambiguous_radius_do_not_choose_other_data(self):
        root, selected, keys, app, ui = self.automatic_radius_fixture()
        spectra = root['TGLF_scan']['scanResults_spectra']
        spectra['0.30000000'] = spectra[.3]
        spectra[.5001] = spectra.pop(.5)
        app.render_mode_cgyro_vs_tglf(selected)
        self.assertEqual(selected['TGLF']['rho_pair_flags'], dict.fromkeys(keys, {}))
        errors = state.selection_check(root)['errors']
        self.assertEqual(sum('唯一的同半径' in item for item in errors), 2)

    def test_reverse_auto_pairing_includes_only_same_radius_isotopes(self):
        root, selected, keys, app, ui = self.automatic_radius_fixture('TGLF_vs_CGYRO')
        run = root['CGYRO_scan']['RUN_DB']['run']
        extra = 'nr=2__rho=0.3__ion=D'
        run[extra] = copy.deepcopy(run[keys[0]])
        app.render_mode_tglf_vs_cgyro(selected)
        pairs, _, _, _ = series.read_settings(root, core.build_context(root), 'TGLF_vs_CGYRO')
        self.assertEqual(set(pairs[.3]), {keys[0], extra})
        self.assertEqual(pairs[.5], [keys[1]])
        self.assertFalse(any(name == 'CheckBox' and 'rho_pair_cfg' in args[0] for _, name, args, _ in ui.events))

    def test_explicit_old_manual_pairs_survive_and_can_switch_to_auto(self):
        root, selected, keys, app, ui = self.automatic_radius_fixture()
        selected['TGLF']['rho_pair_flags'] = {keys[0]: {'0.5': True}, keys[1]: {'0.3': True}}
        app.render_mode_cgyro_vs_tglf(selected)
        self.assertEqual(selected['radius_pairing'], 'manual')
        self.assertTrue(selected['TGLF']['rho_pair_flags'][keys[0]]['0.5'])
        selected['radius_pairing'] = 'auto'
        app.render_mode_cgyro_vs_tglf(selected)
        self.assertEqual(selected['TGLF']['rho_pair_flags'][keys[0]], {'0.3': True})

    def test_auto_pairing_rechecks_selected_source_after_saved_state_reopens(self):
        root, selected, keys, app, ui = self.automatic_radius_fixture()
        app.render_mode_cgyro_vs_tglf(selected)
        saved = json.loads(json.dumps(root['SETTINGS'], default=lambda value: value.tolist()))
        root['SETTINGS'] = saved
        selected = saved['PHYSICS']['CGYRO_vs_TGLF']
        root['TGLF_scan']['scanResults2D_spectra'] = {.5: {'A+B': {1.: {2.: {}}}}}
        selected['TGLF']['result_source'] = 'legacy:2D'
        app = modules['ui'].ComparisonUI(root, FakeUI(root))
        app.render_mode_cgyro_vs_tglf(selected)
        self.assertEqual(selected['TGLF']['rho_pair_flags'], {keys[0]: {}, keys[1]: {'0.5': True}})

    def test_no_overlap_missing_and_single_point_errors(self):
        out=core.cgyro_tglf_error([.1],[1.],[2.],[.3],[1.],[2.])
        self.assertTrue(np.all(np.isnan(out)))
        out=core.cgyro_tglf_error([.1],[1.],[2.],[.1],[2.],[4.])
        np.testing.assert_allclose(out,[[1.],[1.]])

    def test_ambiguous_reference_rejected_before_figure(self):
        state_=self.root['SETTINGS']['PHYSICS']['CGYRO_vs_TGLF']
        state_['plot']['error_flag']='CGYRO-TGLF'
        state_['TGLF']['selected_paras']['A']=[1.,2.]
        with self.assertRaisesRegex(ValueError,'reference'): modules['dispatch'].run_plot(self.root)
        self.assertFalse(Notebook.figures)

    def test_ky_zero_is_masked_without_warning_or_infinity(self):
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            ky,om,ga=core.prepare_spectrum_for_plot(np.array([0.,.2]),np.ones(2),np.ones(2),True)
        self.assertTrue(np.isnan(om[0]) and np.isnan(ga[0]))
        self.assertEqual(om[1],5.)

    def test_real_matplotlib_overlay_and_style(self):
        s=self.root['SETTINGS']['PHYSICS']['CGYRO_vs_TGLF']
        s['plot'].update(error_flag='No_error',comparison_layout='Overlay',divide_by_ky=False)
        s['style'].update(figure_width=11.,figure_height=6.,legend_font_size=8.,line_width=2.2)
        modules['dispatch'].run_plot(self.root)
        self.assertEqual(len(Notebook.figures),1)
        fig=Notebook.figures[0]
        self.assertEqual(len(fig.axes),2)
        np.testing.assert_allclose(fig.get_size_inches(),[11.,6.])
        self.assertEqual(len(fig.axes[0].lines),3)
        self.assertEqual(fig.axes[0].lines[0].get_linewidth(),2.2)
        previews=PREVIEWS; previews.mkdir(exist_ok=True)
        fig.savefig(previews/'spectra_overlay.png',dpi=130)

    def test_real_matplotlib_difference_panels(self):
        s=self.root['SETTINGS']['PHYSICS']['CGYRO_vs_TGLF']
        s['plot'].update(error_flag='CGYRO-TGLF',divide_by_ky=False)
        modules['dispatch'].run_plot(self.root)
        fig=Notebook.figures[0]
        self.assertEqual(len(fig.axes),4)
        self.assertEqual(len(fig.axes[1].lines),2)
        self.assertEqual(fig.axes[0].lines[0].get_color(),fig.axes[1].lines[0].get_color())
        fig.savefig(PREVIEWS/'model_difference.png',dpi=130)

    def test_outside_legend_toggle_and_callback_replacement(self):
        fig,axes=plt.subplots(2,1,figsize=(7,5))
        ctx={'style':{'legend_location':'outside'},'fs2':8}
        for ax in axes:
            ax.plot([0,1],[0,1],label='case A')
            modules['style'].finalize_axis_legend(ax,ctx)
        fig.tight_layout()
        modules['style'].finalize_axis_legend(axes[0],ctx)
        fig.canvas.draw()
        box=axes[0].get_legend().get_texts()[0].get_window_extent(fig.canvas.get_renderer())
        click=MouseEvent('button_press_event',fig.canvas,(box.x0+box.x1)/2,(box.y0+box.y1)/2,button=1)
        self.assertIsNone(click.inaxes)
        fig.canvas.callbacks.process('button_press_event',click)
        self.assertTrue(all(not ax.lines[0].get_visible() for ax in axes))
        fig.canvas.callbacks.process('button_press_event',click)
        self.assertTrue(all(ax.lines[0].get_visible() for ax in axes))

    def test_tglf_only_1d_spectrum_and_flux_plot(self):
        for target in ('Spectra','Flux'):
            root=fixture('TGLF_vs_TGLF')
            root['SETTINGS']['PHYSICS']['TGLF_vs_TGLF']['plot'].update(tglf_vs_tglf_mode=target,show_flux_spectra=False)
            self.render(root)
            modules['dispatch'].run_plot(root)
        self.assertGreaterEqual(len(Notebook.figures),2)
        self.assertTrue(any('not available' in text.get_text() for fig in Notebook.figures for ax in fig.axes for text in ax.texts))

    def test_ratio_keeps_each_indexed_grid_separate_and_accepts_blank_reference(self):
        # Same nominal axis and ky, different fixed radial grids. The linked
        # N_XI follows the axis and must not split either two-point curve.
        record = self.root['SETTINGS']['PHYSICS']['CGYRO_vs_TGLF']
        record['plot'].update(plot_mode='Plot γ/γ_ref', gamma_ref_value='')
        record['CGYRO'].update(selected_paras={'N_THETA': [24, 32]})
        axes = [dict(name='N_THETA', values=[24, 32], linked=[dict(name='N_XI', values=[48, 64])])]
        tasks, branch = {}, {}
        for radial, growth in ((16, [1., 2.]), (32, [10., 10.])):
            for theta, gamma in zip((24, 32), growth):
                point = f'grid{radial}_{theta}'
                path = ['N_THETA', str(theta), 'lin', '0.1']
                values = dict(N_THETA=theta, N_RADIAL=radial, N_XI=2 * theta, KY=.1)
                tasks[point] = dict(values=values, input_parameters=values,
                                    coordinate_path=path, result_path=path + [point])
                branch.setdefault(str(theta), {}).setdefault('lin', {}).setdefault('0.1', {})[point] = dict(
                    n_time=2, kyrhos=.1, freq=dict(omega=[[1., 1.]], gamma=[[gamma, gamma]]))
        self.root['CGYRO_scan']['RUN_DB']['run']['nr=2'] = {
            'N_THETA': branch, '__SCANS__': {'N_THETA': dict(info=dict(scan_axes=axes, scan_dimensions=1), tasks=tasks)}}
        modules['dispatch'].run_plot(self.root)
        lines = [line for fig in Notebook.figures for ax in fig.axes for line in ax.lines]
        for grid, expected in ((16, [1., 2.]), (32, [1., 1.])):
            matches = [line for line in lines if f'N_RADIAL={grid}' in line.get_label()]
            self.assertEqual(len(matches), 1)
            np.testing.assert_equal(matches[0].get_xdata(), [24., 32.])
            np.testing.assert_allclose(matches[0].get_ydata(), expected)
        self.assertTrue(any(line.get_label().startswith('TGLF') for line in lines))

    def test_blank_ratio_uses_first_selected_usable_reference_before_sorting(self):
        spectra = modules['spectra']
        curves = [dict(kind='CGYRO', para='A', value=x, ky=[.2], omega=[1.], gamma=[g])
                  for x, g in ((3., 0.), (2., 4.), (1., 2.))]
        x, ratio, ref = spectra._compute_gamma_ratio_for_group(curves, dict(gamma_ref_value=' '))
        self.assertEqual(ref, 2.)
        np.testing.assert_equal(x, [1., 2., 3.])
        np.testing.assert_allclose(ratio, [.5, 1., 0.])
        self.assertIsNone(spectra._compute_gamma_ratio_for_group(curves, dict(gamma_ref_value=3.)))
        self.assertNotEqual(spectra._gamma_ratio_group_key(dict(curves[0], scan_key='A+B'), {}),
                            spectra._gamma_ratio_group_key(dict(curves[0], scan_key='A+C'), {}))

    def test_main_ion_normalization_includes_last_adiabatic_ion_and_excludes_electrons(self):
        record = self.root['SETTINGS']['PHYSICS']['CGYRO_vs_TGLF']
        record['plot']['normalize_main_ion'] = True
        for node in self.root['CGYRO_scan']['RUN_DB']['run']['nr=2']['A'][1.]['lin'].values():
            node['input.cgyro.gen'] = dict(AE_FLAG=1, N_SPECIES=1, DENS_1=1., MASS_1=1.5, Z_1=1.)
        ctx = core.build_context(self.root)
        _, cg, _ = next(modules['dispatch'].collect_comparison_pages(self.root, ctx))
        self.assertAlmostEqual(cg[0]['ky'][0], .1 * np.sqrt(1.5))
        self.assertAlmostEqual(cg[0]['gamma'][0], -.15 * np.sqrt(1.5))
        card = dict(AE_FLAG=0, N_SPECIES=2, Z_1=-1., MASS_1=.00027, DENS_1=1.,
                    Z_2=2., MASS_2=4., DENS_2=.5)
        scaled = core.normalize_if_needed({'input.cgyro.gen': card}, .1, 1., 2., True)
        np.testing.assert_allclose(scaled, [.1, 2., 4.])
        with self.assertRaisesRegex(ValueError, 'normalization'):
            core.normalize_if_needed({}, .1, 1., 2., True)

    def test_surface_preserves_all_ky_samples_and_masks_unsampled_ranges(self):
        curves = [dict(varying_val=1., ky=[.2, .4], gamma=[20., 30.], omega=[-20., -30.]),
                  dict(varying_val=2., ky=[.1, .3, .8], gamma=[1., 3., 8.], omega=[-1., -3., -8.])]
        ky, _, omega, gamma = core.build_surface_from_curves(curves)
        np.testing.assert_allclose(ky, [.1, .2, .3, .4, .8])
        np.testing.assert_allclose(gamma[0], [np.nan, 20., 25., 30., np.nan])
        np.testing.assert_allclose(gamma[1], [1., 2., 3., 4., 8.])
        np.testing.assert_allclose(omega, -gamma)

    def test_gamma_ratio_independent_of_display_scaling(self):
        curves=[dict(kind='CGYRO',para='A',value=v,ky=np.array([.1,1.]),omega=np.ones(2),gamma=np.array(g))
                for v,g in [(1,[1.,2.]),(2,[2.,3.])]]
        ctx=core.build_context(self.root)
        ctx.update(gamma_ref_value='1',gamma_ref_mode='all ky')
        for d,d2 in ((False,False),(True,False),(False,True)):
            ctx.update(divide_by_ky=d,divide_by_ky2=d2)
            np.testing.assert_allclose(modules['spectra']._compute_gamma_ratio_for_group(curves,ctx)[1],[1.,1.5])

    def test_export_preserves_signed_data_and_existing_exports(self):
        ctx=core.build_context(self.root)
        pages=list(modules['dispatch'].collect_comparison_pages(self.root,ctx))
        with tempfile.TemporaryDirectory() as tmp:
            ctx['mode_state']['linear_export_dir']=tmp
            p1=Path(modules['dispatch'].export_comparison(self.root,ctx,pages))
            original=(p1/'spectra.csv').read_bytes()
            p2=Path(modules['dispatch'].export_comparison(self.root,ctx,pages))
            self.assertNotEqual(p1,p2)
            self.assertEqual(original,(p1/'spectra.csv').read_bytes())
            self.assertIn('-0.15',original.decode('utf-8-sig'))
            self.assertTrue((p2/'metadata.json').exists())

    def test_buttons_use_omfit_cache_and_restore_action_flags(self):
        app,ui=self.render()
        class Node:
            def plot(self): raise RuntimeError('synthetic failure')
            def reload(self): raise AssertionError('Must not discard editor changes')
        self.root['PLOTS']['CGYRO_vs_TGLF']=Node()
        app._select_export_directory=lambda *args: str(BASE)
        with self.assertRaisesRegex(RuntimeError,'synthetic'): app._export()
        self.assertFalse(app.state['comparison_export_now'])

    def test_compatibility_shortcut(self):
        root=fixture()
        root['GUIS']={'CGYRO_vs_TGLF':'unified'}
        ui=FakeUI(root)
        source=(MODULE/'GUIS/CGYRO_vs_CGYRO.py').read_text(encoding='utf-8')
        exec(compile(source,'shortcut','exec'),{'root':root,'OMFITx':ui})
        self.assertEqual(root['SETTINGS']['PHYSICS']['compare_mode'],'CGYRO_vs_CGYRO')
        self.assertTrue(any(name=='CompoundGUI' for _,name,_,_ in ui.events))

    def test_cgyro_self_comparison_without_adjusttext(self):
        root=fixture('CGYRO_vs_CGYRO')
        self.render(root)
        modules['cgyro'].run_plot(root)
        self.assertEqual(len(Notebook.figures),1)
        self.assertEqual(len(Notebook.figures[0].axes),4)

    def test_ky_only_checkbox_plots_full_spectrum_without_placeholder_value(self):
        from test_cgyro_ky_only import ky_case
        root = fixture('CGYRO_vs_CGYRO')
        source = root['CGYRO_scan']['RUN_DB']['run']['nr=2']['A'][1.]['lin']['0.1']
        root['CGYRO_scan']['RUN_DB']['run']['nr=2'] = ky_case(
            result_factory=lambda ky, grid: dict(source, kyrhos=ky))
        settings = root['SETTINGS']['PHYSICS']['CGYRO_vs_CGYRO']
        settings.update(selected_paras={'KY_ONLY': [.00471]},
                        cgyro_multi={'KY_ONLY': {'axis': 'DELTA_T', 'values': {'DELTA_T': []}}})
        _, ui = self.render(root)
        self.assertFalse(any(kind == 'Entry' and args[1] in ('KY_ONLY', 'DELTA_T')
                             for _, kind, args, _ in ui.events))
        modules['cgyro'].run_plot(root)
        self.assertEqual(len(Notebook.figures), 1)
        lines = Notebook.figures[0].axes[0].lines
        self.assertEqual(len(lines), 1)
        np.testing.assert_allclose(lines[0].get_xdata(), [-.2, .2, 1., 3., 23.])
        self.assertIn('KY_ONLY', lines[0].get_label())
        self.assertNotIn('KY_ONLY=', lines[0].get_label())
        self.assertNotIn('.00471', lines[0].get_label())

    def test_ky_only_grid_filter_reads_only_selected_payloads_in_both_plot_paths(self):
        from test_cgyro_ky_only import ky_case
        class Unread(dict):
            def get(self, *args):
                raise AssertionError('Unselected grid result was read')
            def __getitem__(self, key):
                raise AssertionError('Unselected grid result was read')
        source = self.root['CGYRO_scan']['RUN_DB']['run']['nr=2']['A'][1.]['lin']['0.1']
        case = ky_case((24, 32), result_factory=lambda ky, grid:
                       Unread() if grid == 24 else dict(source, kyrhos=ky))
        for mode in ('CGYRO_vs_CGYRO', 'CGYRO_vs_TGLF'):
            with self.subTest(mode=mode):
                root = fixture(mode)
                root['CGYRO_scan']['RUN_DB']['run']['nr=2'] = case
                settings = root['SETTINGS']['PHYSICS'][mode]
                if mode == 'CGYRO_vs_TGLF':
                    settings = settings['CGYRO']
                settings.update(selected_paras={'KY_ONLY': [0.]},
                                cgyro_multi={'KY_ONLY': dict(ky_only=True, values={'N_THETA': [32]})})
                if mode == 'CGYRO_vs_CGYRO':
                    ctx = modules['cgyro'].build_context(root)
                    items = modules['cgyro'].collect_plot_items(root, ctx)
                    self.assertEqual(len(items), 1)
                    ky = items[0]['series'][0]
                else:
                    ctx = core.build_context(root)
                    curves = series.collect_cgyro_curves('nr=2', [.3], 'run',
                        root['CGYRO_scan']['RUN_DB'], settings['selected_paras'], root, ctx)
                    self.assertEqual(len(curves), 1)
                    self.assertIn('KY_ONLY · N_THETA=32', curves[0]['label'])
                    ky = curves[0]['ky']
                np.testing.assert_allclose(ky, [-.2, .2, 1., 3., 23.])
                self.assertFalse(ctx['_diagnostics'])

    def test_tglf_2d_spectra_and_flux_use_selected_varying_axis(self):
        root=fixture('TGLF_vs_TGLF')
        tg=root['SETTINGS']['PHYSICS']['TGLF_vs_TGLF']['TGLF']
        tg.update(spectra_mode='2D', selected_paras_2d={'A+B':{'para1_values':[1.,3.],'para2_values':[2.,4.]}})
        settings=root['SETTINGS']['PHYSICS']['TGLF_vs_TGLF']['plot']
        for target in ('Spectra','Flux'):
            settings.update(tglf_vs_tglf_mode=target, tglf2d_x_axis='para1', show_flux_spectra=False)
            self.render(root)
            # Switching source intentionally clears selections for a previously unseen tree.
            tg.update(rho_selected=[.3], selected_paras_2d={'A+B':{'para1_values':[1.,3.],'para2_values':[2.,4.]}})
            modules['dispatch'].run_plot(root)
        self.assertGreaterEqual(len(Notebook.figures),2)
        spectral_labels=[line.get_label() for ax in Notebook.figures[0].axes for line in ax.lines]
        self.assertTrue(any('B=2' in label for label in spectral_labels),spectral_labels)
        flux_figure=Notebook.figures[-1]
        self.assertEqual(flux_figure.axes[0].get_xlabel(),'A')

    def test_tglf_3d_ragged_spectra_render_without_second_mode(self):
        root=fixture('TGLF_vs_TGLF')
        record=root['SETTINGS']['PHYSICS']['TGLF_vs_TGLF']
        record['TGLF'].update(spectra_mode='2D',selected_paras_2d={'A+B':{'para1_values':[1.,3.],'para2_values':[2.,4.]}})
        record['plot'].update(tglf2d_plot_mode='3D',tglf2d_x_axis='para2',show_flux_spectra=False)
        self.render(root)
        modules['dispatch'].run_plot(root)
        self.assertTrue(Notebook.figures)
        for fig in Notebook.figures: fig.canvas.draw()

    def test_runtime_globals_resolve_without_numpy_star(self):
        import builtins
        import symtable
        unresolved={}
        for name,module in modules.items():
            source=Path(module.__file__).read_text(encoding='utf-8')
            def visit(table):
                for symbol in table.get_symbols():
                    key=symbol.get_name()
                    if (symbol.is_global() and symbol.is_referenced() and key not in module.__dict__
                            and not hasattr(builtins,key) and key not in ('FigureNotebook','__class__')):
                        unresolved.setdefault(name,set()).add(key)
                for child in table.get_children(): visit(child)
            visit(symtable.symtable(source,module.__file__,'exec'))
        self.assertEqual(unresolved,{})

    def test_omfit_pylab_namespace_cannot_shadow_builtin_reductions(self):
        import builtins
        env={'min':np.min,'max':np.max,'all':np.all,'any':np.any,'sum':np.sum}
        source=Path(core.__file__).read_text(encoding='utf-8')
        exec(compile(source,core.__file__,'exec'),env)
        self.assertIs(env['max'],builtins.max)
        self.assertIs(env['all'],builtins.all)
        self.assertEqual(env['_tail_frequency_stats']([-3.,-1.],[-3.,-1.])[0],(-2.,1.,.5))

    def test_grid_toggle_is_effective(self):
        fig,ax=plt.subplots()
        ax.plot([0,1],[0,1])
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            modules['style'].apply_figure_layout(fig,{'style':{'show_grid':False}})
        self.assertFalse(any(line.get_visible() for line in ax.get_xgridlines()+ax.get_ygridlines()))

    def test_all_omfit_file_registrations_resolve_in_result_free_project(self):
        sys.path.insert(0, str(PROJECT / 'OMFITtemplates/LIB'))
        from OMFITlib_template_archive import parse_tree
        for row in parse_tree((PROJECT / 'OMFITsave.txt').read_bytes()):
            if row.ref:
                self.assertTrue((PROJECT / row.ref).exists(), row.ref)
        self.assertFalse((PROJECT / '__COMMANDBOX__').exists())
        self.assertFalse(list(PROJECT.rglob('*.npy')))

    def test_comparison_button_opens_sibling_module_with_its_own_library_scope(self):
        from unittest.mock import Mock
        root = fixture()
        ui = FakeUI(root)
        manager_gui = Mock()
        omfit = {'OMFITtemplates': {'GUIS': {'main': manager_gui}}}
        entry = (MODULE / 'GUIS/CGYRO_vs_TGLF.py').read_text(encoding='utf-8')
        exec(compile(entry, 'CGYRO_vs_TGLF.py', 'exec'), {'root': root, 'OMFITx': ui, 'OMFIT': omfit})
        buttons = [args for child in ui.children.values() for _, kind, args, _ in child.events
                   if kind == 'Button' and args[0] == '模板 / GitHub']
        self.assertEqual(len(buttons), len(state.MODES))
        buttons[0][1]()
        manager_gui.run.assert_called_once_with()

    def test_default_gui_handles_a_project_with_no_calculations(self):
        from unittest.mock import Mock
        settings = json.loads((MODULE / 'SettingsNamelist.txt').read_bytes())
        root = {'SETTINGS': settings, 'CGYRO_scan': {'RUN_DB': {}}, 'TGLF_scan': {}}
        ui = FakeUI(root)
        modules['ui'].ComparisonUI(root, ui).render(open_templates=Mock())
        report = state.selection_check(root)
        self.assertTrue(report['errors'])
        self.assertEqual(root['CGYRO_scan']['RUN_DB'], {})


if __name__=='__main__':
    (PREVIEWS).mkdir(exist_ok=True)
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(RefactorTest)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    report={'tests':result.testsRun,'passed':result.wasSuccessful(),
            'failures':[(str(case),text) for case,text in result.failures+result.errors]}
    print(json.dumps(report))
    raise SystemExit(not result.wasSuccessful())
