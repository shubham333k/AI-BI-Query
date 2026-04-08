"""
AI BI Query Agent - Utility Functions
Handles: SQL generation, query execution, chart generation, PDF export
"""

import os
import re
import base64
import io
from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime

import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from sqlalchemy import create_engine, text, inspect
from fpdf import FPDF

# LangChain imports
try:
    from langchain_groq import ChatGroq
except ImportError:
    raise ImportError("Please install: pip install langchain-groq")

try:
    from langchain_community.utilities import SQLDatabase
except ImportError:
    raise ImportError("Please install: pip install langchain-community")

try:
    from langchain_experimental.sql import SQLDatabaseChain
except ImportError:
    SQLDatabaseChain = None  # Will use fallback implementation

try:
    from langchain.prompts import PromptTemplate
except ImportError:
    from langchain_core.prompts import PromptTemplate

try:
    from langchain.chains import LLMChain
except ImportError:
    LLMChain = None  # Fallback if not available

# ============================================================================
# CONFIGURATION
# ============================================================================

GROQ_MODEL = "llama3-70b-8192"
TEMPERATURE = 0.1

# ============================================================================
# DATA LOADING & DATABASE SETUP
# ============================================================================

def load_data_to_sql(df: pd.DataFrame, table_name: str = "sales") -> Tuple[SQLDatabase, Any]:
    """Load DataFrame into in-memory SQLite database."""
    engine = create_engine("sqlite:///:memory:", echo=False)
    df.to_sql(table_name, engine, index=False, if_exists="replace")
    db = SQLDatabase(engine)
    return db, engine

def get_schema_info(engine, table_name: str = "sales") -> Dict[str, Any]:
    """Extract schema information from database."""
    inspector = inspect(engine)
    columns = inspector.get_columns(table_name)
    
    # Get sample data
    with engine.connect() as conn:
        sample = pd.read_sql(f"SELECT * FROM {table_name} LIMIT 5", conn)
        row_count = conn.execute(text(f"SELECT COUNT(*) FROM {table_name}")).scalar()
    
    return {
        "columns": [{"name": c["name"], "type": str(c["type"])} for c in columns],
        "sample_data": sample,
        "row_count": row_count,
        "table_name": table_name
    }

# ============================================================================
# AI SQL AGENT
# ============================================================================

def create_sql_agent(db: SQLDatabase, api_key: str) -> Any:
    """Create LangChain SQL agent with Groq LLM."""
    llm = ChatGroq(
        api_key=api_key,
        model_name=GROQ_MODEL,
        temperature=TEMPERATURE
    )
    
    # If SQLDatabaseChain is available, use it
    if SQLDatabaseChain:
        try:
            # Custom prompt for better SQL generation
            custom_prompt = """You are an expert SQL analyst. Given an input question, create a syntactically correct SQLite query.
            
            Rules:
            1. Only use columns that exist in the table
            2. Use appropriate aggregations (SUM, AVG, COUNT, etc.)
            3. Group by non-aggregated columns
            4. Order results logically
            5. Limit to top results when appropriate
            6. Use proper date functions for time-based queries
            7. Return ONLY the SQL query, no explanations
            
            Schema: {table_info}
            
            Question: {input}
            
            SQL Query:"""
            
            prompt = PromptTemplate(
                input_variables=["input", "table_info"],
                template=custom_prompt
            )
            
            # Create SQL chain
            db_chain = SQLDatabaseChain.from_llm(
                llm=llm,
                db=db,
                prompt=prompt,
                verbose=False,
                return_intermediate_steps=True
            )
            
            return db_chain
        except Exception:
            pass  # Fall through to None
    
    return None

