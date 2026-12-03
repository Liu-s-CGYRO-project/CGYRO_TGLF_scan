"""Native Tk editing, invalidation and lifetime contracts for lazy tab pages."""
from collections import Counter
import gc
import numpy as np
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch
import weakref

import test_gui_refresh_native as native
from OMFITlib_gui_deferred import TabPages
from OMFITlib_gui_layout import finish_gui_layout
import OMFITlib_gui_layout as layout_module
import OMFITlib_gui_fonts as fonts
import OMFITlib_gui_api as widgets

SOURCE = native.SOURCE


class NativeTabsTests(unittest.TestCase):
    def setUp(self):
        source = patch.object(native, 'SOURCE', SOURCE)
        source.start()
        self.addCleanup(source.stop)
        self.host = native.NativeTkRefreshTests()
        self.addCleanup(self.host.doCleanups)
        font = patch.object(fonts, 'font_family', lambda *args, **kwargs: 'DejaVu Sans')
        font.start()
        self.addCleanup(font.stop)
        self.host.setUp()
        # A recording Mock retains destroyed widgets in its call history.
        # This lifetime test needs a non-recording font adapter.
        style = patch.object(widgets, 'style_widget', lambda *args, **kwargs: None)
        style.start()
        self.addCleanup(style.stop)
        self.addCleanup(self.host.tearDown)
        self.addCleanup(self.host.drain)
        native.native_definitions(SOURCE / 'omfit_classes/OMFITx.py',
            {'Tab', 'Label', '_Label', 'same_row', 'CompoundGUI'}, self.host.api.__dict__)
        self.counts = Counter()
        self.state = dict(page='edit')
        self.values = []
        self.render_fails = False

    def build(self):
        def page(key):
            self.counts[key] += 1
            if key == 'edit':
                self.combo = self.ui.ComboBox("root['mode']", ['spectra', 'ballooning'], updateGUI=True)
                self.entry = self.ui.Entry("root['number']", updateGUI=False)
            else:
                self.values.append(self.host.tree['number'])
                self.ui.Label(str(self.host.tree['number']))
            if self.render_fails:
                raise ValueError('synthetic render failure')
        def render(ui):
            self.ui = ui
            self.header = ui.Label('Header')
            self.pages = TabPages(ui, dict(edit='Edit', run='Run'), self.state, 'page', page)
            ui.Tab('')
            self.footer = ui.Button('Action', lambda: None, updateGUI=True)
            finish_gui_layout(self.header, ui)
        self.host.render(render)

    def select(self, page):
        self.pages.select(page)
        self.host.root.update()
        self.host.drain()

    def commit(self, text):
        self.entry.delete(0, 'end')
        self.entry.insert(0, text)
        self.entry.bind('<<TestCommit>>', self.entry.bind('<Return>'))
        self.entry.event_generate('<<TestCommit>>')
        self.host.drain()

    def test_hidden_tabs_are_lazy_and_switch_preserves_uncommitted_text(self):
        self.build()
        self.assertEqual(self.counts, dict(edit=1))
        entry = self.entry
        entry.delete(0, 'end')
        entry.insert(0, '123')
        for page in ('run', 'edit', 'run', 'edit'):
            self.select(page)
        self.assertEqual(self.counts, dict(edit=1, run=1))
        self.assertIs(self.entry, entry)
        self.assertEqual(entry.get(), '123')
        self.assertEqual(self.host.updates, [])

    def test_committed_no_redraw_entry_invalidates_previous_run_preview(self):
        self.build()
        self.select('run')
        self.select('edit')
        entry, header = self.entry, self.header
        self.commit('39')
        self.assertEqual(self.host.tree['number'], 39)
        self.assertIs(self.entry, entry)
        self.assertEqual(self.counts, dict(edit=1, run=1))
        self.select('run')
        self.assertEqual(self.values, [12.0, 39])
        self.assertEqual(self.counts, dict(edit=1, run=2))
        self.assertIs(self.header, header)
        self.assertEqual(self.host.updates, [])

    def test_tglf_axis_changes_and_presets_refresh_only_the_active_parameter_section(self):
        from test_tglf_parameters import UnreadResults
        from OMFITlib_tglf_workbench import initialize
        from OMFITlib_tglf_workbench_ui import TGLFWorkbench
        self.host.tree.update(SETTINGS={'WORKBENCH': {}}, TGLF_scan={
            'TGLF': {'FILES': {'input.tglf': dict(NS=2, SAT_RULE=0, RLTS_1=4.)}},
            'RUN_DB': UnreadResults(old=UnreadResults())})
        settings, _ = initialize(self.host.tree)
        settings.update(source='current', mode='1d', parameter1='SAT_RULE', value_mode1='list', values1=[0, 1])
        def render(ui):
            self.ui = ui
            self.header = ui.Label('Header')
            self.page_controls = {}
            for kind in ('Entry', 'ComboBox', 'CheckBox'):
                constructor = getattr(ui, kind)
                def capture(path, *args, constructor=constructor, **kwargs):
                    widget = constructor(path, *args, **kwargs)
                    self.controls[path] = widget
                    return widget
                setattr(ui, kind, capture)
            view = SimpleNamespace(root=self.host.tree, actions=SimpleNamespace(factory=dict), ui=ui,
                prefix="root['SETTINGS']['WORKBENCH']", label=ui.Label, cgyro_checkbox=lambda *args: None)
            workbench = TGLFWorkbench(view)
            def page(key):
                self.counts[key] += 1
                self.controls = self.page_controls[key] = {}
                workbench.load_selection()
                if key == 'compact':
                    workbench.preset_controls(workbench.source)
                    workbench.parameter_field('SAT_RULE', workbench.source, 'SAT_RULE')
                else:
                    (workbench.scan_settings if key == 'edit' else workbench.parameters)()
            self.pages = TabPages(ui, dict(edit='Scan', run='Parameters', compact='Input preparation'), self.state, 'page', page)
        self.host.render(render)
        header = self.header
        prefix = "root['SETTINGS']['WORKBENCH']['tglf']"
        self.select('run')
        self.assertNotIn(prefix + "['parameters']['SAT_RULE']['value']", self.page_controls['run'])
        self.select('edit')
        combo = self.page_controls['edit'][prefix + "['parameter1']"]
        combo.set('KYGRID_MODEL')
        combo.event_generate('<<ComboboxSelected>>')
        self.host.drain()
        self.select('run')
        self.assertIn(prefix + "['parameters']['SAT_RULE']['value']", self.page_controls['run'])
        self.assertNotIn(prefix + "['parameters']['KYGRID_MODEL']['value']", self.page_controls['run'])
        combo = self.page_controls['run'][prefix + "['scenario']"]
        for name in ('Kim（JET）', 'Di Siena（ITER）', 'Najlaoui（JET）'):
            self.assertIn(name, combo.cget('values'))
        combo.set('Kim（JET）')
        combo.event_generate('<<ComboboxSelected>>')
        self.host.drain()
        self.assertEqual(settings['parameters']['FILTER']['value'], 2.)
        self.select('compact')
        combo = self.page_controls['compact'][prefix + "['scenario']"]
        self.assertEqual(combo.get(), 'Kim（JET）')
        combo.set('Najlaoui（JET）')
        combo.event_generate('<<ComboboxSelected>>')
        self.host.drain()
        self.assertEqual(settings['parameters']['FILTER']['value'], -1.5)
        self.select('run')  # Reuse the mounted editor after building the other preset menu.
        self.assertEqual(self.page_controls['run'][prefix + "['scenario']"].get(), 'Najlaoui（JET）')
        entry = self.page_controls['run'][prefix + "['parameters']['SAT_RULE']['value']"]
        self.assertEqual(entry.get(), '2')
        before = self.counts.copy()
        entry.delete(0, 'end')
        entry.insert(0, '3')
        self.host.submit_entry(entry)
        self.host.drain()
        self.assertEqual(settings['parameters']['SAT_RULE']['value'], 3)
        self.assertEqual(self.page_controls['run'][prefix + "['scenario']"].get(), '自定义')
        self.assertEqual(self.counts, before)
        self.select('edit')
        mode = self.page_controls['edit'][prefix + "['mode']"]
        mode.set('预设扫描')
        mode.event_generate('<<ComboboxSelected>>')
        self.host.drain()
        flag = prefix + "['scan_presets']['kim_jet']"
        self.assertNotIn(prefix + "['parameter1']", self.page_controls['edit'])
        self.page_controls['edit'][flag][0].event_generate('<ButtonRelease-1>')
        self.host.drain()
        self.assertFalse(settings['scan_presets']['kim_jet'])
        self.select('run')
        self.assertIn(flag, self.page_controls['run'])
        self.assertNotIn(prefix + "['scenario']", self.page_controls['run'])
        self.select('edit')
        mode = self.page_controls['edit'][prefix + "['mode']"]
        mode.set('一维参数扫描')
        mode.event_generate('<<ComboboxSelected>>')
        self.host.drain()
        self.select('run')
        self.assertEqual(self.page_controls['run'][prefix + "['scenario']"].get(), '自定义')
        self.assertIs(self.header, header)
        self.assertEqual(self.host.updates, [])

    def test_tglf_logical_axes_follow_native_parameter_and_dimension_selections(self):
        from OMFITlib_tglf_workbench import initialize, plan
        from OMFITlib_tglf_workbench_ui import TGLFWorkbench
        self.host.tree.update(SETTINGS={'WORKBENCH': {}}, TGLF_scan={
            'TGLF': {'FILES': {'input.tglf': dict(NS=2, USE_BPAR=False, USE_MHD_RULE=False)}}})
        settings, _ = initialize(self.host.tree)
        settings.update(source='current', mode='1d', parameter1='USE_BPAR', value_mode1='range',
                        scan_start1=0, scan_end1=1, scan_count1=2,
                        parameter2='USE_MHD_RULE', value_mode2='factor',
                        parameter3='USE_BPER', value_mode3='factor')
        prefix = "root['SETTINGS']['WORKBENCH']['tglf']"
        def render(ui):
            self.header = ui.Label('Header')
            self.controls = {}
            for kind in ('Entry', 'ComboBox'):
                constructor = getattr(ui, kind)
                def capture(path, *args, constructor=constructor, **kwargs):
                    control = constructor(path, *args, **kwargs)
                    self.controls[path] = control
                    return control
                setattr(ui, kind, capture)
            view = SimpleNamespace(root=self.host.tree, actions=SimpleNamespace(factory=dict), ui=ui,
                prefix="root['SETTINGS']['WORKBENCH']", label=ui.Label, cgyro_checkbox=lambda *args: None)
            self.workbench = TGLFWorkbench(view)
            def page(key):
                self.workbench.load_selection()
                if key == 'edit':
                    self.controls = {}
                    self.workbench.scan_settings()
                else:
                    ui.Label('Run preview')
            self.pages = TabPages(ui, dict(edit='Scan', run='Run'), self.state, 'page', page)
        self.host.render(render)
        header = self.header
        def choose(key, value):
            combo = self.controls[prefix + "[{!r}]".format(key)]
            combo.set(value)
            combo.event_generate('<<ComboboxSelected>>')
            self.host.drain()
        def check_axis(index):
            suffix = str(index)
            self.assertEqual(self.controls[prefix + "['value_mode" + suffix + "']"].get(), '实际值范围')
            self.assertNotIn('原值倍数', self.controls[prefix + "['value_mode" + suffix + "']"].cget('values'))
            for key, expected in (('start', '0'), ('end', '1'), ('count', '2')):
                self.assertEqual(self.controls[prefix + "['scan_" + key + suffix + "']"].get(), expected)
        choose('mode', '二维参数扫描')
        check_axis(1)
        check_axis(2)
        self.assertEqual(plan(self.host.tree, settings)['total'], 4)
        choose('parameter2', 'BETAE')
        self.assertIn('原值倍数', self.controls[prefix + "['value_mode2']"].cget('values'))
        choose('value_mode2', '原值倍数')
        for key, value in (('scan_start2', '3'), ('scan_end2', '7'), ('scan_count2', '5')):
            entry = self.controls[prefix + "[{!r}]".format(key)]
            entry.delete(0, 'end')
            entry.insert(0, value)
            self.host.submit_entry(entry)
            self.host.drain()
        choose('parameter2', 'USE_MHD_RULE')
        check_axis(1)
        check_axis(2)
        choose('mode', '三维参数扫描')
        check_axis(3)
        self.assertEqual(plan(self.host.tree, settings)['total'], 8)
        choose('value_mode2', '指定数值列表')
        entry = self.controls[prefix + "['values2']"]
        entry.delete(0, 'end')
        entry.insert(0, '[1]')
        self.host.submit_entry(entry)
        self.host.drain()
        self.select('run')
        self.select('edit')
        self.assertEqual(self.controls[prefix + "['value_mode2']"].get(), '指定数值列表')
        self.assertEqual(plan(self.host.tree, settings)['axes'][1]['values'], [True])
        self.assertIs(self.header, header)
        self.assertEqual(self.host.updates, [])

    def test_combo_only_rebuilds_edit_section_and_layout_does_not_accumulate(self):
        self.build()
        header, footer, notebook = self.header, self.footer, self.pages.notebook
        layout = header.master.master._cgyro_gui_layout
        old_entry = weakref.ref(self.entry)
        for index in range(12):
            self.combo.set('ballooning' if index % 2 == 0 else 'spectra')
            self.combo.event_generate('<<ComboboxSelected>>')
            self.host.drain(3)
        self.assertEqual(self.counts, dict(edit=13))
        self.assertIs(self.header, header)
        self.assertIs(self.footer, footer)
        self.assertIs(self.pages.notebook, notebook)
        self.assertEqual(self.host.updates, [])
        self.assertTrue(all(w.winfo_exists() for w in layout.labels + layout.panels + layout.notebooks))
        gc.collect()
        self.assertIsNone(old_entry())
        self.assertLess(len(layout.panels), 15)
        self.assertLess(len(self.host.root.tk.call('after', 'info')), 6)

    def build_parameter_table(self):
        from test_tglf_parameters import UnreadResults
        from OMFITlib_tglf_workbench import initialize
        from OMFITlib_tglf_workbench_ui import TGLFWorkbench
        self.host.tree.update(SETTINGS={'WORKBENCH': {}}, TGLF_scan={
            'TGLF': {'FILES': {'input.tglf': dict(NS=7, Q_LOC=2.)}},
            'RUN_DB': UnreadResults(old=UnreadResults())})
        self.settings, _ = initialize(self.host.tree)
        self.settings.update(source='current', mode='single', parameter_group='all')
        def render(ui):
            self.ui = ui
            self.header = ui.Label('Header')
            self.fields = {}
            for kind in ('Entry', 'ComboBox'):
                constructor = getattr(ui, kind)
                def capture(path, *args, constructor=constructor, **kwargs):
                    control = constructor(path, *args, **kwargs)
                    self.fields[path] = control
                    return control
                setattr(ui, kind, capture)
            view = SimpleNamespace(root=self.host.tree, actions=SimpleNamespace(factory=dict), ui=ui,
                prefix="root['SETTINGS']['WORKBENCH']", label=ui.Label, cgyro_checkbox=lambda *args: None)
            self.workbench = TGLFWorkbench(view)
            def page(key):
                self.counts[key] += 1
                if key == 'edit':
                    self.workbench.load_selection()
                    self.workbench.parameters()
                else:
                    self.values.append(self.settings['parameters'].get('Q_LOC', {}).get('value', 2.))
                    ui.Label('Run preview')
            self.pages = TabPages(ui, dict(edit='Parameters', run='Run'), self.state, 'page', page)
            ui.Tab('')
            finish_gui_layout(self.header, ui)
        self.host.render(render)
        self.table = self.workbench.parameter_list
        self.tree_events = []
        self.host.root.bind('<<update_treeGUI>>', lambda event: self.tree_events.append('tree'), add='+')

    def test_plain_live_search_coalesces_and_only_replaces_matching_rows(self):
        from OMFITlib_gui_controls import SEARCH_DELAY_MS
        self.build_parameter_table()
        table, header = self.table, self.header
        body = table.section.frame
        with patch.object(self.workbench, 'parameter_rows', wraps=self.workbench.parameter_rows) as render, \
                patch('OMFITlib_tglf_workbench_ui.parameter_catalog', side_effect=AssertionError('catalog reread')):
            table.group.set('常用参数')
            for value in ('Q', 'Q_', 'Q_L', 'Q_LOC'):
                table.query.set(value)
            self.assertIs(table.section.frame, body)
            self.host.drain(SEARCH_DELAY_MS + 30)
            self.assertEqual(render.call_count, 1)
            self.assertEqual(table.names, ['Q_LOC'])
            self.assertEqual(self.settings['search'], 'Q_LOC')
            self.assertTrue(table.search.winfo_exists())
            body = table.section.frame
            table.query.set('  q_loc  ')
            table.flush()
            self.assertIs(table.section.frame, body)
            self.assertEqual(render.call_count, 1)
            table.query.set('安全因子 绝对')
            table.flush()
            self.assertEqual(table.names, ['Q_LOC'])
        self.assertIs(self.header, header)
        self.assertEqual(self.counts, dict(edit=1))
        self.assertEqual(self.tree_events, [])
        self.assertEqual(self.host.updates, [])

    def test_filtered_native_parameter_commit_keeps_editor_and_invalidates_run_only(self):
        self.build_parameter_table()
        self.table.query.set('Q_LOC')
        self.table.flush()
        self.select('run')
        self.select('edit')
        table, header = self.table, self.header
        body = table.section.frame
        path = "root['SETTINGS']['WORKBENCH']['tglf']['parameters']['Q_LOC']['value']"
        entry = self.fields[path]
        entry.delete(0, 'end')
        entry.insert(0, '3.5')
        self.host.submit_entry(entry)
        self.host.drain()
        self.assertEqual(self.settings['parameters']['Q_LOC'], dict(value=3.5, enabled=True))
        self.assertIs(table.section.frame, body)
        self.assertIs(self.fields[path], entry)
        self.assertEqual(self.workbench.preset_combo.get(), '自定义')
        self.assertEqual(self.tree_events, [])
        self.assertEqual(self.host.updates, [])
        self.assertEqual(self.counts, dict(edit=1, run=1))
        self.select('run')
        self.assertEqual(self.values, [2., 3.5])
        self.assertIs(self.header, header)

    def test_all_parameters_reachable_with_bounded_widgets_and_correct_native_context(self):
        from OMFITlib_gui_controls import PARAMETER_PAGE_SIZE
        self.build_parameter_table()
        found, table = set(), self.table
        # Construction globals can belong to a different GUI when paging.
        self.host.api._aux['parentGUI'] = self.host.other.top
        while True:
            found.update(table.visible_names())
            self.assertLessEqual(len(table.visible_names()), PARAMETER_PAGE_SIZE)
            if table.following.instate(['disabled']):
                break
            table.following.invoke()
            self.host.drain(2)
        self.assertEqual(found, set(table.names))
        self.assertIn('SHAPE_S_SIN6', found)
        self.assertIn('RLTS_7', found)
        self.assertIs(self.host.api._aux['parentGUI'], self.host.other.top)
        self.assertEqual(self.tree_events, [])
        self.assertEqual(self.host.updates, [])

    def test_reset_filtered_parameter_updates_mounted_preset_without_header_redraw(self):
        self.build_parameter_table()
        table, header = self.table, self.header
        table.query.set('Q_LOC')
        table.flush()
        combo = self.workbench.preset_combo
        self.assertEqual(combo.get(), '沿用当前设置')
        self.host.button(table.section.frame, '沿用输入').invoke()
        self.host.drain(300)
        self.assertEqual(combo.get(), '自定义')
        self.assertIs(self.header, header)
        self.assertIs(self.workbench.preset_combo, combo)
        self.assertEqual(self.counts, dict(edit=1))
        self.assertEqual(self.tree_events, [])
        self.assertEqual(self.host.updates, [])

    def test_search_timer_cancelled_when_page_is_destroyed(self):
        from OMFITlib_gui_controls import SEARCH_DELAY_MS
        self.build_parameter_table()
        table = self.table
        table.query.set('WIDTH')
        self.assertIsNotNone(table.pending)
        self.host.owner.top.destroy()
        self.assertIsNone(table.pending)
        self.assertEqual(self.settings['search'], 'WIDTH')
        self.host.drain(SEARCH_DELAY_MS + 20)

    def test_search_state_writes_are_coalesced_and_hidden_page_remembers_pending_text(self):
        self.build_parameter_table()
        writes = []
        class State(dict):
            def __setitem__(self, key, value):
                if key == 'search':
                    writes.append(value)
                super().__setitem__(key, value)
        table = self.table
        table.state = State(self.settings)
        for text in ('W', 'WI', 'WID', 'WIDTH'):
            table.query.set(text)
        self.assertEqual(writes, [])
        table.flush()
        table.flush()
        self.assertEqual(writes, ['WIDTH'])
        table.query.set('Q_LOC')
        self.pages.select('run')
        self.host.root.update()
        self.assertEqual(table.state['search'], 'Q_LOC')
        self.assertEqual(writes, ['WIDTH', 'Q_LOC'])
        self.assertEqual(self.tree_events, [])
        self.assertEqual(self.host.updates, [])

    def test_error_details_capture_only_the_named_record_without_tree_refresh(self):
        import OMFITlib_project_ui as project_ui
        from OMFITlib_project import ERROR_NOTICE_SUFFIX
        class Records(dict):
            def __iter__(self):
                raise AssertionError('history scanned')
            def values(self):
                raise AssertionError('history scanned')
        records = Records(chosen=dict(title='Chosen action', error='First line\nComplete diagnostic'),
                          unrelated=object())
        state = dict(message='Operation failed' + ERROR_NOTICE_SUFFIX, message_record_id='chosen')
        actions = SimpleNamespace(root={'PROJECT_STATE': {'activity': records}}, settings=state)
        self.host.render(lambda ui: project_ui.ProjectUI(actions, ui).show_message())
        self.assertEqual(state['message'], '')
        self.assertNotIn('message_record_id', state)
        records['chosen']['error'] = 'Later error'
        with patch.object(project_ui, 'show_help') as details:
            self.host.button(self.host.owner.top, '查看详情').invoke()
        self.assertEqual(details.call_args.args[1], 'Chosen action\n\nFirst line\nComplete diagnostic')
        self.assertEqual(self.host.updates, [])

    def build_cgyro_parameter_table(self):
        from test_tglf_parameters import UnreadResults
        from OMFITlib_project import ProjectActions
        from OMFITlib_workbench_cgyro_ui import CgyroPage
        native.native_definitions(SOURCE / 'omfit_classes/OMFITx.py', {'Separator'}, self.host.api.__dict__)
        self.settings = dict(cgyro_radii={'current': True}, cgyro_advanced=False,
            cgyro_parameter_catalog_revision=1, cgyro_parameter_group='common', cgyro_parameter_search='')
        node = dict(SETTINGS=dict(PHYSICS=dict(restart_mode=0, scale_time_with_ky=False), SETUP=dict(idimrun=0)),
            INPUTS={'input.cgyro': dict(CUSTOM_NUMBER=2.)}, RUN_DB=UnreadResults(old=UnreadResults()))
        self.host.tree.update(SETTINGS={'WORKBENCH': self.settings}, CGYRO_scan=node)
        actions = ProjectActions.__new__(ProjectActions)
        actions.root, actions.settings, actions.factory = self.host.tree, self.settings, dict
        view = CgyroPage()
        view.root, view.settings, view.actions = self.host.tree, self.settings, actions
        view.prefix = "root['SETTINGS']['WORKBENCH']"
        view.cgyro_checkbox = lambda *args: None
        rows = [dict(key='current', nr=1, path=('CGYRO_scan', 'INPUTS', 'input.cgyro'))]
        self.fields = {}
        def render(ui):
            view.ui, view.label = ui, ui.Label
            self.header = ui.Label('CGYRO parameters')
            constructor = ui.Entry
            def capture(path, *args, **kwargs):
                widget = constructor(path, *args, **kwargs)
                self.fields[path] = widget
                return widget
            ui.Entry = capture
            def page(key):
                self.counts[key] += 1
                if key == 'edit':
                    view.render_cgyro_parameters(node, rows)
                else:
                    self.values.append(node['SETTINGS']['PHYSICS']['fixed_parameters']['CUSTOM_NUMBER']['value'])
                    ui.Label('Run preview')
            self.pages = TabPages(ui, dict(edit='Parameters', run='Run'), self.state, 'page', page)
            ui.Tab('')
            finish_gui_layout(self.header, ui)
        self.host.render(render)
        return view, node

    def test_cgyro_parameter_search_and_commit_use_local_native_controls(self):
        view, node = self.build_cgyro_parameter_table()
        table, header, events = view.cgyro_parameter_list, self.header, []
        self.host.root.bind('<<update_treeGUI>>', lambda event: events.append('tree'), add='+')
        self.assertNotIn('CUSTOM_NUMBER', table.names)
        with patch('OMFITlib_workbench_cgyro_ui.parameter_catalog', side_effect=AssertionError('catalog reread')):
            parameter_body = table.section.frame
            toggle = next(widget for widget in self.host.descendants(self.host.owner.top)
                          if isinstance(widget, native.ttk.Checkbutton)
                          and widget.cget('text') == '按 ky 缩放时间')
            self.host.invoke(lambda: toggle.event_generate('<ButtonRelease-1>'))
            self.host.drain(60)
            self.assertTrue(node['SETTINGS']['PHYSICS']['scale_time_with_ky'])
            self.assertIs(table.section.frame, parameter_body)
            table.query.set('custom_number')
            table.flush()
            self.assertEqual(table.names, ['CUSTOM_NUMBER'])
            self.select('run')
            self.select('edit')
            body = table.section.frame
            path = "root['CGYRO_scan']['SETTINGS']['PHYSICS']['fixed_parameters']['CUSTOM_NUMBER']['value']"
            entry = self.fields[path]
            entry.delete(0, 'end')
            entry.insert(0, '3.5')
            self.host.submit_entry(entry)
            self.host.drain()
            self.assertEqual(node['SETTINGS']['PHYSICS']['fixed_parameters']['CUSTOM_NUMBER'], dict(value=3.5, enabled=True))
            self.assertIs(table.section.frame, body)
            self.select('run')
        self.assertEqual(self.values, [2., 3.5])
        self.assertEqual(self.counts, dict(edit=1, run=2))
        self.assertIs(self.header, header)
        self.assertEqual(events, [])
        self.assertEqual(self.host.updates, [])

    def test_cgyro_clearing_search_restores_mapped_parameter_rows(self):
        view, _ = self.build_cgyro_parameter_table()
        table, header = view.cgyro_parameter_list, self.header
        table.group.set('全部参数')
        table.filter()
        initial = list(table.names)
        prefix = "root['CGYRO_scan']['SETTINGS']['PHYSICS']['fixed_parameters']"
        with patch('OMFITlib_workbench_cgyro_ui.parameter_catalog', side_effect=AssertionError('catalog reread')):
            for query in ('N_THETA', '', 'NO_SUCH_PARAMETER', '', 'FIELD', ''):
                table.query.set(query)
                table.flush()
                self.host.drain()
                if not query:
                    self.assertEqual(table.names, initial)
                for name in table.visible_names():
                    entry = self.fields[prefix + '[' + repr(name) + "][" + repr('value') + ']']
                    with self.subTest(query=query, name=name):
                        self.assertTrue(entry.winfo_exists())
                        self.assertEqual(entry.master.master.winfo_manager(), 'grid')
                if table.visible_names():
                    first = self.fields[prefix + '[' + repr(table.visible_names()[0]) + "][" + repr('value') + ']']
                    self.assertTrue(first.winfo_ismapped())
        self.assertIs(self.header, header)
        self.assertEqual(self.counts, dict(edit=1))
        self.assertEqual(self.host.updates, [])

    def test_tglf_clear_search_restores_group_and_paging_without_redrawing_tabs(self):
        self.build_parameter_table()
        table, header, toolbar, notebook = self.table, self.header, self.table.toolbar, self.pages.notebook
        initial = list(table.names)
        table.move(1)
        self.assertEqual(table.page, 1)
        with patch('OMFITlib_tglf_workbench_ui.parameter_catalog', side_effect=AssertionError('catalog reread')):
            table.query.set('NO_SUCH_PARAMETER')
            table.flush()
            self.assertEqual(table.names, [])
            table.query.set('')
            table.flush()
            self.host.drain()
            self.assertEqual(table.names, initial)
            self.assertEqual(table.page, 0)
            path = "root['SETTINGS']['WORKBENCH']['tglf']['parameters']['SAT_RULE']['value']"
            self.assertTrue(self.fields[path].winfo_ismapped())
        self.assertIs(self.header, header)
        self.assertIs(table.toolbar, toolbar)
        self.assertIs(self.pages.notebook, notebook)
        self.assertEqual(self.counts, dict(edit=1))
        self.assertEqual(self.tree_events, [])
        self.assertEqual(self.host.updates, [])

    def test_clear_search_deferred_by_save_finishes_when_returning_to_parameter_tab(self):
        view, _ = self.build_cgyro_parameter_table()
        table = view.cgyro_parameter_list
        table.query.set('NO_SUCH_PARAMETER')
        table.flush()
        self.host.api.OMFITaux['GUI'].lockSave = True
        table.query.set('')
        table.flush()
        self.assertIsNotNone(table.section.pending)
        self.select('run')
        self.host.api.OMFITaux['GUI'].lockSave = False
        self.host.drain(120)
        self.assertFalse(table.section.built)
        self.select('edit')
        self.assertTrue(table.section.built)
        path = "root['CGYRO_scan']['SETTINGS']['PHYSICS']['fixed_parameters']['DELTA_T']['value']"
        self.assertTrue(self.fields[path].winfo_ismapped())
        self.assertEqual(self.counts, dict(edit=1, run=1))
        self.assertEqual(self.host.updates, [])

    def test_clearing_search_during_local_row_build_uses_latest_selection(self):
        """Native widget construction may service another queued Tk callback."""
        view, _ = self.build_cgyro_parameter_table()
        table = view.cgyro_parameter_list
        original, drawn = table.render, []
        def render(names):
            drawn[:] = names
            if not names:
                table.query.set('')
                table.filter()
            original(names)
        table.render = render
        table.query.set('NO_SUCH_PARAMETER')
        table.flush()
        self.host.drain(60)
        self.assertEqual(drawn, table.visible_names())
        self.assertEqual(self.host.updates, [])

    def test_action_still_rebuilds_owner_header_and_remembers_selected_tab(self):
        self.build()
        self.select('run')
        old = self.header
        self.host.invoke(self.footer.invoke)
        self.host.drain()
        self.assertEqual(self.host.updates, [('owner', False)])
        self.assertFalse(old.winfo_exists())
        self.assertEqual(self.state['page'], 'run')
        self.assertEqual(self.pages.notebook.index('current'), 1)

    def test_full_redraw_does_not_use_layout_left_on_persistent_content(self):
        self.build()
        content, anchor = self.header.master.master, self.header
        # Native GUI.update destroys the children but keeps this frame
        # and its Python attributes, including an older layout object.
        # Do not supply prune: pre-1.24.23 objects have no such method.
        legacy = SimpleNamespace(anchor=anchor, _cancel_scroll=lambda: None)
        content._cgyro_gui_layout = legacy
        self.host.owner.update()
        self.host.root.update()
        self.assertFalse(anchor.winfo_exists())
        self.assertIs(self.header.master.master, content)
        self.assertIsNot(content._cgyro_gui_layout, legacy)
        self.assertIs(content._cgyro_gui_layout.anchor, self.header)
        self.assertTrue(self.entry.winfo_exists())

    def test_nested_cgyro_scan_opens_without_configure_column_oscillation(self):
        """Opening a saved scan must leave native update_idletasks promptly.

        The row's own requested width changes when its column count changes.
        A Configure handler that regrids synchronously can therefore alternate
        forever before the native launcher has even shown the window.
        """
        import test_cgyro_storage  # Isolated file-reader host, no solver or OMFIT startup.
        import test_project as project_fixture
        from OMFITlib_project import ProjectActions
        from OMFITlib_project_ui import ProjectUI

        class UnreadResults(dict):
            def __getitem__(self, key):
                raise AssertionError('Opening a scan inspected result data')
            def __iter__(self):
                raise AssertionError('Opening a scan traversed result data')
            keys = values = items = __iter__

        root = project_fixture.fixture()
        root['SETTINGS'].setdefault('WORKBENCH', {}).update(dict(
            page='cgyro', cgyro_main_tab='input', cgyro_scan_page='settings',
            cgyro_source_mode='generated', cgyro_ion_mode='custom',
            cgyro_ion_cases=dict(BASE=False, H=False, D=False, T=True)))
        root['Transfer_tool']['OUTPUTS']['Profiles_gen'] = {
            'input.cgyro_' + str(i): project_fixture.cgyro() for i in range(1, 4)}
        node = root['CGYRO_scan']
        node['RUN_DB'] = UnreadResults()
        node['SETTINGS']['SETUP']['idimrun'] = 2
        node['SETTINGS']['PHYSICS']['2d'].update(dict(
            Para_x='BETAE_UNIT', Para_y='N_XI', Range_x=[.0001],
            Range_y=np.linspace(2., 11., 20)))
        self.host.tree.clear()
        self.host.tree.update(root)
        native.native_definitions(SOURCE / 'omfit_classes/OMFITx.py',
                                  {'Separator', 'TitleGUI'}, self.host.api.__dict__)

        class ChildGUI:
            def __run__(self, workbench, **kwargs):
                return workbench.render_cgyro_scan_tabs()
        self.host.tree['GUIS']['CGYRO_controls'] = ChildGUI()
        python_host = ModuleType('omfit_classes.omfit_python')
        python_host.OMFITpythonGUI = ChildGUI
        font_host = ModuleType('utils_widgets')
        font_host.OMFITfont = lambda *args: 'TkDefaultFont'
        actions = ProjectActions(self.host.tree)
        column_changes, views = Counter(), []
        original = layout_module.NativeLayout._row

        def bounded_reflow(layout, frame, items):
            # A regression must fail rather than hang the test process in Tk.
            if column_changes[frame] < 12:
                previous = getattr(frame, '_cgyro_columns', None)
                result = original(layout, frame, items)
                if previous != getattr(frame, '_cgyro_columns', None):
                    column_changes[frame] += 1
                return result

        def build(api):
            widgets.begin_view_open(api)
            view = ProjectUI(actions, widgets.adapt(api))
            view.render()
            views.append(view)

        with patch.dict(sys.modules, {'omfit_classes.omfit_python': python_host,
                                      'utils_widgets': font_host}):
            with patch.object(layout_module.NativeLayout, '_row', bounded_reflow):
                script = self.host.raw_view(build)
                script()
                self.host.root.update()
                self.host.drain(300)
        self.assertLess(max(column_changes.values()), 12, 'Row columns oscillated during window opening')
        view = views[0]
        top = view.page_picker.winfo_toplevel()
        self.assertTrue(top.winfo_viewable())
        content = view.page_intro.master.master
        layout = content._cgyro_gui_layout
        self.assertIsNone(layout.scroll_pending)
        self.assertEqual(view.cgyro_scan_notebook.index('current'), 1)
        self.assertFalse(view.cgyro_main_pages.sections['results'].built)
        self.assertEqual(self.host.errors, [])

    def test_cgyro_constant_survives_native_tab_switch_and_grid_commit(self):
        import test_cgyro_storage
        import test_project as fixture
        from test_tglf_parameters import UnreadResults
        from OMFITlib_project import ProjectActions
        from OMFITlib_project_ui import ProjectUI
        from OMFITlib_cgyro_plan import sync_cgyro_choices

        root = fixture.fixture()
        source = fixture.cgyro()
        source.update(BETAE_UNIT=.00848771, N_ENERGY=32, N_XI=48, rho=.33)
        root['Transfer_tool']['Transfer_file']['input.cgyro'] = source
        node = root['CGYRO_scan']
        node['RUN_DB'] = UnreadResults(old=UnreadResults())
        node['SETTINGS']['SETUP']['idimrun'] = 1
        physics = node['SETTINGS']['PHYSICS']
        physics.update(kyarr=[.1], constant_parameter='BETAE_UNIT',
            fixed_parameters={'BETAE_UNIT': dict(enabled=False, value=.00848771)},
            **{'1d': dict(Para='N_THETA', Range=[24, 32])})
        root['SETTINGS'].setdefault('WORKBENCH', {}).update(cgyro_source_mode='imported',
            cgyro_ion_cases=dict(BASE=True, H=False, D=False, T=False))
        self.host.tree.clear()
        self.host.tree.update(root)
        native.native_definitions(SOURCE / 'omfit_classes/OMFITx.py',
                                  {'Separator', 'TitleGUI'}, self.host.api.__dict__)
        actions = ProjectActions(self.host.tree)
        fields, events = {}, []
        def render(ui):
            constructor = ui.Entry
            def capture(path, *args, **kwargs):
                value = constructor(path, *args, **kwargs)
                fields[path] = value
                return value
            ui.Entry = capture
            self.header = ui.Label('CGYRO scan')
            view = ProjectUI(actions, ui)
            def page(key):
                self.counts[key] += 1
                rows = sync_cgyro_choices(self.host.tree, actions.settings)
                if key == 'edit':
                    view.render_cgyro_scan_settings(node, rows)
                else:
                    view.render_cgyro_parameters(node, rows)
            self.pages = TabPages(ui, dict(edit='扫描设置', run='计算参数'), self.state, 'page', page)
            finish_gui_layout(self.header, ui)
        self.host.render(render)
        self.host.root.bind('<<update_treeGUI>>', lambda event: events.append('tree'), add='+')
        header, notebook = self.header, self.pages.notebook
        prefix = "root['CGYRO_scan']['SETTINGS']['PHYSICS']['fixed_parameters']"
        beta_path, grid_path = (prefix + "['{}']['value']".format(name) for name in ('BETAE_UNIT', 'N_ENERGY'))
        self.entry = fields[beta_path]
        self.commit('0.0001')
        self.assertEqual(physics['fixed_parameters']['BETAE_UNIT']['value'], .0001)
        self.select('run')
        self.assertEqual(physics['fixed_parameters']['BETAE_UNIT']['value'], .0001)
        self.entry = fields[grid_path]
        grid_entry = self.entry
        self.commit('48')
        self.assertTrue(grid_entry.winfo_exists())
        self.select('edit')
        self.assertEqual(float(fields[beta_path].get()), .0001)
        self.assertEqual(physics['fixed_parameters']['BETAE_UNIT'], dict(enabled=False, value=.0001))
        self.assertEqual(physics['fixed_parameters']['N_ENERGY'], dict(enabled=True, value=48))
        self.assertEqual(source['BETAE_UNIT'], .00848771)
        self.assertIs(self.header, header)
        self.assertIs(self.pages.notebook, notebook)
        self.assertEqual(self.host.updates, [])
        self.assertEqual(events, [])

    def test_convergence_plot_checkbox_keeps_source_tabs_and_result_readers_untouched(self):
        from test_compare_convergence import fixture
        from OMFITlib_compare_cases import CaseSelection

        class UnreadOwner(dict):
            def __getitem__(self, key):
                raise AssertionError('Selector opened a result owner')
            def load(self):
                raise AssertionError('Selector loaded a result file')

        native.native_definitions(SOURCE / 'omfit_classes/OMFITx.py', {'Separator'}, self.host.api.__dict__)
        settings = dict(runid='Jet', nr_CGYRO=['nr=1'], cgyro_view='收敛测试',
                        selected_paras={'ordinary': [1.]}, compare_multiple_runs=False,
                        force_read_all_nr_items=False)
        self.host.tree.update(SETTINGS=dict(PHYSICS=dict(CGYRO_vs_CGYRO=settings)), radius=True)
        case = fixture()
        for record in case['__SCANS__'].values():
            for row in record['tasks'].values():
                branch, value, kind, ky = row['result_path']
                case[branch][value][kind][ky] = UnreadOwner()
        case['ordinary'] = {'1': {'lin': {'.5': UnreadOwner()}}, '2': {'lin': {'.5': UnreadOwner()}}}
        fields, checks = {}, {}
        prefix = "root['SETTINGS']['PHYSICS']['CGYRO_vs_CGYRO']"

        def render(ui):
            ui = ui.view_only()  # ComparisonUI uses this same native adapter.
            self.ui = ui
            for kind, controls in (('Entry', fields), ('CheckBox', checks)):
                constructor = getattr(ui, kind)
                def capture(path, *args, constructor=constructor, controls=controls, **kwargs):
                    widget = constructor(path, *args, **kwargs)
                    controls[path] = widget
                    return widget
                setattr(ui, kind, capture)
            self.header = ui.Label('Comparison')
            app = CaseSelection(self.host.tree, ui)
            def choose(*args, **kwargs):
                self.source = ui.ComboBox(prefix + "['runid']", ['Jet'], updateGUI=True)
                self.radius = ui.CheckBox("root['radius']", 'Radius', default=True, updateGUI=True)[0]
                return {'nr=1': case}, ['nr=1']
            app._choose_cgyro = choose
            def page(key):
                self.counts[key] += 1
                if key == 'edit':
                    app.render_mode_cgyro_vs_cgyro(settings)
                else:
                    ui.Label('Plot settings')
            self.pages = TabPages(ui, dict(edit='Cases', run='Plot settings'), self.state, 'page', page)
            ui.Tab('')
            finish_gui_layout(self.header, ui)

        self.host.render(render)
        source, radius, header, notebook = self.source, self.radius, self.header, self.pages.notebook
        ordinary_path = prefix + "['para_list_flag'][0]"
        ordinary = checks[ordinary_path][0]
        convergence = checks[prefix + "['cgyro_view']"][0]
        # These are sibling cells in the scan grid, below the source/isotope
        # selector. The mapped scan choice remains clickable while ordinary
        # controls are disabled and retain their saved selection.
        self.assertIs(ordinary.master.master.master, convergence.master.master.master)
        self.assertTrue(ordinary.instate(['disabled', 'selected']))
        self.assertFalse(convergence.instate(['disabled']))
        self.assertNotIn(prefix + "['selected_paras']['ordinary']", fields)
        events = []
        self.host.root.bind('<<update_treeGUI>>', lambda event: events.append('tree'), add='+')
        def toggle():
            control = checks[prefix + "['cgyro_view']"][0]
            self.assertEqual(control.cget('text'), 'convergence_test')
            self.host.invoke(lambda: control.event_generate('<ButtonRelease-1>'))
            self.host.drain(80)

        toggle()
        self.assertEqual(settings['cgyro_view'], '常规扫描')
        self.assertFalse(checks[ordinary_path][0].instate(['disabled']))
        self.entry = fields[prefix + "['selected_paras']['ordinary']"]
        self.commit('[2]')
        toggle()
        self.assertEqual(settings['cgyro_view'], '收敛测试')
        self.assertTrue(checks[ordinary_path][0].instate(['disabled']))
        self.assertEqual(settings['selected_paras'], {'ordinary': [2]})
        token = next(key for key in settings['convergence_flags_by_nr']['nr=1'] if ':N_XI:' in key)
        control = checks[prefix + "['convergence_flags_by_nr']['nr=1'][" + repr(token) + "]"][0]
        self.host.invoke(lambda: control.event_generate('<ButtonRelease-1>'))
        self.host.drain(80)
        toggle()
        self.assertEqual(fields[prefix + "['selected_paras']['ordinary']"].get(), '[2]')
        toggle()
        self.assertFalse(settings['convergence_flags_by_nr']['nr=1'][token])
        self.assertIs(self.source, source)
        self.assertIs(self.radius, radius)
        self.assertIs(self.header, header)
        self.assertIs(self.pages.notebook, notebook)
        self.assertEqual(self.counts, dict(edit=1))
        self.assertEqual(self.host.updates, [])
        self.assertEqual(self.host.errors, [])
        self.assertEqual(events, [])

    def test_convergence_content_selection_and_edits_keep_refresh_local(self):
        import test_cgyro_storage
        import test_project as fixture
        from OMFITlib_project import ProjectActions
        from OMFITlib_project_ui import ProjectUI
        from OMFITlib_cgyro_plan import sync_cgyro_choices

        class UnreadResults(dict):
            def __getitem__(self, key):
                raise AssertionError('A convergence GUI edit inspected results')
            def __iter__(self):
                raise AssertionError('A convergence GUI edit traversed results')
            keys = values = items = __iter__

        root = fixture.fixture()
        source = fixture.cgyro()
        source.update(N_ENERGY=32, N_XI=48, N_THETA=32, N_RADIAL=32, E_MAX=8, ERROR_TOL=1e-4)
        root['Transfer_tool']['Transfer_file']['input.cgyro'] = source
        node = root['CGYRO_scan']
        node['RUN_DB'] = UnreadResults()
        node['SETTINGS']['SETUP']['idimrun'] = 2
        node['SETTINGS']['PHYSICS']['kyarr'] = [.1, .2]
        root['SETTINGS'].setdefault('WORKBENCH', {}).update(cgyro_source_mode='imported',
            cgyro_ion_cases=dict(BASE=True, H=False, D=False, T=False))
        self.host.tree.clear()
        self.host.tree.update(root)
        native.native_definitions(SOURCE / 'omfit_classes/OMFITx.py',
                                  {'Separator', 'TitleGUI'}, self.host.api.__dict__)
        actions = ProjectActions(self.host.tree)
        fields, combos, checks = {}, {}, {}
        def render(ui):
            self.ui = ui
            for kind, controls in (('Entry', fields), ('ComboBox', combos), ('CheckBox', checks)):
                constructor = getattr(ui, kind)
                def capture(path, *args, constructor=constructor, controls=controls, **kwargs):
                    value = constructor(path, *args, **kwargs)
                    controls[path] = value
                    return value
                setattr(ui, kind, capture)
            self.header = ui.Label('Convergence scan')
            self.view = ProjectUI(actions, ui)
            self.pages = TabPages(ui, dict(edit='扫描设置', run='运行'), self.state, 'page',
                lambda key: self.view.render_cgyro_scan_settings(node,
                    sync_cgyro_choices(self.host.tree, actions.settings)) if key == 'edit' else ui.Label('Run'))
            finish_gui_layout(self.header, ui)
        self.host.render(render)
        header = self.header
        picker = next(value for path, value in combos.items() if path.endswith("['cgyro_scan_content']"))
        picker.set('单变量收敛扫描')
        picker.event_generate('<<ComboboxSelected>>')
        self.host.drain(200)
        physics = node['SETTINGS']['PHYSICS']
        self.assertEqual(physics['scan_mode'], 'convergence')
        self.assertEqual(node['SETTINGS']['SETUP']['idimrun'], 2)
        radial = next(value[0] for path, value in checks.items()
                      if path.endswith("['groups']['N_RADIAL']['enabled']"))
        radial_auto = next(value[0] for path, value in checks.items()
                           if path.endswith("['groups']['N_RADIAL']['auto_values']"))
        left, right = radial.master.master, radial_auto.master.master
        row = left.master
        self.assertIs(row, right.master)
        self.assertEqual(radial.cget('text'), 'N_RADIAL · 区间')
        self.host.owner.top.geometry('760x900')
        self.host.drain(150)
        self.assertEqual((int(left.grid_info()['row']), int(right.grid_info()['row'])), (0, 0))
        for control in (left, right):
            self.assertGreaterEqual(control.winfo_width(), control.winfo_reqwidth())
        self.entry = next(value for path, value in fields.items()
                          if path.endswith("['baseline']['N_ENERGY']"))
        saved_entry = self.entry
        direction = "['groups']['N_ENERGY']"
        values = next(value for path, value in fields.items() if path.endswith(direction + "['values']"))
        neighbor = next(value for path, value in fields.items() if path.endswith("['groups']['N_XI']['values']"))
        neighbor.delete(0, 'end')
        neighbor.insert(0, '[24, 48, 72]')  # Uncommitted text in another direction must survive.
        tree_events = []
        self.host.root.bind('<<update_treeGUI>>', lambda event: tree_events.append(event), add='+')
        self.commit('16')
        self.assertEqual(physics['convergence']['groups']['N_ENERGY']['values'], [12, 16, 20])
        self.assertEqual(values.get(), '[12, 16, 20]')
        self.commit('48')
        self.assertEqual(physics['convergence']['baseline']['N_ENERGY'], 48)
        self.assertEqual(physics['convergence']['groups']['N_ENERGY']['values'], [36, 48, 60])
        self.assertTrue(values.winfo_exists())
        self.assertEqual(values.get(), '[36, 48, 60]')
        self.assertTrue(neighbor.winfo_exists())
        self.assertEqual(neighbor.get(), '[24, 48, 72]')
        self.assertTrue(saved_entry.winfo_exists())
        self.assertIs(self.header, header)

        self.entry = next(value for path, value in fields.items() if path.endswith(direction + "['values']"))
        self.assertEqual(self.entry.get(), '[36, 48, 60]')
        self.commit('[24, 48, 80]')
        self.assertFalse(physics['convergence']['groups']['N_ENERGY']['auto_values'])
        self.entry = saved_entry
        self.commit('64')
        self.assertEqual(physics['convergence']['groups']['N_ENERGY']['values'], [24, 48, 80])
        automatic = next(value[0] for path, value in checks.items() if path.endswith(direction + "['auto_values']"))
        automatic.event_generate('<ButtonRelease-1>')
        self.host.drain(100)
        self.assertTrue(physics['convergence']['groups']['N_ENERGY']['auto_values'])
        self.assertEqual(physics['convergence']['groups']['N_ENERGY']['values'], [48, 64, 80])
        self.entry = next(value for path, value in fields.items() if path.endswith("['baseline']['N_XI']"))
        self.commit('16')
        self.assertEqual(physics['convergence']['groups']['N_XI']['values'], [10, 16, 22])
        self.commit('48')
        self.assertEqual(physics['convergence']['groups']['N_XI']['values'], [32, 48, 64])
        self.assertEqual(tree_events, [])
        self.assertEqual(physics['convergence']['high_resolution'], dict(enabled=True, N_ENERGY=24, N_XI=48))
        self.entry = next(value for path, value in fields.items() if path.endswith("['high_resolution']['N_ENERGY']"))
        self.commit('48')
        self.assertEqual(physics['convergence']['high_resolution']['N_ENERGY'], 48)
        self.assertEqual(physics['convergence']['baseline']['N_ENERGY'], 64)
        for enabled in (False, True):
            toggle = next(value[0] for path, value in checks.items() if path.endswith("['high_resolution']['enabled']"))
            toggle.event_generate('<ButtonRelease-1>')
            self.host.drain(150)
            self.assertEqual(physics['convergence']['high_resolution']['enabled'], enabled)
            self.assertEqual(physics['convergence']['high_resolution']['N_ENERGY'], 48)
            self.assertIs(self.header, header)
        picker = next(value for path, value in combos.items() if path.endswith("['cgyro_scan_content']"))
        picker.set('ky + 2 个参数')
        picker.event_generate('<<ComboboxSelected>>')
        self.host.drain(200)
        self.assertEqual(physics['scan_mode'], 'regular')
        self.assertEqual(physics['convergence']['baseline']['N_ENERGY'], 64)
        self.assertEqual(node['SETTINGS']['SETUP']['idimrun'], 2)
        parameter = next(value for path, value in combos.items() if path.endswith("['2d']['Para_y']"))
        parameter.set('N_THETA')
        parameter.event_generate('<<ComboboxSelected>>')
        self.host.drain(100)
        self.assertEqual(physics['2d']['Range_y'], [32])
        self.entry = next(value for path, value in fields.items() if path.endswith("['2d']['Range_y']"))
        self.commit('[16, 24, 32, 48]')
        self.host.drain(100)
        mode = next(value for path, value in combos.items() if path.endswith("['value_specs']['Range_y']['mode']"))
        mode.set('实际值范围')
        mode.event_generate('<<ComboboxSelected>>')
        self.host.drain(100)
        self.assertEqual(physics['2d']['value_specs']['Range_y']['count'], 5)
        mode = next(value for path, value in combos.items() if path.endswith("['value_specs']['Range_y']['mode']"))
        mode.set('列表 / 表达式')
        mode.event_generate('<<ComboboxSelected>>')
        self.host.drain(100)
        self.assertEqual(physics['2d']['Range_y'], [16, 24, 32, 48])
        self.assertIs(self.header, header)
        self.assertEqual(self.host.updates, [])
        self.assertEqual(self.host.errors, [])

    def test_mounted_legacy_layout_accepts_subtree_without_new_instance_methods(self):
        self.build()
        content, anchor = self.header.master.master, self.header
        child = native.ttk.Frame(content)
        child.pack()
        dead = native.ttk.Label(child, text='retired')
        dead.destroy()
        calls = []
        legacy = SimpleNamespace(anchor=anchor,
            _walk=lambda frame: calls.append(('walk', frame)),
            reflow=lambda: calls.append(('reflow',)),
            _queue_scroll=lambda: calls.append(('queue',)))
        for key in ('labels', 'notebooks', 'panels', 'reset_help_buttons', 'reset_help_spacers'):
            setattr(legacy, key, [dead, anchor])
        for key in ('rows', 'inline_rows', 'forms'):
            setattr(legacy, key, [(dead, []), (anchor, [])])
        current = content._cgyro_gui_layout
        content._cgyro_gui_layout = legacy
        try:
            layout_module.finish_gui_subtree(child)
            self.assertEqual(calls, [('walk', child), ('reflow',), ('queue',)])
            self.assertEqual(legacy.labels, [anchor])
            self.assertEqual(legacy.rows, [(anchor, [])])
        finally:
            content._cgyro_gui_layout = current
            child.destroy()

    def test_failed_replacement_retains_prior_panel_and_retry_has_no_duplicates(self):
        self.build()
        self.select('run')
        section = self.pages.sections['run']
        old_frame = section.frame
        section.invalidate()
        section.built = False
        self.render_fails = True
        with self.assertRaisesRegex(ValueError, 'synthetic'):
            section.show()
        self.assertTrue(old_frame.winfo_exists())
        self.assertEqual(len(section.parent.winfo_children()), 1)
        self.render_fails = False
        section.show()
        self.assertFalse(old_frame.winfo_exists())
        self.assertEqual(len(section.parent.winfo_children()), 1)

    def test_scope_refresh_waits_for_save_and_closing_cancels_timer(self):
        self.build()
        section = self.pages.sections['edit']
        self.host.api.OMFITaux['GUI'].lockSave = True
        self.combo.set('ballooning')
        self.combo.event_generate('<<ComboboxSelected>>')
        self.host.drain()
        self.assertEqual(self.counts, dict(edit=1))
        self.assertIsNotNone(section.refresh.pending)
        self.host.owner.top.destroy()
        self.assertIsNone(section.refresh.pending)
        self.host.drain(130)

    def test_nested_compound_edit_retains_outer_tabs_and_full_refresh_has_no_dead_books(self):
        class Script:
            def __run__(script, **kwargs):
                self.nested = TabPages(self.ui, dict(edit='Edit', run='Run'),
                    self.state, 'nested', child)
        module = ModuleType('omfit_classes.omfit_python')
        module.OMFITpythonGUI = Script
        patcher = patch.dict(sys.modules, {'omfit_classes.omfit_python': module})
        patcher.start()
        self.addCleanup(patcher.stop)
        def child(key):
            self.counts[key] += 1
            self.combo = self.ui.ComboBox("root['mode']", ['spectra', 'ballooning'], updateGUI=True)
        def outer(key):
            if key == 'edit':
                self.ui.CompoundGUI(Script(), title='')
            else:
                self.ui.Label('Other')
        def render(ui):
            self.ui = ui
            self.header = ui.Label('Header')
            self.pages = TabPages(ui, dict(edit='Scan', other='Other'), self.state, 'page', outer)
            ui.Tab('')
            self.footer = ui.Button('Action', lambda: None, updateGUI=True)
            finish_gui_layout(self.header, ui)
        self.host.render(render)
        original = self.pages.notebook
        self.combo.set('ballooning')
        self.combo.event_generate('<<ComboboxSelected>>')
        self.host.drain()
        self.assertIs(self.pages.notebook, original)
        self.assertEqual(self.counts, dict(edit=2))
        self.pages.select('other')
        self.pages.sections['other'].invalidate()
        self.pages.select('edit')
        self.host.root.update()
        self.assertTrue(all(w.winfo_exists() for w in self.host.owner.notebooks.values()))
        self.host.invoke(self.footer.invoke)
        self.host.drain()
        self.assertEqual(self.host.updates, [('owner', False)])


if __name__ == '__main__':
    unittest.main()
