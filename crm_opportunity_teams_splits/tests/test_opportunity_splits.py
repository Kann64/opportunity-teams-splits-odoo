# Part of the crm_opportunity_teams_splits module.

from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestOpportunitySplits(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_owner = cls.env['res.users'].create({
            'name': 'Owner Salesperson',
            'login': 'split_owner',
            'email': 'split.owner@example.com',
        })
        cls.user_engineer = cls.env['res.users'].create({
            'name': 'Sales Engineer',
            'login': 'split_engineer',
            'email': 'split.engineer@example.com',
        })
        cls.lead = cls.env['crm.lead'].create({
            'name': 'Test Opportunity',
            'type': 'opportunity',
            'user_id': cls.user_owner.id,
            'expected_revenue': 1000.0,
        })

    def _share_between_owner_and_engineer(self, owner_pct, engineer_pct):
        """Put both users in the team and distribute the revenue between them."""
        return {
            'team_member_ids': [
                Command.clear(),
                Command.create({
                    'user_id': self.user_owner.id, 'role': 'account_manager'}),
                Command.create({
                    'user_id': self.user_engineer.id, 'role': 'sales_engineer'}),
            ],
            'split_ids': [
                Command.clear(),
                Command.create({
                    'user_id': self.user_owner.id, 'percentage': owner_pct}),
                Command.create({
                    'user_id': self.user_engineer.id, 'percentage': engineer_pct}),
            ],
        }

    # ------------------------------------------------------------------
    # BF-7 - initialisation
    # ------------------------------------------------------------------

    def test_01_create_initializes_owner_split(self):
        """BF-7: the owner gets a 100% split and joins the team on creation."""
        self.assertEqual(len(self.lead.split_ids), 1)
        self.assertEqual(self.lead.split_ids.user_id, self.user_owner)
        self.assertEqual(self.lead.split_ids.percentage, 100.0)
        self.assertEqual(self.lead.total_split_percentage, 100.0)
        self.assertFalse(self.lead.split_percentage_invalid)
        self.assertEqual(self.lead.team_member_ids.user_id, self.user_owner)
        self.assertEqual(self.lead.team_member_ids.role, 'account_manager')

    def test_02_create_respects_caller_distribution(self):
        """A caller providing its own distribution keeps full control."""
        lead = self.env['crm.lead'].create({
            'name': 'Explicit Distribution',
            'type': 'opportunity',
            'user_id': self.user_owner.id,
            'expected_revenue': 1000.0,
            'team_member_ids': [Command.create({
                'user_id': self.user_engineer.id, 'role': 'sales_engineer'})],
            'split_ids': [Command.create({
                'user_id': self.user_engineer.id, 'percentage': 100.0})],
        })
        self.assertEqual(lead.split_ids.user_id, self.user_engineer)
        self.assertEqual(lead.team_member_ids.user_id, self.user_engineer)

    def test_03_assigning_a_salesperson_initializes_the_distribution(self):
        """Assigning an owner to an unassigned lead must not be rejected."""
        lead = self.env['crm.lead'].create({
            'name': 'Unassigned Lead',
            'type': 'lead',
            'user_id': False,
        })
        self.assertFalse(lead.split_ids)

        lead.user_id = self.user_engineer
        self.assertEqual(lead.split_ids.user_id, self.user_engineer)
        self.assertEqual(lead.split_ids.percentage, 100.0)
        self.assertEqual(lead.team_member_ids.user_id, self.user_engineer)

    def test_04_assignment_does_not_duplicate_an_existing_member(self):
        """Assigning a user who is already in the team must not breach RG-2."""
        lead = self.env['crm.lead'].create({
            'name': 'Member Already There',
            'type': 'opportunity',
            'user_id': False,
            'team_member_ids': [Command.create({
                'user_id': self.user_engineer.id, 'role': 'sales_engineer'})],
        })
        self.assertFalse(lead.split_ids)

        lead.user_id = self.user_engineer
        self.assertEqual(len(lead.team_member_ids), 1)
        self.assertEqual(lead.split_ids.user_id, self.user_engineer)

    def test_05_batch_assignment(self):
        """Mass assignment mixes leads that need an initialisation and leads
        that do not; each group must be handled correctly."""
        assigned = self.env['crm.lead'].create({
            'name': 'Already Distributed',
            'type': 'opportunity',
            'user_id': self.user_owner.id,
        })
        unassigned = self.env['crm.lead'].create({
            'name': 'Nobody Yet', 'type': 'lead', 'user_id': False,
        })
        member_only = self.env['crm.lead'].create({
            'name': 'Member Only',
            'type': 'lead',
            'user_id': False,
            'team_member_ids': [Command.create({
                'user_id': self.user_engineer.id, 'role': 'support'})],
        })

        (assigned + unassigned + member_only).write({
            'user_id': self.user_engineer.id,
        })

        # The already distributed lead keeps its original distribution.
        self.assertEqual(assigned.split_ids.user_id, self.user_owner)
        self.assertEqual(assigned.total_split_percentage, 100.0)
        # The two others receive one.
        self.assertEqual(unassigned.split_ids.user_id, self.user_engineer)
        self.assertEqual(member_only.split_ids.user_id, self.user_engineer)
        self.assertEqual(len(member_only.team_member_ids), 1)

    # ------------------------------------------------------------------
    # BF-4 / RG-4 - computed amount
    # ------------------------------------------------------------------

    def test_06_amount_computation(self):
        """BF-4: amount = expected revenue * percentage / 100."""
        self.assertEqual(self.lead.split_ids.amount, 1000.0)
        self.assertEqual(
            self.lead.split_ids.currency_id,
            self.lead.company_currency,
        )

    def test_07_amount_recomputed_on_revenue_change(self):
        """RG-4: changing the expected revenue recomputes the split amounts."""
        self.lead.write(self._share_between_owner_and_engineer(60.0, 40.0))
        self.assertEqual(self.lead.total_split_percentage, 100.0)

        self.lead.expected_revenue = 2000.0
        self.lead.flush_recordset()
        amounts = {s.user_id: s.amount for s in self.lead.split_ids}
        self.assertEqual(amounts[self.user_owner], 1200.0)
        self.assertEqual(amounts[self.user_engineer], 800.0)

    def test_08_currency_is_derived_from_the_lead(self):
        """The stored currency describes the record, not who happened to write it.

        Recomputing the field from another company must not move it: a stored
        field falling back on ``self.env.company`` would silently freeze the
        currency of the user who created the split.
        """
        expected = (self.lead.company_id or self.user_owner.company_id).currency_id
        self.assertEqual(self.lead.split_ids.currency_id, expected)

        other_currency = self.env['res.currency'].with_context(
            active_test=False).search(
            [('id', '!=', expected.id)], limit=1)
        other_company = self.env['res.company'].create({
            'name': 'Other Split Company',
            'currency_id': other_currency.id,
        })
        self.lead.split_ids.with_company(other_company)._compute_currency_id()
        self.assertEqual(self.lead.split_ids.currency_id, expected)

    # ------------------------------------------------------------------
    # RG-1 / RG-2 / RG-3 and the team membership rule
    # ------------------------------------------------------------------

    def test_09_total_must_be_100(self):
        """RG-1: the sum of the percentages must be exactly 100%."""
        with self.assertRaises(ValidationError):
            self.lead.write(self._share_between_owner_and_engineer(60.0, 30.0))

    def test_10_total_must_be_100_on_deletion(self):
        """RG-1: removing a line without adjusting the rest is rejected."""
        self.lead.write(self._share_between_owner_and_engineer(50.0, 50.0))
        engineer_split = self.lead.split_ids.filtered(
            lambda s: s.user_id == self.user_engineer
        )
        with self.assertRaises(ValidationError):
            self.lead.write({'split_ids': [Command.delete(engineer_split.id)]})

    def test_11_owned_opportunity_cannot_be_left_without_distribution(self):
        """RG-1: emptying the distribution of an owned deal is refused."""
        with self.assertRaises(ValidationError):
            self.lead.write({'split_ids': [Command.clear()]})

    def test_12_unassigned_lead_without_split_is_saveable(self):
        """BNF-2: a lead with neither owner nor split stays valid."""
        lead = self.env['crm.lead'].create({
            'name': 'Raw Lead', 'type': 'lead', 'user_id': False,
        })
        self.assertFalse(lead.split_ids)
        self.assertFalse(lead.split_percentage_invalid)

    def test_13_unique_user_per_opportunity(self):
        """RG-2 / BF-6: a user cannot appear twice in the splits."""
        with self.assertRaises(ValidationError):
            self.lead.write({
                'split_ids': [
                    Command.clear(),
                    Command.create({'user_id': self.user_owner.id, 'percentage': 50.0}),
                    Command.create({'user_id': self.user_owner.id, 'percentage': 50.0}),
                ],
            })

    def test_14_unique_team_member(self):
        """BF-6: a user cannot be listed twice in the opportunity team."""
        with self.assertRaises(ValidationError):
            self.lead.write({
                'team_member_ids': [
                    Command.create({
                        'user_id': self.user_engineer.id, 'role': 'sales_engineer'}),
                    Command.create({
                        'user_id': self.user_engineer.id, 'role': 'support'}),
                ],
            })

    def test_15_percentage_out_of_range(self):
        """RG-3: 0 < percentage <= 100."""
        with self.assertRaises(ValidationError):
            self.lead.write(self._share_between_owner_and_engineer(130.0, -30.0))

    def test_16_split_user_must_be_a_team_member(self):
        """The revenue is shared between the members of the team only."""
        with self.assertRaises(ValidationError):
            self.lead.write({
                'split_ids': [
                    Command.clear(),
                    Command.create({'user_id': self.user_owner.id, 'percentage': 50.0}),
                    Command.create({
                        'user_id': self.user_engineer.id, 'percentage': 50.0}),
                ],
            })

    def test_17_removing_a_member_holding_a_split_is_refused(self):
        """The team and the distribution cannot drift apart."""
        self.lead.write(self._share_between_owner_and_engineer(50.0, 50.0))
        engineer_member = self.lead.team_member_ids.filtered(
            lambda m: m.user_id == self.user_engineer
        )
        with self.assertRaises(ValidationError):
            self.lead.write({
                'team_member_ids': [Command.delete(engineer_member.id)],
            })

    def test_18_rules_are_enforced_on_a_direct_split_write(self):
        """Editing a split outside of the opportunity form is validated too."""
        self.lead.write(self._share_between_owner_and_engineer(50.0, 50.0))
        with self.assertRaises(ValidationError):
            self.lead.split_ids[0].percentage = 80.0

    # ------------------------------------------------------------------
    # Actions and lifecycle
    # ------------------------------------------------------------------

    def test_19_reset_action(self):
        """The reset action restores a single 100% split for the owner."""
        self.lead.write(self._share_between_owner_and_engineer(70.0, 30.0))
        self.lead.action_reset_revenue_splits()
        self.assertEqual(len(self.lead.split_ids), 1)
        self.assertEqual(self.lead.split_ids.user_id, self.user_owner)
        self.assertEqual(self.lead.split_ids.percentage, 100.0)

    def test_20_reset_action_adds_the_owner_to_the_team(self):
        """Resetting must produce a state that satisfies the membership rule."""
        self.lead.write({
            'team_member_ids': [
                Command.clear(),
                Command.create({
                    'user_id': self.user_engineer.id, 'role': 'sales_engineer'}),
            ],
            'split_ids': [
                Command.clear(),
                Command.create({
                    'user_id': self.user_engineer.id, 'percentage': 100.0}),
            ],
        })
        self.lead.action_reset_revenue_splits()
        self.assertIn(self.user_owner, self.lead.team_member_ids.user_id)
        self.assertEqual(self.lead.split_ids.user_id, self.user_owner)

    def test_21_reset_action_without_salesperson(self):
        """Resetting a deal with no salesperson is a user error, not a crash."""
        lead = self.env['crm.lead'].create({
            'name': 'No Owner', 'type': 'lead', 'user_id': False,
        })
        with self.assertRaises(UserError):
            lead.action_reset_revenue_splits()

    def test_22_split_deleted_with_opportunity(self):
        """BNF-6: splits are removed together with their opportunity."""
        lead = self.env['crm.lead'].create({
            'name': 'Temporary Opportunity',
            'type': 'opportunity',
            'user_id': self.user_owner.id,
            'expected_revenue': 500.0,
        })
        split_ids = lead.split_ids.ids
        lead.unlink()
        self.assertFalse(self.env['crm.opportunity.split'].search([
            ('id', 'in', split_ids),
        ]))