def generate_sql_query(question: str, db: SQLDatabase, api_key: str) -> Dict[str, Any]:
    """Generate SQL query from natural language question."""
    try:
        agent = create_sql_agent(db, api_key)
        
        # If agent creation succeeded, use it
        if agent is not None:
            result = agent.invoke(question)
            return {
                "success": True,
                "query": result.get("intermediate_steps", ["", ""])[1] if "intermediate_steps" in result else result.get("query", ""),
                "result": result.get("result", ""),
                "intermediate_steps": result.get("intermediate_steps", [])
            }
    except Exception as e:
        pass  # Fall through to fallback
    
    # Fallback: Try direct LLM query generation
    try:
        llm = ChatGroq(api_key=api_key, model_name=GROQ_MODEL, temperature=TEMPERATURE)
        
        # Get schema
        schema_info = db.get_table_info()
        
        fallback_prompt = f"""Generate a SQLite SQL query for this question. Return ONLY the SQL query.

Table Schema:
{schema_info}

Question: {question}

SQL Query:"""
        
        response = llm.invoke(fallback_prompt)
        sql_query = response.content.strip()
        
        # Clean up the query
        sql_query = re.sub(r'```sql\s*', '', sql_query)
        sql_query = re.sub(r'```\s*', '', sql_query)
        sql_query = sql_query.strip()
        
        return {
            "success": True,
            "query": sql_query,
            "result": None,
            "intermediate_steps": [],
            "fallback": True
        }
    except Exception as e2:
        return {
            "success": False,
            "error": str(e2),
            "query": None
        }

def execute_sql_query(engine, query: str) -> Tuple[bool, Optional[pd.DataFrame], str]:
    """Execute SQL query and return results as DataFrame."""
    try:
        with engine.connect() as conn:
            # Clean query - remove markdown formatting
            clean_query = re.sub(r'```sql\s*', '', query)
            clean_query = re.sub(r'```\s*', '', clean_query)
            clean_query = clean_query.strip()
            
            df = pd.read_sql(text(clean_query), conn)
            return True, df, "Query executed successfully"
    except Exception as e:
        return False, None, str(e)

# ============================================================================
# CHART GENERATION
# ============================================================================

def detect_chart_type(df: pd.DataFrame, question: str) -> str:
    """Intelligently detect the best chart type based on data and question."""
    question_lower = question.lower()
    
    # Override based on question keywords
    if any(word in question_lower for word in ["pie", "distribution", "share", "percentage", "proportion"]):
        return "pie"
    if any(word in question_lower for word in ["line", "trend", "over time", "monthly", "yearly", "growth"]):
        return "line"
    if any(word in question_lower for word in ["scatter", "correlation", "relationship", "vs", "versus"]):
        return "scatter"
    if any(word in question_lower for word in ["heatmap", "heatmap", "matrix"]):
        return "heatmap"
    if any(word in question_lower for word in ["funnel", "stage", "flow"]):
        return "funnel"
    
    # Auto-detect based on data structure
    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    categorical_cols = df.select_dtypes(include=["object", "category"]).columns.tolist()
    
    if len(df) == 0:
        return "table"
    
    # Time series detection
    for col in categorical_cols:
        if any(time_word in col.lower() for time_word in ["date", "month", "year", "quarter", "time"]):
            return "line"
    
    # Single numeric, single categorical -> bar or pie
    if len(numeric_cols) == 1 and len(categorical_cols) >= 1:
        if len(df) <= 6:
            return "pie"
        return "bar"
    
    # Two numeric -> scatter
    if len(numeric_cols) == 2 and len(categorical_cols) == 0:
        return "scatter"
    
    # Multiple numeric -> bar (grouped)
    if len(numeric_cols) > 1:
        return "bar"
    
    return "bar"

