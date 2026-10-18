"""Ngao dashboard. The entry point and the navigation.

This replaces the Oracle APEX application, and it follows the page list in
docs/ORACLE_APEX.md rather than inventing a layout: one page per audience, because an
agricultural officer, a vet, a health officer and a drought committee need different
things and putting them on one screen serves none of them.

  Ward risk map      page 1 in the spec    all officers
  One ward           the APEX "Ward Risk" page beside the map
  Wet maize, dryers  page 2                agricultural officer, operator, co-op
  Reports            page 3                all officers, with Accept / Correct / Reject
  Vet priority       page 4                vets
  Health watch       page 5                health officers
  Drought, grazing   page 6                NDMA, committees
  Approvals          the APEX "Alert Approvals" page
  Scorecard          page 7                PUBLIC

Not built, and why:
  Garissa 2006 RVF replay (page 8) - the replay exists as
    data/models/replay_rvf_2018.py and its result is on the scorecard page. An animated
    map of it is presentation, not function, and B3 failed its test, so an animation of
    that failure would flatter it.
  Ask Ngao (page 9) - needs Oracle Select AI (DBMS_CLOUD_AI.GENERATE), which is the one
    page of the eleven that genuinely cannot be ported off Oracle. Writing a different
    text-to-SQL layer is a project of its own, not a port.
  Demo controls (page 10) - the daily job and the API endpoints do this from a terminal,
    where an accidental click cannot send real SMS.

Run: streamlit run standalone/dashboard/app.py
"""
from __future__ import annotations

import os
import sys

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

st.set_page_config(page_title="Ngao", page_icon=None, layout="wide",
                   initial_sidebar_state="expanded")

from config import load_env  # noqa: E402

load_env()

if not os.environ.get("DATABASE_URL"):
    st.error("DATABASE_URL is not set. Open the `.env` file in the project root and set "
             "it; see `standalone/.env.example`.")
    st.stop()

HERE = os.path.dirname(os.path.abspath(__file__))


def p(f: str, title: str, icon: str, default: bool = False):
    return st.Page(os.path.join(HERE, "pages", f), title=title, icon=icon, default=default)


nav = st.navigation({
    "Try it": [
        p("p0_ussd.py", "Try it on a phone", ":material/dialpad:"),
    ],
    "Today": [
        p("p1_ward_map.py", "Ward risk map", ":material/map:", default=True),
        p("p9_ward.py", "One ward", ":material/location_on:"),
        p("p11_seasonal.py", "The season ahead", ":material/public:"),
    ],
    "Farmers": [
        p("p2_dryers.py", "Wet maize and dryers", ":material/grain:"),
        p("p15_routing.py", "Tomorrow's lorry run", ":material/local_shipping:"),
    ],
    "Herders": [
        p("p6_drought.py", "Drought and grazing", ":material/water_drop:"),
        p("p4_vet.py", "Vet priority", ":material/pets:"),
    ],
    "Health": [
        p("p5_health.py", "Health watch", ":material/health_and_safety:"),
    ],
    "The people it serves": [
        p("p12_farmer.py", "What a farmer sees", ":material/smartphone:"),
        p("p13_coop.py", "Cooperative view", ":material/groups:"),
    ],
    "Operations": [
        p("p3_reports.py", "Reports from the ground", ":material/inbox:"),
        p("p8_approvals.py", "Alert approvals", ":material/how_to_reg:"),
    ],
    "Evidence": [
        p("p7_scorecard.py", "How good is it", ":material/verified:"),
        p("p10_proof.py", "The proof", ":material/lock:"),
        p("p14_insurer.py", "For insurers and lenders", ":material/payments:"),
    ],
})

st.sidebar.title("Ngao")
st.sidebar.caption("Ward-level early warnings for Kenya")
st.sidebar.page_link(os.path.join(HERE, "pages", "p0_ussd.py"),
                     label="Try it on a phone", icon=":material/dialpad:")

# The chrome: ink, hairlines and one type scale. Deliberately contains no status colour -
# red, amber and green belong to the decision palette, and a green button beside a green
# NONE ward would make the furniture read as a result. See common.py on DECISION_RGBA.
st.markdown("""
<style>
  .block-container{padding-top:2rem;padding-bottom:4rem;max-width:1560px}

  h1{font-size:1.75rem!important;font-weight:650!important;letter-spacing:-.02em;
     color:#0b0b0b;margin-bottom:.15rem!important}
  h2{font-size:1.2rem!important;font-weight:620!important;letter-spacing:-.01em}
  h3{font-size:1.02rem!important;font-weight:620!important}
  h5{font-size:.7rem!important;font-weight:620!important;letter-spacing:.09em;
     text-transform:uppercase;color:#898781;margin:.2rem 0 .5rem!important}

  [data-testid="stCaptionContainer"] p{color:#52514e;font-size:.8rem;line-height:1.5}

  [data-testid="stMetricValue"]{font-size:1.5rem;font-weight:650;color:#0b0b0b;
     font-variant-numeric:tabular-nums}
  [data-testid="stMetricLabel"]{font-size:.68rem;letter-spacing:.08em;
     text-transform:uppercase;color:#898781;font-weight:550}
  [data-testid="stMetricDelta"]{font-size:.72rem}

  hr{margin:1.4rem 0;border:none;border-top:1px solid #e1e0d9}
  [data-testid="stDataFrame"]{border:1px solid rgba(11,11,11,.10);border-radius:6px}
  [data-testid="stDataFrame"] div{font-variant-numeric:tabular-nums}
  [data-testid="stExpander"]{border:1px solid rgba(11,11,11,.10);border-radius:6px;
     background:#fcfcfb}
  [data-testid="stExpander"] summary{font-size:.85rem;font-weight:550;color:#52514e}

  .stTabs [data-baseweb="tab-list"]{gap:0;border-bottom:1px solid #e1e0d9}
  .stTabs [data-baseweb="tab"]{padding:9px 16px;font-size:.86rem;font-weight:520;
     color:#898781}
  .stTabs [aria-selected="true"]{color:#0b0b0b!important;font-weight:620!important}

  section[data-testid="stSidebar"]{border-right:1px solid #e1e0d9;background:#f9f9f7}
  section[data-testid="stSidebar"] h1{font-size:1.1rem!important;letter-spacing:.01em}

  [data-testid="stDeckGlJsonChart"]{border:1px solid rgba(11,11,11,.10);
     border-radius:6px;overflow:hidden}

  button[kind="primary"]{font-weight:570}
  .stAlert{border-radius:6px;font-size:.85rem}
</style>
""", unsafe_allow_html=True)

nav.run()

st.sidebar.divider()
st.sidebar.caption(
    "MvuaSmart farmers   |   Ngao Mifugo herders   |   Ngao Afya health"
)
st.sidebar.caption(
    "Free satellite and forecast data, as a ward-level instruction, "
    "by SMS or USSD in Kiswahili or English."
)
