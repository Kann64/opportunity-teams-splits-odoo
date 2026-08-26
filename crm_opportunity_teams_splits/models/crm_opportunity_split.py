# Part of the crm_opportunity_teams_splits module.

from odoo import api, fields, models

from .crm_lead import PARENT_WRITE_CONTEXT_KEY


class CrmOpportunitySplit(models.Model):
    """Revenue split of an opportunity between the members of its team.

    The percentage is entered by the user (BF-3) while the amount is computed
    from the expected revenue of the opportunity (BF-4 / BNF-1) and is
    automatically recomputed whenever the expected revenue changes (RG-4).

    The business rules bearing on a distribution (RG-1, RG-2, RG-3 and the
    restriction to team members) are implemented once on ``crm.lead``; this
    model only makes sure they are also evaluated when a split is edited
    outside of the opportunity form.
    """

    _name = 'crm.opportunity.split'
    _description = 'Opportunity Revenue Split'
    _order = 'lead_id, percentage desc, id'
    _rec_name = 'user_id'

    lead_id = fields.Many2one(
        comodel_name='crm.lead',
        string='Opportunity',
        required=True,
        ondelete='cascade',
        index=True,
    )
    user_id = fields.Many2one(
        comodel_name='res.users',
        string='Team Member',
        required=True,
        # Deleting a user must not silently drop their share: that would leave
        # the opportunity below 100% and, RG-1 being enforced on every write,
        # would make the record impossible to edit afterwards.
        ondelete='restrict',
        index=True,
        domain="[('share', '=', False)]",
    )
    percentage = fields.Float(
        string='Split (%)',
        required=True,
        default=100.0,
        digits=(16, 2),
        help='Share of the expected revenue allocated to this user. '
             'The sum of the splits of an opportunity must be equal to 100%.',
    )
    amount = fields.Monetary(
        string='Split Amount',
        compute='_compute_amount',
        store=True,
        readonly=True,
        currency_field='currency_id',
        help='Expected revenue of the opportunity multiplied by the split percentage. '
             'This value is computed and cannot be encoded manually.',
    )
    # Stored so that the monetary "amount" stays aggregable in the list, pivot
    # and graph views of the analysis report (BF-8): Odoo only aggregates a
    # monetary field whose currency field is itself stored.
    currency_id = fields.Many2one(
        comodel_name='res.currency',
        string='Currency',
        compute='_compute_currency_id',
        store=True,
        readonly=True,
    )
    company_id = fields.Many2one(
        comodel_name='res.company',
        string='Company',
        related='lead_id.company_id',
        store=True,
        index=True,
    )
    # Denormalised opportunity information, used as grouping axes in the report.
    stage_id = fields.Many2one(
        comodel_name='crm.stage',
        string='Stage',
        related='lead_id.stage_id',
        store=True,
    )
    team_id = fields.Many2one(
        comodel_name='crm.team',
        string='Sales Team',
        related='lead_id.team_id',
        store=True,
    )
    expected_revenue = fields.Monetary(
        string='Expected Revenue',
        related='lead_id.expected_revenue',
        currency_field='currency_id',
        readonly=True,
    )

    @api.depends('lead_id.company_id', 'lead_id.user_id.company_id')
    def _compute_currency_id(self):
        """Currency in which the allocated amount is expressed.

        ``crm.lead.company_currency`` falls back on ``self.env.company`` when
        the lead carries no company. That fallback cannot be reused here: this
        field is stored, so it would freeze the currency of whoever happened to
        create the split rather than describe the record itself. The company of
        the salesperson is used instead, which is a property of the lead. A
        split only ever exists on a lead that has a salesperson, so the last
        fallback below is a safety net rather than a functional case.
        """
        for split in self:
            lead = split.lead_id
            company = lead.company_id or lead.user_id.company_id or self.env.company
            split.currency_id = company.currency_id

    @api.depends('lead_id.expected_revenue', 'percentage')
    def _compute_amount(self):
        """BF-4 / RG-4: recompute the allocated amount on every change of the
        expected revenue of the opportunity or of the split percentage."""
        for split in self:
            split.amount = split.lead_id.expected_revenue * split.percentage / 100.0

    @api.constrains('lead_id', 'user_id', 'percentage')
    def _check_lead_distribution(self):
        """Validate the parent opportunity when a split is edited directly.

        A constraint declared on ``crm.lead`` is not triggered by a write made
        on a split alone, hence this delegation. When the opportunity is the
        one writing, it validates itself once every field has been applied and
        this check stands down - see ``PARENT_WRITE_CONTEXT_KEY``.
        """
        if self.env.context.get(PARENT_WRITE_CONTEXT_KEY):
            return
        leads = self.lead_id
        if leads:
            leads._check_opportunity_splits()