def generate_chart(df: pd.DataFrame, chart_type: str, title: str = "", 
                   x_col: Optional[str] = None, y_col: Optional[str] = None,
                   color_col: Optional[str] = None) -> Optional[go.Figure]:
    """Generate Plotly chart based on type and data."""
    if df.empty:
        return None
    
    # Auto-select columns if not specified
    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    categorical_cols = df.select_dtypes(include=["object", "category"]).columns.tolist()
    
    if not x_col and categorical_cols:
        x_col = categorical_cols[0]
    if not y_col and numeric_cols:
        y_col = numeric_cols[0]
    if not color_col and len(categorical_cols) > 1:
        color_col = categorical_cols[1] if categorical_cols[1] != x_col else None
    
    # Color scheme
    colors = px.colors.qualitative.Bold
    
    try:
        if chart_type == "bar":
            if len(numeric_cols) > 1 and x_col:
                # Grouped bar chart
                fig = go.Figure()
                for i, col in enumerate(numeric_cols[:5]):  # Limit to 5 metrics
                    fig.add_trace(go.Bar(
                        x=df[x_col],
                        y=df[col],
                        name=col,
                        marker_color=colors[i % len(colors)]
                    ))
                fig.update_layout(barmode='group')
            else:
                fig = px.bar(df, x=x_col, y=y_col, color=color_col,
                           title=title, color_discrete_sequence=colors)
            
        elif chart_type == "line":
            fig = px.line(df, x=x_col, y=y_col, color=color_col,
                         title=title, color_discrete_sequence=colors,
                         markers=True)
            
        elif chart_type == "pie":
            if x_col and y_col:
                fig = px.pie(df, names=x_col, values=y_col, title=title,
                           color_discrete_sequence=colors)
            else:
                # Use first categorical and first numeric
                fig = px.pie(df, names=categorical_cols[0] if categorical_cols else df.columns[0],
                           values=numeric_cols[0] if numeric_cols else df.columns[1],
                           title=title, color_discrete_sequence=colors)
            
        elif chart_type == "scatter":
            x_scatter = x_col if x_col else numeric_cols[0] if len(numeric_cols) > 0 else df.columns[0]
            y_scatter = y_col if y_col else numeric_cols[1] if len(numeric_cols) > 1 else df.columns[1]
            fig = px.scatter(df, x=x_scatter, y=y_scatter, color=color_col,
                           title=title, color_discrete_sequence=colors,
                           size_max=15, opacity=0.7)
            
        elif chart_type == "heatmap":
            # Create correlation heatmap
            numeric_df = df.select_dtypes(include=[np.number])
            if not numeric_df.empty and len(numeric_df.columns) > 1:
                corr_matrix = numeric_df.corr()
                fig = px.imshow(corr_matrix, text_auto=True, aspect="auto",
                              title=title or "Correlation Heatmap",
                              color_continuous_scale="RdBu")
            else:
                return None
            
        elif chart_type == "area":
            fig = px.area(df, x=x_col, y=y_col, color=color_col,
                         title=title, color_discrete_sequence=colors)
            
        elif chart_type == "funnel":
            if x_col and y_col:
                fig = go.Figure(go.Funnel(
                    y=df[x_col],
                    x=df[y_col],
                    textposition="inside",
                    textinfo="value+percent initial",
                    marker=dict(color=colors)
                ))
                fig.update_layout(title=title)
            else:
                return None
        else:
            # Default to bar
            fig = px.bar(df, x=x_col, y=y_col, title=title, color_discrete_sequence=colors)
        
        # Common layout updates
        fig.update_layout(
            template="plotly_white",
            title_font_size=16,
            title_x=0.5,
            height=500,
            showlegend=True,
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
        )
        
        return fig
        
    except Exception as e:
        print(f"Chart generation error: {e}")
        return None

def chart_to_image(fig: go.Figure) -> bytes:
    """Convert Plotly figure to PNG image bytes."""
    try:
        img_bytes = fig.to_image(format="png", scale=2)
        return img_bytes
    except Exception as e:
        print(f"Chart to image error: {e}")
        return b""

# ============================================================================
# PDF REPORT GENERATION
# ============================================================================

