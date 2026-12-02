import streamlit as st
from ui import setup_page, metric_card, feature_card

setup_page("Home", show_header=False)

st.caption("MARKET INTELLIGENCE PLATFORM  /  OVERVIEW")

# ==========================================
# Hero Banner
# ==========================================

st.html("""
<style>
.hero-layout {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 28px;
    align-items: center;
}

.hero-tags {
    display: flex;
    gap: 10px;
    margin-top: 22px;
}

.hero-tag {
    background: #D8E3F2;
    color: #14243C;
    padding: 8px 14px;
    border-radius: 8px;
    font-size: 14px;
    font-weight: 600;
}

.market-chart {
    background: #FFFFFF;
    border-radius: 16px;
    padding: 24px;
}

.market-chart-title {
    color: #14243C;
    font-size: 20px;
    font-weight: 700;
    margin-bottom: 6px;
}

.market-chart-subtitle {
    color: #64748B;
    font-size: 14px;
    margin-bottom: 18px;
}

.market-gap {
    display: flex;
    justify-content: space-between;
    align-items: center;
    border-top: 1px solid #E2E8F0;
    padding-top: 18px;
    margin-top: 12px;
    color: #64748B;
    font-size: 14px;
}

.market-gap-value {
    color: #14243C;
    font-size: 26px;
    font-weight: 700;
}

@media (max-width: 800px) {
    .hero-layout {
        grid-template-columns: 1fr;
    }
}
</style>

<div class="hero">
    <div class="hero-layout">

        <div>
            <div class="hero-label">
                SPORTS × DATA × AI
            </div>

            <div class="hero-title">
                Can the crowd beat<br>
                the bookmakers?
            </div>

            <div class="hero-description">
                Discover how prediction markets,
                traditional sportsbooks, and machine
                learning compare in forecasting
                sports outcomes.
            </div>

            <div class="hero-tags">
                <span class="hero-tag">NBA</span>
                <span class="hero-tag">NHL</span>
                <span class="hero-tag">NFL</span>
            </div>
        </div>

        <div class="market-chart">

            <div class="market-chart-title">
                Market Probability Comparison
            </div>

            <div class="market-chart-subtitle">
                Example Matchup · Team A vs. Team B
            </div>

            <svg viewBox="0 0 400 230" width="100%"
                 xmlns="http://www.w3.org/2000/svg">

                <g stroke="#DCE4EF"
                   stroke-dasharray="4 4">
                    <line x1="50" y1="20" x2="390" y2="20"/>
                    <line x1="50" y1="60" x2="390" y2="60"/>
                    <line x1="50" y1="100" x2="390" y2="100"/>
                    <line x1="50" y1="140" x2="390" y2="140"/>
                    <line x1="50" y1="180" x2="390" y2="180"/>
                </g>

                <g fill="#64748B"
                   font-size="12"
                   text-anchor="end">
                    <text x="40" y="24">100%</text>
                    <text x="40" y="64">75%</text>
                    <text x="40" y="104">50%</text>
                    <text x="40" y="144">25%</text>
                    <text x="40" y="184">0%</text>
                </g>

                <rect x="95" y="84"
                      width="90" height="96"
                      rx="6" fill="#2563EB"/>

                <rect x="250" y="76"
                      width="90" height="104"
                      rx="6" fill="#F59E0B"/>

                <g fill="#14243C"
                   font-size="18"
                   font-weight="700"
                   text-anchor="middle">
                    <text x="140" y="72">60.00%</text>
                    <text x="295" y="64">65.00%</text>
                </g>

                <g fill="#475569"
                   font-size="14"
                   text-anchor="middle">
                    <text x="140" y="204">Sportsbooks</text>
                    <text x="295" y="204">Polymarket</text>
                </g>

            </svg>

            <div class="market-gap">
                <span>Market probability gap</span>
                <span class="market-gap-value">
                    5.00 pp
                </span>
            </div>

        </div>
    </div>
</div>
""")


# ==========================================
# Project Overview
# ==========================================

st.markdown(
    '<div class="section-label">PROJECT AT A GLANCE</div>',
    unsafe_allow_html=True
)

col1, col2, col3 = st.columns(3)

with col1:
    metric_card(
        "Sports Leagues",
        "03",
        "NBA · NHL · NFL"
    )

with col2:
    metric_card(
        "Market Sources",
        "02",
        "Polymarket · Sportsbooks"
    )

with col3:
    metric_card(
        "Analytics Tools",
        "04",
        "AI-powered market exploration"
    )


# ==========================================
# Platform Features
# ==========================================

st.markdown(
    '<div class="section-label">WORKSPACE</div>',
    unsafe_allow_html=True
)

st.header("Explore your market intelligence")

st.caption(
    "Four tools to explore data, understand markets, "
    "and evaluate forecasting performance."
)

col1, col2 = st.columns(2)

with col1:
    feature_card(
        "💬",
        "Chat with the Data",
        "Ask questions in natural language and get "
        "data-driven answers directly from BigQuery.",
        "#DBEAFE"
    )

with col2:
    feature_card(
        "📖",
        "Ask the Rules",
        "Understand Polymarket's market resolution "
        "rules and how contracts are settled.",
        "#EDE9FE"
    )

col3, col4 = st.columns(2)

with col3:
    feature_card(
        "📰",
        "Daily Briefing",
        "Discover key market movements, upcoming "
        "games, and AI-generated insights.",
        "#FEF3C7"
    )

with col4:
    feature_card(
        "📊",
        "Performance Dashboard",
        "Compare forecasting accuracy across "
        "prediction markets, sportsbooks, and ML models.",
        "#D1FAE5"
    )


# ==========================================
# Footer
# ==========================================

st.divider()

st.caption("POWERED BY")

st.markdown(
    "**BigQuery** · **Vertex AI** · **dbt** · **Streamlit**"
)

st.caption(
    "BA882 | Team 8 | Boston University"
)
