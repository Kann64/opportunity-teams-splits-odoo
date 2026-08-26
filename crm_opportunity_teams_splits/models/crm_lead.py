# Part of the crm_opportunity_teams_splits module.

from odoo import _, api, fields, models, Command
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare

#: Context key set while an opportunity writes its own distribution.
#:
#: Odoo applies the fields of a write one at a time and validates each created
#: line straight away, so a split can be created before the team member that
#: entitles it - or the other way round. While the opportunity is being written
#: as a whole, its lines therefore stop validating it themselves: the
#: opportunity does it once, after every field of the write has been applied.
PARENT_WRITE_CONTEXT_KEY = 'crm_splits_parent_write'


class CrmLead(models.Model):
    """Adds the opportunity team and the revenue splits to the standard lead.

    The module only extends the existing model, it never alters the standard
    behaviour of the CRM (BNF-2).

    The whole feature rests on a single invariant:

        *an opportunity that has a salesperson always carries a revenue
        distribution totalling exactly 100%, allocated to members of its
        opportunity team.*

    Everything else derives from it: :meth:`create` and :meth:`write` establish
    the invariant, :meth:`_check_opportunity_splits` is the single place where
    it is verified, and the two satellite models simply delegate their own
    constraints to that method.
    """

    _inherit = 'crm.lead'

    # Rounding used for every comparison made on percentages. Declared once so
    # that the lead, the splits and the views cannot drift apart.
    SPLIT_PERCENTAGE_PRECISION = 2

    team_member_ids = fields.One2many(
        comodel_name='crm.opportunity.team.member',
        inverse_name='lead_id',
        string='Opportunity Team',
        copy=True,
        help='Users involved in this opportunity, with their role on the deal.',
    )
    split_ids = fields.One2many(
        comodel_name='crm.opportunity.split',
        inverse_name='lead_id',
        string='Revenue Splits',
        copy=True,
        help='Distribution of the expected revenue between the members of the '
             'opportunity team. The percentages must total 100%.',
    )
    team_user_ids = fields.Many2many(
        comodel_name='res.users',
        string='Team Users',
        compute='_compute_team_user_ids',
        help='Technical field: users of the opportunity team. Used to restrict '
             'the revenue splits to the members of the team.',
    )
    split_user_ids = fields.Many2many(
        comodel_name='res.users',
        string='Users With a Split',
        compute='_compute_split_user_ids',
        help='Technical field: users already holding a share of the revenue. '
             'Used to keep them out of the selection of a new split.',
    )
    total_split_percentage = fields.Float(
        string='Total Split (%)',
        compute='_compute_total_split_percentage',
        store=True,
        digits=(16, 2),
        help='Sum of the percentages of the revenue splits of this opportunity.',
    )
    split_percentage_invalid = fields.Boolean(
        string='Invalid Split Distribution',
        compute='_compute_split_percentage_invalid',
        help='Technical field: True when the distribution does not total 100%. '
             'Used to display the warning on the opportunity form.',
    )

    @api.depends('team_member_ids.user_id')
    def _compute_team_user_ids(self):
        for lead in self:
            lead.team_user_ids = lead.team_member_ids.user_id

    @api.depends('split_ids.user_id')
    def _compute_split_user_ids(self):
        for lead in self:
            lead.split_user_ids = lead.split_ids.user_id

    @api.depends('split_ids.percentage')
    def _compute_total_split_percentage(self):
        for lead in self:
            lead.total_split_percentage = sum(lead.split_ids.mapped('percentage'))

    @api.depends('user_id', 'split_ids', 'total_split_percentage')
    def _compute_split_percentage_invalid(self):
        for lead in self:
            lead.split_percentage_invalid = (
                lead._is_split_distribution_required()
                and not lead._has_valid_split_total()
            )

    # ------------------------------------------------------------------
    # BUSINESS RULES - RG-1 / RG-2 / RG-3
    # ------------------------------------------------------------------

    def _is_split_distribution_required(self):
        """Return whether this lead must carry a 100% distribution.

        A distribution is required as soon as the lead has a salesperson (the
        revenue is attributable to someone) or as soon as splits have been
        encoded. A lead with neither - a raw lead coming from a web form, an
        incoming e-mail or an import - stays saveable, which is what keeps the
        standard CRM flows working (BNF-2).
        """
        self.ensure_one()
        return bool(self.user_id or self.split_ids)

    def _has_valid_split_total(self):
        """Return whether the splits of this lead total exactly 100%."""
        self.ensure_one()
        return float_compare(
            self.total_split_percentage, 100.0,
            precision_digits=self.SPLIT_PERCENTAGE_PRECISION,
        ) == 0

    @api.constrains('user_id', 'team_member_ids', 'split_ids')
    def _constrain_opportunity_splits(self):
        """Trigger the rules on the fields that a user can actually change.

        ``total_split_percentage`` is deliberately *not* a trigger even though
        the rules read it. It is a stored computed field, and Odoo validates
        the constraints of a stored computed field as soon as it computes it -
        including when its column is first filled while the module is being
        installed. Listing it here would therefore reject every pre-existing
        opportunity during the installation itself, before the initialisation
        hook has had a chance to give them a distribution.

        Nothing is lost: the total is derived from ``split_ids``, which is a
        trigger, and a split edited on its own is caught by the constraint of
        ``crm.opportunity.split``.
        """
        self._check_opportunity_splits()

    def _check_opportunity_splits(self):
        """Single implementation of every rule bearing on the distribution.

        ``crm.opportunity.split`` and ``crm.opportunity.team.member`` delegate
        their own constraints to this method, so the rules exist exactly once
        and cannot diverge between the parent and the children.
        """
        precision = self.SPLIT_PERCENTAGE_PRECISION
        for lead in self:
            # RG-3: each percentage is strictly greater than 0 and <= 100.
            for split in lead.split_ids:
                below = float_compare(
                    split.percentage, 0.0, precision_digits=precision) <= 0
                above = float_compare(
                    split.percentage, 100.0, precision_digits=precision) > 0
                if below or above:
                    raise ValidationError(_(
                        'The split percentage of "%(user)s" on the opportunity '
                        '"%(lead)s" is %(percentage).2f%%. It must be strictly '
                        'greater than 0%% and lower than or equal to 100%%.',
                        user=split.user_id.display_name,
                        lead=lead.display_name,
                        percentage=split.percentage,
                    ))

            # RG-2 / BF-6: a user appears at most once, in the team as well as
            # in the distribution.
            duplicate = self._find_duplicate_user(lead.team_member_ids)
            if duplicate:
                raise ValidationError(_(
                    'The user "%(user)s" appears several times in the team of '
                    'the opportunity "%(lead)s". Each user may only be listed '
                    'once.',
                    user=duplicate.display_name,
                    lead=lead.display_name,
                ))
            duplicate = self._find_duplicate_user(lead.split_ids)
            if duplicate:
                raise ValidationError(_(
                    'The user "%(user)s" appears several times in the revenue '
                    'splits of the opportunity "%(lead)s". Each user may only '
                    'be listed once.',
                    user=duplicate.display_name,
                    lead=lead.display_name,
                ))

            # The revenue is shared between the members of the opportunity
            # team: a split can only target a user who belongs to that team.
            team_user_ids = set(lead.team_member_ids.user_id.ids)
            outsiders = lead.split_ids.filtered(
                lambda split: split.user_id.id not in team_user_ids
            )
            if outsiders:
                raise ValidationError(_(
                    'The revenue of the opportunity "%(lead)s" can only be '
                    'shared between the members of its team. Add %(users)s to '
                    'the opportunity team first.',
                    lead=lead.display_name,
                    users=', '.join(outsiders.user_id.mapped('display_name')),
                ))

            # RG-1: the sum of the percentages is strictly equal to 100%.
            if lead._is_split_distribution_required() and not lead._has_valid_split_total():
                if not lead.split_ids:
                    raise ValidationError(_(
                        'The opportunity "%(lead)s" is assigned to %(user)s but '
                        'carries no revenue distribution. Allocate 100%% of its '
                        'revenue in the "Team & Splits" tab.',
                        lead=lead.display_name,
                        user=lead.user_id.display_name,
                    ))
                raise ValidationError(_(
                    'The revenue splits of the opportunity "%(lead)s" total '
                    '%(total).2f%% instead of 100%%. Please adjust the '
                    'percentages before saving.',
                    lead=lead.display_name,
                    total=lead.total_split_percentage,
                ))

    @api.model
    def _find_duplicate_user(self, records):
        """Return the first user listed twice in ``records``, if any.

        ``records`` is a set of splits or of team members; both carry a
        ``user_id``, so the unicity rule is written once for the two models.
        """
        seen = set()
        for record in records:
            if record.user_id.id in seen:
                return record.user_id
            seen.add(record.user_id.id)
        return self.env['res.users']

    # ------------------------------------------------------------------
    # ORM OVERRIDES - establishing the invariant
    # ------------------------------------------------------------------

    def _writing_distribution(self):
        """Return ``self`` flagged as writing its own distribution."""
        return self.with_context(**{PARENT_WRITE_CONTEXT_KEY: True})

    @api.model
    def _prepare_owner_distribution_commands(self, user_id):
        """Return the o2m commands granting 100% of the revenue to ``user_id``."""
        return {
            'team_member_ids': [Command.create({
                'user_id': user_id,
                'role': 'account_manager',
            })],
            'split_ids': [Command.create({
                'user_id': user_id,
                'percentage': 100.0,
            })],
        }

    @api.model_create_multi
    def create(self, vals_list):
        """BF-7: initialise the distribution together with the opportunity.

        The values are injected *before* the record is written rather than
        added afterwards: the constraints are evaluated on the flushed state,
        so a lead must never exist - even transiently - with a salesperson and
        no distribution.

        The initialisation is skipped as soon as the caller provides a team or
        a distribution of its own: in that case the caller owns the whole
        distribution and the constraints report any inconsistency.
        """
        default_user_id = self.default_get(['user_id']).get('user_id')
        prepared_vals_list = []
        for vals in vals_list:
            if 'split_ids' in vals or 'team_member_ids' in vals:
                prepared_vals_list.append(vals)
                continue
            user_id = vals['user_id'] if 'user_id' in vals else default_user_id
            if not user_id:
                prepared_vals_list.append(vals)
                continue
            prepared_vals_list.append({
                **vals,
                **self._prepare_owner_distribution_commands(user_id),
            })
        leads = super(CrmLead, self._writing_distribution()).create(prepared_vals_list)
        return leads.with_env(self.env)

    def write(self, vals):
        """Keep the invariant true when a salesperson is assigned.

        Assigning a salesperson to a lead that carries no distribution yet
        would otherwise be rejected by RG-1. The distribution is therefore
        created by the very same write, which keeps assignment - including the
        standard mass assignment of the CRM - working unchanged.
        """
        user_id = vals.get('user_id')
        writable = self._writing_distribution()
        if not user_id or 'split_ids' in vals or 'team_member_ids' in vals:
            # No assignment, or the caller manages the distribution itself.
            return super(CrmLead, writable).write(vals)

        to_initialize = self.filtered(lambda lead: not lead.split_ids)
        if not to_initialize:
            return super(CrmLead, writable).write(vals)

        owner_commands = self._prepare_owner_distribution_commands(user_id)
        # A lead may already list the new salesperson in its team; adding the
        # member a second time would breach RG-2.
        already_member = to_initialize.filtered(
            lambda lead: user_id in lead.team_member_ids.user_id.ids
        )
        result = True
        untouched = self - to_initialize
        if untouched:
            result = super(CrmLead, untouched._writing_distribution()).write(vals)
        if already_member:
            result = super(CrmLead, already_member._writing_distribution()).write({
                **vals, 'split_ids': owner_commands['split_ids'],
            })
        newcomers = to_initialize - already_member
        if newcomers:
            result = super(CrmLead, newcomers._writing_distribution()).write(
                {**vals, **owner_commands})
        return result

    @api.model
    def _backfill_revenue_splits(self, batch_size=1000):
        """Give a distribution to the opportunities that predate the module.

        Records created before the module was installed carry a salesperson
        but no distribution, a state the invariant forbids: without this
        backfill they would be rejected on their next save. Called from the
        installation hook and from the migration scripts.

        Returns the number of opportunities that were initialised.
        """
        # Archived and lost opportunities keep a salesperson too, and would
        # break the first time someone reopens them.
        leads = self.with_context(active_test=False).search([
            ('user_id', '!=', False),
            ('split_ids', '=', False),
        ])
        for index in range(0, len(leads), batch_size):
            batch = leads[index:index + batch_size]
            for lead in batch:
                # The team and the split must be written by a single call:
                # constraints are evaluated at the end of each create/write, so
                # creating the members first would momentarily leave the
                # opportunity assigned and undistributed.
                values = {'split_ids': [Command.create({
                    'user_id': lead.user_id.id,
                    'percentage': 100.0,
                })]}
                if lead.user_id not in lead.team_member_ids.user_id:
                    values['team_member_ids'] = [Command.create({
                        'user_id': lead.user_id.id,
                        'role': 'account_manager',
                    })]
                lead.write(values)
            self.env.flush_all()
            self.env.invalidate_all()
        return len(leads)

    # ------------------------------------------------------------------
    # ACTIONS
    # ------------------------------------------------------------------

    def action_reset_revenue_splits(self):
        """Reset the distribution to 100% for the salesperson of the deal.

        Provided as an escape hatch: an opportunity whose distribution has
        drifted can be brought back to a valid state in one click.
        """
        self.ensure_one()
        if not self.user_id:
            raise UserError(_(
                'The opportunity "%(lead)s" has no salesperson: there is no one '
                'to allocate the revenue to.',
                lead=self.display_name,
            ))
        values = {'split_ids': [
            Command.clear(),
            Command.create({'user_id': self.user_id.id, 'percentage': 100.0}),
        ]}
        # The salesperson must belong to the team to be allowed to hold a split.
        if self.user_id not in self.team_member_ids.user_id:
            values['team_member_ids'] = [Command.create({
                'user_id': self.user_id.id,
                'role': 'account_manager',
            })]
        self.write(values)
        return True
