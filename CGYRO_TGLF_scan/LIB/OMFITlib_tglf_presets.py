"""Shared literature model switches for TGLF scans and TGYRO inputs."""
from builtins import dict, list, set
from collections import OrderedDict
import copy

# Only switches listed in the table or supplied input cards are overrides.
# In particular the four species in Kim's JET case describe its input plasma.
_paper_common = dict(SAT_RULE=2, NMODES=6, NKY=19, NBASIS_MIN=2, NBASIS_MAX=6,
                     USE_BPER=True, USE_BPAR=False, USE_AVE_ION_GRID=True,
                     ALPHA_MACH=0.0, ALPHA_E=1.0, ALPHA_QUENCH=0.0)
_paper_cards = dict(_paper_common, XNU_MODEL=3, WIDTH_MIN=-0.3, WIDTH=3.0, WDIA_TRAPPED=1.0,
                    USE_MHD_RULE=True, UNITS='CGYRO', ALPHA_ZF=-1.0)
PAPER_PRESETS = OrderedDict([
    ('kim_jet', ('Kim（JET）', dict(_paper_common, GEOMETRY_FLAG=1, KYGRID_MODEL=4, FILTER=2.0))),
    ('di_siena_iter', ('Di Siena（ITER）', dict(_paper_cards, KYGRID_MODEL=4, FILTER=-0.1))),
    ('najlaoui_jet', ('Najlaoui（JET）', dict(_paper_cards, KYGRID_MODEL=1, FILTER=-1.5))),
])

TGYRO_REVISIONS = OrderedDict([
    ('0 - Customize settings', 0),
    ('2 - Quench rule (2009)', 2),
    ('3 - Spectral shift ExB shear model', 3),
    ('4 - Momentum transport without EM terms', 4),
    ('Kim (JET)', 'kim_jet'),
    ('Di Siena (ITER)', 'di_siena_iter'),
    ('Najlaoui (JET)', 'najlaoui_jet'),
])


def tgyro_revision_choice(settings, tgyro):
    """Display a saved preset without reapplying it when a window opens."""
    revision = tgyro.get('TGYRO_TGLF_REVISION', 3)
    state = settings.get('TGLF_PAPER_PRESET', {})
    if revision == 0 and settings.get('PHYSICS', {}).get('Customized_TGLF_input', False):
        # The former two-step GUI could save a pending, unapplied "chosen".
        # Identify the applied switches, without changing the current card.
        applied = state.get('applied', {})
        for name, (label, values) in PAPER_PRESETS.items():
            if applied == values:
                return name
    return revision


def select_tgyro_revision(settings, card, tgyro, chosen):
    """Commit a native revision-dropdown selection; never stage paper IDs."""
    if chosen in PAPER_PRESETS:
        apply_tgyro_preset(settings, card, tgyro, chosen)
    elif chosen in (0, 2, 3, 4):
        if settings.get('TGLF_PAPER_PRESET', {}).get('applied', {}):
            apply_tgyro_preset(settings, card, tgyro, 'input')
        tgyro['TGYRO_TGLF_REVISION'] = chosen
    else:
        raise ValueError('Unknown TGLF revision: ' + str(chosen))
    settings['TGLF_REVISION_CHOICE'] = chosen


def apply_tgyro_preset(settings, card, tgyro, chosen):
    """Explicit apply only. Release previous overrides; keep intervening edits."""
    values = {} if chosen == 'input' else PAPER_PRESETS[chosen][1]
    state = settings.setdefault('TGLF_PAPER_PRESET', {})
    previous = state.get('applied', {})
    original = state.get('original', {})
    for name, value in previous.items():
        if name in card and card[name] == value:
            saved = original[name]
            if saved['present']:
                card[name] = saved['value']
            else:
                card.pop(name, None)
    original = {name: dict(present=name in card, value=copy.deepcopy(card.get(name, None)))
                for name in values}
    card.update(values)
    state.update(dict(chosen=chosen, original=original, applied=copy.deepcopy(values)))
    # Revision presets in TGYRO can override input.tglf at solver startup.
    # Use explicit local switches. Species and profile fields are untouched.
    if values:
        state.setdefault('revision', dict(present='TGYRO_TGLF_REVISION' in tgyro,
                                         value=tgyro.get('TGYRO_TGLF_REVISION', None)))
        tgyro['TGYRO_TGLF_REVISION'] = 0
    elif 'revision' in state:
        saved = state.pop('revision')
        if tgyro.get('TGYRO_TGLF_REVISION', None) == 0:
            if saved['present']:
                tgyro['TGYRO_TGLF_REVISION'] = saved['value']
            else:
                tgyro.pop('TGYRO_TGLF_REVISION', None)
    settings.setdefault('PHYSICS', {})['Customized_TGLF_input'] = True
