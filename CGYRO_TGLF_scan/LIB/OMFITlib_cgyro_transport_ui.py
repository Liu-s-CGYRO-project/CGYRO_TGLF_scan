"""Compact transport controls inside the existing CGYRO result browser."""
from builtins import (KeyError, OSError, ValueError, any, dict, enumerate, float, int, len, list, str)
from collections import OrderedDict
from pathlib import Path
from tkinter import filedialog, messagebox
from OMFITlib_gui_api import plot_view
from OMFITlib_cgyro_external import references, register, remove, generated_input, FIELDS
from OMFITlib_cgyro_transport import spectrum_groups, selected_card, pair_cards


class TransportPanel:
    def __init__(self, root, ui, prefix, select_record, run_options, refresh):
        self.root, self.ui, self.prefix = root, ui, prefix
        self.module = root['CGYRO_scan']
        self.view = root['SETTINGS']['WORKBENCH'].setdefault('cgyro_result_view', {})
        self.select_record, self.run_options, self.refresh = select_record, run_options, refresh

    def combo(self, key, options, label, update=True):
        if self.view.get(key, '') not in options.values():
            self.view[key] = list(options.values())[0]
        self.ui.ComboBox(self.prefix + "['" + key + "']", options, label, state='readonly', updateGUI=update)

    def render(self):
        self.combo('result_mode', OrderedDict([('频率 / 增长率', 'frequency'),
                    ('准线性 / 非线性输运', 'transport')]), '结果内容')
        if self.view['result_mode'] == 'frequency':
            return False
        self.ui.Label('非线性数据保留在外部目录；工程只保存引用。', align='left')
        self.ui.Button('添加非线性目录引用…', self.add, refresh_tree=False)
        external = references(self.module)
        record = None
        if external:
            options = OrderedDict(('{} · {} [{}]'.format(item['label'], item['path'], key[:8]), key)
                                  for key, item in external.items())
            previous = self.view.get('transport_external', '')
            self.combo('transport_external', options, '非线性案例')
            key = self.view['transport_external']
            record = external[key]
            if previous != key or self.view.get('transport_time_source', '') != key:
                self.view.update(dict(transport_time_source=key, transport_start='', transport_end=''))
            with self.ui.same_row():
                self.ui.Button('刷新外部案例', self.reload, refresh_tree=False)
                self.ui.Button('重新定位…', self.relocate, refresh_tree=False)
                self.ui.Button('移除引用', self.remove, refresh_tree=False)
        groups, entry, problems = {}, None, []
        try:
            _, token, entry, options = self.select_record(self.root, resolve_stopped=False)
            self.ui.ComboBox(self.prefix + "['run_token']", options, '线性结果记录', state='readonly', updateGUI=True)
            groups, problems = spectrum_groups(self.module, entry)
        except (KeyError, OSError, ValueError) as exc:
            _, options = self.run_options(self.root)
            if options:
                self.ui.ComboBox(self.prefix + "['run_token']", options, '线性结果记录', state='readonly', updateGUI=True)
            problems.append(str(exc))
        card = None
        if groups:
            self.combo('transport_grid', OrderedDict((group['label'] + ' [' + key[:8] + ']', key)
                       for key, group in groups.items()), '线性网格')
            key = self.view['transport_grid']
            group = groups[key]
            context = entry['selection_key'] + ':' + key
            if self.view.get('transport_context', '') != context:
                self.view.update(dict(transport_context=context, transport_bindings=group['bindings']))
            self.view['transport_context_label'] = '{} | {} | {}'.format(entry.get('runid', ''), entry.get('case_id', ''), group['label'])
            self.ui.Button('刷新线性结果选择', self.rebind, refresh_tree=False)
            try:
                card = selected_card(self.module, self.view['transport_bindings'])
                if card['NONLINEAR_FLAG'] != 0:
                    card = None
            except (KeyError, OSError, ValueError) as exc:
                problems.append(str(exc))
        kinds = OrderedDict()
        if card is not None:
            kinds['线性准线性权重'] = 'ql'
        caps = record['capabilities'] if record and Path(record['path']).is_dir() else {}
        if record and not caps:
            self.ui.Label('外部目录不可访问，请重新定位。原引用已保留。', align='left')
        if 'flux' in caps:
            kinds['非线性通量谱'] = 'flux'
        if any(field in caps for field in FIELDS):
            kinds['非线性场功率谱'] = 'power'
        if card is not None and caps.get('pair', False):
            try:
                pair_cards(card, generated_input(Path(record['path']) / 'input.cgyro.gen'))
                if len(self.view['transport_bindings']) >= 2:
                    kinds['QL / NL 重构对比'] = 'pair'
            except (KeyError, OSError, ValueError) as exc:
                problems.append(str(exc))
        if not kinds:
            self.ui.Label('当前选择没有可绘制的输运诊断。', align='left')
        else:
            self.combo('transport_kind', kinds, '绘图内容')
            kind = self.view['transport_kind']
            source = ([dict((key, card[key + '_' + str(i + 1)]) for key in ('Z', 'MASS'))
                       for i in range(int(card['N_SPECIES']))] if kind in ('ql', 'pair') else record['species'])
            if kind != 'power':
                self.combo('transport_species', OrderedDict(('{} · Z={:g}, MASS={:g}'.format(i + 1, item['Z'], item['MASS']), i)
                           for i, item in enumerate(source)), '物种')
                self.combo('transport_channel', OrderedDict([('粒子通量', 0), ('热通量', 1), ('动量通量', 2)]), '通量')
                nf = int(card['N_FIELD']) if kind in ('ql', 'pair') else int(record['nfield'])
                options = OrderedDict([('全部场贡献之和', -1)])
                options.update((name, i) for i, name in enumerate(FIELDS[:nf]))
                self.combo('transport_field', options, '场贡献')
            else:
                self.combo('transport_power_field', OrderedDict((field, field) for field in FIELDS if field in caps), '场')
                self.view.setdefault('transport_species', 0)
                self.view.setdefault('transport_channel', 1)
                self.view.setdefault('transport_field', -1)
            if kind in ('ql', 'pair'):
                self.view.setdefault('tail_fraction', .02)
                self.ui.Entry(self.prefix + "['tail_fraction']", '线性末段平均比例', default=.02)
            if kind != 'ql':
                for key, default in [('transport_start', ''), ('transport_end', ''), ('transport_tail', .5)]:
                    self.view.setdefault(key, default)
                self.ui.Entry(self.prefix + "['transport_start']", '非线性起始时间（留空自动）', default='')
                self.ui.Entry(self.prefix + "['transport_end']", '非线性结束时间（留空自动）', default='')
                self.ui.Entry(self.prefix + "['transport_tail']", '非线性末段平均比例', default=.5)
                self.ui.Label('已有时间 {:g}…{:g}；按实际时间加权平均，图中标注采用范围。'.format(*record['time']), align='left')
            self.ui.Button('绘制输运结果', self.draw, refresh_tree=False)
        if record:
            problems.extend(record.get('problems', {}).values())
        if problems:
            self.ui.Label('\n'.join(problems[:4]), align='left', wraplength=650)
        return True

    def _change(self, action):
        try:
            action()
        except (KeyError, OSError, ValueError) as exc:
            messagebox.showerror('CGYRO 外部案例', str(exc))
            return
        self.refresh()

    def add(self):
        path = filedialog.askdirectory(title='选择 OMFIT 所在机器可访问的 CGYRO 非线性结果目录')
        if path:
            self._change(lambda: self.view.__setitem__('transport_external', register(self.module, path)))

    def reload(self):
        key = self.view['transport_external']
        record = references(self.module)[key]
        self._change(lambda: register(self.module, record['path'], record['label'], replace=key))

    def relocate(self):
        path = filedialog.askdirectory(title='重新定位同一非线性案例（原数据不会复制到工程）')
        if path:
            key = self.view['transport_external']
            self._change(lambda: register(self.module, path, references(self.module)[key]['label'], replace=key))

    def remove(self):
        self._change(lambda: remove(self.module, self.view['transport_external']))

    def rebind(self):
        self.view['transport_context'] = ''
        self.refresh()

    def draw(self):
        plot_view(self.root['PLOTS']['CGYRO_results'], transport=True)
