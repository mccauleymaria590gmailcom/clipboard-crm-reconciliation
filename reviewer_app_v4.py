"""Bellhaven CRM human-in-the-loop reviewer. No writes without clicking Apply.
Run: streamlit run reviewer_app.py
"""
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import requests
import streamlit as st
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'
JOURNAL = DATA / 'review_journal.json'
BASE = 'https://analyst-assessment-production.up.railway.app/api/v1'
load_dotenv(ROOT / '.env', override=True)
TOKEN = os.getenv('CRM_API_TOKEN', '')

st.set_page_config(page_title='Bellhaven CRM Reviewer', layout='wide')


def norm(value):
    x = str(value or '').strip().lower()
    for word, replacement in [('northwest', 'nw'), ('northeast', 'ne'), ('southwest','sw'), ('southeast','se'), ('avenue','ave'), ('street','st'), ('lane','ln'), ('road','rd'), ('drive','dr'), ('pike','pk'), ('boulevard','blvd')]:
        x = re.sub(r'\b'+word+r'\b', replacement, x)
    return re.sub(r'[^a-z0-9]', '', x)


def money(value):
    try:
        return float(str(value or 0).replace('$','').replace(',',''))
    except (ValueError, TypeError):
        return 0.0


def address_key(x, website=False):
    return (norm(x.get('street_address' if website else 'billing_street')),
            norm(x.get('city' if website else 'billing_city')),
            norm(x.get('state' if website else 'billing_state')))


def read_json(path, default):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


def save_json(path, obj):
    path.parent.mkdir(exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding='utf-8')
    temp.replace(path)


def client(method, endpoint, payload=None, params=None):
    if not TOKEN:
        raise RuntimeError('CRM_API_TOKEN is missing from .env')
    response = requests.request(method, BASE + endpoint,
                                headers={'Authorization': 'Bearer ' + TOKEN},
                                json=payload, params=params, timeout=25)
    if not response.ok:
        raise RuntimeError(f'CRM HTTP {response.status_code}: {response.text[:400]}')
    return response.json()


def get_all_accounts():
    page, results = 1, []
    while True:
        result = client('GET', '/accounts', params={'page': page, 'page_size': 50})
        chunk = result['data']
        results.extend(chunk)
        if len(results) >= int(result['total']) or not chunk:
            return results
        page += 1


def proposal(kind, title, details, payload, source, account_id=None, confidence='high'):
    key_obj = {'kind':kind, 'account_id':account_id, 'payload':payload, 'source':source}
    key = hashlib.sha256(json.dumps(key_obj, sort_keys=True, default=str).encode()).hexdigest()[:18]
    return {'key': key, 'kind':kind, 'title':title, 'details':details, 'payload':payload,
            'source':source, 'account_id':account_id, 'confidence':confidence}


