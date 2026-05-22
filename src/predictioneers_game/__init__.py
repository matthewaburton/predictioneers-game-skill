"""Predictioneer's Game: BDM expected utility model and presentation tools.

Re-exports ``BDMModel`` as the package's public surface. The presentation
renderer lives in ``predictioneers_game.generate_presentation`` and is imported
directly when needed (it is also exposed via the ``predictioneers-render``
console script).
"""

from predictioneers_game.bdm_engine import BDMModel

__all__ = ["BDMModel"]
__version__ = "0.0.0+placeholder"
