#
# Copyright 2008,2009 Free Software Foundation, Inc.
#
# SPDX-License-Identifier: GPL-3.0-or-later
#

# The presence of this file turns this directory into a Python package

'''
OFDMA mesh modem for up to five ANTSDR E200s: 5G NR LDPC, adaptive QAM,
same-band full duplex, and Fake Air for simulation.
'''
import os

# import pybind11 generated symbols into the ofdma_mesh namespace
try:
    # this might fail if the module is python-only
    from .ofdma_mesh_python import *
except ModuleNotFoundError:
    pass

# import any pure python here
from .e200_radio import e200_radio, hub_addresses, loop_delay_range
from .slip_watch import slip_watch
from .link_test import link_test
from .console import station_console
from .mac import mac
from .mac_core import MacConfig, MacCore, QueueFull