def build_proposals(web, crm):
    out = []
    parents = [a for a in crm if a.get('name') == 'Bellhaven Senior Living (Parent Account)']
    bellhaven_id = parents[0]['account_id'] if len(parents) == 1 else None
    if not bellhaven_id:
        return [], 'Could not identify exactly one Bellhaven parent account. Writes disabled.'

    for site in web:
        place = site['name']
        candidates = [a for a in crm if address_key(site, True) == address_key(a)]
        exact_names = [a for a in crm if norm(a.get('name')) == norm(place)
                       and norm(a.get('billing_city')) == norm(site.get('city'))
                       and norm(a.get('billing_state')) == norm(site.get('state'))]
        all_candidates = {a['account_id']: a for a in candidates + exact_names}
        matches = list(all_candidates.values())
        canonical = [a for a in matches if norm(a.get('name')) == norm(place) and
                     a.get('parent_id') == bellhaven_id]
        if len(canonical) == 1:
            chosen = canonical[0]
        elif len(matches) == 1:
            chosen = matches[0]
        else:
            # A different-address account in the same city is a manual ambiguity,
            # not automatically a duplicate. Allow an evidence-reviewed CREATE
            # proposal only if the proposed physical site is distinct by street,
            # and there is no same-name account in the same state.
            same_city = [a for a in crm if norm(a.get('billing_city')) == norm(site.get('city'))
                         and norm(a.get('billing_state')) == norm(site.get('state'))]
            same_name_anywhere = [a for a in crm if norm(a.get('name')) == norm(place)]
            if not matches and not any(norm(a.get('billing_state')) == norm(site.get('state')) for a in same_name_anywhere):
                new_account = {
                    'name': place, 'parent_id': bellhaven_id,
                    'billing_street': site['street_address'],
                    'billing_city': site['city'], 'billing_state': site['state'],
                    'billing_zip': str(site['zip']),
                    'care_type': ', '.join(site.get('care_offerings', [])) if isinstance(site.get('care_offerings'), list) else site.get('care_offerings', ''),
                    'status': 'Active', 'phone': site.get('phone') or ''
                }
                conflicting = ', '.join(
                    f"{a.get('name')} ({a.get('billing_street')}, {a.get('billing_city')}, {a.get('billing_state')})"
                    for a in same_city
                )
                details = (
                    'No matching exact name and physical address. '
                    + (f'SAME-CITY RECORD(S) AT DIFFERENT ADDRESSES: {conflicting}. '
                       'This could be a relocated/renamed facility; do not create unless you have independently checked identity. '
                       if same_city else 'No other CRM accounts in this city/state. ')
                    + f'{len(same_name_anywhere)} same-name record(s) elsewhere; they will not be modified. '
                    'Review website evidence before creating.'
                )
                out.append(proposal('create', 'Create missing account: '+place,
                    details, new_account, site['source_url'], confidence='manual'))
            else:
                out.append(proposal('investigate', 'Investigate '+place,
                         f'{len(matches)} plausible exact-name/address matches; {len(same_city)} CRM accounts in same city/state; '
                         f'{len(same_name_anywhere)} same-name CRM records elsewhere. Investigate before creating.',
                         {}, site['source_url'], confidence='manual'))
            continue

        current_id = chosen['account_id']
        needs_parent = chosen.get('parent_id') != bellhaven_id
        protected = money(chosen.get('lifetime_revenue')) > 0 and money(chosen.get('outstanding_ar')) > 0
        if needs_parent and protected:
            if chosen.get('chow_current_account'):
                continue
            new_account = {'name':place,'parent_id':bellhaven_id,
                           'billing_street':site['street_address'], 'billing_city':site['city'],
                           'billing_state':site['state'], 'billing_zip':str(site['zip']),
                           'care_type':', '.join(site.get('care_offerings', [])) if isinstance(site.get('care_offerings'),list) else site.get('care_offerings',''),
                           'status':'Active', 'phone':site.get('phone') or ''}
            out.append(proposal('chow', f'CHOW-protected ownership change: {place}',
                     f'Existing account {current_id}: parent={chosen.get("parent_name")}; revenue={chosen.get("lifetime_revenue")}, AR={chosen.get("outstanding_ar")}. Preserve existing fields except chow_current_account.',
                     {'old_id':current_id, 'new_account':new_account},site['source_url'],current_id,'manual'))
            continue

        changes = {}
        expected = {'name': place,'billing_street':site['street_address'],
                    'billing_city':site['city'],'billing_state':site['state'],
                    'billing_zip':str(site['zip']),
                    'care_type':site.get('care_offerings','')}
        for field, value in expected.items():
            # Preserve existing street spelling when merely abbreviated differently.
            same = norm(chosen.get(field)) == norm(value) if field != 'billing_zip' else str(chosen.get(field)) == str(value)
            if not same:
                changes[field] = value
        if needs_parent:
            changes['parent_id'] = bellhaven_id
        if changes:
            out.append(proposal('patch', 'Update '+place,
                       f'CRM {chosen.get("name")} ({current_id}), parent={chosen.get("parent_name")}. Fields proposed: {", ".join(changes)}.',
                       changes,site['source_url'],current_id,
                       'high' if len(matches)==1 and not needs_parent else 'manual'))

    # Duplicate cleanup: only propose when one clearly named Bellhaven account exists and loser has no revenue/AR.
    groups = {}
    for a in crm:
        key = address_key(a)
        if all(key):
            groups.setdefault(key, []).append(a)
    for group in groups.values():
        if len(group) < 2:
            continue
        winners = [a for a in group if a.get('parent_id') == bellhaven_id
                   and any(norm(a.get('name')) == norm(w.get('name')) and address_key(w,True)==address_key(a) for w in web)]
        if len(winners) != 1:
            continue
        winner = winners[0]
        for a in group:
            if a['account_id'] == winner['account_id'] or a.get('duplicate_of_account'):
                continue
            if money(a.get('lifetime_revenue')) or money(a.get('outstanding_ar')):
                continue
            out.append(proposal('patch',f'Flag duplicate: {a["name"]}',
                f'At same street as website-listed {winner["name"]}. Candidate survivor {winner["account_id"]}. Review identity before approving.',
                {'duplicate_of_account':winner['account_id'],'status':'Inactive',
                 'note':f'Candidate duplicate of {winner["account_id"]}; website evidence reviewed.'},
                next((w['source_url'] for w in web if address_key(w,True)==address_key(winner)),'Website directory'),
                a['account_id'],'manual'))
    return out, None


