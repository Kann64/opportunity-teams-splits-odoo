# Part of the crm_opportunity_teams_splits module.
"""Backfill the distributions after the tightening of RG-1.

Up to 19.0.1.0.0 an opportunity was allowed to carry a salesperson without any
revenue split. From 19.0.1.1.0 on, such an opportunity is rejected on save, so
the databases already running the module must be brought up to the invariant.
"""

import logging

from odoo import api, SUPERUSER_ID

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    initialized = env['crm.lead']._backfill_revenue_splits()
    _logger.info(
        'crm_opportunity_teams_splits: initialised the revenue distribution '
        'of %s opportunit%s.', initialized, 'y' if initialized == 1 else 'ies',
    )
