"""
Streamlit Web Interface for the AI Travel Booking System (LangGraph + MCP + RBAC).

Sections:
1. Page setup, RBAC database bootstrap, and dark-theme CSS styling.
2. Persistent PostgreSQL-backed authentication gate (`st.query_params["sid"]`).
3. Sidebar with user badge, Sign Out, password change, thread isolation, and 5-agent pipeline list.
4. Tab 1 — Travel Planner: destination chips, query input, live 5-agent streaming cards, and Markdown/DB export.
5. Tab 2 — Saved Plans: role-scoped plan history (`admin` sees all; `planner`/`viewer` see own).
6. Tab 3 — Admin · RBAC: user creation, role updates, account enable/disable, and audit log viewer.
"""

# ── Imports & Page Configuration ──────────────────────────────────────────────
import os
from pathlib import Path
import streamlit as st
import streamlit.components.v1 as components
from datetime import datetime
from agent_runner import get_execution_mode, get_runtime_label, stream_travel_plan
from auth_rbac import (
    ROLES,
    authenticate,
    change_password,
    create_session,
    create_user,
    get_user_by_session,
    has_permission,
    init_rbac_db,
    list_audit_logs,
    list_travel_plans,
    list_users,
    record_logout,
    require_permission,
    save_travel_plan,
    set_user_active,
    update_user_role,
)

st.set_page_config(
    page_title="AI Travel Booking System",
    page_icon="✈️",
    layout="wide"
)


# ── One-Time RBAC Database Bootstrap ──────────────────────────────────────────
@st.cache_resource
def _bootstrap_rbac() -> bool:
    """Initialize PostgreSQL RBAC tables and seed default users once per server process."""
    init_rbac_db()
    return True


_bootstrap_rbac()

# ── Archify Standalone HTML Loader (Cached) ───────────────────────────────────
ARCHIFY_HTML_PATH = Path(__file__).resolve().parent / "assets" / "architecture_diagram.html"


@st.cache_data
def _load_archify_html() -> str:
    """Load the standalone architecture diagram HTML and hide third-party footer/update branding."""
    if not ARCHIFY_HTML_PATH.exists():
        return ""
    raw_html = ARCHIFY_HTML_PATH.read_text(encoding="utf-8")
    hide_branding_css = (
        "<style>"
        ".page-feedback, .archify-update-notice { display: none !important; }"
        "</style>"
    )
    if "</head>" in raw_html:
        return raw_html.replace("</head>", f"{hide_branding_css}</head>", 1)
    return hide_branding_css + raw_html


# ── Custom Dark-Theme CSS Styling ─────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');

html, body, .stApp {
    font-family: 'Inter', sans-serif;
    background-color: #080d14;
}

/* ── Hero ── */
.hero-wrapper {
    position: relative;
    border-radius: 20px;
    overflow: hidden;
    margin-bottom: 2rem;
    height: 280px;
}
.hero-bg {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
    filter: brightness(0.35);
    position: absolute;
    top: 0; left: 0;
}
.hero-content {
    position: relative;
    z-index: 2;
    height: 100%;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    text-align: center;
    padding: 2rem;
}
.hero-badge {
    background: rgba(58,123,213,0.25);
    border: 1px solid rgba(58,123,213,0.5);
    color: #7ab8f5 !important;
    font-size: 0.75rem;
    font-weight: 600;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    padding: 0.3rem 0.9rem;
    border-radius: 20px;
    margin-bottom: 0.9rem;
    display: inline-block;
}
.hero-title {
    font-size: 2.6rem;
    font-weight: 700;
    color: #ffffff;
    margin: 0 0 0.6rem;
    line-height: 1.2;
}
.hero-sub {
    color: #94adc8;
    font-size: 1rem;
    max-width: 560px;
}

/* ── Input card ── */
.input-card {
    background: #0e1623;
    border: 1px solid #1e2e44;
    border-radius: 16px;
    padding: 1.6rem 1.8rem;
    margin-bottom: 1.5rem;
}
.input-label {
    color: #7ab8f5;
    font-size: 0.8rem;
    font-weight: 600;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    margin-bottom: 0.5rem;
}

