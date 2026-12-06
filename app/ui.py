import streamlit as st

APP_NAME = "Market Intel"

COLORS = {
    "books": "#2563EB",
    "polymarket": "#F59E0B",
    "model": "#10B981"
}


def load_css():
    st.markdown("""
    <style>

    .block-container {
        padding-top: 2.5rem;
        padding-bottom: 2rem;
        max-width: 1400px;
    }

    h1, h2, h3 {
        letter-spacing: -0.5px;
    }

    /* Sidebar branding */
    .sidebar-brand {
        font-size: 24px;
        font-weight: 800;
        color: #14243C;
        margin-bottom: 4px;
    }

    .sidebar-subtitle {
        font-size: 11px;
        letter-spacing: 2px;
        color: #64748B;
        margin-bottom: 24px;
    }

    /* Hero banner */
    .hero {
        background: linear-gradient(120deg, #EDF3FC, #E8EEF6);
        border-radius: 18px;
        padding: 36px;
        margin-bottom: 24px;
        overflow: hidden;
    
        border: 1px solid #D6E2F2;
}

    .hero-label {
        color: #2563EB;
        font-size: 12px;
        font-weight: 700;
        letter-spacing: 3px;
        margin-bottom: 16px;
    }

    .hero-title {
        color: #14243C;
        font-size: clamp(28px, 3vw, 42px);
        font-weight: 800;
        line-height: 1.15;
        margin-bottom: 16px;
    }

    .hero-description {
        color: #475569;
        font-size: 16px;
        line-height: 1.7;
        max-width: 800px;
    }

    /* Project overview cards */
    .metric-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 14px;
        padding: 22px;
        margin-bottom: 12px;
    }

    .metric-label {
        color: #64748B;
        font-size: 13px;
        font-weight: 600;
    }

    .metric-value {
        color: #14243C;
        font-size: 36px;
        font-weight: 800;
        margin: 6px 0;
    }

    .metric-detail {
        color: #64748B;
        font-size: 12px;
    }

    /* Feature cards */
    .feature-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 14px;
        padding: 24px;
        min-height: 190px;
        margin-bottom: 16px;
        box-shadow: 0 3px 12px rgba(15, 23, 42, 0.04);
        transition: all 0.2s ease;
    }

    .feature-card:hover {
        border-color: #93C5FD;
        box-shadow: 0 6px 20px rgba(15, 23, 42, 0.08);
        transform: translateY(-3px);
    }

    .feature-icon {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        width: 46px;
        height: 46px;
        border-radius: 12px;
        font-size: 24px;
        margin-bottom: 14px;
    }

    .feature-title {
        color: #14243C;
        font-size: 20px;
        font-weight: 700;
        margin-bottom: 8px;
    }

    .feature-description {
        color: #64748B;
        font-size: 14px;
        line-height: 1.6;
    }

    /* Section heading */
    .section-label {
        color: #2563EB;
        font-size: 11px;
        font-weight: 700;
        letter-spacing: 2px;
        margin-top: 20px;
        margin-bottom: 8px;
    }

    
/* Uppercase sidebar navigation */
[data-testid="stSidebarNav"] a {
    text-transform: uppercase !important;
}

[data-testid="stSidebarNav"] a span {
    text-transform: uppercase !important;
}

</style>
    """, unsafe_allow_html=True)


def setup_page(title, description="", show_header=True):
    st.set_page_config(
        page_title=f"{title} | {APP_NAME}",
        page_icon="📊",
        layout="wide",
        initial_sidebar_state="expanded"
    )

    load_css()

    with st.sidebar:
        st.markdown("""
        <div class="sidebar-brand">📊 Market Intel</div>
        <div class="sidebar-subtitle">
            SPORTS ANALYTICS
        </div>
        """, unsafe_allow_html=True)

        st.divider()
        st.caption("BA882 | Team 8")
        st.caption("Prediction Markets vs. Sportsbooks")

    if show_header:
        st.caption("MARKET INTELLIGENCE | TEAM 8")
        st.title(title)
        st.caption(description)
        st.divider()


def metric_card(label, value, detail):
    st.markdown(f"""
    <div class="metric-card">
        <div class="metric-label">{label}</div>
        <div class="metric-value">{value}</div>
        <div class="metric-detail">{detail}</div>
    </div>
    """, unsafe_allow_html=True)


def feature_card(icon, title, description, color): st.markdown(f"""
    <div class="feature-card">
        <div class="feature-icon"
             style="background-color: {color};">
            {icon}
        </div>
        <div class="feature-title">{title}</div>
        <div class="feature-description">
            {description}
        </div>
    </div>
    """, unsafe_allow_html=True)


