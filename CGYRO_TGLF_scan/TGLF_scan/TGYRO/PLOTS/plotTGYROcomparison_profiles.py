# -*-Python-*-
# Created by grierson at 03  Aug 2016  17:13

from OMFITlib_tgyro_plot_selection import plot_iteration, profile_curve, saved_profile

defaultVars(iteration_step=None)

runs = root['RUN_DB']
selections = {}
for run in scratch['plot_runids']:
    outputs = runs[run]['OUTPUTS']
    nit = plot_iteration(outputs['output'], root['SETTINGS'], iteration_step)
    selections[run] = nit, saved_profile(outputs['output'], nit, outputs.get('input.gacode', None))

fig, ax = plt.subplots(2, 4)

for ip, ipkey, opkey, lpkey, ptex, pname, punits, pscale in zip(
    range(4),
    ['Te', 'Ti_1', 'ne', 'omega0'],
    ['te', 'ti1', 'ne', 'w0'],
    ['te', 'ti1', 'ne', 'a*gamma_e/cs'],
    ['T_e', 'T_i', 'n_e', '\\omega_0'],
    ['Electron Temperature', 'Ion Temperature', 'Electron Density', 'Toroidal Rotation'],
    ['keV', 'keV', 'e19m**-3', 'rad/s'],
    [1.0, 1.0, 1e-13, 1.0],
):

    ylim = None
    for i, run in enumerate(scratch['plot_runids']):
        input = root['RUN_DB'][run]['PROFILES_GEN']['input.gacode']
        output = root['RUN_DB'][run]['OUTPUTS']['output']
        a = np.max(input['rmin'])

        nit, input_new = selections[run]
        run_label = f'{run} (it {nit})'

        # Profiles in rho
        if i == 0:
            ax[0, ip].plot(input['rho'], input[ipkey], color='grey', label='Target', linewidth=2)  # Legend label
        else:
            ax[0, ip].plot(input['rho'], input[ipkey], color='grey')
        x, y = profile_curve(output, nit, input_new, opkey, ipkey, pscale)
        ax[0, ip].plot(x, y, label=run_label, linewidth=2)

        # a/L_X in rho
        if ipkey == 'omega0':
            cs = np.sqrt(input['Te'] * 1e3 * scipy.constants.e / 2.0 / scipy.constants.m_p)
            der = -(input['rmin'] / input['q']) * deriv(input['rmin'], input['omega0'])
            aol = a * der / cs
            aolt = output['a*gamma_e/cs']
            ylab = '$a\\gamma_E/c_s$'
        else:
            aol = -a * deriv(input['rmin'], input[ipkey]) / input[ipkey]
            aolt = output['a/L{}'.format(lpkey)]
            ylab = '$a/L{}$'.format(lpkey)
        # Setting good limits
        if ylim is None:
            ylim = [np.floor(np.min(aolt)), np.ceil(np.max(aolt))]
            if ylim[1] <= 1.0:
                ylim = [np.floor(np.min(aolt)), np.ceil(np.max(aolt) * 10.0) / 10.0]
        else:
            ylim2 = [np.floor(np.min(aolt)), np.ceil(np.max(aolt))]
            if ylim2[1] <= 1.0:
                ylim2 = [np.floor(np.min(aolt)), np.ceil(np.max(aolt) * 10.0) / 10.0]
            if ylim2[0] < ylim[0]:
                ylim[0] = ylim2[0]
            if ylim2[1] > ylim[1]:
                ylim[1] = ylim2[1]
        ax[1, ip].plot(input['rho'], aol, color='grey', linewidth=2)
        ax[1, ip].plot(output['rho'][nit, :], aolt[nit, :], label=run_label, linewidth=2)

    # Labels for profiles
    ax[0, ip].set_title(pname)
    ax[0, ip].set_ylabel('${}$'.format(ptex))

    # Labels for a/L_X
    ax[1, ip].set_title('Norm. Inverse Scale Length')
    ax[1, ip].set_xlabel('$\\rho$')
    ax[1, ip].set_ylim(ylim)
    ax[1, ip].set_ylabel(ylab)

ax[0, 0].legend(loc='best').set_draggable(True)