/* ── Quick destinations ── */
.dest-row {
    display: flex;
    gap: 0.5rem;
    flex-wrap: wrap;
    margin: 0.8rem 0 1.2rem;
}
.dest-chip {
    background: #111b2b;
    border: 1px solid #1e3050;
    color: #f7fdf4;
    padding: 0.35rem 0.85rem;
    border-radius: 20px;
    font-size: 0.82rem;
    cursor: pointer;
    transition: all 0.2s;
}
.dest-chip:hover { background: #1a2e47; border-color: #3a7bd5; color: #fff; }

/* ── Generate button ── */
div[data-testid="stButton"] > button {
    background: linear-gradient(135deg, #1a6bbf 0%, #0d4a8a 50%, #0a3d75 100%) !important;
    color: #ffffff !important;
    border: none !important;
    border-radius: 12px !important;
    padding: 0.85rem 2.5rem !important;
    font-size: 1.05rem !important;
    font-weight: 700 !important;
    letter-spacing: 0.03em !important;
    width: 100% !important;
    box-shadow: 0 0 24px rgba(26,107,191,0.35), 0 4px 15px rgba(0,0,0,0.4) !important;
    transition: all 0.3s ease !important;
}
div[data-testid="stButton"] > button:hover {
    box-shadow: 0 0 40px rgba(26,107,191,0.6), 0 6px 20px rgba(0,0,0,0.5) !important;
    transform: translateY(-2px) !important;
    background: linear-gradient(135deg, #2278d4 0%, #1057a0 50%, #0d4a8a 100%) !important;
}
div[data-testid="stButton"] > button:active {
    transform: translateY(0px) !important;
}

/* ── Agent status cards ── */
[data-testid="stStatusWidget"] {
    background: #0e1a2e !important;
    border: 1px solid #1e3050 !important;
    border-radius: 12px !important;
}
[data-testid="stStatusWidget"] > div:first-child {
    background: #0e1a2e !important;
    border-radius: 12px 12px 0 0 !important;
}
[data-testid="stStatusWidget"] details,
[data-testid="stStatusWidget"] details > div,
[data-testid="stStatusWidget"] [data-testid="stVerticalBlock"] {
    background: #0a1520 !important;
    color: #ffffff !important;
    padding: 0.25rem 0.5rem !important;
}
[data-testid="stStatusWidget"] * { color: #ffffff !important; }
[data-testid="stStatusWidget"] a { color: #4ea8f0 !important; }
[data-testid="stStatusWidget"] hr { border-color: #1e3050 !important; }

/* ── Section headers ── */
.sec-head {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    margin: 2rem 0 0.75rem;
    padding-bottom: 0.5rem;
    border-bottom: 1px solid #1e2e44;
}
.sec-head span { font-size: 1.15rem; font-weight: 600; color: #e0edf8; }

/* ── Metric bar ── */
.metric-row {
    display: flex;
    gap: 1rem;
    margin: 1.5rem 0;
}
.metric-box {
    flex: 1;
    background: #0e1623;
    border: 1px solid #1e2e44;
    border-radius: 12px;
    padding: 1rem 1.2rem;
    text-align: center;
}
.metric-val { font-size: 1.8rem; font-weight: 700; color: #4ea8f0; }
.metric-lbl { font-size: 0.78rem; color: #5a7a96; margin-top: 0.2rem; text-transform: uppercase; letter-spacing: 0.08em; }

/* ── Final plan ── */
.final-card {
    background: linear-gradient(160deg, #0c1a2e 0%, #0a1520 100%);
    border: 1px solid #1e3a5c;
    border-left: 4px solid #3a7bd5;
    border-radius: 14px;
    padding: 1.8rem;
    line-height: 1.8;
    color: #cce0f5;
    font-size: 0.95rem;
}

/* ── Save bar ── */
.save-bar {
    background: #0e1623;
    border: 1px solid #1e2e44;
    border-radius: 10px;
    padding: 0.85rem 1.2rem;
    color: #5a8ab0;
    font-size: 0.88rem;
    margin-top: 0.5rem;
}

/* ── Sidebar ── */
section[data-testid="stSidebar"] {
    background: #090e18 !important;
    border-right: 1px solid #141f30 !important;
}
.sidebar-chip {
    background: #0e1a2b;
    border: 1px solid #1a2e44;
    border-radius: 8px;
    padding: 0.45rem 0.75rem;
    margin-bottom: 0.4rem;
    font-size: 0.83rem;
    color: #7aa8cc;
}
.sidebar-title { color: #e0edf8; font-size: 1rem; font-weight: 600; margin: 1rem 0 0.5rem; }

/* Hide branding */
#MainMenu, footer, header { visibility: hidden; }

/* Textarea */
.stTextArea textarea {
    background: #0a1520 !important;
    border: 1px solid #1e2e44 !important;
    border-radius: 10px !important;
    color: #e8f4ff !important;
    font-size: 0.95rem !important;
    resize: none !important;
}
.stTextArea textarea:focus {
    border-color: #3a7bd5 !important;
    box-shadow: 0 0 0 2px rgba(58,123,213,0.2) !important;
}
.stTextArea textarea::placeholder { color: #4a6a85 !important; }

/* Text input (sidebar User ID field) */
input[type="text"], .stTextInput input {
    background: #0e1a2b !important;
    border: 1px solid #1a2e44 !important;
    border-radius: 8px !important;
    color: #e0edf8 !important;
}
input[type="text"]:focus, .stTextInput input:focus {
    border-color: #3a7bd5 !important;
    box-shadow: 0 0 0 2px rgba(58,123,213,0.2) !important;
}
input[type="text"]::placeholder { color: #3a5570 !important; }

/* All Streamlit labels — dark bg → light text */
.stTextInput label, .stTextArea label,
.stSelectbox label, .stNumberInput label {
    color: #7ab8f5 !important;
    font-size: 0.82rem !important;
    font-weight: 600 !important;
    letter-spacing: 0.08em !important;
}

/* General markdown / paragraph text */
.stMarkdown p, .stMarkdown li, .stMarkdown td, .stMarkdown th {
    color: #cce0f5 !important;
}
.stMarkdown h1, .stMarkdown h2, .stMarkdown h3 { color: #e8f4ff !important; }
.stMarkdown code {
    background: #0e1a2b !important;
    color: #7ab8f5 !important;
    padding: 0.15em 0.4em;
    border-radius: 4px;
}

/* Metric labels — was #5a7a96 (too dim on dark bg) */
.metric-lbl { color: #7aa8cc !important; }

/* Save bar — was #5a8ab0 (slightly dim) */
.save-bar { color: #8ab8d8 !important; }
.save-bar code { color: #7ab8f5 !important; background: #0a1520 !important; }

/* Streamlit warning / info / success on dark bg */
.stAlert { background: #0e1a2b !important; border-radius: 10px !important; }
.stAlert p, .stAlert div { color: #e0edf8 !important; }

/* Sidebar text & dividers */
section[data-testid="stSidebar"] p,
section[data-testid="stSidebar"] span,
section[data-testid="stSidebar"] label,
section[data-testid="stSidebar"] .stMarkdown { color: #a0c4e0 !important; }
section[data-testid="stSidebar"] hr { border-color: #1a2e44 !important; }

/* Download button — light bg → dark text  */
div[data-testid="stDownloadButton"] > button {
    background: #1a3a5c !important;
    color: #e8f4ff !important;
    border: 1px solid #2a5080 !important;
    border-radius: 10px !important;
}
</style>
""", unsafe_allow_html=True)

# ── Authentication Gate (persistent across browser refresh via DB session) ────
if "user" not in st.session_state:
    st.session_state["user"] = None

session_token = st.query_params.get("sid")
if not st.session_state["user"] and session_token:
    restored = get_user_by_session(session_token)
    if restored:
        st.session_state["user"] = restored
    else:
        st.query_params.pop("sid", None)
        session_token = None
elif st.session_state["user"] and session_token:
    # Keep role / active status fresh on reload or admin role change
    refreshed = get_user_by_session(session_token)
    if refreshed:
        st.session_state["user"] = refreshed
    else:
        st.session_state["user"] = None
        st.query_params.pop("sid", None)
        session_token = None

if not st.session_state["user"]:
    st.markdown("""
    <div class="hero-wrapper" style="height:220px;">
        <img class="hero-bg"
             src="https://images.unsplash.com/photo-1436491865332-7a61a109cc05?w=1400&q=80"
             alt="airplane above clouds"/>
        <div class="hero-content">
            <div class="hero-badge">✦ Role-Based Access Control</div>
            <div class="hero-title">✈️ AI Travel Booking System</div>
            <div class="hero-sub">Sign in with your account to plan trips, access saved itineraries, or manage team roles.</div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    _, login_col, _ = st.columns([1, 1.4, 1])
    with login_col:
        st.markdown("<div class='input-label'>🔐 Sign In</div>", unsafe_allow_html=True)
        with st.form("rbac_login_form", clear_on_submit=False):
            login_username = st.text_input("Username", value="rajendra_user", placeholder="Enter username")
            login_password = st.text_input("Password", type="password", placeholder="Enter password")
            submitted = st.form_submit_button("Sign In", use_container_width=True)

        if submitted:
            user_record = authenticate(login_username, login_password)
            if user_record:
                new_token = create_session(user_record["username"])
                st.query_params["sid"] = new_token
                st.session_state["user"] = user_record
                st.rerun()
            else:
                st.error("Invalid username or password, or account is deactivated.")

        st.caption(
            "Roles: **admin** (full access + user management) · "
            "**planner** (generate & view own plans) · "
            "**viewer** (read-only own plans)"
        )
    st.stop()

current_user = st.session_state["user"]
current_role = current_user["role"]

# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("<div class='sidebar-title'>🌍 AI Travel Planner</div>", unsafe_allow_html=True)
    st.markdown(
        f"<div class='sidebar-chip'>👤 <b>{current_user['username']}</b> · <code>{current_role.upper()}</code></div>",
        unsafe_allow_html=True,
    )
    if st.button("🚪 Sign Out", key="rbac_logout_btn", use_container_width=True):
        record_logout(current_user, st.query_params.get("sid"))
        st.query_params.pop("sid", None)
        st.session_state["user"] = None
        st.rerun()

    with st.expander("🔑 Change Password"):
        with st.form("self_pw_form", clear_on_submit=True):
            new_pw = st.text_input("New Password (min 8 chars)", type="password")
            confirm_pw = st.text_input("Confirm Password", type="password")
            pw_submit = st.form_submit_button("Update Password", use_container_width=True)
            if pw_submit:
                if new_pw != confirm_pw:
                    st.error("Passwords do not match.")
                else:
                    try:
                        change_password(current_user, current_user["username"], new_pw)
                        st.success("Password updated.")
                    except Exception as exc:
                        st.error(str(exc))

    st.markdown("---")

    if has_permission(current_role, "users:manage"):
        thread_id = st.text_input(
            "🧵 Session Thread ID",
            value=current_user["username"],
            help="Admin override: inspect or continue any LangGraph memory thread",
        )
    else:
        thread_id = current_user["username"]
        st.markdown(
            f"<div class='sidebar-chip'>🧵 Thread: <code>{thread_id}</code> (isolated)</div>",
            unsafe_allow_html=True,
        )

    st.markdown("<div class='sidebar-title'>Powered by</div>", unsafe_allow_html=True)
    groq_model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
    runtime_badge = (
        "☁️ AWS Bedrock AgentCore (Active)"
        if get_execution_mode() == "agentcore"
        else "☁️ AWS Bedrock AgentCore · 💻 Local"
    )
    for tech in [
        runtime_badge,
        "📚 Agentic RAG (BM25 + Web)",
        "🔗 LangGraph",
        f"🧠 Groq · {groq_model}",
        "🐘 PostgreSQL + RBAC",
        "🔍 Tavily Search",
        "✈️ AviationStack",
    ]:
        st.markdown(f"<div class='sidebar-chip'>{tech}</div>", unsafe_allow_html=True)

    # Sidebar shortcut button under Powered by to immediately open the interactive architecture diagram
    if st.button("📐 Travel App Architecture", key="sidebar_open_archify", use_container_width=True):
        st.session_state["show_archify_viewer"] = not st.session_state.get("show_archify_viewer", False)

    st.markdown("<div class='sidebar-title'>Agent Pipeline</div>", unsafe_allow_html=True)
    for step in [
        "① Agentic RAG Agent",
        "② Flight Agent",
        "③ Hotel Agent",
        "④ Weather Agent",
        "⑤ Sightseeing Agent",
        "⑥ Itinerary Agent",
    ]:
        st.markdown(f"<div class='sidebar-chip'>{step}</div>", unsafe_allow_html=True)

# ── Hero ──────────────────────────────────────────────────────────────────────
st.markdown("""
<div class="hero-wrapper">
    <img class="hero-bg"
         src="https://images.unsplash.com/photo-1436491865332-7a61a109cc05?w=1400&q=80"
         alt="airplane above clouds"/>
    <div class="hero-content">
        <div class="hero-badge">✦ Multi-Agent AI · Agentic RAG · Bedrock AgentCore</div>
        <div class="hero-title">✈️ AI Travel Booking System</div>
        <div class="hero-sub">Six specialized agents work together — grounded Agentic RAG advisories, flights, hotels, weather, sightseeing places, and your complete trip plan.</div>
    </div>
</div>
""", unsafe_allow_html=True)

# ── Quick-Open Archify Drawer (Triggered from Sidebar "Powered by") ───────────
if st.session_state.get("show_archify_viewer", False):
    head_l, head_r = st.columns([5, 1])
    with head_l:
        st.markdown(
            "<div class='sec-head' style='margin-top:0;'><span>📐 Travel App Architecture</span></div>",
            unsafe_allow_html=True,
        )
    with head_r:
        if st.button("✖ Close", key="close_archify_viewer", use_container_width=True):
            st.session_state["show_archify_viewer"] = False
            st.rerun()

    arch_html = _load_archify_html()
    if arch_html:
        components.html(arch_html, height=760, scrolling=True)
    else:
        st.warning("Architecture diagram asset not found at `assets/architecture_diagram.html`.")

# ── Navigation Tabs (Role-Gated) ──────────────────────────────────────────────
tab_names = ["✈️ Travel Planner", "📁 Saved Plans", "📐 Architecture"]
if has_permission(current_role, "users:manage"):
    tab_names.append("🛡️ Admin · RBAC")

tabs = st.tabs(tab_names)

# ── Tab 1: Travel Planner (5-Agent Live Pipeline) ─────────────────────────────
with tabs[0]:
    # ── Destination image strip ───────────────────────────────────────────────
    DESTINATIONS = [
        ("🇯🇵 Tokyo",     "https://images.unsplash.com/photo-1540959733332-eab4deabeeaf?w=300&q=70"),
        ("🇫🇷 Paris",     "https://images.unsplash.com/photo-1502602898657-3e91760cbb34?w=300&q=70"),
        ("🇹🇭 Bangkok",   "https://images.unsplash.com/photo-1508009603885-50cf7c579365?w=300&q=70"),
        ("🇮🇹 Rome",      "https://images.unsplash.com/photo-1552832230-c0197dd311b5?w=300&q=70"),
        ("🇦🇪 Dubai",     "https://images.unsplash.com/photo-1512453979798-5ea266f8880c?w=300&q=70"),
    ]

    cols = st.columns(5)
    for col, (name, img_url) in zip(cols, DESTINATIONS):
        with col:
            st.markdown(f"""
            <div style="border-radius:10px;overflow:hidden;position:relative;height:90px;cursor:pointer;">
                <img src="{img_url}" style="width:100%;height:100%;object-fit:cover;filter:brightness(0.55);" />
                <div style="position:absolute;bottom:8px;left:0;right:0;text-align:center;
                            color:#fff;font-size:0.8rem;font-weight:600;">{name}</div>
            </div>
            """, unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    if not has_permission(current_role, "plan:create"):
        st.info(
            f"Your role (`{current_role}`) has read-only access. "
            "Open the **Saved Plans** tab to view existing plans, or ask an admin to upgrade your role to `planner`."
        )
    else:
        # ── Input ─────────────────────────────────────────────────────────────
        st.markdown("<div class='input-label'>🗺️ Describe your trip</div>", unsafe_allow_html=True)

        QUICK = ["7-day Japan under ₹2L", "Paris trip for 5 days", "Dubai weekend trip", "Bali backpacking 10 days"]
        qcols = st.columns(len(QUICK))
        quick_fill = ""
        for qc, label in zip(qcols, QUICK):
            with qc:
                if st.button(label, key=f"q_{label}"):
                    quick_fill = label

        user_query = st.text_area(
            "",
            value=quick_fill,
            placeholder="e.g. Plan a complete 7-day Japan trip including flights, hotels and sightseeing under ₹2 lakhs",
            height=100,
            label_visibility="collapsed",
        )

        generate = st.button("🚀  Generate My Travel Plan", use_container_width=True)

        # ── Agent pipeline ────────────────────────────────────────────────────
        AGENT_META = {
            "rag_agent":         ("📚", "Agentic RAG Agent"),
            "flight_agent":      ("✈️", "Flight Agent"),
            "hotel_agent":       ("🏨", "Hotel Agent"),
            "weather_agent":     ("🌦️", "Weather Agent"),
            "sightseeing_agent": ("🏛️", "Sightseeing Agent"),
            "itinerary_agent":   ("🗓️", "Itinerary Agent"),
            "final_agent":       ("🧠", "Final Agent"),
        }

        if generate:
            require_permission(current_user, "plan:create")
            if not user_query.strip():
                st.warning("Please describe your trip first.")
            else:
                collected = {
                    "rag_results": "",
                    "flight_results": "",
                    "hotel_results": "",
                    "weather_results": "",
                    "sightseeing_results": "",
                    "itinerary": "",
                    "final_response": "",
                    "llm_calls": 0,
                }

                st.markdown("---")
                st.markdown("<div class='sec-head'><span>🤖 Agent Pipeline — Live</span></div>",
                            unsafe_allow_html=True)

                # Dual-mode runner: local LangGraph on localhost:6041, or AWS Bedrock AgentCore on AWS
                for chunk in stream_travel_plan(user_query, thread_id):
                    for node_name, state_update in chunk.items():
                        icon, label = AGENT_META.get(node_name, ("🔧", node_name))

                        with st.status(f"{icon}  {label}", state="complete", expanded=True):
                            if node_name == "rag_agent":
                                text = state_update.get("rag_results", "")
                                collected["rag_results"] = text
                                st.markdown(text or "_No RAG advisories returned._")

                            elif node_name == "flight_agent":
                                text = state_update.get("flight_results", "")
                                collected["flight_results"] = text
                                st.markdown(text or "_No flight data returned._")

                            elif node_name == "hotel_agent":
                                text = state_update.get("hotel_results", "")
                                collected["hotel_results"] = text
                                st.markdown(text or "_No hotel data returned._")

                            elif node_name == "weather_agent":
                                text = state_update.get("weather_results", "")
                                collected["weather_results"] = text
                                st.markdown(text or "_No weather data returned._")

                            elif node_name == "sightseeing_agent":
                                text = state_update.get("sightseeing_results", "")
                                collected["sightseeing_results"] = text
                                st.markdown(text or "_No sightseeing recommendations returned._")

                            elif node_name == "itinerary_agent":
                                text = state_update.get("itinerary", "")
                                collected["itinerary"] = text
                                if not collected["final_response"]:
                                    collected["final_response"] = text
                                st.markdown(text or "_No itinerary generated._")

                            elif node_name == "final_agent":
                                msgs = state_update.get("messages", [])
                                text = msgs[-1].content if msgs else ""
                                collected["final_response"] = text
                                st.markdown(text or "_No final response._")

                            collected["llm_calls"] = state_update.get("llm_calls", collected["llm_calls"])

                # Metrics
                st.markdown(f"""
                <div class="metric-row">
                    <div class="metric-box"><div class="metric-val">6</div><div class="metric-lbl">Agents Run</div></div>
                    <div class="metric-box"><div class="metric-val">{collected['llm_calls']}</div><div class="metric-lbl">LLM Calls</div></div>
                    <div class="metric-box"><div class="metric-val">✅</div><div class="metric-lbl">Status</div></div>
                </div>
                """, unsafe_allow_html=True)

                # Final plan card
                if collected["final_response"]:
                    st.markdown("<div class='sec-head'><span>🧠 Final Travel Plan</span></div>",
                                unsafe_allow_html=True)
                    st.markdown(f"<div class='final-card'>{collected['final_response']}</div>",
                                unsafe_allow_html=True)

                # Save to disk & PostgreSQL (scoped to authenticated user)
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                filename = f"travel_plan_{current_user['username']}_{timestamp}.md"
                save_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "travel_plans")
                os.makedirs(save_dir, exist_ok=True)

                file_content = f"""# Travel Plan
**Query:** {user_query}
**Generated:** {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
**User:** {current_user['username']} ({current_role})
**Thread ID:** {thread_id}

---

## 📚 Agentic RAG — Visa, Transit & Travel Advisories
{collected['rag_results'] or 'N/A'}

---

## ✈️ Flight Information
{collected['flight_results'] or 'N/A'}

---

## 🏨 Hotel Information
{collected['hotel_results'] or 'N/A'}

---

## 🌦️ Weather Information
{collected['weather_results'] or 'N/A'}

---

## 🏛️ Sightseeing Places & Ticket Details
{collected['sightseeing_results'] or 'N/A'}

---

## 🗓️ Itinerary
{collected['itinerary'] or 'N/A'}

---

## 🧠 Final Travel Plan
{collected['final_response'] or 'N/A'}

---
*LLM Calls: {collected['llm_calls']}*
"""
                with open(os.path.join(save_dir, filename), "w", encoding="utf-8") as f:
                    f.write(file_content)

                save_travel_plan(
                    current_user,
                    query=user_query,
                    filename=filename,
                    content=file_content,
                    llm_calls=collected["llm_calls"],
                )

                dl_col, info_col = st.columns([1, 3])
                with dl_col:
                    st.download_button("⬇️ Download Plan", data=file_content,
                                       file_name=filename, mime="text/markdown",
                                       use_container_width=True)
                with info_col:
                    st.markdown(f"<div class='save-bar'>📁 Saved to PostgreSQL & <code>travel_plans/{filename}</code></div>",
                                unsafe_allow_html=True)

# ── Tab 2: Saved Travel Plans (Tenant-Isolated by Role) ───────────────────────
with tabs[1]:
    st.markdown("<div class='sec-head'><span>📁 Saved Travel Plans</span></div>", unsafe_allow_html=True)
    scope_note = (
        "Showing plans across **all users** (`admin` view)."
        if has_permission(current_role, "plan:view_all")
        else f"Showing plans owned by **`{current_user['username']}`**."
    )
    st.caption(scope_note)
    plans = list_travel_plans(current_user)
    if not plans:
        st.info("No saved travel plans yet.")
    else:
        for plan in plans:
            header = f"🗓️ {plan['query'][:80]} — {plan['username']} ({plan['created_at'].strftime('%Y-%m-%d %H:%M')})"
            with st.expander(header):
                st.markdown(plan["content"])
                st.download_button(
                    "⬇️ Download Markdown",
                    data=plan["content"],
                    file_name=plan["filename"],
                    mime="text/markdown",
                    key=f"dl_plan_{plan['id']}",
                )

# ── Tab 3: Interactive Archify Architecture Diagram ───────────────────────────
with tabs[2]:
    st.markdown(
        "<div class='sec-head'><span>📐 System Architecture — Dual-Mode AgentCore + Agentic RAG</span></div>",
        unsafe_allow_html=True,
    )
    st.caption(
        f"Active runtime: **{get_runtime_label()}** · Interactive Archify diagram (pan, zoom, toggle theme, and inspect components)."
    )
    arch_html_tab = _load_archify_html()
    if arch_html_tab:
        components.html(arch_html_tab, height=820, scrolling=True)
        st.download_button(
            "⬇️ Download Travel App Architecture HTML",
            data=arch_html_tab,
            file_name="travel_app_architecture.html",
            mime="text/html",
        )
    else:
        st.warning("Architecture diagram not found at `assets/architecture_diagram.html`.")

# ── Tab 4: Admin · RBAC Management & Audit Log ────────────────────────────────
if has_permission(current_role, "users:manage"):
    with tabs[3]:
        st.markdown("<div class='sec-head'><span>🛡️ User & Role Management</span></div>", unsafe_allow_html=True)

        c_left, c_right = st.columns([1, 1.4])
        with c_left:
            st.markdown("#### Create User")
            with st.form("admin_create_user_form", clear_on_submit=True):
                new_u = st.text_input("Username", placeholder="e.g. alice_planner")
                new_p = st.text_input("Initial Password (min 8 chars)", type="password")
                new_r = st.selectbox("Role", options=list(ROLES), index=1)
                if st.form_submit_button("➕ Create User", use_container_width=True):
                    try:
                        create_user(current_user, new_u, new_p, new_r)
                        st.success(f"Created user `{new_u}` with role `{new_r}`.")
                        st.rerun()
                    except Exception as exc:
                        st.error(str(exc))

        with c_right:
            st.markdown("#### Existing Users")
            for u in list_users(current_user):
                u_col1, u_col2, u_col3, u_col4 = st.columns([1.6, 1.2, 1.0, 1.2])
                with u_col1:
                    badge = "🟢" if u["is_active"] else "🔴"
                    st.markdown(f"{badge} **{u['username']}**")
                with u_col2:
                    selected_role = st.selectbox(
                        "Role",
                        options=list(ROLES),
                        index=ROLES.index(u["role"]),
                        key=f"role_sel_{u['username']}",
                        label_visibility="collapsed",
                    )
                with u_col3:
                    if st.button("Save", key=f"save_role_{u['username']}", use_container_width=True):
                        try:
                            update_user_role(current_user, u["username"], selected_role)
                            st.success(f"Updated `{u['username']}` → `{selected_role}`.")
                            st.rerun()
                        except Exception as exc:
                            st.error(str(exc))
                with u_col4:
                    toggle_label = "Disable" if u["is_active"] else "Enable"
                    if st.button(toggle_label, key=f"toggle_{u['username']}", use_container_width=True):
                        try:
                            set_user_active(current_user, u["username"], not u["is_active"])
                            st.rerun()
                        except Exception as exc:
                            st.error(str(exc))

        st.markdown("<div class='sec-head'><span>📜 Recent Audit Log</span></div>", unsafe_allow_html=True)
        logs = list_audit_logs(current_user, limit=30)
        if logs:
            st.dataframe(
                [
                    {
                        "Time (UTC)": log["created_at"].strftime("%Y-%m-%d %H:%M:%S"),
                        "Actor": log["actor"],
                        "Action": log["action"],
                        "Target": log["target"],
                        "Details": log["details"],
                    }
                    for log in logs
                ],
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info("No audit entries yet.")
