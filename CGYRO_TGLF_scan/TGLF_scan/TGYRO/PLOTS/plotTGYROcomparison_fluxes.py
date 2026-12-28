# -*-Python-*-
# Created by thomek at 27 Sep 2016  16:43

from builtins import all, enumerate, int, len, range, zip

from OMFITlib_tgyro_plot_selection import plot_iteration, ion_flux_keys, power_exchange_keys

defaultVars(loggb=False, gb=True, nit=None)

selections = {run: plot_iteration(root['RUN_DB'][run]['OUTPUTS']['output'], root['SETTINGS'], nit)
              for run in scratch['plot_runids']}

fn = FigureNotebook(0, 'TGYRO Flux Matching')

for chkey, chtex, chname, mks in zip(
    ['eflux_e', 'eflux_i', 'pflux_e', 'pflux_i', 'mflux_e', 'mflux_i', 'p_e', 'p_i'],
    ['Q_e', 'Q_i', '\\Gamma_e', '\\Gamma_i', '\\Pi_e', '\\Pi_i', 'S_e', 'S_i'],
    [
        'Electron Energy',
        'Ion Energy',
        'Electron Particle',
        'Ion Particle',
        'Electron Momentum',
        'Ion Momentum',
        'Electron Power Flow',
        'Ion Power Flow',
    ],
    ['MW/m^2', 'MW/m^2', 'e19m^2/s', 'e19m^2/s', 'J/m^2', 'J/m^2', 'MW', 'MW'],
):

    fig, ax = fn.subplots(label=chname)
    channel, species = chkey.split('_')
    power = channel == 'p'
    unit_key = chtex.split('_')[0].lstrip('\\') + '_GB'
    use_gb = gb
    if power and gb and not all(unit_key in root['RUN_DB'][run]['OUTPUTS']['output'] for run in selections):
        # Don't combine normalized power with MW on the same axis.
        use_gb = False
        printe('S_GB unavailable for at least one run. Showing all power flows in MW.')
    colors = (cm.rainbow_r(linspace(0, 1, len(selections))) if len(selections) > 5
              else default_matplotlib_line_cycle)
    for i, run in enumerate(scratch['plot_runids']):
        record = root['RUN_DB'][run]
        output = record['OUTPUTS']['output']
        input_tgyro = record['INPUTS']['input.tgyro']
        ions = record['PROFILES_GEN']['input.gacode']['IONS']
        step = selections[run]
        run_label = f'{run} (it {step})'
        rho = output['rho'][step, :]
        scale = 1.0
        if power and use_gb:
            scale = 1 / output[unit_key][step, :]
        elif not power and not use_gb:
            scale = output[unit_key][step, :]

        def draw_component(key, caption, style, width=1):
            ax.plot(rho, output[key][step, :] * scale, color=colors[i],
                    linestyle=style, linewidth=width, label=f'{run_label} {caption}')

        if power:
            exchange, work = power_exchange_keys(species)
            draw_component(chkey + '_tot', f'Total({species})', '-')
            draw_component(chkey + '_aux', f'Aux({species})', '--')
            draw_component(exchange, f'Col Exc({species})', ':', 2)
            draw_component(work, f'Tur Exc({species})', '-.', 2)
            continue
        if chkey not in ('pflux_i', 'mflux_e'):
            total = 'mflux' if chkey == 'mflux_i' else chkey
            draw_component(total + '_tot', 'Total', '-')
            draw_component(total + '_target', 'target', '-.')
        if species == 'e':
            draw_component(chkey + '_tur', 'Turb(e)', '--', 2)
            draw_component(chkey + '_neo', 'Neo(e)', ':', 2)
        else:
            for s in range(1, int(input_tgyro['LOC_N_ION']) + 1):
                if not input_tgyro['TGYRO_THERM_FLAG{}'.format(s)]:
                    continue
                name = ions[s][0]
                turbulent, neoclassical = ion_flux_keys(output, channel, s)
                draw_component(turbulent, f'Turb({name})', '--', 2)
                draw_component(neoclassical, f'Neo({name})', ':', 2)

    ax.set_xlabel('$\\rho$')
    if use_gb:
        ax.set_ylabel('$%s/%s_{GB}$' % (chtex, chtex.split('_')[0]))
        if loggb:
            ax.set_yscale('symlog')
    else:
        ax.set_ylabel('$%s$ (%s)' % (chtex, mks))
    ax.legend(loc='best').set_draggable(True)
