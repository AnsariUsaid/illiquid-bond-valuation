"""illiquid: a valuation engine for rarely traded bonds.

It estimates a fair price for each bond together with a prediction interval
that is calibrated, i.e. a 90% interval really contains the price ~90% of the time.
"""

import os

# Use at most 2 threads for model training, unless the user chose a number themselves.
# The model library starts one thread per CPU core by default, and those threads wait for
# each other at every training step. On a machine that is busy with anything else, they
# mostly wait: measured 95-124 s with 8 threads vs 49 s with 2, with identical results.
# This must run before scikit-learn is imported, which is why it lives here.
os.environ.setdefault("OMP_NUM_THREADS", "2")

__version__ = "0.1.0"