class BIPDF(FPDF):
    """Custom PDF class for BI reports."""
    
    def header(self):
        self.set_font('Arial', 'B', 12)
        self.cell(0, 10, 'AI BI Query Agent - Report', 0, 1, 'C')
        self.ln(2)
    
    def footer(self):
        self.set_y(-15)
        self.set_font('Arial', 'I', 8)
        self.cell(0, 10, f'Page {self.page_no()}', 0, 0, 'C')
    
    def chapter_title(self, title):
        self.set_font('Arial', 'B', 14)
        self.set_fill_color(200, 220, 255)
        self.cell(0, 10, title, 0, 1, 'L', True)
        self.ln(4)
    
    def chapter_body(self, body):
        self.set_font('Arial', '', 11)
        self.multi_cell(0, 6, body)
        self.ln()

def generate_pdf_report(title: str, question: str, sql_query: str, 
                       df: pd.DataFrame, chart_img: Optional[bytes] = None,
                       insights: str = "") -> bytes:
    """Generate comprehensive PDF report."""
    pdf = BIPDF()
    pdf.add_page()
    
    # Title
    pdf.set_font('Arial', 'B', 16)
    pdf.cell(0, 10, title, 0, 1, 'C')
    pdf.ln(5)
    
    # Metadata
    pdf.set_font('Arial', '', 10)
    pdf.cell(0, 6, f'Generated: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}', 0, 1)
    pdf.ln(3)
    
    # Question Section
    pdf.chapter_title('Question')
    pdf.chapter_body(question)
    
    # SQL Query Section
    pdf.chapter_title('Generated SQL Query')
    pdf.set_font('Courier', '', 9)
    pdf.multi_cell(0, 5, sql_query)
    pdf.ln(3)
    
    # Results Summary
    pdf.chapter_title('Results Summary')
    pdf.set_font('Arial', '', 11)
    pdf.cell(0, 6, f'Total Records: {len(df)}', 0, 1)
    pdf.cell(0, 6, f'Columns: {", ".join(df.columns.tolist())}', 0, 1)
    pdf.ln(3)
    
    # Data Preview (first 20 rows)
    pdf.chapter_title('Data Preview (Top 20)')
    pdf.set_font('Courier', '', 8)
    
    # Create table header
    col_width = 190 / len(df.columns) if df.columns else 190
    for col in df.columns:
        pdf.cell(col_width, 6, str(col)[:15], 1, 0, 'C')
    pdf.ln()
    
    # Table rows
    for idx, row in df.head(20).iterrows():
        for val in row.values:
            text = str(val)[:15] if pd.notna(val) else ""
            pdf.cell(col_width, 6, text, 1, 0, 'L')
        pdf.ln()
    
    # Add chart if available
    if chart_img:
        pdf.add_page()
        pdf.chapter_title('Visualization')
        # Save temporarily and add
        temp_path = f"/tmp/chart_{datetime.now().strftime('%Y%m%d%H%M%S')}.png"
        with open(temp_path, 'wb') as f:
            f.write(chart_img)
        pdf.image(temp_path, x=10, y=30, w=190)
        os.remove(temp_path)
    
    # Insights
    if insights:
        pdf.add_page()
        pdf.chapter_title('AI Insights')
        pdf.chapter_body(insights)
    
    return pdf.output(dest='S').encode('latin-1')

# ============================================================================
# EDA FUNCTIONS
# ============================================================================