def perform(p):
    kind = p['kind']
    if kind == 'investigate':
        raise RuntimeError('Investigations cannot be applied. Resolve evidence first.')
    if kind == 'create':
        new = p['payload']
        # Reread the live sandbox immediately before a write, because the local
        # CRM export may be stale and a previous POST could have succeeded even
        # if the client saw a timeout.
        current = get_all_accounts()
        matches = [a for a in current if (
            (address_key(a) == address_key({'billing_street': new['billing_street'],
              'billing_city':new['billing_city'], 'billing_state':new['billing_state']}))
            or (norm(a.get('name')) == norm(new['name'])
                and norm(a.get('billing_city')) == norm(new['billing_city'])
                and norm(a.get('billing_state')) == norm(new['billing_state']))
        )]
        if matches:
            ids = ', '.join(a['account_id'] for a in matches)
            raise RuntimeError(f'Possible existing CRM account(s) found: {ids}. No account created; refresh and review.')
        same_city = [a for a in current if norm(a.get('billing_city')) == norm(new['billing_city'])
                     and norm(a.get('billing_state')) == norm(new['billing_state'])]
        same_name_same_state = [a for a in current if norm(a.get('name')) == norm(new['name'])
                                and norm(a.get('billing_state')) == norm(new['billing_state'])]
        if same_name_same_state:
            raise RuntimeError('Same-name account in this state detected. No creation; investigate identity.')
        if same_city:
            # Explicit review is required for different-address accounts in the
            # same city. If the live situation differs from the reviewed snapshot,
            # stop rather than silently accepting a new ambiguity.
            snapshot = read_json(DATA / 'crm_accounts.json', [])
            originally_same_city = [a for a in snapshot if norm(a.get('billing_city')) == norm(new['billing_city'])
                                    and norm(a.get('billing_state')) == norm(new['billing_state'])]
            reviewed_ids = {a['account_id'] for a in originally_same_city}
            live_ids = {a['account_id'] for a in same_city}
            if live_ids != reviewed_ids:
                raise RuntimeError('Same-city CRM accounts changed since snapshot. Refresh and review before creating.')
            if not reviewed_ids:
                raise RuntimeError('Same-city account unexpectedly found. Refresh and review before creating.')
        created = client('POST','/accounts',new)
        if isinstance(created,dict) and isinstance(created.get('data'),dict):
            created=created['data']
        new_id = created.get('account_id') or created.get('id')
        if not new_id:
            raise RuntimeError('POST response omitted ID; account may have been created. Inspect live CRM before retrying.')
        return f'Created current account {new_id} under Bellhaven. Verify live CRM before continuing.'
    if kind == 'patch':
        live = client('GET','/accounts/'+p['account_id'])
        if isinstance(live,dict) and 'data' in live and isinstance(live['data'],dict):
            live = live['data']
        if 'parent_id' in p['payload'] and money(live.get('lifetime_revenue'))>0 and money(live.get('outstanding_ar'))>0:
            raise RuntimeError('CHOW protection triggered: cannot reparent this account directly.')
        if 'duplicate_of_account' in p['payload'] and (money(live.get('lifetime_revenue')) or money(live.get('outstanding_ar'))):
            raise RuntimeError('Duplicate has financial history; requires manual billing review.')
        if all(str(live.get(k)) == str(v) for k,v in p['payload'].items()):
            return 'Already matches proposed values; no write needed.'
        client('PATCH','/accounts/'+p['account_id'],p['payload'])
        return 'PATCH completed.'
    if kind == 'chow':
        old = client('GET','/accounts/'+p['account_id'])
        if isinstance(old,dict) and 'data' in old and isinstance(old['data'],dict):
            old=old['data']
        if old.get('chow_current_account'):
            return 'Existing CHOW pointer found; no write performed.'
        if not (money(old.get('lifetime_revenue'))>0 and money(old.get('outstanding_ar'))>0):
            raise RuntimeError('Financial conditions changed. Reassess before CHOW.')
        # Check for an already-created destination so repeated runs never create a second new account.
        current = get_all_accounts()
        new = p['payload']['new_account']
        matches = [a for a in current if norm(a.get('name'))==norm(new['name'])
                   and norm(a.get('billing_street'))==norm(new['billing_street'])
                   and a.get('parent_id')==new['parent_id']]
        if len(matches)>1:
            raise RuntimeError('Multiple possible destination accounts; manual resolution needed.')
        if len(matches)==1:
            new_id=matches[0]['account_id']
        else:
            created=client('POST','/accounts',new)
            if isinstance(created,dict) and 'data' in created and isinstance(created['data'],dict):
                created=created['data']
            new_id=created.get('account_id') or created.get('id')
            if not new_id:
                raise RuntimeError('New account created, but API did not return an ID. Locate it manually before retrying.')
        # No modification of historical account except this single pointer.
        client('PATCH','/accounts/'+p['account_id'],{'chow_current_account':new_id})
        return f'CHOW linked old {p["account_id"]} to current {new_id}.'
    raise RuntimeError('Unsupported proposal type')


