"""Register a nonlinear directory without embedding data."""
from tkinter import filedialog
from OMFITlib_plot_style import project_root
from OMFITlib_cgyro_external import register

project = project_root(root)
path = filedialog.askdirectory(title='选择 OMFIT 所在机器可访问的 CGYRO 非线性目录')
if path:
    key = register(project['CGYRO_scan'], path)
    view = project['SETTINGS']['WORKBENCH'].setdefault('cgyro_result_view', {})
    view.update(dict(result_mode='transport', transport_external=key))
    print('已保存外部目录引用；请在结果与记录中选择输运绘图。')
