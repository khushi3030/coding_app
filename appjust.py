import streamlit as st
import pandas as pd
import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import date, timedelta

st.set_page_config(page_title="Donor Query Builder", page_icon="🎯", layout="wide")

st.markdown("""
<style>
  @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=DM+Serif+Display&display=swap');
  html, body, [class*="css"] { font-family: 'Inter', sans-serif; }
  [data-testid="stSidebar"] { background: #0f1117; border-right: 1px solid #1e2130; }
  [data-testid="stSidebar"] * { color: #e2e8f0 !important; }
  .main .block-container { padding-top: 1.5rem; padding-bottom: 2rem; }
  .app-header h1 { font-family: 'DM Serif Display', serif; font-size: 1.9rem; font-weight: 400; color: #0f172a; margin: 0; }
  .app-header .subtitle { font-size: 0.82rem; color: #64748b; margin: 0; }
  .metric-row { display: flex; gap: 12px; margin-bottom: 1.2rem; }
  .metric-card { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 14px 20px; flex: 1; }
  .metric-card .m-label { font-size: 0.72rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.07em; color: #94a3b8; margin-bottom: 4px; }
  .metric-card .m-value { font-size: 1.7rem; font-weight: 700; color: #0f172a; line-height: 1; }
  .metric-card.accent { background: #1e40af; border-color: #1e40af; }
  .metric-card.accent .m-label, .metric-card.accent .m-value { color: #fff !important; }
  .section-heading { font-size: 0.72rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.1em; color: #64748b; margin-bottom: 0.5rem; padding-bottom: 6px; border-bottom: 2px solid #e2e8f0; }
  .stButton > button { border-radius: 7px !important; font-weight: 600 !important; }
  hr { border: none; border-top: 1px solid #e2e8f0; margin: 1rem 0; }

  /* Big all-arrows */
  .big-arrow button {
    font-size: 1.35rem !important;
    font-weight: 900 !important;
    letter-spacing: -2px !important;
  }
</style>
""", unsafe_allow_html=True)

# ── DB connection ─────────────────────────────────────────────────────────────
@st.cache_resource
def get_conn():
    cfg = st.secrets["postgres"]
    return psycopg2.connect(
        host=cfg["host"], port=int(cfg["port"]),
        dbname=cfg["dbname"], user=cfg["user"], password=cfg["password"],
    )

def qry(sql, params=None):
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params)
            return pd.DataFrame(cur.fetchall())
    except Exception as e:
        conn.close()
        st.cache_resource.clear()
        raise e

@st.cache_data(ttl=300)
def load_meta():
    cities = qry('SELECT DISTINCT city FROM "Donor" WHERE city IS NOT NULL ORDER BY city')["city"].tolist()
    states = qry('SELECT DISTINCT state FROM "Donor" WHERE state IS NOT NULL ORDER BY state')["state"].tolist()
    dob    = qry('SELECT MIN(birth_date) AS mn, MAX(birth_date) AS mx FROM "Donor"').iloc[0]
    return cities, states, dob["mn"], dob["mx"]

# ── Session state ─────────────────────────────────────────────────────────────
for k, v in [("target", pd.DataFrame(columns=["donor_id","full_name","email"])),
              ("results", pd.DataFrame()), ("ran", False),
              ("src_selected_idx", None), ("tgt_selected_idx", None)]:
    if k not in st.session_state:
        st.session_state[k] = v

# ── Header ────────────────────────────────────────────────────────────────────
st.markdown('<div class="app-header"><h1>🎯 Donor Query Builder</h1><p class="subtitle">Filter your donor database · Build target lists · Export with confidence</p></div>', unsafe_allow_html=True)

try:
    all_cities, all_states, min_dob, max_dob = load_meta()
except Exception as e:
    st.error(f"⚠️ Could not connect to PostgreSQL: {e}")
    st.stop()

