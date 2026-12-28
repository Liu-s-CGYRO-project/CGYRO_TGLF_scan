"""Shared literature model switches for TGLF scans and TGYRO inputs."""
# OMFIT injects pylab.all, which does not consume a generator like builtins.all.
from builtins import all, dict, list, set
from collections import OrderedDict
import copy
from OMFITlib_tglf_parameters import FIELDS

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


_TGYRO_PRESET_PROPERTY = 'tglf_paper_preset'

# A paper overrides its listed switches. Existing model fields stay present
# and use their defaults when the paper does not specify them. Actual plasma,
# species and equilibrium data are not model defaults.
_PLASMA_FIELDS = {'BETAE', 'XNUE', 'ZEFF', 'DEBYE', 'VEXB', 'VEXB_SHEAR'}
TGYRO_MODEL_FIELDS = {name for name, (_, _, group) in FIELDS.items()
                      if group not in ('species', 'geometry', 'sa') and name not in _PLASMA_FIELDS}
TGYRO_MODEL_FIELDS.update({'GEOMETRY_FLAG', 'UNITS', 'NEW_EIKONAL', 'B_MODEL_SA', 'FT_MODEL_SA'})

# Original TGYRO custom-revision controls for SAT_RULE=2 (all three papers).
# UNITS follows the native SAT2 rule; the other values are the control defaults.
_TGYRO_SAT2_DEFAULTS = dict(ALPHA_ZF=1.0, XNU_MODEL=2, WDIA_TRAPPED=0.0, UNITS='CGYRO')


def tgyro_preset_values(chosen, fields=()):
    """Keep existing known model fields at defaults, then apply the paper."""
    values = {name: FIELDS[name][0] for name in fields
              if name in TGYRO_MODEL_FIELDS and name in FIELDS}
    values.update(_TGYRO_SAT2_DEFAULTS)
    values.update(PAPER_PRESETS[chosen][1])
    return values



def _preset_state(settings, card):
    """A preset belongs to its input card, not to the last displayed run."""
    properties = getattr(card, 'OMFITproperties', None)
    if properties is not None:
        return copy.deepcopy(properties.get(_TGYRO_PRESET_PROPERTY, {}))
    # Plain mappings are also supported by callers outside the OMFIT tree.
    state = settings.get('TGLF_PAPER_PRESET', {})
    return copy.deepcopy(state) if state.get('_card_id', None) == id(card) else {}


def _store_preset_state(settings, card, state):
    state = copy.deepcopy(state)
    state.pop('_card_id', None)
    properties = getattr(card, 'OMFITproperties', None)
    if properties is not None:
        properties[_TGYRO_PRESET_PROPERTY] = state
    else:
        state['_card_id'] = id(card)
    settings['TGLF_PAPER_PRESET'] = copy.deepcopy(state)


def _matches(card, chosen):
    paper = PAPER_PRESETS[chosen][1]
    expected = tgyro_preset_values(chosen, card)
    return (all(name in card and card[name] == value for name, value in paper.items())
            and all(card[name] == expected[name] for name in card if name in TGYRO_MODEL_FIELDS))


def tgyro_revision_choice(settings, tgyro, card=None):
    """Describe the current input; never apply switches while opening a GUI."""
    revision = tgyro.get('TGYRO_TGLF_REVISION', 3)
    state = settings.get('TGLF_PAPER_PRESET', {}) if card is None else _preset_state(settings, card)
    if card is not None:
        settings['TGLF_PAPER_PRESET'] = copy.deepcopy(state)
    if revision == 0:
        # The last window's scenario switch does not belong to a reloaded card.
        # Respect an explicit return to numeric revision 0 on this very card.
        if state.get('chosen', None) == 'input' and not state.get('applied', {}):
            return revision
        applied = state.get('applied', {})
        for name, (label, values) in PAPER_PRESETS.items():
            if _matches(applied if card is None else card, name):
                if card is not None:
                    settings.setdefault('PHYSICS', {})['Customized_TGLF_input'] = True
                if card is not None and not state:
                    # Legacy cases did not store per-card provenance. Recognize
                    # their actual switches, without borrowing another case's
                    # pre-preset values from the global SETTINGS dictionary.
                    state = dict(chosen=name, applied=copy.deepcopy(values),
                                 original={key: dict(present=True, value=copy.deepcopy(card[key]))
                                           for key in values},
                                 revision=dict(present=True, value=revision))
                    _store_preset_state(settings, card, state)
                return name
    return revision


def select_tgyro_revision(settings, card, tgyro, chosen):
    """Commit a native revision-dropdown selection; never stage paper IDs."""
    if chosen in PAPER_PRESETS:
        apply_tgyro_preset(settings, card, tgyro, chosen)
    elif chosen in (0, 2, 3, 4):
        if _preset_state(settings, card).get('applied', {}):
            apply_tgyro_preset(settings, card, tgyro, 'input')
        tgyro['TGYRO_TGLF_REVISION'] = chosen
    else:
        raise ValueError('Unknown TGLF revision: ' + str(chosen))
    settings['TGLF_REVISION_CHOICE'] = chosen


def apply_tgyro_preset(settings, card, tgyro, chosen):
    """Apply paper overrides on native defaults without removing model fields."""
    state = _preset_state(settings, card)
    previous = state.get('applied', {})
    # Retain keys from the current card and from the 1.24.83 removal metadata.
    # Restoring an earlier preset below can temporarily release added keys.
    fields = set(card) | set(previous) | set(state.get('removed', {}))
    original = state.get('original', {})
    for name, value in previous.items():
        if name in card and card[name] == value:
            saved = original.get(name, dict(present=True, value=copy.deepcopy(card[name])))
            if saved['present']:
                card[name] = saved['value']
            else:
                card.pop(name, None)
    for name, value in state.get('removed', {}).items():
        if name not in card:
            card[name] = copy.deepcopy(value)
    values = {} if chosen == 'input' else tgyro_preset_values(chosen, fields | set(card))
    original = {name: dict(present=name in card, value=copy.deepcopy(card.get(name, None)))
                for name in values}
    card.update(values)
    state.pop('removed', None)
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
    _store_preset_state(settings, card, state)
    settings.setdefault('PHYSICS', {})['Customized_TGLF_input'] = True


def revised_tgyro_inputs(settings, card, tgyro, chosen):
    """Edit independent working cards; archived file objects stay untouched."""
    if chosen not in PAPER_PRESETS and chosen not in (0, 2, 3, 4):
        raise ValueError('Unknown TGLF revision: ' + str(chosen))
    state = _preset_state(settings, card)

    def duplicate(value):
        # OMFIT deepcopy can retain the same backing filename. duplicate()
        # writes an independent file and preserves the object's input format.
        method = getattr(value, 'duplicate', None)
        result = method() if callable(method) else copy.deepcopy(value)
        if getattr(result, 'OMFITproperties', None) is not None:
            result.OMFITproperties = copy.deepcopy(result.OMFITproperties)
        return result

    working_card, working_tgyro = duplicate(card), duplicate(tgyro)
    pending = dict(PHYSICS=dict(Customized_TGLF_input=True))
    _store_preset_state(pending, working_card, state)
    select_tgyro_revision(pending, working_card, working_tgyro, chosen)
    settings['TGLF_PAPER_PRESET'] = copy.deepcopy(pending['TGLF_PAPER_PRESET'])
    settings['TGLF_REVISION_CHOICE'] = chosen
    settings.setdefault('PHYSICS', {})['Customized_TGLF_input'] = True
    return working_card, working_tgyro
