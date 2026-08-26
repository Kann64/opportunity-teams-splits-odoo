# Part of the crm_opportunity_teams_splits module.
"""Interaction with the standard CRM flows (BNF-2: no regression).

The module tightens what a valid opportunity is, so every standard flow that
creates or reassigns one must keep working.
"""

from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import Form, TransactionCase, tagged, new_test_user


@tagged('post_install', '-at_install')
class TestCrmIntegration(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.salesman = new_test_user(
            cls.env, login='split_salesman',
            groups='sales_team.group_sale_salesman',
        )
        cls.manager = new_test_user(
            cls.env, login='split_manager',
            groups='sales_team.group_sale_manager',
        )
        cls.partner = cls.env['res.partner'].create({'name': 'Split Customer'})

    # ------------------------------------------------------------------
    # Standard CRM flows
    # ------------------------------------------------------------------

    def test_01_lead_to_opportunity_conversion(self):
        """Converting a lead must produce a valid distribution."""
        lead = self.env['crm.lead'].create({
            'name': 'Raw Lead', 'type': 'lead', 'user_id': False,
            'expected_revenue': 3000.0,
        })
        self.assertFalse(lead.split_ids)

        lead.convert_opportunity(self.partner, user_ids=[self.salesman.id])
        lead.flush_recordset()

        self.assertEqual(lead.type, 'opportunity')
        self.assertEqual(lead.user_id, self.salesman)
        self.assertEqual(lead.split_ids.user_id, self.salesman)
        self.assertEqual(lead.total_split_percentage, 100.0)
        self.assertEqual(lead.split_ids.amount, 3000.0)

    def test_02_merge_opportunities(self):
        """Merging opportunities must leave a valid survivor."""
        first = self.env['crm.lead'].create({
            'name': 'Deal A', 'type': 'opportunity',
            'user_id': self.salesman.id, 'expected_revenue': 1000.0,
            'partner_id': self.partner.id,
        })
        second = self.env['crm.lead'].create({
            'name': 'Deal B', 'type': 'opportunity',
            'user_id': self.manager.id, 'expected_revenue': 2000.0,
            'partner_id': self.partner.id,
        })

        survivor = (first + second)._merge_opportunity()
        survivor.flush_recordset()

        self.assertTrue(survivor.exists())
        self.assertEqual(survivor.total_split_percentage, 100.0)
        self.assertIn(survivor.split_ids.user_id, survivor.team_member_ids.user_id)

    def test_03_duplicating_an_opportunity(self):
        """A copy must carry its own valid distribution."""
        lead = self.env['crm.lead'].create({
            'name': 'Original', 'type': 'opportunity',
            'user_id': self.salesman.id, 'expected_revenue': 4000.0,
        })
        lead.write({
            'team_member_ids': [Command.create({
                'user_id': self.manager.id, 'role': 'manager'})],
            'split_ids': [
                Command.clear(),
                Command.create({
                    'user_id': self.salesman.id, 'percentage': 25.0}),
                Command.create({'user_id': self.manager.id, 'percentage': 75.0}),
            ],
        })

        copy = lead.copy()
        copy.flush_recordset()

        self.assertEqual(copy.total_split_percentage, 100.0)
        self.assertEqual(len(copy.split_ids), 2)
        self.assertNotEqual(copy.split_ids, lead.split_ids)
        self.assertEqual(
            set(copy.split_ids.mapped('percentage')), {25.0, 75.0})
        # The copy is independent from the original.
        self.assertEqual(
            set(copy.split_ids.user_id.ids),
            set(copy.team_member_ids.user_id.ids),
        )

    def test_04_won_and_lost(self):
        """Marking an opportunity won or lost must not break the rules."""
        lead = self.env['crm.lead'].create({
            'name': 'To Win', 'type': 'opportunity',
            'user_id': self.salesman.id, 'expected_revenue': 5000.0,
        })
        lead.action_set_won()
        lead.flush_recordset()
        self.assertEqual(lead.total_split_percentage, 100.0)

        lost = self.env['crm.lead'].create({
            'name': 'To Lose', 'type': 'opportunity',
            'user_id': self.salesman.id,
        })
        lost.action_set_lost()
        lost.flush_recordset()
        self.assertEqual(lost.total_split_percentage, 100.0)

    def test_05_archiving_and_restoring(self):
        """Archived opportunities keep a valid distribution."""
        lead = self.env['crm.lead'].create({
            'name': 'To Archive', 'type': 'opportunity',
            'user_id': self.salesman.id,
        })
        lead.action_archive()
        lead.action_unarchive()
        lead.flush_recordset()
        self.assertEqual(lead.total_split_percentage, 100.0)

    # ------------------------------------------------------------------
    # Access rights (BNF-5)
    # ------------------------------------------------------------------

    def test_06_salesman_can_manage_the_distribution(self):
        """A salesperson must be able to use the feature end to end."""
        Lead = self.env['crm.lead'].with_user(self.salesman)
        lead = Lead.create({
            'name': 'Salesman Deal', 'type': 'opportunity',
            'expected_revenue': 1000.0,
        })
        # BF-7 ran under the salesperson's own rights.
        self.assertEqual(lead.split_ids.user_id, self.salesman)
        self.assertEqual(lead.split_ids.percentage, 100.0)

        lead.write({
            'team_member_ids': [Command.create({
                'user_id': self.manager.id, 'role': 'manager'})],
            'split_ids': [
                Command.clear(),
                Command.create({
                    'user_id': self.salesman.id, 'percentage': 40.0}),
                Command.create({'user_id': self.manager.id, 'percentage': 60.0}),
            ],
        })
        self.assertEqual(lead.total_split_percentage, 100.0)
        self.assertEqual(
            lead.split_ids.filtered(
                lambda s: s.user_id == self.manager).amount, 600.0)

        # And read the analysis report.
        self.env['crm.opportunity.split'].with_user(self.salesman)._read_group(
            [], groupby=['user_id'], aggregates=['amount:sum'])

    def test_07_manager_can_manage_the_distribution(self):
        """A sales manager has the same rights on both models."""
        lead = self.env['crm.lead'].with_user(self.manager).create({
            'name': 'Manager Deal', 'type': 'opportunity',
            'expected_revenue': 800.0,
        })
        self.assertEqual(lead.split_ids.percentage, 100.0)
        lead.split_ids.with_user(self.manager).unlink()
        self.assertFalse(lead.split_ids)

    # ------------------------------------------------------------------
    # What the form offers in the "Add a line" selections
    # ------------------------------------------------------------------

    def test_09_selectable_users_follow_the_team(self):
        """The users offered for a split are the team members, minus those who
        already hold a share.

        ``team_user_ids`` and ``split_user_ids`` are what the domains of the
        two embedded lists read, so they must track the lines being edited in
        the form - before anything is saved.
        """
        lead = self.env['crm.lead'].create({
            'name': 'Selection Deal', 'type': 'opportunity',
            'user_id': self.salesman.id, 'expected_revenue': 1000.0,
        })
        # Straight after creation: the owner is the only member, and holds 100%.
        self.assertEqual(lead.team_user_ids, self.salesman)
        self.assertEqual(lead.split_user_ids, self.salesman)

        # Adding a member widens the team, without widening the splits.
        lead.write({'team_member_ids': [Command.create({
            'user_id': self.manager.id, 'role': 'manager'})]})
        self.assertEqual(lead.team_user_ids, self.salesman + self.manager)
        self.assertEqual(lead.split_user_ids, self.salesman)

        # So the only user selectable for a new split line is the manager:
        # a member of the team who does not hold a share yet.
        selectable = lead.team_user_ids - lead.split_user_ids
        self.assertEqual(selectable, self.manager)

        # Once allocated, nobody is left to add.
        lead.write({'split_ids': [
            Command.clear(),
            Command.create({'user_id': self.salesman.id, 'percentage': 30.0}),
            Command.create({'user_id': self.manager.id, 'percentage': 70.0}),
        ]})
        self.assertEqual(lead.split_user_ids, self.salesman + self.manager)
        self.assertFalse(lead.team_user_ids - lead.split_user_ids)

    def test_10_selection_fields_recompute_in_an_unsaved_form(self):
        """The domains must react to lines added but not yet saved.

        ``Form`` drives the real opportunity form: it loads the inherited arch
        and replays the onchanges exactly as the web client does, so this is
        what the "Add a line" selections actually see while editing.
        """
        with Form(self.env['crm.lead'].with_user(self.salesman)) as form:
            form.name = 'Form Deal'
            form.expected_revenue = 1000.0

            # ``Form`` exposes a many2many as a proxy, hence the id sets.
            def ids(proxy):
                return {record.id for record in proxy}

            # Nothing is offered for a split until the team has a member.
            self.assertEqual(ids(form.team_user_ids), set())
            self.assertEqual(ids(form.split_user_ids), set())

            with form.team_member_ids.new() as member:
                member.user_id = self.manager
                member.role = 'manager'
            # The new member is immediately selectable, before any save.
            self.assertEqual(ids(form.team_user_ids), set(self.manager.ids))
            self.assertEqual(ids(form.split_user_ids), set())

            with form.split_ids.new() as split:
                split.user_id = self.manager
                split.percentage = 100.0
            # Once allocated they drop out of the remaining selection.
            self.assertEqual(ids(form.split_user_ids), set(self.manager.ids))
            self.assertFalse(ids(form.team_user_ids) - ids(form.split_user_ids))

        lead = form.record
        self.assertEqual(lead.total_split_percentage, 100.0)
        self.assertEqual(lead.split_ids.user_id, self.manager)
        self.assertEqual(lead.split_ids.amount, 1000.0)

    def test_11_form_refuses_a_split_outside_the_team(self):
        """The server still refuses what the widget would not have offered."""
        with self.assertRaises(ValidationError):
            with Form(self.env['crm.lead'].with_user(self.salesman)) as form:
                form.name = 'Outsider Deal'
                with form.team_member_ids.new() as member:
                    member.user_id = self.manager
                    member.role = 'manager'
                with form.split_ids.new() as split:
                    split.user_id = self.salesman
                    split.percentage = 100.0

    def test_12_portal_user_has_no_access(self):
        """The models are internal: a portal user must be refused."""
        portal = new_test_user(
            self.env, login='split_portal', groups='base.group_portal')
        with self.assertRaises(AccessError):
            self.env['crm.opportunity.split'].with_user(portal).search([])