st.title('Bellhaven CRM — Human Review')
st.caption('Website-grounded proposals. All CRM modifications require an explicit Apply click. Same-city different-address records always require manual identity review.')
if not TOKEN:
    st.error('Add CRM_API_TOKEN to your local .env file before running.')
    st.stop()
try:
    web = read_json(DATA/'bellhaven_communities.json', [])
    crm = read_json(DATA/'crm_accounts.json', [])
except Exception as exc:
    st.error(f'Failed to load local data: {exc}')
    st.stop()
if not web or not crm:
    st.error('Missing website or CRM snapshots. Run scrape_bellhaven.py and fetch_crm_accounts.py first.')
    st.stop()

st.write(f'**{len(web)} website communities** · **{len(crm)} snapshot CRM accounts**')
if st.button('Refresh CRM snapshot (read only)'):
    try:
        crm=get_all_accounts()
        save_json(DATA/'crm_accounts.json',crm)
        st.success(f'Refreshed {len(crm)} accounts.')
    except Exception as e:
        st.error(str(e))

proposals, err = build_proposals(web,crm)
if err:
    st.error(err)
    st.stop()
journal=read_json(JOURNAL,{})
st.write(f'**{len(proposals)} proposals/investigations generated** · **{sum(v.get("decision") == "applied" for v in journal.values())} applied in journal**')
choices=['All','high','manual']
filter_choice=st.selectbox('Review filter',choices)
for p in proposals:
    if filter_choice != 'All' and p['confidence'] != filter_choice:
        continue
    record=journal.get(p['key'],{})
    if record.get('decision') in ('applied','rejected'):
        continue
    with st.expander(f'{p["kind"].upper()} | {p["title"]} | {p["confidence"]}'):
        st.write(p['details'])
        st.markdown(f'**Website evidence:** {p["source"]}')
        st.json(p['payload'])
        if p['kind']=='create':
            st.warning('CREATES A REAL CRM ACCOUNT after approval. Confirm this facility does not already exist under another name. The application rechecks live CRM before POST.')
        if p['kind']=='chow':
            st.warning('Financial CHOW protection: creates a separate new Bellhaven account, then updates ONLY the historical account chow_current_account pointer.')
        elif p['confidence']=='manual':
            st.warning('Manual evidence check required; do not assume this is a duplicate, missing account, or confirmed ownership transfer.')
        key='confirm_'+p['key']
        confirmed=st.checkbox('I reviewed the website evidence and proposed CRM changes',key=key)
        col1,col2=st.columns(2)
        if col1.button('Approve & apply to CRM',key='apply_'+p['key'],disabled=not confirmed or p['kind']=='investigate'):
            try:
                result=perform(p)
                journal[p['key']]={'decision':'applied','timestamp':datetime.now(timezone.utc).isoformat(),
                                   'details':result,'proposal':p}
                save_json(JOURNAL,journal)
                st.success(result)
                st.rerun()
            except Exception as exc:
                st.error(f'No approval recorded: {exc}. Check live CRM before retrying.')
        if col2.button('Reject proposal',key='reject_'+p['key']):
            journal[p['key']]={'decision':'rejected','timestamp':datetime.now(timezone.utc).isoformat(), 'proposal':p}
            save_json(JOURNAL,journal)
            st.rerun()

st.divider()
st.subheader('Decision log')
st.dataframe([{'timestamp':v.get('timestamp'),'decision':v.get('decision'),
               'title':v.get('proposal',{}).get('title'),'result':v.get('details','')}
               for v in journal.values()],width='stretch')
st.caption('After applying changes, refresh the CRM snapshot. Do not publish .env or raw CRM exports.')