def perform_eda(df: pd.DataFrame) -> Dict[str, Any]:
    """Perform comprehensive EDA and return insights."""
    eda_results = {
        "shape": df.shape,
        "columns": [],
        "missing_data": {},
        "numeric_summary": {},
        "categorical_summary": {},
        "correlations": None
    }
    
    # Column analysis
    for col in df.columns:
        col_info = {
            "name": col,
            "dtype": str(df[col].dtype),
            "missing": df[col].isnull().sum(),
            "missing_pct": round(df[col].isnull().sum() / len(df) * 100, 2)
        }
        eda_results["columns"].append(col_info)
        eda_results["missing_data"][col] = col_info["missing"]
    
    # Numeric columns
    numeric_df = df.select_dtypes(include=[np.number])
    if not numeric_df.empty:
        eda_results["numeric_summary"] = numeric_df.describe().to_dict()
        
        # Correlation for numeric columns
        if len(numeric_df.columns) > 1:
            eda_results["correlations"] = numeric_df.corr()
    
    # Categorical columns
    cat_df = df.select_dtypes(include=["object", "category"])
    for col in cat_df.columns:
        eda_results["categorical_summary"][col] = {
            "unique_count": df[col].nunique(),
            "top_values": df[col].value_counts().head(5).to_dict()
        }
    
    return eda_results

def generate_eda_charts(df: pd.DataFrame) -> Dict[str, go.Figure]:
    """Generate standard EDA charts."""
    charts = {}
    
    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    categorical_cols = df.select_dtypes(include=["object", "category"]).columns.tolist()
    
    # Missing data chart
    missing_data = df.isnull().sum()
    if missing_data.sum() > 0:
        charts["missing_data"] = px.bar(
            x=missing_data.index,
            y=missing_data.values,
            title="Missing Data by Column",
            labels={"x": "Column", "y": "Missing Count"},
            color_discrete_sequence=["#ff6b6b"]
        )
    
    # Distribution of first numeric column
    if numeric_cols:
        charts[f"dist_{numeric_cols[0]}"] = px.histogram(
            df, x=numeric_cols[0], 
            title=f"Distribution of {numeric_cols[0]}",
            color_discrete_sequence=["#4ecdc4"]
        )
    
    # Top categories for first categorical column
    if categorical_cols:
        top_cat = df[categorical_cols[0]].value_counts().head(10)
        charts[f"top_{categorical_cols[0]}"] = px.bar(
            x=top_cat.index,
            y=top_cat.values,
            title=f"Top 10 {categorical_cols[0]}",
            labels={"x": categorical_cols[0], "y": "Count"},
            color_discrete_sequence=["#45b7d1"]
        )
    
    # Correlation heatmap
    if len(numeric_cols) > 1:
        corr = df[numeric_cols].corr()
        charts["correlation"] = px.imshow(
            corr, text_auto=True, aspect="auto",
            title="Correlation Matrix",
            color_continuous_scale="RdBu"
        )
    
    return charts

# ============================================================================
# INSIGHTS GENERATION
# ============================================================================

def generate_insights(df: pd.DataFrame, question: str, api_key: str) -> str:
    """Generate AI insights from query results."""
    try:
        llm = ChatGroq(api_key=api_key, model_name="llama3-8b-8192", temperature=0.3)
        
        # Create data summary
        summary = f"""
        Question: {question}
        
        Data Summary:
        - Total Records: {len(df)}
        - Columns: {', '.join(df.columns.tolist())}
        
        First 5 rows:
        {df.head().to_string()}
        
        Data Types:
        {df.dtypes.to_string()}
        
        Basic Stats:
        {df.describe().to_string() if not df.select_dtypes(include=[np.number]).empty else 'No numeric columns'}
        """
        
        prompt = f"""Based on the following query results, provide 3-4 key business insights in bullet points.
        Be concise and actionable. Focus on trends, outliers, and business recommendations.
        
        {summary}
        
        Insights:"""
        
        response = llm.invoke(prompt)
        return response.content.strip()
    except Exception as e:
        return f"Could not generate insights: {str(e)}"

# ============================================================================
# QUERY HISTORY
# ============================================================================

class QueryHistory:
    """Simple in-memory query history manager."""
    
    def __init__(self):
        self.queries = []
    
    def add(self, question: str, sql: str, success: bool, row_count: int):
        self.queries.append({
            "timestamp": datetime.now(),
            "question": question,
            "sql": sql,
            "success": success,
            "row_count": row_count
        })
    
    def get_all(self) -> List[Dict]:
        return sorted(self.queries, key=lambda x: x["timestamp"], reverse=True)
    
    def clear(self):
        self.queries = []

