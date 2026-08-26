# Part of the crm_opportunity_teams_splits module.

from odoo import api, fields, models

from .crm_lead import PARENT_WRITE_CONTEXT_KEY


class CrmOpportunityTeamMember(models.Model):
    """Junction between an opportunity (crm.lead) and a user (res.users).

    Each record carries the role played by the user on the deal (BF-1, BF-2).
    Membership is what grants a user the right to hold a share of the revenue,
    so the unicity rule and the coherence between the team and the
    distribution are verified by ``crm.lead._check_opportunity_splits``.
    """

    _name = 'crm.opportunity.team.member'
    _description = 'Opportunity Team Member'
    _order = 'lead_id, role, id'
    _rec_name = 'user_id'

    ROLE_SELECTION = [
        ('account_manager', 'Account Manager'),
        ('sales_engineer', 'Sales Engineer'),
        ('manager', 'Manager'),
        ('support', 'Support'),
        ('other', 'Other'),
    ]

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
        # A member may hold a share of the revenue; removing them silently
        # would break the distribution of the opportunity.
        ondelete='restrict',
        index=True,
        domain="[('share', '=', False)]",
    )
    role = fields.Selection(
        selection=ROLE_SELECTION,
        string='Role',
        required=True,
        default='account_manager',
    )
    # Stored mirror of the opportunity company, used for multi-company consistency.
    company_id = fields.Many2one(
        comodel_name='res.company',
        string='Company',
        related='lead_id.company_id',
        store=True,
        index=True,
    )

    @api.constrains('lead_id', 'user_id')
    def _check_lead_distribution(self):
        """Validate the parent opportunity when the team is edited directly.

        Dropping a member who still holds a revenue split is caught by the
        constraint of ``crm.lead`` itself, since removing a line of the team
        from the opportunity form is a write on the opportunity - which is
        also why this check stands down while the opportunity is writing, see
        ``PARENT_WRITE_CONTEXT_KEY``.
        """
        if self.env.context.get(PARENT_WRITE_CONTEXT_KEY):
            return
        leads = self.lead_id
        if leads:
            leads._check_opportunity_splits()

    @api.depends('user_id', 'role')
    def _compute_display_name(self):
        role_labels = dict(self._fields['role'].selection)
        for member in self:
            if member.role:
                member.display_name = '%s (%s)' % (
                    member.user_id.display_name or '',
                    role_labels.get(member.role, ''),
                )
            else:
                member.display_name = member.user_id.display_name or ''
