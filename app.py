"""
AI BI Query Agent - Main Streamlit Application
Natural Language to SQL + Auto-Visualization Dashboard
"""

import os
import sys
from datetime import datetime
from io import BytesIO

import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px
from dotenv import load_dotenv

# Import utility functions
from utils import (
    load_data_to_sql, get_schema_info, generate_sql_query, execute_sql_query,
    detect_chart_type, generate_chart, chart_to_image, generate_pdf_report,
    perform_eda, generate_eda_charts, generate_insights, QueryHistory,
    download_superstore_data, save_data
)

# ============================================================================
# PAGE CONFIGURATION
# ============================================================================

st.set_page_config(
    page_title="AI BI Query Agent",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ============================================================================
# CUSTOM CSS
# ============================================================================

st.markdown("""
<style>
    /* Main container */
    .main {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        min-height: 100vh;
    }
    
    /* Headers */
    h1 {
        color: #ffffff !important;
        font-weight: 700 !important;
        text-shadow: 2px 2px 4px rgba(0,0,0,0.3);
    }
    
    h2, h3 {
        color: #2d3748 !important;
        font-weight: 600 !important;
    }
    
    /* Cards */
    .metric-card {
        background: white;
        border-radius: 16px;
        padding: 20px;
        box-shadow: 0 4px 20px rgba(0,0,0,0.1);
        border: 1px solid #e2e8f0;
    }
    
    /* Sidebar */
    .css-1d391kg {
        background: linear-gradient(180deg, #1a202c 0%, #2d3748 100%);
    }
    
    /* Tabs */
    .stTabs [data-baseweb="tab-list"] {
        gap: 8px;
        background: white;
        padding: 10px;
        border-radius: 12px;
        box-shadow: 0 2px 10px rgba(0,0,0,0.05);
    }
    
    .stTabs [data-baseweb="tab"] {
        background: #f7fafc;
        border-radius: 8px;
        padding: 12px 24px;
        font-weight: 500;
        color: #4a5568;
    }
    
    .stTabs [data-baseweb="tab"][aria-selected="true"] {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        color: white;
    }
    
    /* Chat messages */
    .user-message {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        color: white;
        padding: 15px;
        border-radius: 15px 15px 15px 5px;
        margin: 10px 0;
        max-width: 80%;
    }
    
    .assistant-message {
        background: #f7fafc;
        color: #2d3748;
        padding: 15px;
        border-radius: 15px 15px 5px 15px;
        margin: 10px 0;
        max-width: 80%;
        border: 1px solid #e2e8f0;
    }
    
    /* Buttons */
    .stButton>button {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        color: white;
        border: none;
        border-radius: 8px;
        padding: 12px 24px;
        font-weight: 600;
        transition: all 0.3s ease;
    }
    
    .stButton>button:hover {
        transform: translateY(-2px);
        box-shadow: 0 4px 15px rgba(102, 126, 234, 0.4);
    }
    
    /* Dataframe */
    .stDataFrame {
        border-radius: 12px;
        overflow: hidden;
        box-shadow: 0 4px 15px rgba(0,0,0,0.1);
    }
    
    /* Success/Info messages */
    .success-box {
        background: #c6f6d5;
        border-left: 4px solid #48bb78;
        padding: 12px;
        border-radius: 8px;
        margin: 10px 0;
    }
    
    .info-box {
        background: #bee3f8;
        border-left: 4px solid #4299e1;
        padding: 12px;
        border-radius: 8px;
        margin: 10px 0;
    }
    
    /* Code blocks */
    .stCodeBlock {
        border-radius: 10px;
        margin: 10px 0;
    }
    
    /* Spinner */
    .stSpinner > div {
        border-color: #667eea !important;
    }
</style>
""", unsafe_allow_html=True)

# ============================================================================
# SESSION STATE INITIALIZATION
# ============================================================================

def init_session_state():
    """Initialize all session state variables."""
    defaults = {
        "df": None,
        "engine": None,
        "db": None,
        "schema_info": None,
        "query_history": QueryHistory(),
        "chat_history": [],
        "saved_insights": [],
        "api_key": "",
        "data_loaded": False,
        "uploaded_file": None,
        "current_chart": None,
        "current_results": None
    }
    
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value

# ============================================================================
# SIDEBAR
# ============================================================================

def render_sidebar():
    """Render the application sidebar."""
    with st.sidebar:
        # Logo and Title
        st.markdown("""
        <div style="text-align: center; padding: 20px 0;">
            <h1 style="color: white; font-size: 2.5em;">🤖</h1>
            <h2 style="color: white; margin: 0;">AI BI Query</h2>
            <p style="color: #a0aec0; font-size: 0.9em;">Natural Language to Insights</p>
        </div>
        """, unsafe_allow_html=True)
        
        st.markdown("---")
        
        # API Key Input
        st.markdown("### 🔐 API Configuration")
        api_key = st.text_input(
            "Groq API Key",
            type="password",
            value=st.session_state.get("api_key", ""),
            help="Get your free API key at console.groq.com"
        )
        st.session_state.api_key = api_key
        
        if not api_key:
            st.warning("⚠️ Please enter your Groq API key to use the AI features")
        else:
            st.success("✅ API Key configured")
        
        st.markdown("---")
        
        # Data Source
        st.markdown("### 📊 Data Source")
        
        data_source = st.radio(
            "Choose data source:",
            ["Sample Superstore", "Upload CSV"],
            index=0 if st.session_state.df is None or not st.session_state.uploaded_file else 1
        )
        
        if data_source == "Upload CSV":
            uploaded_file = st.file_uploader(
                "Upload your CSV file",
                type=["csv"],
                help="Upload any CSV file for analysis"
            )
            
            if uploaded_file is not None:
                try:
                    with st.spinner("📥 Loading your data..."):
                        df = pd.read_csv(uploaded_file)
                        st.session_state.df = df
                        st.session_state.uploaded_file = uploaded_file.name
                        st.session_state.data_loaded = False  # Force reload
                        st.success(f"✅ Loaded {len(df):,} rows")
                except Exception as e:
                    st.error(f"❌ Error loading file: {e}")
        else:
            if st.button("🔄 Reload Superstore Data"):
                st.session_state.data_loaded = False
                st.session_state.df = None
                st.rerun()
        
        st.markdown("---")
        
        # Stats
        if st.session_state.df is not None:
            st.markdown("### 📈 Dataset Stats")
            df = st.session_state.df
            
            col1, col2 = st.columns(2)
            with col1:
                st.metric("Rows", f"{len(df):,}")
            with col2:
                st.metric("Columns", len(df.columns))
            
            st.markdown("**Columns:**")
            for col in df.columns[:10]:
                st.markdown(f"<small>• {col}</small>", unsafe_allow_html=True)
            if len(df.columns) > 10:
                st.markdown(f"<small>... and {len(df.columns) - 10} more</small>", unsafe_allow_html=True)
        
        st.markdown("---")
        
        # Quick Links
        st.markdown("### 🔗 Quick Links")
        st.markdown("""
        <small>
        • <a href="https://console.groq.com/keys" target="_blank" style="color: #a0aec0;">Get Groq API Key</a><br>
        • <a href="https://streamlit.io/cloud" target="_blank" style="color: #a0aec0;">Deploy to Streamlit Cloud</a><br>
        • <a href="https://github.com" target="_blank" style="color: #a0aec0;">Documentation</a>
        </small>
        """, unsafe_allow_html=True)

# ============================================================================
# LOAD DATA
# ============================================================================

def load_data():
    """Load data into session state."""
    if st.session_state.df is None:
        with st.spinner("📥 Downloading Sample Superstore dataset..."):
            df = download_superstore_data()
            st.session_state.df = df
            # Save to data folder
            save_data(df, "data/superstore.csv")
    
    if not st.session_state.data_loaded and st.session_state.df is not None:
        with st.spinner("🔄 Initializing database..."):
            df = st.session_state.df
            db, engine = load_data_to_sql(df, "sales")
            schema_info = get_schema_info(engine, "sales")
            
            st.session_state.db = db
            st.session_state.engine = engine
            st.session_state.schema_info = schema_info
            st.session_state.data_loaded = True

# ============================================================================
# TAB 1: OVERVIEW & EDA
# ============================================================================

def render_overview_tab():
    """Render the Overview & EDA tab."""
    st.markdown("## 📊 Overview & Exploratory Data Analysis")
    
    if st.session_state.df is None:
        st.info("Please load data from the sidebar to begin analysis.")
        return
    
    df = st.session_state.df
    
    # Key Metrics Cards
    st.markdown("### 🎯 Key Metrics")
    
    # Calculate metrics
    metrics = {}
    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    
    if "Sales" in df.columns:
        metrics["Total Sales"] = f"${df['Sales'].sum():,.2f}"
        metrics["Avg Order"] = f"${df['Sales'].mean():,.2f}"
    if "Profit" in df.columns:
        metrics["Total Profit"] = f"${df['Profit'].sum():,.2f}"
        metrics["Profit Margin"] = f"{(df['Profit'].sum() / df['Sales'].sum() * 100):.1f}%" if "Sales" in df.columns else "N/A"
    if "Quantity" in df.columns:
        metrics["Total Quantity"] = f"{df['Quantity'].sum():,}"
    
    # Default metrics if specific columns not found
    if not metrics and numeric_cols:
        metrics[f"Total {numeric_cols[0]}"] = f"{df[numeric_cols[0]].sum():,.2f}"
        if len(numeric_cols) > 1:
            metrics[f"Avg {numeric_cols[1]}"] = f"{df[numeric_cols[1]].mean():,.2f}"
    
    # Display metrics
    cols = st.columns(min(len(metrics), 4))
    for i, (name, value) in enumerate(metrics.items()):
        with cols[i % 4]:
            st.markdown(f"""
            <div class="metric-card">
                <h4 style="margin: 0; color: #667eea;">{name}</h4>
                <h2 style="margin: 5px 0; color: #2d3748;">{value}</h2>
            </div>
            """, unsafe_allow_html=True)
    
    st.markdown("---")
    
    # EDA Charts
    st.markdown("### 📈 Automated Visualizations")
    
    with st.spinner("🎨 Generating EDA charts..."):
        eda_charts = generate_eda_charts(df)
    
    if eda_charts:
        chart_cols = list(eda_charts.keys())
        
        for i in range(0, len(chart_cols), 2):
            cols = st.columns(2)
            
            with cols[0]:
                if i < len(chart_cols):
                    fig = eda_charts[chart_cols[i]]
                    fig.update_layout(height=350)
                    st.plotly_chart(fig, use_container_width=True, key=f"eda_{chart_cols[i]}")
            
            with cols[1]:
                if i + 1 < len(chart_cols):
                    fig = eda_charts[chart_cols[i + 1]]
                    fig.update_layout(height=350)
                    st.plotly_chart(fig, use_container_width=True, key=f"eda_{chart_cols[i+1]}")
    
    st.markdown("---")
    
    # Data Preview
    st.markdown("### 🔍 Data Preview")
    
    col1, col2 = st.columns([3, 1])
    with col1:
        preview_rows = st.slider("Rows to display", 5, 100, 10)
    with col2:
        if st.button("📋 Full Data Info"):
            with st.expander("Detailed Dataset Information", expanded=True):
                buffer = BytesIO()
                df.info(buf=buffer)
                info_str = buffer.getvalue().decode()
                st.text(info_str)
    
    st.dataframe(df.head(preview_rows), use_container_width=True, height=400)
    
    # Download option
    csv = df.to_csv(index=False)
    st.download_button(
        label="📥 Download Full Dataset (CSV)",
        data=csv,
        file_name="data_export.csv",
        mime="text/csv"
    )

# ============================================================================
# TAB 2: ASK ANYTHING (AI CHAT)
# ============================================================================

def render_ask_anything_tab():
    """Render the AI Chat interface tab."""
    st.markdown("## 💬 Ask Anything")
    st.markdown("<p style='color: #666;'>Ask questions in plain English and get instant SQL queries + visualizations</p>", unsafe_allow_html=True)
    
    if not st.session_state.api_key:
        st.error("⚠️ Please enter your Groq API key in the sidebar to use this feature")
        return
    
    if st.session_state.df is None:
        st.info("Please load data from the sidebar first.")
        return
    
    # Example questions
    st.markdown("### 💡 Example Questions")
    examples = [
        "Show me sales by region",
        "What are the top 10 products by profit?",
        "Compare sales this year vs last year",
        "Which category has the highest growth?",
        "Show me monthly sales trend",
        "What is the average discount by sub-category?"
    ]
    
    cols = st.columns(3)
    for i, example in enumerate(examples):
        with cols[i % 3]:
            if st.button(f"🔍 {example[:30]}...", key=f"example_{i}"):
                st.session_state.current_question = example
                st.rerun()
    
    st.markdown("---")
    
    # Chat Interface
    st.markdown("### 🎯 Your Question")
    
    # Initialize current question if not set
    if "current_question" not in st.session_state:
        st.session_state.current_question = ""
    
    question = st.text_input(
        "Type your question here:",
        value=st.session_state.current_question,
        placeholder="e.g., Show me sales by region as a bar chart",
        key="question_input"
    )
    
    col1, col2, col3 = st.columns([1, 1, 3])
    
    with col1:
        ask_button = st.button("🚀 Ask AI", use_container_width=True, type="primary")
    
    with col2:
        clear_button = st.button("🔄 Clear", use_container_width=True)
        if clear_button:
            st.session_state.current_question = ""
            st.session_state.current_results = None
            st.session_state.current_chart = None
            st.rerun()
    
    # Process question
    if ask_button and question:
        process_question(question)
    
    # Display results
    if st.session_state.current_results is not None:
        display_results(st.session_state.current_results)

def process_question(question: str):
    """Process a natural language question."""
    with st.spinner("🤖 AI is analyzing your question..."):
        # Generate SQL
        sql_result = generate_sql_query(
            question, 
            st.session_state.db, 
            st.session_state.api_key
        )
        
        if not sql_result["success"]:
            st.error(f"❌ Error generating query: {sql_result.get('error', 'Unknown error')}")
            return
        
        sql_query = sql_result.get("query", "")
        
        # Execute SQL
        with st.spinner("⚡ Executing query..."):
            success, df_result, message = execute_sql_query(
                st.session_state.engine, 
                sql_query
            )
        
        if not success:
            st.error(f"❌ Query execution failed: {message}")
            st.code(sql_query, language="sql")
            return
        
        # Detect chart type and generate
        with st.spinner("📊 Generating visualization..."):
            chart_type = detect_chart_type(df_result, question)
            chart = generate_chart(df_result, chart_type, title=f"Results: {question}")
        
        # Generate insights
        with st.spinner("💡 Generating insights..."):
            insights = generate_insights(df_result, question, st.session_state.api_key)
        
        # Store results
        results = {
            "question": question,
            "sql": sql_query,
            "data": df_result,
            "chart": chart,
            "chart_type": chart_type,
            "insights": insights,
            "timestamp": datetime.now()
        }
        
        st.session_state.current_results = results
        st.session_state.query_history.add(question, sql_query, True, len(df_result))
        st.session_state.current_chart = chart
        
        # Clear the input
        st.session_state.current_question = ""

def display_results(results: dict):
    """Display query results with visualization and downloads."""
    st.markdown("---")
    
    # SQL Query Display
    with st.expander("🔍 View Generated SQL", expanded=False):
        st.code(results["sql"], language="sql")
        
        # Copy SQL button
        st.download_button(
            "📋 Copy SQL",
            data=results["sql"],
            file_name="query.sql",
            mime="text/plain"
        )
    
    # Results metrics
    st.markdown(f"### 📊 Results ({len(results['data']):,} rows)")
    
    # Layout: Chart and Data side by side if wide enough
    col_chart, col_data = st.columns([2, 1])
    
    with col_chart:
        if results["chart"]:
            st.plotly_chart(results["chart"], use_container_width=True, key="main_chart")
        else:
            st.info("Could not generate chart for this data.")
    
    with col_data:
        st.dataframe(results["data"], use_container_width=True, height=400)
    
    # AI Insights
    st.markdown("### 💡 AI Insights")
    st.markdown(f"<div class='info-box'>{results['insights']}</div>", unsafe_allow_html=True)
    
    # Download Options
    st.markdown("### 📥 Download Options")
    
    col1, col2, col3 = st.columns(3)
    
    # CSV Download
    with col1:
        csv = results["data"].to_csv(index=False)
        st.download_button(
            label="📄 Download CSV",
            data=csv,
            file_name=f"query_results_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            mime="text/csv",
            use_container_width=True
        )
    
    # Chart PNG Download
    with col2:
        if results["chart"]:
            try:
                img_bytes = chart_to_image(results["chart"])
                st.download_button(
                    label="🖼️ Download Chart (PNG)",
                    data=img_bytes,
                    file_name=f"chart_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png",
                    mime="image/png",
                    use_container_width=True
                )
            except Exception as e:
                st.error(f"Chart export failed: {e}")
    
    # PDF Report Download
    with col3:
        try:
            chart_img = chart_to_image(results["chart"]) if results["chart"] else None
            pdf_bytes = generate_pdf_report(
                title="AI BI Query Report",
                question=results["question"],
                sql_query=results["sql"],
                df=results["data"],
                chart_img=chart_img,
                insights=results["insights"]
            )
            st.download_button(
                label="📑 Download PDF Report",
                data=pdf_bytes,
                file_name=f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf",
                mime="application/pdf",
                use_container_width=True
            )
        except Exception as e:
            st.error(f"PDF export failed: {e}")
    
    # Save to Insights
    if st.button("💾 Save to Insights", key="save_insight"):
        st.session_state.saved_insights.append(results)
        st.success("✅ Saved to Query History & Insights!")

# ============================================================================
# TAB 3: QUERY HISTORY & SAVED INSIGHTS
# ============================================================================

def render_history_tab():
    """Render Query History & Saved Insights tab."""
    st.markdown("## 📜 Query History & Saved Insights")
    
    # Query History
    st.markdown("### 🕐 Recent Queries")
    
    history = st.session_state.query_history.get_all()
    
    if not history:
        st.info("No queries yet. Go to 'Ask Anything' to start exploring!")
    else:
        for i, item in enumerate(history[:10]):
            with st.expander(f"{item['timestamp'].strftime('%H:%M:%S')} - {item['question'][:50]}..."):
                st.markdown(f"**Question:** {item['question']}")
                st.markdown(f"**SQL:**")
                st.code(item['sql'], language="sql")
                st.markdown(f"**Status:** {'✅ Success' if item['success'] else '❌ Failed'}")
                st.markdown(f"**Rows returned:** {item['row_count']:,}")
                
                if st.button("🔄 Rerun Query", key=f"rerun_{i}"):
                    st.session_state.current_question = item['question']
                    st.rerun()
    
    if history and st.button("🗑️ Clear History"):
        st.session_state.query_history.clear()
        st.rerun()
    
    st.markdown("---")
    
    # Saved Insights
    st.markdown("### ⭐ Saved Insights")
    
    if not st.session_state.saved_insights:
        st.info("No saved insights yet. Save interesting queries from the 'Ask Anything' tab!")
    else:
        for i, insight in enumerate(st.session_state.saved_insights):
            with st.container():
                st.markdown(f"#### {insight['question']}")
                st.markdown(f"<small>Saved: {insight['timestamp'].strftime('%Y-%m-%d %H:%M')}</small>", 
                           unsafe_allow_html=True)
                
                col1, col2 = st.columns([2, 1])
                
                with col1:
                    if insight['chart']:
                        st.plotly_chart(insight['chart'], use_container_width=True, 
                                       key=f"saved_chart_{i}")
                
                with col2:
                    st.dataframe(insight['data'], use_container_width=True, height=300)
                    
                    # Re-download options
                    csv = insight["data"].to_csv(index=False)
                    st.download_button(
                        "📄 Download CSV",
                        data=csv,
                        file_name=f"saved_insight_{i}.csv",
                        mime="text/csv",
                        key=f"dl_csv_{i}"
                    )
                
                st.markdown("---")

# ============================================================================
# TAB 4: MODEL/DATA INSIGHTS
# ============================================================================

def render_insights_tab():
    """Render Model/Data Insights tab."""
    st.markdown("## 🔬 Model & Data Insights")
    
    if st.session_state.df is None:
        st.info("Please load data from the sidebar first.")
        return
    
    # Schema Information
    st.markdown("### 📋 Database Schema")
    
    if st.session_state.schema_info:
        schema = st.session_state.schema_info
        
        col1, col2 = st.columns(2)
        with col1:
            st.markdown(f"**Table:** `{schema['table_name']}`")
            st.markdown(f"**Total Rows:** {schema['row_count']:,}")
        
        st.markdown("**Columns:**")
        
        schema_df = pd.DataFrame(schema['columns'])
        st.dataframe(schema_df, use_container_width=True)
        
        st.markdown("**Sample Data:**")
        st.dataframe(schema['sample_data'], use_container_width=True)
    
    st.markdown("---")
    
    # EDA Deep Dive
    st.markdown("### 📊 Detailed EDA")
    
    with st.spinner("🔍 Performing deep analysis..."):
        eda_results = perform_eda(st.session_state.df)
    
    # Numeric Summary
    if eda_results['numeric_summary']:
        st.markdown("#### Numeric Columns Summary")
        numeric_df = pd.DataFrame(eda_results['numeric_summary'])
        st.dataframe(numeric_df, use_container_width=True)
    
    # Categorical Summary
    if eda_results['categorical_summary']:
        st.markdown("#### Categorical Columns Summary")
        
        for col, info in eda_results['categorical_summary'].items():
            with st.expander(f"📁 {col} ({info['unique_count']} unique values)"):
                top_df = pd.DataFrame(
                    list(info['top_values'].items()),
                    columns=['Value', 'Count']
                )
                st.dataframe(top_df, use_container_width=True)
    
    # Missing Data
    st.markdown("#### Missing Data Analysis")
    missing_data = eda_results['missing_data']
    missing_df = pd.DataFrame([
        {'Column': col, 'Missing': count, 'Percentage': f"{count/eda_results['shape'][0]*100:.2f}%"}
        for col, count in missing_data.items() if count > 0
    ])
    
    if not missing_df.empty:
        st.dataframe(missing_df, use_container_width=True)
        
        # Missing data chart
        fig = go.Figure(data=[
            go.Bar(
                x=missing_df['Column'],
                y=missing_df['Missing'].astype(int),
                marker_color='#ff6b6b'
            )
        ])
        fig.update_layout(
            title="Missing Values by Column",
            xaxis_title="Column",
            yaxis_title="Missing Count",
            template="plotly_white"
        )
        st.plotly_chart(fig, use_container_width=True, key="missing_chart")
    else:
        st.success("✅ No missing data found!")
    
    # Correlation Matrix
    if eda_results['correlations'] is not None:
        st.markdown("#### Correlation Matrix")
        corr = eda_results['correlations']
        
        fig = px.imshow(
            corr,
            text_auto=True,
            aspect="auto",
            color_continuous_scale="RdBu",
            title="Feature Correlations"
        )
        st.plotly_chart(fig, use_container_width=True, key="correlation_insight")

# ============================================================================
# MAIN APPLICATION
# ============================================================================

def main():
    """Main application entry point."""
    # Load environment variables
    load_dotenv()
    
    # Initialize session state
    init_session_state()
    
    # Load API key from env if available
    if not st.session_state.api_key and os.getenv("GROQ_API_KEY"):
        st.session_state.api_key = os.getenv("GROQ_API_KEY")
    
    # Render sidebar
    render_sidebar()
    
    # Load data
    load_data()
    
    # Main Header
    st.markdown("""
    <div style="text-align: center; padding: 20px 0;">
        <h1>🤖 AI BI Query Agent</h1>
        <p style="font-size: 1.2em; color: #e2e8f0;">
            Transform Natural Language into Powerful Business Intelligence
        </p>
    </div>
    """, unsafe_allow_html=True)
    
    # Main Tabs
    tabs = st.tabs([
        "📊 Overview & EDA",
        "💬 Ask Anything",
        "📜 Query History",
        "🔬 Model Insights"
    ])
    
    with tabs[0]:
        render_overview_tab()
    
    with tabs[1]:
        render_ask_anything_tab()
    
    with tabs[2]:
        render_history_tab()
    
    with tabs[3]:
        render_insights_tab()
    
    # Footer
    st.markdown("---")
    st.markdown("""
    <div style="text-align: center; padding: 20px; color: #a0aec0;">
        <small>
        🤖 AI BI Query Agent | Built with Streamlit + LangChain + Groq | 2024
        </small>
    </div>
    """, unsafe_allow_html=True)

# ============================================================================
# ENTRY POINT
# ============================================================================

if __name__ == "__main__":
    main()
