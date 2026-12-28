"""Native file-layout fixtures, external-only persistence and exact selection."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from unittest.mock import patch
import numpy as np
import test_cgyro_storage as fixture
import test_cgyro_results_metadata as metadata
import OMFITlib_cgyro_external as external
import OMFITlib_cgyro_transport as transport
import OMFITlib_cgyro_transport_ui as controls


def write_case(path, nonlinear=1, ky=None, nr=2):
    path.mkdir(parents=True, exist_ok=True)
    ky = list(ky if ky is not None else [0., .1, .2])
    card = dict(N_ENERGY=2, N_XI=2, N_THETA=2, N_RADIAL=nr, N_TOROIDAL=len(ky),
                N_SPECIES=2, N_FIELD=2, NONLINEAR_FLAG=nonlinear, GLOBAL_FLAG=0,
                HIPREC_FLAG=1, EXCH_FLAG=0, CONSTANT_STREAM_FLAG=0, KY=.1,
                BETAE_UNIT=.008, Q=1.5, RMIN=.33, RMAJ=3., GAMMA_E=0.,
                Z_1=1., MASS_1=1., DENS_1=1., TEMP_1=1.2, DLNNDR_1=1., DLNTDR_1=3.,
                Z_2=-1., MASS_2=.000272, DENS_2=1., TEMP_2=1., DLNNDR_2=1., DLNTDR_2=2.)
    (path / 'input.cgyro.gen').write_text(''.join('{} {}\n'.format(v, k) for k, v in card.items()))
    grid = [len(ky), 2, 2, nr, 2, 2, 2, 1, 1., 0, 2]
    grid += list(range(nr)) + [-np.pi, 0.] + [1., 2.] + [-1., 1.] + [0.] * (2 * nr) + ky
    np.savetxt(path / 'out.cgyro.grids', grid)
    times = np.array([0., 1., 3., 6.])
    np.savetxt(path / 'out.cgyro.time', np.column_stack((times, np.zeros((4, 3)))))
    eq = np.ones(40); eq[35] = .1
    np.savetxt(path / 'out.cgyro.equilibrium', eq)
    geo = np.array([[-np.pi, 2., 1.], [0., 1., 1.]])
    geo.ravel(order='F').astype('float64').tofile(path / 'bin.cgyro.geo')
    flux = np.zeros((2, 3, 2, len(ky), 4))
    for s in range(2):
        for moment in range(3):
            for f in range(2):
                flux[s, moment, f, :, :] = s * 100 + moment * 10 + f + 1
    flux.ravel(order='F').tofile(path / 'bin.cgyro.ky_flux')
    fields = np.zeros((2, nr, 2, len(ky), 4))
    fields[0] = np.array([1., 2., 3., 5.])
    fields.ravel(order='F').tofile(path / 'bin.cgyro.kxky_phi')
    fields *= 3
    fields.ravel(order='F').tofile(path / 'bin.cgyro.kxky_apar')
    return card


class ExternalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'nonlinear'
        self.card = write_case(self.path)
        self.module = {}

    def test_save_reopen_contains_only_small_json_references(self):
        # Unrelated multi-gigabyte restart/Full-T files must never be inspected,
        # read or copied by registration, plotting, saving or removing a link.
        giant = self.path / 'bin.cgyro.fullt_asym'
        with giant.open('wb') as stream:
            stream.truncate(128 * 1024 ** 2)
        key = external.register(self.module, self.path)
        serialized = json.dumps(self.module)
        self.assertLess(len(serialized), 12000)
        self.assertNotIn('fullt_asym', serialized)
        self.assertEqual(set(self.module['RUN_DB']), {external.REGISTRY})
        reopened = json.loads(serialized)
        self.assertEqual(Path(external.open_reference(reopened, key).directory), self.path.resolve())
        before = {p.name: p.stat().st_size for p in self.path.iterdir()}
        external.remove(reopened, key)
        self.assertEqual(before, {p.name: p.stat().st_size for p in self.path.iterdir()})

    def test_relocation_missing_path_and_wrong_case(self):
        key = external.register(self.module, self.path)
        moved = self.path.with_name('moved')
        self.path.rename(moved)
        with self.assertRaisesRegex(ValueError, '重新定位'):
            external.open_reference(self.module, key)
        self.assertEqual(key, external.register(self.module, moved, replace=key))
        wrong = self.path.with_name('wrong')
        write_case(wrong, nr=4)
        before = copy.deepcopy(self.module)
        with self.assertRaisesRegex(ValueError, '不一致'):
            external.register(self.module, wrong, replace=key)
        self.assertEqual(self.module, before)

    def test_changed_file_is_not_silently_read_and_refresh_is_explicit(self):
        key = external.register(self.module, self.path)
        file = self.path / 'bin.cgyro.ky_flux'
        with file.open('r+b') as stream:
            stream.write(np.array([17.]).tobytes())
        with self.assertRaisesRegex(ValueError, '刷新'):
            external.open_reference(self.module, key)
        external.register(self.module, self.path, replace=key)
        external.open_reference(self.module, key)

    def test_new_binary_requires_refresh_and_cannot_redirect_open_reader(self):
        binary = self.path / 'bin.cgyro.ky_flux'
        values = np.fromfile(binary, dtype='float64')
        np.savetxt(self.path / 'out.cgyro.ky_flux', values)
        binary.unlink()
        key = external.register(self.module, self.path)
        saved = json.loads(json.dumps(self.module))
        reader = external.open_reference(saved, key)
        np.testing.assert_allclose(reader.flux()[0], 23.)
        (values * 10).tofile(binary)
        np.testing.assert_allclose(reader.flux()[0], 23.)
        with self.assertRaisesRegex(ValueError, '刷新'):
            external.open_reference(saved, key)
        external.register(saved, self.path, replace=key)
        np.testing.assert_allclose(external.open_reference(saved, key).flux()[0], 230.)

    def test_linear_and_empty_directories_are_not_nonlinear_cases(self):
        write_case(self.path, nonlinear=0, ky=[.1])
        with self.assertRaisesRegex(ValueError, 'NONLINEAR_FLAG'):
            external.register(self.module, self.path)
        self.assertEqual(self.module, {})

    def test_time_weighting_and_field_resolved_flux(self):
        reader = external.Diagnostics(self.path)
        values, window = reader.flux(channel=1, species=1, field=1, tail=1.)
        np.testing.assert_allclose(values, 112.)
        self.assertEqual(window, [0., 6., 4])
        summed, _ = reader.flux(channel=1, species=1, field=-1, tail=1.)
        np.testing.assert_allclose(summed, 223.)
        index, weights, _ = external.time_weights([0., 1., 3., 6.], tail=1.)
        np.testing.assert_allclose(weights, np.array([.5, 1.5, 2.5, 1.5]) / 6)
        self.assertEqual(index.tolist(), [0, 1, 2, 3])

    def test_power_squares_before_time_average_and_does_not_mix_fields(self):
        reader = external.Diagnostics(self.path)
        power, _ = reader.power('phi', tail=1., surface=True)
        expected = 2 * (.5 * 1 + 1.5 * 4 + 2.5 * 9 + 1.5 * 25) / 6 / .1 ** 2
        np.testing.assert_allclose(power, expected)
        apar, _ = reader.power('apar', tail=1., surface=True)
        np.testing.assert_allclose(apar, 9 * expected)

    def test_truncated_diagnostic_has_own_time_range(self):
        file = self.path / 'bin.cgyro.ky_flux'
        with file.open('r+b') as stream:
            stream.truncate(file.stat().st_size * 3 // 4)
        reader = external.Diagnostics(self.path)
        self.assertEqual(reader.capabilities()[0]['flux'], [0., 3., 3])
        with self.assertRaisesRegex(ValueError, '时间范围'):
            reader.flux(start=0., end=6.)
        _, window = reader.flux(tail=1.)
        self.assertEqual(window, [0., 3., 3])

    def test_theta_zero_output_can_plot_power_but_not_surface_reconstruction(self):
        grid = np.loadtxt(self.path / 'out.cgyro.grids'); grid[10] = 1
        np.savetxt(self.path / 'out.cgyro.grids', grid)
        for name in ('phi', 'apar'):
            file = self.path / ('bin.cgyro.kxky_' + name)
            old = np.fromfile(file).reshape((2, 2, 2, 3, 4), order='F')
            old[:, :, :1].ravel(order='F').tofile(file)
        reader = external.Diagnostics(self.path)
        caps, problems = reader.capabilities()
        self.assertIn('phi', caps)
        self.assertNotIn('pair', caps)
        self.assertIn('THETA_PLOT', problems['pair'])
        self.assertEqual(len(reader.power('phi')[0]), 3)

    def test_duplicate_time_and_malformed_binary_are_diagnosed(self):
        with (self.path / 'bin.cgyro.ky_flux').open('ab') as stream:
            stream.write(b'x')
        caps, problems = external.Diagnostics(self.path).capabilities()
        self.assertNotIn('flux', caps)
        self.assertIn('未写完', problems['flux'])
        np.savetxt(self.path / 'out.cgyro.time', [[0, 0, 0, 0], [0, 0, 0, 0]])
        with self.assertRaisesRegex(ValueError, '重复'):
            external.Diagnostics(self.path)


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.card = write_case(self.path / 'nl')

    def test_pair_maps_species_by_physics_and_rejects_gradients_and_unknown_changes(self):
        reordered = dict(self.card)
        for base in transport.SPECIES_KEYS[:6]:
            reordered[base + '_1'], reordered[base + '_2'] = self.card[base + '_2'], self.card[base + '_1']
        reordered['N_RADIAL'] = 32
        mapping, differences = transport.pair_cards(self.card, reordered)
        self.assertEqual(mapping, [1, 0])
        self.assertIn('N_RADIAL: 2 → 32', differences)
        reordered['DLNTDR_2'] += .1
        with self.assertRaisesRegex(ValueError, '梯度'):
            transport.pair_cards(self.card, reordered)
        changed = dict(self.card, NEW_PHYSICS_SWITCH=1)
        with self.assertRaisesRegex(ValueError, 'NEW_PHYSICS_SWITCH'):
            transport.pair_cards(self.card, changed)

    def test_reconstruction_normalization_overlap_and_sign(self):
        values = transport.reconstruct([.1, .3], [2., 4.], [0., .05, .1, .2, .3, .4], np.full(6, 10.))
        np.testing.assert_allclose(values[2:5], [4., 12., 24.])
        self.assertTrue(np.all(np.isnan(values[[0, 1, 5]])))
        negative = transport.reconstruct([.1, .3], [-2., -4.], [.1, .2], [10., 10.])
        np.testing.assert_allclose(negative, [-4., -12.])

    def indexed(self):
        root = metadata.fixture()
        case = root['CGYRO_scan']['RUN_DB']['Jet']['nr=1_rho=0.33']
        entry = case['__SCANS__']['N_THETA']
        entry['tasks'] = {}
        for i, (ky, nr) in enumerate([(.1, 24), (.2, 24), (.1, 32), (.2, 32)]):
            point = 'p' + str(i)
            label = str(ky)
            path = self.path / point
            write_case(path, nonlinear=0, ky=[ky], nr=nr)
            row = dict(task_id=point, values=dict(N_THETA=2, KY=ky), input_parameters=dict(N_RADIAL=nr),
                       coordinate_path=['N_THETA', '2', 'lin', label],
                       result_path=['N_THETA', '2', 'lin', label, 'N_RADIAL=' + str(nr)])
            entry['tasks'][point] = row
            node = case.setdefault('N_THETA', {}).setdefault('2', {}).setdefault('lin', {}).setdefault(label, {})
            node['N_RADIAL=' + str(nr)] = fixture.OMFITcgyro(path)
        entry['info']['scan_axes'][0]['values'] = [2]
        root['CGYRO_scan']['RUN_DB']['__RUNS__'] = {}
        return root

    def test_full_coordinates_keep_nradial_grids_separate(self):
        root = self.indexed()
        entry = list(transport.selected_result.__globals__['result_records'](root['CGYRO_scan']).values())[0]
        groups, issues = transport.spectrum_groups(root['CGYRO_scan'], entry)
        self.assertEqual(issues, [])
        self.assertEqual(len(groups), 2)
        self.assertEqual(sorted(len(g['bindings']) for g in groups.values()), [2, 2])
        for group in groups.values():
            spectrum = transport.linear_spectrum(root['CGYRO_scan'], group['bindings'], 0, 1, -1, .02)
            np.testing.assert_allclose(spectrum['ky'], [.1, .2])
            np.testing.assert_allclose(spectrum['weight'], [23., 23.])
        group = list(groups.values())[0]
        # An explicit stale binding cannot silently switch to a replacement.
        binding = group['bindings'][0]
        node = root['CGYRO_scan']['RUN_DB']
        for part in binding['location'][:-1]:
            node = node[part]
        node[binding['location'][-1]] = fixture.OMFITcgyro(self.path / 'p0')
        with self.assertRaises(ValueError):
            transport.linear_spectrum(root['CGYRO_scan'], group['bindings'], 0, 1, -1, .02)

    def test_external_only_project_has_working_controls(self):
        root = dict(SETTINGS=dict(WORKBENCH={}), CGYRO_scan={})
        key = external.register(root['CGYRO_scan'], self.path / 'nl')
        root['SETTINGS']['WORKBENCH']['cgyro_result_view'] = dict(result_mode='transport')
        ui = metadata.UI()
        panel = controls.TransportPanel(root, ui, 'root', metadata.browser.selected_record,
                                        metadata.browser._run_options, lambda: None)
        self.assertTrue(panel.render())
        self.assertIn('绘制输运结果', ui.buttons)
        view = root['SETTINGS']['WORKBENCH']['cgyro_result_view']
        self.assertEqual(view['transport_external'], key)
        self.assertEqual(view['transport_kind'], 'flux')

    def test_each_renderer_reads_only_selected_records_and_keeps_arrays_out_of_project(self):
        root = self.indexed()
        key = external.register(root['CGYRO_scan'], self.path / 'nl')
        entry = list(fixture.index_api.result_records(root['CGYRO_scan']).values())[0]
        groups, _ = transport.spectrum_groups(root['CGYRO_scan'], entry)
        view = dict(transport_bindings=list(groups.values())[0]['bindings'], transport_external=key,
                    transport_species=0, transport_channel=1, transport_field=-1, transport_power_field='phi',
                    transport_start=0., transport_end=6., transport_tail=1., tail_fraction=1.)
        root['SETTINGS']['WORKBENCH']['cgyro_result_view'] = view
        class Notebook:
            def __init__(self, *args):
                pass
            def subplots(self, *args, **kwargs):
                kwargs.pop('label', None)
                return plt.subplots(*args, **kwargs)
        for kind in ('ql', 'flux', 'power', 'pair'):
            view['transport_kind'] = kind
            with patch.object(transport, 'fit_figure_window'):
                figure = transport.plot_transport(root, Notebook)
            figure.canvas.draw()
            self.assertTrue(figure.cgyro_transport_provenance)
            if kind == 'pair':
                self.assertEqual(len(figure.axes), 2)
                self.assertEqual(len(figure.axes[0].lines), 2)
            plt.close(figure)
        self.assertNotIn('QLW', root['CGYRO_scan'])
        self.assertNotIn('_PLOT_CACHE', root['CGYRO_scan'])
        json.dumps(view)


if __name__ == '__main__':
    unittest.main()
