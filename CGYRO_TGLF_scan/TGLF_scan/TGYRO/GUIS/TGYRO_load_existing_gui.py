# -*-Python-*-
# Created by smithsp at 2015/03/10 11:52

from OMFITlib_gui_api import gui_view, task_action

OMFITx.TitleGUI('TGYRO load existing run GUI')


def load_existing(location):
    d, server, tunnel = eval(location)
    task_action(root['SCRIPTS']['load_remote'], server=server, tunnel=tunnel, remote_dir=d, load_input_gacode=True)
    gui_view(root['GUIS']['TGYROgui'])


OMFITx.FilePicker(
    "scratch['existing_dir']",
    lbl='Directory of existing TGYRO run',
    default='',
    transferRemoteFile=None,
    directory=True,
    postcommand=load_existing,
)
