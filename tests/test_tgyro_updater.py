"""Standalone TGYRO update boundaries, using the production live transaction."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'tools'))
sys.path.insert(0, str(REPO / 'OMFITtemplates/tests'))
import tgyro_update_commandbox as updater
import OMFITlib_template_archive as archive
from OMFITlib_template_service import publish
from OMFITlib_template_live import Prepared, MISSING
from OMFITlib_template_session import OMFITSession

spec = importlib.util.spec_from_file_location('tgyro_live_fixture', REPO / 'OMFITtemplates/tests/test_live.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


class TgyroUpdaterTests(unittest.TestCase):
    def test_native_transaction_keeps_results_inputs_local_scripts_and_other_modules(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            prefix = ('CGYRO_TGLF_scan', 'TGLF_scan', 'TGYRO')
            rows = [fixture.row(prefix[:i], 'OMFITmodule') for i in (1, 2, 3)]
            files = {}
            for branch, name in [('GUIS', 'Plotgui'), ('GUIS', 'TGLFinputGUI'),
                                 ('PLOTS', 'plotTGYROprofiles2'), ('LIB', 'OMFITlib_general'),
                                 ('LIB', 'OMFITlib_tgyro_plot_selection'), ('SCRIPTS', 'local'), ('SCRIPTS', 'load_remote'),
                                 ('INPUTS', 'input.tglf'), ('RUN_DB', 'data')]:
                if not any(row.keys == prefix + (branch,) for row in rows):
                    rows.append(fixture.row(prefix + (branch,)))
                name_path = 'files/' + name + '.py'
                files[name_path] = '# ' + name
                rows.append(fixture.row(prefix + (branch, name), 'OMFITpythonTask', name_path))
            source = folder / 'source.zip'
            with zipfile.ZipFile(source, 'w') as z:
                z.writestr('OMFITsave.txt', archive.tree_bytes(rows))
                for name, value in files.items():
                    z.writestr(name, value)
            stock = updater.tgyro_code_project(source, folder / 'stock.zip', archive, include_loader=True)
            with archive.Project(stock) as project:
                self.assertIn(('TGYRO_GACODE', 'SCRIPTS', 'load_remote'), [row.keys for row in project.rows])
                self.assertNotIn(('TGYRO_GACODE', 'SCRIPTS', 'local'), [row.keys for row in project.rows])
            selected = updater.tgyro_code_project(source, folder / 'selected.zip', archive)
            with archive.Project(selected) as project:
                self.assertEqual(project.roots, ['TGYRO_GACODE'])
                self.assertFalse(any(row.keys[-1] in ('input.tglf', 'data', 'OMFITlib_general', 'load_remote') for row in project.rows))
            template = publish(selected, folder / 'library', dict(id='tgyro', name='TGYRO',
                author='test', version='1.0.0', description='fixture'), ['TGYRO_GACODE'])
            module = fixture.OMFITmodule(INPUTS={'input.tglf': fixture.UnreadResult()},
                OUTPUTS={'output': fixture.UnreadResult()}, RUN_DB={'job': fixture.UnreadResult()},
                SETTINGS={'setting': 42}, LIB={'OMFITlib_general': fixture.OMFITpythonTask('# custom')},
                GUIS={'Plotgui': fixture.OMFITpythonTask('# previous')}, PLOTS={},
                SCRIPTS={'local': fixture.OMFITpythonTask('# keep')})
            other = fixture.UnreadResult()
            omfit = fixture.LiveOMFIT(TGYRO_GACODE=module, TGYRO_GACODE_old=other)
            inputs, outputs, runs, settings = [module[key] for key in ('INPUTS', 'OUTPUTS', 'RUN_DB', 'SETTINGS')]
            session = OMFITSession(omfit, tree_factory=fixture.factory)
            plan = session.preview_live(Prepared(template, data_policy='keep', settings_policy='keep'))
            plan.operations = [op for op in plan.operations if op['new'] is not MISSING]
            session.apply_live(plan)
            self.assertIs(omfit['TGYRO_GACODE'], module)
            for key, value in [('INPUTS', inputs), ('OUTPUTS', outputs), ('RUN_DB', runs), ('SETTINGS', settings)]:
                self.assertIs(module[key], value)
            self.assertIs(omfit['TGYRO_GACODE_old'], other)
            self.assertEqual(module['LIB']['OMFITlib_general'].read(), '# custom')
            self.assertEqual(module['SCRIPTS']['local'].read(), '# keep')
            self.assertIn('OMFITlib_tgyro_plot_selection', module['LIB'])
            self.assertEqual(module['GUIS']['Plotgui'].read(), '# Plotgui')
            session.undo_live()
            self.assertEqual(module['GUIS']['Plotgui'].read(), '# previous')


if __name__ == '__main__':
    unittest.main()