today = date.today()
age_min = max(0, (today - (max_dob or today)).days // 365)
age_max = max(0, (today - (min_dob or date(1950,1,1))).days // 365)
if age_min > age_max:
    age_min, age_max = age_max, age_min

# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### 🔍 Query Filters")
    st.markdown("---")
    st.markdown("**Location**")
    sel_cities = st.multiselect("City",  options=all_cities, placeholder="All cities")
    sel_states = st.multiselect("State", options=all_states, placeholder="All states")
    st.markdown("---")
    st.markdown("**Donor Age Range**")
    age_range = st.slider("Age", min_value=age_min, max_value=age_max, value=(age_min, age_max))
    st.markdown("---")
    st.markdown("**Created Date**")
    c1, c2 = st.columns(2)
    with c1: created_start = st.date_input("From", value=today - timedelta(days=365*5), key="cs")
    with c2: created_end   = st.date_input("To",   value=today, key="ce")
    st.markdown("---")
    run_btn = st.button("▶  Execute Query", use_container_width=True, type="primary")

# ── Run query ─────────────────────────────────────────────────────────────────
if run_btn:
    conds  = ["birth_date BETWEEN %s AND %s", "created_date BETWEEN %s AND %s"]
    params = [
        today - timedelta(days=age_range[1] * 365),
        today - timedelta(days=age_range[0] * 365),
        created_start, created_end,
    ]
    if sel_cities:
        conds.append("city IN ({})".format(",".join(["%s"]*len(sel_cities))))
        params.extend(sel_cities)
    if sel_states:
        conds.append("state IN ({})".format(",".join(["%s"]*len(sel_states))))
        params.extend(sel_states)

    sql = """
        SELECT donor_id,
               first_name || ' ' || last_name AS full_name,
               email, city, state, birth_date, created_date, street, pin
        FROM "Donor"
        WHERE {}
        ORDER BY last_name, first_name
    """.format(" AND ".join(conds))

    try:
        with st.spinner("Querying…"):
            st.session_state.results = qry(sql, params)
        st.session_state.ran = True
        st.session_state.src_selected_idx = None
        st.session_state.tgt_selected_idx = None
    except Exception as e:
        st.error(f"Query failed: {e}")

# ── Layout ────────────────────────────────────────────────────────────────────
col_src, col_arrows, col_tgt = st.columns([5, 1, 5], gap="small")

src = st.session_state.results
tgt = st.session_state.target

# ─── SOURCE LIST ──────────────────────────────────────────────────────────────
with col_src:
    st.markdown('<div class="section-heading">Source List — Query Results</div>', unsafe_allow_html=True)
    if not st.session_state.ran:
        st.info("👈 Set filters and click **Execute Query**.")
    elif src.empty:
        st.warning("No donors match. Try adjusting filters.")
    else:
        in_tgt = set(tgt["donor_id"].tolist())
        st.markdown(f"""<div class="metric-row">
          <div class="metric-card accent"><div class="m-label">Found</div><div class="m-value">{len(src)}</div></div>
          <div class="metric-card"><div class="m-label">Not in Target</div><div class="m-value">{len(src[~src.donor_id.isin(in_tgt)])}</div></div>
          <div class="metric-card"><div class="m-label">Already Added</div><div class="m-value">{len(in_tgt & set(src.donor_id))}</div></div>
        </div>""", unsafe_allow_html=True)

        display_df = src[["full_name", "email", "city", "state", "birth_date"]].rename(columns={
            "full_name": "Full Name",
            "email": "Email",
            "city": "City",
            "state": "State",
            "birth_date": "Date of Birth",
        }).reset_index(drop=True)

        if st.session_state.src_selected_idx is None and len(display_df) > 0:
            st.session_state.src_selected_idx = 0
        if st.session_state.src_selected_idx is not None and st.session_state.src_selected_idx >= len(display_df):
            st.session_state.src_selected_idx = len(display_df) - 1

        sel_i = st.session_state.src_selected_idx
        options = list(range(len(display_df)))
        chosen = st.selectbox(
            "Select a donor",
            options=options,
            index=sel_i if sel_i is not None else 0,
            format_func=lambda i: f"{display_df.iloc[i]['Full Name']}  —  {display_df.iloc[i]['Email']}",
            key="src_select_box",
            label_visibility="collapsed",
        )
        if chosen != st.session_state.src_selected_idx:
            st.session_state.src_selected_idx = chosen
            st.rerun()

        def _highlight_src(row):
            if st.session_state.src_selected_idx is not None and row.name == st.session_state.src_selected_idx:
                return ["background-color: #dbeafe"] * len(row)
            return [""] * len(row)

        st.dataframe(
            display_df.style.apply(_highlight_src, axis=1),
            use_container_width=True,
            height=340,
            hide_index=True,
        )

# ─── ARROW BUTTONS ────────────────────────────────────────────────────────────
with col_arrows:
    st.markdown("<div style='margin-top:20px'></div>", unsafe_allow_html=True)

    if st.button("▶", key="move_one_right", use_container_width=True, help="Add selected to target"):
        if st.session_state.ran and not src.empty and st.session_state.src_selected_idx is not None:
            row = src.iloc[st.session_state.src_selected_idx]
            if row["donor_id"] not in set(tgt["donor_id"]):
                new = pd.DataFrame([{"donor_id": row["donor_id"], "full_name": row["full_name"], "email": row["email"]}])
                st.session_state.target = pd.concat([tgt, new], ignore_index=True)
                st.toast(f"✅ {row['full_name']} added!")
                st.rerun()
            else:
                st.toast("ℹ️ Already in target.")

    if st.button("◀", key="move_one_left", use_container_width=True, help="Remove selected from target"):
        if not tgt.empty and st.session_state.tgt_selected_idx is not None:
            idx = st.session_state.tgt_selected_idx
            st.session_state.target = tgt.drop(tgt.index[idx]).reset_index(drop=True)
            st.session_state.tgt_selected_idx = None
            st.toast("🗑️ Removed.")
            st.rerun()

    st.markdown("<div style='margin-top:8px'></div>", unsafe_allow_html=True)

    st.markdown('<div class="big-arrow">', unsafe_allow_html=True)
    if st.button("▶▶", key="move_all_right", use_container_width=True, help="Add all to target"):
        if st.session_state.ran and not src.empty:
            new = src[["donor_id","full_name","email"]]
            new = new[~new.donor_id.isin(set(tgt["donor_id"]))]
            if not new.empty:
                st.session_state.target = pd.concat([tgt, new], ignore_index=True)
                st.toast(f"✅ {len(new)} added!")
                st.rerun()
            else:
                st.toast("ℹ️ All already in target.")
    st.markdown('</div>', unsafe_allow_html=True)

    st.markdown('<div class="big-arrow">', unsafe_allow_html=True)
    if st.button("◀◀", key="move_all_left", use_container_width=True, help="Clear all from target"):
        if not tgt.empty:
            st.session_state.target = pd.DataFrame(columns=["donor_id","full_name","email"])
            st.session_state.tgt_selected_idx = None
            st.toast("Cleared.")
            st.rerun()
    st.markdown('</div>', unsafe_allow_html=True)

# ─── TARGET LIST ──────────────────────────────────────────────────────────────
with col_tgt:
    st.markdown('<div class="section-heading">Target List — Final Selection</div>', unsafe_allow_html=True)
    tgt = st.session_state.target

    st.markdown(f"""<div class="metric-row">
      <div class="metric-card accent"><div class="m-label">In Target</div><div class="m-value">{len(tgt)}</div></div>
    </div>""", unsafe_allow_html=True)

    if tgt.empty:
        st.info("Target list is empty. Use ▶ or ▶▶ to add donors.")
    else:
        display_tgt = tgt[["full_name", "email"]].rename(columns={"full_name": "Full Name", "email": "Email"}).reset_index(drop=True)

        if st.session_state.tgt_selected_idx is None and len(display_tgt) > 0:
            st.session_state.tgt_selected_idx = 0
        if st.session_state.tgt_selected_idx is not None and st.session_state.tgt_selected_idx >= len(display_tgt):
            st.session_state.tgt_selected_idx = len(display_tgt) - 1

        tsel_i = st.session_state.tgt_selected_idx
        t_options = list(range(len(display_tgt)))
        t_chosen = st.selectbox(
            "Select a donor",
            options=t_options,
            index=tsel_i if tsel_i is not None else 0,
            format_func=lambda i: f"{display_tgt.iloc[i]['Full Name']}  —  {display_tgt.iloc[i]['Email']}",
            key="tgt_select_box",
            label_visibility="collapsed",
        )
        if t_chosen != st.session_state.tgt_selected_idx:
            st.session_state.tgt_selected_idx = t_chosen
            st.rerun()

        def _highlight_tgt(row):
            if st.session_state.tgt_selected_idx is not None and row.name == st.session_state.tgt_selected_idx:
                return ["background-color: #dbeafe"] * len(row)
            return [""] * len(row)

        st.dataframe(
            display_tgt.style.apply(_highlight_tgt, axis=1),
            use_container_width=True,
            height=340,
            hide_index=True,
        )

        display_tgt_csv = display_tgt

        st.markdown("---")
        csv = display_tgt_csv.to_csv(index=False).encode()
        st.download_button("📥 Export as CSV", data=csv, file_name="donors.csv", mime="text/csv",
                           use_container_width=True, type="primary")

st.markdown("---")
st.markdown("<p style='text-align:center;color:#94a3b8;font-size:0.75rem;'>Donor Query Builder · Streamlit + PostgreSQL</p>", unsafe_allow_html=True)
