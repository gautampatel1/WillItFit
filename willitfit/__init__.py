"""Will It Fit? Uncertainty-aware furniture passability through real delivery paths.

CS 5330 Pattern Recognition and Computer Vision term project, Northeastern University.
"""

from .geometry import Box, Doorway, HallwayTurn, Measurement, Path
from .uncertainty import probability_of_fit, rank_measurements, clearance_margin
from . import baselines

__all__ = [
    "Box",
    "Doorway",
    "HallwayTurn",
    "Measurement",
    "Path",
    "probability_of_fit",
    "rank_measurements",
    "clearance_margin",
    "baselines",
]
