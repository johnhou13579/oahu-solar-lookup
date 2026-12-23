"""Address search over Buena Park's published monthly building-permit reports."""
import pandas as pd
import streamlit as st
from .. import buena_park as BP


@st.cache_data(show_spinner=False)
def _lookup(address, index_mtime):
    return BP.lookup(address)


def page():
    st.markdown('#### Look up a Buena Park address')
    st.caption('Search published monthly permit reports. This is a report index, not a live or complete city permit history.')
    with st.form('buena_park_address_lookup'):
        address = st.text_input('Property address', placeholder='7943 Azalea Dr, Buena Park, CA 90620-1919')
        submitted = st.form_submit_button('Look up solar & battery permits')
    if submitted:
        st.session_state.pop('buena_park_result', None)
        try:
            st.session_state['buena_park_result'] = _lookup(address, BP.INDEX.stat().st_mtime)
        except ValueError as exc:
            st.warning(str(exc))
        except Exception:
            st.error('The Buena Park report index is unavailable. Use the city report links below.')
    result = st.session_state.get('buena_park_result')
    if result:
        st.write(f"**{result['address']}** · Buena Park")
        a, b = st.columns(2)
        a.metric('PV permit issued', result['solar_issued'] or 'Not found in reports')
        b.metric('PV permit finaled / completed', result['solar_completed'] or 'Not confirmed')
        st.caption('Permit dates do not establish the exact installation date. Payment dates are shown separately and are never used as permit issue dates. Statuses reflect the report publication, not current city records.')
        if result['battery']:
            st.success('Battery / ESS mentioned in the reported permit scope.')
        else:
            st.info('Battery: not confirmed. No battery/ESS evidence was identified in the matched report descriptions; this does not prove there is no battery.')
        if result['records']:
            st.dataframe(pd.DataFrame(result['records']), hide_index=True, use_container_width=True)
            for i, (url, label) in enumerate(dict((r['Source URL'], r['Permit']) for r in result['records']).items()):
                st.link_button(f'Open city report · {label}', url)
        else:
            st.warning('No matching address in the indexed records. Reports can omit records, older history, or details; solar and battery status remain unknown.')
        reports = result['reports']
        errors = sum('error' in r for r in reports)
        skipped = sum(len(r.get('unparsed_pages', [])) for r in reports)
        st.caption(f"Index built {result['built']} · {len(reports)} published reports · {errors} unreadable reports · {skipped} pages with records not fully indexed.")
        if errors or skipped:
            st.warning('Coverage is incomplete. Some report pages could not be reliably indexed. Review the city reports or request the property record before relying on a missing match.')
        with st.expander('Report coverage and sources'):
            st.dataframe(pd.DataFrame([{'Report': r['url'], 'Indexed records': r.get('records', 0),
                                       'Pages needing review': ', '.join(map(str, r.get('unparsed_pages', []))),
                                       'Error': r.get('error', '')} for r in reports]),
                         hide_index=True, use_container_width=True)
    st.link_button('City monthly permit reports', BP.REPORTS)
    st.link_button('City public records portal', BP.RECORDS)
