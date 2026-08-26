# Part of the crm_opportunity_teams_splits module.
{
    'name': 'CRM Opportunity Teams & Revenue Splits',
    'version': '19.0.1.1.0',
    'category': 'Sales/CRM',
    'sequence': 16,
    'summary': 'Salesforce-style Opportunity Teams and Revenue Splits for the CRM',
    'description': """
CRM Opportunity Teams & Revenue Splits
======================================

Adds two Salesforce-inspired features to the Odoo CRM pipeline:

* **Opportunity Teams**: associate several users to a single opportunity,
  each one carrying a functional role on the deal (Account Manager,
  Sales Engineer, Manager, Support, ...).
* **Revenue Splits**: share the expected revenue of an opportunity between
  those users through percentages whose sum must be exactly 100%.

The split amount is a stored computed field, so it stays consistent whenever
the expected revenue of the opportunity changes. A dedicated pivot / graph
report allows sales managers to analyse the split revenue per user instead of
the sole opportunity owner.
""",
    'author': 'EMSI Casablanca - Internship Project',
    'license': 'LGPL-3',
    'depends': [
        'crm',
    ],
    'data': [
        'security/ir.model.access.csv',
        'views/crm_lead_views.xml',
        'views/crm_split_report_views.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
    'auto_install': False,
}