# ============================================================================
# DATASET AUTO-DOWNLOAD
# ============================================================================

def download_superstore_data() -> pd.DataFrame:
    """Download Sample Superstore dataset from public source."""
    # Primary URL (data.world)
    urls = [
        "https://raw.githubusercontent.com/plotly/datasets/master/Superstore.csv",
        "https://raw.githubusercontent.com/datasets/superstore/main/data/superstore.csv"
    ]
    
    for url in urls:
        try:
            df = pd.read_csv(url, encoding='utf-8')
            print(f"Successfully downloaded from: {url}")
            return df
        except Exception as e:
            print(f"Failed to download from {url}: {e}")
            continue
    
    # If all fail, create synthetic dataset
    print("Creating synthetic Superstore dataset...")
    return create_synthetic_superstore()

def create_synthetic_superstore() -> pd.DataFrame:
    """Create a synthetic Superstore dataset if download fails."""
    np.random.seed(42)
    n = 9994  # Same size as original
    
    regions = ['West', 'East', 'Central', 'South']
    categories = ['Furniture', 'Office Supplies', 'Technology']
    sub_categories = {
        'Furniture': ['Chairs', 'Tables', 'Bookcases', 'Furnishings'],
        'Office Supplies': ['Paper', 'Binders', 'Art', 'Storage', 'Accessories', 'Envelopes', 'Labels', 'Supplies'],
        'Technology': ['Phones', 'Copiers', 'Machines', 'Accessories']
    }
    segments = ['Consumer', 'Corporate', 'Home Office']
    ship_modes = ['Standard Class', 'Second Class', 'First Class', 'Same Day']
    
    data = {
        'Row ID': range(1, n + 1),
        'Order ID': [f'CA-{np.random.randint(2011, 2015)}-{str(i).zfill(6)}' for i in range(1, n + 1)],
        'Order Date': pd.date_range('2014-01-01', periods=n, freq='h').tolist(),
        'Ship Date': pd.date_range('2014-01-03', periods=n, freq='h').tolist(),
        'Ship Mode': np.random.choice(ship_modes, n),
        'Customer ID': [f'CUST-{np.random.randint(1, 800)}' for _ in range(n)],
        'Customer Name': [f'Customer {i}' for i in range(1, n + 1)],
        'Segment': np.random.choice(segments, n),
        'Country': ['United States'] * n,
        'City': [f'City {np.random.randint(1, 1000)}' for _ in range(n)],
        'State': [f'State {np.random.randint(1, 50)}' for _ in range(n)],
        'Postal Code': np.random.randint(10000, 99999, n),
        'Region': np.random.choice(regions, n),
        'Product ID': [f'PROD-{np.random.randint(1, 10000)}' for _ in range(n)],
        'Category': np.random.choice(categories, n),
        'Sub-Category': [np.random.choice(sub_categories[cat]) for cat in np.random.choice(categories, n)],
        'Product Name': [f'Product {i}' for i in range(1, n + 1)],
        'Sales': np.random.uniform(10, 5000, n).round(2),
        'Quantity': np.random.randint(1, 10, n),
        'Discount': np.random.choice([0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8], n, p=[0.6, 0.1, 0.1, 0.05, 0.05, 0.04, 0.03, 0.02, 0.01]),
        'Profit': np.random.uniform(-500, 1000, n).round(2)
    }
    
    # Adjust profit based on sales
    for i in range(n):
        data['Profit'][i] = data['Sales'][i] * np.random.uniform(-0.2, 0.3)
    
    df = pd.DataFrame(data)
    return df

def save_data(df: pd.DataFrame, path: str):
    """Save DataFrame to CSV."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    df.to_csv(path, index=False)
