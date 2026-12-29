# CRM Opportunity Teams & Revenue Splits (Odoo 19)

Odoo module that adds two features known from Salesforce to the standard CRM:

- **Opportunity Teams**: several users can work on one opportunity, each with a role.
- **Revenue Splits**: the expected revenue is shared between team members. The total must be exactly 100%.

In standard Odoo, an opportunity has a single salesperson, so the revenue cannot be shared between the people who worked on the deal.

![Team and splits on an opportunity](docs/opportunity-splits.png)

## Features

- A "Team & Splits" tab on the opportunity form
- The salesperson gets 100% automatically when an opportunity is created or assigned
- Split amounts are recomputed when the expected revenue or a percentage changes
- "Reset to Owner" button
- Pivot, graph and list report: CRM > Reporting > Revenue Splits Analysis
- Existing opportunities are initialised when the module is installed

![Revenue by team member](docs/splits-report.png)

## Business rules

1. The splits of an opportunity total exactly 100%.
2. A user appears only once in the team and once in the splits.
3. Each percentage is greater than 0 and at most 100.
4. Only a member of the team can receive a split.

## How it works

| Model | Role |
|---|---|
| `crm.lead` (inherited) | Holds the team and the splits, and checks all the rules in one method |
| `crm.opportunity.team.member` | Links a user to an opportunity, with a role |
| `crm.opportunity.split` | Percentage and computed amount for one user |

## Install

1. Copy `crm_opportunity_teams_splits` into your Odoo 19 addons folder.
2. Restart Odoo and update the apps list.
3. Install "CRM Opportunity Teams & Revenue Splits".

## Tests

```bash
./odoo-bin -d test_db -i crm_opportunity_teams_splits \
  --test-tags /crm_opportunity_teams_splits --stop-after-init
```

33 automated tests cover the rules, the standard CRM flows and the access rights.

## Known limits

- Record rules were left out of scope: a salesperson can access the splits of opportunities they cannot open.
- The 100% rule is not checked when a split is deleted directly, outside the opportunity form.

## Context

Built by Mourad Kanchouch during an internship at ObysTech (summer 2026).

License: LGPL-3
