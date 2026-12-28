# -*-Python-*-
# Created by meneghini at 2013/03/08 15:34

import copy
from OMFITlib_tglf_parameters import validate_flux_species

inputTGLF = None
if 'input.tglf' in root['FILES']:
    inputTGLF = root['FILES']['input.tglf']

defaultVars(inputTGLF=inputTGLF)

if inputTGLF is None:
    raise OMFITexception('Need an input.tglf file to run TGLF')

# Constraints and transport flags belong to the submitted copy only.
inputTGLF = inputTGLF.duplicate() if hasattr(inputTGLF, 'duplicate') else copy.deepcopy(inputTGLF)
constraints = root.get('constraint_vars', {})
if constraints:
    for k in inputTGLF:
        exec("%s = inputTGLF['%s']" % (k, k))
    for k, v in constraints.items():
        inputTGLF[k] = eval(v)
inputTGLF['USE_TRANSPORT_MODEL'] = True
inputs = [(inputTGLF, 'input.tglf')]

# OMFITtglf takes the whole running directory
outputs = ['./']

OMFITx.executable(root, inputs, outputs)

result = OMFITtglf(root['SETTINGS']['SETUP']['workDir'])
validate_flux_species(result['gbflux']['data'], inputTGLF.get('NS', 2))
root['FILES'] = result
root.get('_workbench_index', {}).pop(('FILES',), None)
