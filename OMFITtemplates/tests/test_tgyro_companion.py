"""Existing online update transaction also patches independent TGYRO code."""
from pathlib import Path
import tempfile
import hashlib
from unittest.mock import patch
from types import SimpleNamespace
import unittest
import zipfile

import test_live as fixture
from OMFITlib_template_archive import TemplateError, tree_bytes
from OMFITlib_template_live import (Prepared, TGYRO_GUI, TGYRO_PLOTS, TGYRO_SOURCE,
                                    TGYRO_TARGET, lookup)
from OMFITlib_template_service import publish
from OMFITlib_template_session import OMFITSession


class CompanionTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)

    def template(self, version='1.24.79', author='tdxy-liu', missing=None):
        rows = [fixture.row(TGYRO_SOURCE[:i], 'OMFITmodule') for i in (1, 2, 3)]
        files = {}
        selected = dict(GUIS=TGYRO_GUI | {'local'}, PLOTS=TGYRO_PLOTS | {'local'},
                        LIB={'OMFITlib_general', 'OMFITlib_tglf_presets',
                             'OMFITlib_tgyro_plot_selection', 'OMFITlib_gui_api'}, SCRIPTS={'run', 'load_remote'})
        for section, names in selected.items():
            rows.append(fixture.row(TGYRO_SOURCE + (section,)))
            for name in sorted(names):
                if name == missing:
                    continue
                path = 'code/' + section + '/' + name + '.py'
                files[path] = '# incoming ' + name
                rows.append(fixture.row(TGYRO_SOURCE + (section, name), 'OMFITpythonTask', path))
        source = self.folder / (version + '-' + author + str(missing) + '.zip')
        with zipfile.ZipFile(source, 'w') as archive:
            archive.writestr('OMFITsave.txt', tree_bytes(rows))
            for path, text in files.items():
                archive.writestr(path, text)
        return publish(source, self.folder / 'library', dict(id='cgyro-tglf', name='Test',
                       author=author, version=version), ['CGYRO_TGLF_scan'], include_examples=True)

    def current(self):
        module = fixture.OMFITmodule(
            INPUTS={'input.tglf': fixture.UnreadResult()},
            OUTPUTS={'result': fixture.UnreadResult()}, RUN_DB={'run': fixture.UnreadResult()},
            SETTINGS={'setting': 42},
            GUIS={'Plotgui': fixture.OMFITpythonTask('# previous'),
                  'local': fixture.OMFITpythonTask('# custom GUI')},
            PLOTS={'local': fixture.OMFITpythonTask('# custom plot')},
            LIB={'OMFITlib_general': fixture.OMFITpythonTask('# custom general')},
            SCRIPTS={'run': fixture.OMFITpythonTask('# custom runner')})
        return fixture.LiveOMFIT(TGYRO_GACODE=module,
                                 TGYRO_GACODE_old=fixture.UnreadResult(),
                                 TGYRO_GACODE_new=fixture.UnreadResult())

    def test_online_preview_apply_refresh_undo_and_distinct_native_owners(self):
        omfit = self.current()
        target = omfit[TGYRO_TARGET]
        retained = {key: target[key] for key in ('INPUTS', 'OUTPUTS', 'RUN_DB', 'SETTINGS', 'SCRIPTS')}
        previous = target['GUIS']['Plotgui']
        redraws = []
        window = SimpleNamespace(pythonFile=previous, top=SimpleNamespace(winfo_exists=lambda: True),
                                 update=lambda: redraws.append(True))
        api = SimpleNamespace(_GUIs={'tgyro': window})
        session = OMFITSession(omfit, tree_factory=fixture.factory, gui_api=api)
        plan = session.preview_live(Prepared(self.template()))
        changes = [item for item in plan.report()['changes'] if "['TGYRO_GACODE']" in item['path']]
        self.assertTrue(changes)
        self.assertTrue(all(item['action'] != 'delete' for item in changes))
        self.assertIn(TGYRO_TARGET, plan.report()['updated_modules'])
        self.assertEqual(previous.read(), '# previous')  # Preview is read-only.
        session.apply_live(plan)
        for key, value in retained.items():
            self.assertIs(target[key], value)
        self.assertEqual(target['GUIS']['local'].read(), '# custom GUI')
        self.assertEqual(target['PLOTS']['local'].read(), '# custom plot')
        self.assertEqual(target['LIB']['OMFITlib_general'].read(), '# custom general')
        self.assertIs(window.pythonFile, target['GUIS']['Plotgui'])
        self.assertEqual(len(redraws), 1)
        self.assertIsNot(target['GUIS']['Plotgui'], lookup(omfit, TGYRO_SOURCE + ('GUIS', 'Plotgui')))
        self.assertEqual(target['GUIS']['Plotgui'].read(), '# incoming Plotgui')
        session.undo_live()
        self.assertIs(target['GUIS']['Plotgui'], previous)
        self.assertIs(window.pythonFile, previous)
        self.assertNotIn('OMFITlib_tglf_presets', target['LIB'])
        for key, value in retained.items():
            self.assertIs(target[key], value)

    def test_absent_target_older_release_and_other_author_do_not_opt_in(self):
        template = self.template()
        empty = fixture.LiveOMFIT()
        session = OMFITSession(empty, tree_factory=fixture.factory)
        plan = session.preview_live(Prepared(template))
        session.apply_live(plan)
        self.assertNotIn(TGYRO_TARGET, empty)
        for path in (self.template(version='1.24.78'), self.template(author='someone')):
            omfit = self.current()
            plan = OMFITSession(omfit, tree_factory=fixture.factory).preview_live(Prepared(path))
            self.assertFalse(any(op['path'][0] == TGYRO_TARGET for op in plan.operations))

    def test_only_stock_retrieval_script_is_updated_with_undo(self):
        omfit = self.current()
        scripts = omfit[TGYRO_TARGET]['SCRIPTS']
        run = scripts['run']
        loader = scripts['load_remote'] = fixture.OMFITpythonTask('# stock\r\n')
        session = OMFITSession(omfit, tree_factory=fixture.factory)
        path = self.template(version='1.24.85')
        with patch('OMFITlib_template_live.STOCK_TGYRO_LOADER', hashlib.sha256(b'# stock').hexdigest()):
            plan = session.preview_live(Prepared(path))
            self.assertFalse(plan.report()['custom_tgyro_loader'])
            self.assertIs(scripts['load_remote'], loader)
            session.apply_live(plan)
            self.assertEqual(scripts['load_remote'].read(), '# incoming load_remote')
            self.assertIs(scripts['run'], run)
            session.undo_live()
            self.assertIs(scripts['load_remote'], loader)
            loader.text = '# customized'
            plan = session.preview_live(Prepared(path))
            self.assertTrue(plan.report()['custom_tgyro_loader'])
            session.apply_live(plan)
            self.assertIs(scripts['load_remote'], loader)
            self.assertIs(scripts['run'], run)

    def test_missing_code_or_conflicting_target_fails_before_any_update(self):
        omfit = self.current()
        previous = omfit[TGYRO_TARGET]['GUIS']['Plotgui']
        session = OMFITSession(omfit, tree_factory=fixture.factory)
        with self.assertRaises(TemplateError):
            session.preview_live(Prepared(self.template(missing='OMFITlib_tglf_presets')))
        self.assertIs(omfit[TGYRO_TARGET]['GUIS']['Plotgui'], previous)
        self.assertNotIn('CGYRO_TGLF_scan', omfit)
        omfit[TGYRO_TARGET] = fixture.UnreadResult()
        with self.assertRaises(TemplateError):
            session.preview_live(Prepared(self.template()))

    def test_stale_companion_code_and_failed_redraw_cannot_partially_install(self):
        omfit = self.current()
        session = OMFITSession(omfit, tree_factory=fixture.factory)
        template = self.template()
        plan = session.preview_live(Prepared(template))
        previous = omfit[TGYRO_TARGET]['GUIS']['Plotgui']
        previous.text = '# edited after preview'
        with self.assertRaises(TemplateError):
            session.apply_live(plan)
        self.assertNotIn('CGYRO_TGLF_scan', omfit)
        plan = session.preview_live(Prepared(template))
        def fail_refresh(plan, restoring):
            if not restoring:
                raise RuntimeError('redraw failed')
        with self.assertRaisesRegex(TemplateError, 'redraw failed'):
            plan.apply(fail_refresh)
        self.assertNotIn('CGYRO_TGLF_scan', omfit)
        self.assertIs(omfit[TGYRO_TARGET]['GUIS']['Plotgui'], previous)
        self.assertNotIn('OMFITlib_tglf_presets', omfit[TGYRO_TARGET]['LIB'])

    def test_missing_branch_adds_reviewed_code_only_and_preserves_data_even_in_template_mode(self):
        omfit = self.current()
        target = omfit[TGYRO_TARGET]
        del target['GUIS']
        del target['LIB']
        settings, inputs = target['SETTINGS'], target['INPUTS']
        session = OMFITSession(omfit, tree_factory=fixture.factory)
        plan = session.preview_live(Prepared(self.template(), data_policy='examples', settings_policy='template'))
        session.apply_live(plan)
        self.assertEqual(set(target['GUIS']), TGYRO_GUI)
        self.assertNotIn('OMFITlib_general', target['LIB'])
        self.assertIs(target['SETTINGS'], settings)
        self.assertIs(target['INPUTS'], inputs)
        session.undo_live()
        self.assertNotIn('GUIS', target)
        self.assertNotIn('LIB', target)


if __name__ == '__main__':
    unittest.main()
