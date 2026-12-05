from OMFITlib_tgyro_plot_selection import residual_history

# -*-Python-*-
# Created by thomek at 27 Sep 2016  16:43

# Residual Convergence
fig = plt.figure()
title('Global Residual')
xlabel('Iteration')
ylabel('Residual')
yscale('log')
mk = ['o', '^', 's', 'D', 'x', '.', 'v', '8', '+', '*']
for i, run in enumerate(scratch['plot_runids']):
    if i >= len(mk):
        printi('This will plot only {} runs at once'.format(len(mk)))
    else:
        output = root['RUN_DB'][run]['OUTPUTS']['output']
        residual, selected, metric = residual_history(output, root['SETTINGS'])
        line, = plot(arange(len(residual)), residual, marker=mk[i], label=f'{run}, {metric}, it {selected} ({residual[selected]:.6g})')
        axvline(selected, color=line.get_color(), ls='--', lw=1)
if scratch['plot_runids']:
    legend(loc='best').set_draggable(True)
