"""Clash-style look for the Streamlit app: chunky outlined headings, wooden panels with gold trim, grass background,
fat bevelled buttons. Original CSS only: free Google fonts (Lilita One, Nunito), no game artwork or logos."""

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Lilita+One&family=Nunito:wght@600;800&display=swap');

:root {
  --gold: #ffd23f; --gold-dark: #c98a00; --wood: #6b4423; --wood-dark: #3d2412; --wood-light: #8a5a2e;
  --grass: #4f8f2b; --grass-dark: #1f3d12; --cream: #fff4d6; --ink: #1b1208;
  --green: #7ccf3c; --green-dark: #3f8f1d; --red: #e2482d; --red-dark: #9c2a16; --blue: #4cb4ef; --blue-dark: #1f6fa8;
}

/* ---------- background: grass field ---------- */
.stApp {
  background:
    radial-gradient(circle at 20% 15%, rgba(255,255,255,.06) 0 2px, transparent 3px) 0 0/38px 38px,
    radial-gradient(circle at 70% 60%, rgba(0,0,0,.10) 0 2px, transparent 3px) 0 0/46px 46px,
    linear-gradient(180deg, #3f7a22 0%, #2c5a17 45%, #1f3d12 100%) fixed;
  font-family: 'Nunito', 'Segoe UI', sans-serif;
}
[data-testid="stHeader"] { background: transparent; }

/* ---------- headings: chunky cartoon letters with a dark outline ---------- */
h1, h2, h3, h4, h5, .wr-title {
  font-family: 'Lilita One', 'Arial Black', sans-serif !important; letter-spacing: .5px; color: #fff !important;
  text-shadow: -2px -2px 0 var(--ink), 2px -2px 0 var(--ink), -2px 2px 0 var(--ink), 2px 2px 0 var(--ink),
               0 4px 0 var(--ink) !important;
}
h1 span, h2 span, h3 span, h4 span { color: inherit; }
.wr-title {
  font-size: 3.1rem; line-height: 1.05; margin: .2rem 0 .1rem;
  background: linear-gradient(180deg, #fff6b0 0%, var(--gold) 45%, #f0a500 100%);
  -webkit-background-clip: text; background-clip: text; color: transparent !important;
  -webkit-text-stroke: 2px var(--ink); text-shadow: 0 5px 0 rgba(0,0,0,.55) !important;
}
.wr-sub { font-family: 'Lilita One', 'Arial Black', sans-serif; color: var(--cream); font-size: 1.1rem;
          text-shadow: 0 2px 0 var(--ink); margin-bottom: .6rem; }
p, li, label, .stMarkdown { color: var(--cream); }

/* ---------- wooden panels with gold trim (bordered containers, expanders, forms) ---------- */
[data-testid="stVerticalBlockBorderWrapper"], [class*="st-key-wood_"], [data-testid="stExpander"] details,
[data-testid="stForm"] {
  background:
    repeating-linear-gradient(90deg, rgba(0,0,0,.07) 0 2px, transparent 2px 60px),
    linear-gradient(180deg, var(--wood-light) 0%, var(--wood) 55%, var(--wood-dark) 100%) !important;
  border: 3px solid var(--gold-dark) !important; border-radius: 14px !important;
  box-shadow: inset 0 0 0 2px rgba(255,210,63,.35), 0 5px 0 rgba(0,0,0,.45) !important;
}
[data-testid="stExpander"] summary { font-family: 'Lilita One', sans-serif; font-size: 1.05rem; color: #fff !important;
                                    text-shadow: 0 2px 0 var(--ink); }
[data-testid="stExpander"] summary:hover { color: var(--gold) !important; }

/* ---------- sidebar: stone wall ---------- */
[data-testid="stSidebar"] {
  background:
    repeating-linear-gradient(0deg, rgba(0,0,0,.18) 0 2px, transparent 2px 34px),
    repeating-linear-gradient(90deg, rgba(0,0,0,.12) 0 2px, transparent 2px 68px),
    linear-gradient(180deg, #6d7480, #4a505a) !important;
  border-right: 4px solid var(--ink);
}
[data-testid="stSidebar"] [data-testid="stVerticalBlockBorderWrapper"], [data-testid="stSidebar"] [class*="st-key-wood_"],
[data-testid="stSidebar"] [data-testid="stExpander"] details {
  background: linear-gradient(180deg, #5b616b, #3d424a) !important; border-color: #222 !important;
}

/* ---------- buttons: fat bevelled game buttons ---------- */
.stButton > button, .stDownloadButton > button, [data-testid="stFormSubmitButton"] > button {
  font-family: 'Lilita One', 'Arial Black', Impact, sans-serif !important; font-size: 1.05rem !important; letter-spacing: .4px;
  color: #fff !important; text-shadow: 0 2px 0 rgba(0,0,0,.55);
  background: linear-gradient(180deg, #8fd3ff 0%, var(--blue) 45%, var(--blue-dark) 100%) !important;
  border: 3px solid var(--ink) !important; border-radius: 12px !important;
  box-shadow: inset 0 2px 0 rgba(255,255,255,.45), 0 5px 0 var(--ink) !important;
  transition: transform .06s ease, box-shadow .06s ease, filter .1s;
}
.stButton > button[kind="primary"], .stButton > button[data-testid="stBaseButton-primary"] {
  background: linear-gradient(180deg, #b6f27a 0%, var(--green) 45%, var(--green-dark) 100%) !important;
  font-size: 1.2rem !important;
}
.stButton > button:hover, .stDownloadButton > button:hover { filter: brightness(1.08); }
.stButton > button:active, .stDownloadButton > button:active {
  transform: translateY(4px); box-shadow: inset 0 2px 0 rgba(255,255,255,.3), 0 1px 0 var(--ink) !important;
}
.stButton > button p, .stDownloadButton > button p { color: #fff !important; }

/* ---------- tabs: wooden signboards ---------- */
.stTabs [data-baseweb="tab-list"] { gap: 8px; border-bottom: none; }
.stTabs [data-baseweb="tab"], .stTabs [role="tab"] {
  font-family: 'Lilita One', 'Arial Black', Impact, sans-serif; font-size: 1.15rem; color: var(--cream);
  background: linear-gradient(180deg, var(--wood-light), var(--wood-dark)); padding: 8px 18px;
  border: 3px solid var(--ink); border-bottom: none; border-radius: 12px 12px 0 0;
  text-shadow: 0 2px 0 var(--ink);
}
.stTabs [aria-selected="true"], .stTabs [role="tab"][aria-selected="true"] {
  background: linear-gradient(180deg, #fff1a6, var(--gold) 50%, var(--gold-dark)) !important; color: var(--ink) !important;
  text-shadow: none;
}
.stTabs [aria-selected="true"] p { color: var(--ink) !important; }
.stTabs [role="tab"] p { font-family: 'Lilita One', 'Arial Black', Impact, sans-serif; font-size: 1.1rem; }
.stButton button *, .stDownloadButton button *, .stTabs [role="tab"] * {
  font-family: 'Lilita One', 'Arial Black', Impact, sans-serif !important; }
[class*="st-key-wood_"] { padding: 14px 16px !important; }
[data-testid="stAlertContainer"] { border: 3px solid var(--gold-dark) !important; border-radius: 12px !important; }
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] { display: none; }

/* ---------- inputs: parchment ---------- */
.stTextInput input, .stNumberInput input, [data-baseweb="select"] > div, .stTextArea textarea {
  background: var(--cream) !important; color: var(--ink) !important; font-weight: 800;
  border: 2px solid var(--wood-dark) !important; border-radius: 10px !important;
}
[data-baseweb="select"] span, [data-baseweb="select"] div { color: var(--ink); }
[data-baseweb="tag"] { background: var(--wood) !important; }
[data-baseweb="tag"] span { color: #fff !important; }

/* ---------- alerts: banners ---------- */
[data-testid="stAlert"] { border-radius: 12px; border: 3px solid var(--ink); box-shadow: 0 4px 0 rgba(0,0,0,.45); }
[data-testid="stAlertContentSuccess"] h3 { color: #fff !important; }

/* ---------- metrics & progress ---------- */
[data-testid="stMetricValue"] { font-family: 'Lilita One', sans-serif; color: var(--gold) !important;
                                text-shadow: 0 2px 0 var(--ink); }
.stProgress > div > div > div > div { background: linear-gradient(90deg, var(--gold), #ff9d00) !important; }
.stProgress > div > div > div { background: rgba(0,0,0,.45) !important; border: 2px solid var(--ink); border-radius: 8px; }

/* ---------- agent chat: parchment speech bubbles ---------- */
[data-testid="stChatMessage"] {
  background: var(--cream) !important; border: 3px solid var(--ink); border-radius: 14px;
  box-shadow: 0 4px 0 rgba(0,0,0,.4);
}
[data-testid="stChatMessage"] p, [data-testid="stChatMessage"] li, [data-testid="stChatMessage"] strong,
[data-testid="stChatMessage"] span, [data-testid="stChatMessage"] code { color: var(--ink) !important; }

/* ---------- tables & images ---------- */
[data-testid="stDataFrame"], [data-testid="stDataEditor"] { border: 3px solid var(--ink); border-radius: 10px; }
[data-testid="stImage"] img { border: 4px solid var(--ink); border-radius: 12px; box-shadow: 0 5px 0 rgba(0,0,0,.45); }
code { color: var(--ink) !important; background: var(--gold) !important; border-radius: 6px; font-weight: 800; }
hr { border-color: rgba(255,210,63,.4) !important; }
.stCaption, [data-testid="stCaptionContainer"] { color: #f3e2b3 !important; }
</style>
"""


def inject(st):
    st.markdown(CSS, unsafe_allow_html=True)


def title(st):
    st.markdown('<div class="wr-title">⚔️ AI WAR ROOM</div>'
                '<div class="wr-sub">Scout it · Plan it · Raid it · Defend it</div>', unsafe_allow_html=True)
