# -*-Python-*-
# Created by smithsp at 2013/06/03 14:20
#
# load_remote script loads TGYRO files after job is completed

defaultVars(
    server=root['SETTINGS']['REMOTE_SETUP']['server'],
    tunnel=root['SETTINGS']['REMOTE_SETUP']['tunnel'],
    remote_dir=root['SETTINGS']['REMOTE_SETUP']['workDir'],
    load_input_gacode=True,
)

runid = str(root['SETTINGS']['EXPERIMENT']['runid'])
print('Loading remote simulation for runid `%s` from %s on %s through %s' % (runid, remote_dir, server, tunnel))

local_dir = root['SETTINGS']['SETUP']['workDir']
OMFITx.initWorkdir(root, server=server, tunnel=tunnel, workdir=local_dir, remotedir=remote_dir, clean='local')

# take all outputs
outputs = remote_dir.rstrip('/') + '/*'

# dowsync remote results
OMFITx.remote_downsync(server, outputs, local_dir, tunnel=tunnel)

# check that everything would be loaded all right
try:
    tmp = OMFITtgyro(local_dir)
except Exception:
    for k in range(10):
        printe('Are you sure that pygacode tools is up-to-date with the version of GACODE that was run?')
    raise

# Validate this download before clearing the working output or replacing inputs.
# The first DIR supplies the representative input recorded by saveTGYRO.
loaded_tgyro = OMFITgacode(os.path.join(local_dir, 'input.tgyro.gen'))
directories = list(loaded_tgyro['DIR'].keys())
if not directories:
    raise ValueError('The downloaded input.tgyro.gen has no DIR entries.')
first = str(directories[0])
model_dir = os.path.join(local_dir, first)
model = root['SETTINGS'].get('PHYSICS', {}).get('Turb_Model', '')
first_model = os.path.basename(os.path.normpath(first)).upper()
other_model = first_model.startswith(('MMM', 'GYRO', 'GLF23', 'CGYRO', 'NEO'))
needs_tglf = first_model.startswith('TGLF') or (not other_model and model in ('TGLF', 'OMFIT QLGYRO'))
loaded_inputs = {'input.tgyro': loaded_tgyro}
for k in ('tglf', 'glf23', 'gyro'):
    name = 'input.' + k
    path = os.path.join(model_dir, name)
    if not os.path.isfile(path) or not os.path.getsize(path):
        if k == 'tglf' and needs_tglf:
            raise ValueError('Missing or empty TGLF input for this run: ' + path +
                             '. The run was not archived. Check the download and load it again.')
        continue
    card = OMFITgacode(path)
    list(card.keys())  # Force lazy parsing before committing any of the new inputs.
    loaded_inputs[name] = card

root['SCRIPTS']['reset'].runNoGUI(soft=True)
root['OUTPUTS']['output'] = tmp
for name, card in loaded_inputs.items():
    root['INPUTS'][name] = card

# load PROFILES_GEN output files
input_gacode_location = parseLocation(root['SETTINGS']['DEPENDENCIES']['input_gacode'])

if load_input_gacode and os.path.exists(os.path.join(local_dir, 'input.gacode')):
    eval(buildLocation(input_gacode_location[:-1]))['input.gacode'] = OMFITinputgacode(os.path.join(local_dir, 'input.gacode'))

# load TGYRO output input.gacode.new (or last one generated)
if os.path.exists(os.path.join(local_dir, 'input.gacode.new')):
    root['OUTPUTS']['input.gacode'] = OMFITinputgacode(os.path.join(local_dir, 'input.gacode.new'))
else:
    ips = {}
    for item in glob.glob(os.path.join(local_dir, 'input.gacode.*')):
        if re.match('.*/input.gacode.[0-9]+$', item):
            ips[int(re.sub('.*/input.gacode.([0-9]+)$', r'\1', item))] = item
    if len(ips):
        root['OUTPUTS']['input.gacode'] = OMFITinputgacode(ips[sorted(ips.keys())[-1]])
