"""Compatibility entry for the indexed transport browser."""
from OMFITlib_plot_style import project_root
from OMFITlib_gui_api import plot_view
from builtins import ValueError

project = project_root(root)
view = project['SETTINGS']['WORKBENCH'].get('cgyro_result_view', {})
if view.get('result_mode', '') != 'transport':
    raise ValueError('请先在“CGYRO 扫描 → 结果与记录 → 准线性 / 非线性输运”选择记录和网格。')
view['transport_kind'] = 'power'
plot_view(project['PLOTS']['CGYRO_results'], transport=True)
