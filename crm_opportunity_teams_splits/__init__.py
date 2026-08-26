# Part of the crm_opportunity_teams_splits module.

from . import models


def post_init_hook(env):
    """Give a distribution to the opportunities that already exist.

    Installing the module on a live database would otherwise leave every
    existing opportunity with a salesperson but no revenue split, a state the
    module forbids: the records would be rejected on their next save.
    """
    env['crm.lead']._backfill_revenue_splits()
