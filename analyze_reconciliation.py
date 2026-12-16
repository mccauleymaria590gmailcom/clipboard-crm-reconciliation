"""Read-only CRM / website diagnostic. No network calls or CRM updates.

Run: python analyze_reconciliation.py
Inputs: data/bellhaven_communities.json, data/crm_accounts.json
Output: data/reconciliation_diagnostic.json (local only)
"""
import json
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

DATA = Path('data')

def norm(value):
    text = str(value or '').lower().replace('&', ' and ')
    text = re.sub(r'[^a-z0-9]+', ' ', text)
    return ' '.join(text.split())

def score(site, account):
    name_sim = SequenceMatcher(None, norm(site.get('name')), norm(account.get('name'))).ratio()
    zip_match = bool(site.get('zip')) and str(site['zip']).strip() == str(account.get('billing_zip') or '').strip()
    city_match = norm(site.get('city')) == norm(account.get('billing_city'))
    state_match = norm(site.get('state')) == norm(account.get('billing_state'))
    street_match = norm(site.get('street_address')) == norm(account.get('billing_street'))
    # Name plus geographic data are evidence for review, not automatic authorization to update.
    return round(100 * (0.48 * name_sim + 0.22 * zip_match + 0.12 * city_match + 0.08 * state_match + 0.10 * street_match), 1)

def main():
    sites = json.loads((DATA / 'bellhaven_communities.json').read_text(encoding='utf-8'))
    accounts = json.loads((DATA / 'crm_accounts.json').read_text(encoding='utf-8'))
    if not isinstance(sites, list) or not isinstance(accounts, list):
        raise SystemExit('Expected both JSON files to contain lists.')
    rows = []
    candidate_usage = defaultdict(list)
    for site in sites:
        ranked = sorted(accounts, key=lambda a: score(site, a), reverse=True)
        top = ranked[:3]
        if not top:
            raise SystemExit('No CRM accounts found.')
        best = top[0]
        top_score = score(site, best)
        runner_up = score(site, top[1]) if len(top) > 1 else 0
        # Initial automated triage only; never automatically approve.
        status = 'LIKELY_MATCH' if top_score >= 85 and top_score - runner_up >= 8 else 'NEEDS_MANUAL_REVIEW'
        if top_score < 60:
            status = 'POSSIBLY_MISSING'
        candidate_usage[str(best.get('account_id'))].append(site['name'])
        rows.append({
            'website_name': site.get('name'),
            'website_location': ', '.join([str(site.get('city','')), str(site.get('state','')), str(site.get('zip',''))]),
            'source_url': site.get('source_url'),
            'triage': status,
            'candidates': [
                {'account_id': a.get('account_id'), 'name': a.get('name'),
                 'location': f"{a.get('billing_city','')}, {a.get('billing_state','')} {a.get('billing_zip','')}",
                 'score': score(site, a), 'parent_name': a.get('parent_name'),
                 'lifetime_revenue': a.get('lifetime_revenue'), 'outstanding_ar': a.get('outstanding_ar')}
                for a in top
            ]
        })
    possible_collisions = {k: v for k, v in candidate_usage.items() if len(v) > 1}
    statuses = Counter(norm(a.get('status')) or '(blank)' for a in accounts)
    parents = Counter(str(a.get('parent_name') or '(none)') for a in accounts)
    report = {
        'website_total': len(sites), 'crm_total': len(accounts),
        'triage_counts': dict(Counter(r['triage'] for r in rows)),
        'account_status_counts': dict(statuses),
        'crm_parent_counts': dict(parents),
        'candidate_collisions': possible_collisions,
        'matches': rows,
        'warning': 'Triage only. No account changes have been authorized or made.'
    }
    DATA.mkdir(exist_ok=True)
    (DATA / 'reconciliation_diagnostic.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(f'Website communities: {len(sites)} | CRM accounts: {len(accounts)}')
    print('Preliminary matching categories (NOT approved changes):')
    for label in ('LIKELY_MATCH', 'NEEDS_MANUAL_REVIEW', 'POSSIBLY_MISSING'):
        print(f'  {label}: {report["triage_counts"].get(label, 0)}')
    print('CRM status counts:', dict(statuses))
    print('CRM parent counts:', dict(parents))
    print('Cases where multiple communities have the same top-ranked CRM candidate:', len(possible_collisions))
    print('\nFirst 12 community matches for review:')
    for r in rows[:12]:
        c = r['candidates'][0]
        print(f"  {r['triage']}: {r['website_name']} -> {c['name']} (score {c['score']})")
    print('\nSaved local diagnostic: data/reconciliation_diagnostic.json')
    print('No API requests or CRM writes performed.')

if __name__ == '__main__':
    main()
