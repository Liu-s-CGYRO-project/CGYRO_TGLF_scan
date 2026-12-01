"""Exercise the new controls with native OMFIT widget/callback bodies."""
from pathlib import Path
import tempfile
import unittest
import test_cgyro_transport as data_fixture
import test_gui_open_native as gui_fixture
from OMFITlib_cgyro_results import ResultBrowser
from OMFITlib_cgyro_external import register


class TransportNativeTests(unittest.TestCase):
    def setUp(self):
        self.fixture = gui_fixture.NativeOpenTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.host = self.fixture.host
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        data_fixture.write_case(Path(self.temp.name))
        self.host.tree['CGYRO_scan']['RUN_DB'] = {}
        self.key = register(self.host.tree['CGYRO_scan'], self.temp.name)
        self.view = dict(result_mode='transport')
        self.host.tree['SETTINGS']['WORKBENCH']['cgyro_result_view'] = self.view

    def test_external_controls_rebuild_modes_without_loading_binary_data(self):
        def build(ui):
            self.browser = ResultBrowser(self.host.tree, ui)
            self.browser.render(title=False)
        self.host.render(build)
        self.host.drain(100)
        self.assertEqual(self.host.errors, [])
        self.assertEqual(self.view['transport_external'], self.key)
        self.assertEqual(self.view['transport_kind'], 'flux')
        for kind in ('power', 'flux'):
            self.view['transport_kind'] = kind
            self.browser.content.refresh.request()
            self.host.drain(100)
            self.assertEqual(self.host.errors, [])
            self.assertEqual(self.view['transport_kind'], kind)
        self.assertEqual(self.host.updates, [])
        self.assertEqual(set(self.host.tree['CGYRO_scan']['RUN_DB']), {'__EXTERNAL_NL__'})


if __name__ == '__main__':
    unittest.main()
