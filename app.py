import streamlit as st
import pandas as pd
import yfinance as yf
import requests
from bs4 import BeautifulSoup
import io
from openpyxl.styles import PatternFill, Alignment, Font

# --- DATA EXTRACTION ENGINE ---
class FundamentalScraper:
    @staticmethod
    def get_screener_data(ticker):
        """
        Extracts Quarterly Sales and Net Profit from Screener.in
        Note: In a production environment, consider using a dedicated financial API.
        """
        url = f"https://www.screener.in/company/{ticker}/"
        headers = {'User-Agent': 'Mozilla/5.0'}
        
        try:
            response = requests.get(url, headers=headers, timeout=10)
            soup = BeautifulSoup(response.content, 'html.parser')
            
            # Find the Quarterly Results table
            table = soup.find('section', {'id': 'quarters'}).find('table')
            df = pd.read_html(str(table))[0]
            df = df.set_index(df.columns[0])
            
            # Extract Sales and Net Profit rows
            sales = df.loc['Sales']
            profit = df.loc['Net Profit']
            
            return {"sales": sales, "profit": profit}
        except Exception:
            return None

# --- RS LOGIC ENGINE (Your Original Logic) ---
# [The RSHeatmapScreener class remains the same as your provided code]
class RSHeatmapScreener:
    def __init__(self, rs_threshold, lookback_months, output_history):
        self.rs_threshold = rs_threshold / 100.0
        self.lookback_months = lookback_months
        self.output_history = output_history
        self.index_ticker = "^NSEI"

    def fetch_data(self, tickers):
        all_tickers = tickers + [self.index_ticker]
        data = yf.download(all_tickers, period="2y", interval="1mo", auto_adjust=True)['Close']
        return data.dropna(how='all')

    def generate_matrix(self, price_df, sector_map):
        index_prices = price_df[self.index_ticker]
        stock_prices = price_df.drop(columns=[self.index_ticker])
        target_months = sorted(stock_prices.index[-self.output_history:])
        month_headers = [d.strftime('%b-%y') for d in target_months]
        
        matrix_data = []
        for ticker in stock_prices.columns:
            clean_name = ticker.replace(".NS", "")
            sector = sector_map.get(clean_name, "N/A")
            row = {"Symbols": f"NSE:{clean_name},", "Sector": sector}
            has_any_dot = False
            full_rs_series = (stock_prices[ticker] / index_prices).dropna()

            for i, date in enumerate(target_months):
                header = month_headers[i]
                if date in full_rs_series.index:
                    idx = full_rs_series.index.get_loc(date)
                    if idx >= self.lookback_months:
                        window = full_rs_series.iloc[idx - self.lookback_months + 1 : idx + 1]
                        retainment = (full_rs_series.loc[date] / window.max())
                        if retainment >= 1.0:
                            row[header] = f"CYAN_{100}"
                            has_any_dot = True
                        elif retainment >= self.rs_threshold:
                            row[header] = f"GREEN_{int(retainment * 100)}"
                            has_any_dot = True
            if has_any_dot: matrix_data.append(row)
        return pd.DataFrame(matrix_data)

# --- UI SETUP ---
st.set_page_config(page_title="Alpha Analytics Pro", layout="wide")

tabs = st.tabs(["📈 RS Leaderboard", "📊 Sector Fundamentals"])

# Shared Sidebar
with st.sidebar:
    st.header("⚙️ Global Settings")
    uploaded_files = st.file_uploader("Upload Sector CSVs", type="csv", accept_multiple_files=True)
    
# --- TAB 1: RS LEADERBOARD ---
with tabs[0]:
    st.title("Relative Strength Heatmap")
    # [Insert logic from your original app.py here using the uploaded_files]
    # (Abbreviated for clarity, but you would keep your original run_button logic here)

# --- TAB 2: SECTOR FUNDAMENTALS ---
with tabs[1]:
    st.title("Sector-wise YoY Growth Analysis")
    if st.button("Calculate Sector Fundamentals"):
        if uploaded_files:
            all_data = []
            sector_map = {}
            
            # Combine CSVs
            for f in uploaded_files:
                temp_df = pd.read_csv(f)
                for _, row in temp_df.iterrows():
                    sector_map[str(row['Symbols']).strip()] = str(row['Sector']).strip()

            with st.spinner("Fetching quarterly data from Screener..."):
                sector_agg = {}

                for ticker, sector in sector_map.items():
                    data = FundamentalScraper.get_screener_data(ticker)
                    if data:
                        if sector not in sector_agg:
                            sector_agg[sector] = {"sales": [], "profit": []}
                        sector_agg[sector]["sales"].append(data['sales'])
                        sector_agg[sector]["profit"].append(data['profit'])

                # Process Aggregated Data
                final_rows = []
                for sector, values in sector_agg.items():
                    # Sum all company sales/profits for the sector
                    total_sales = pd.concat(values['sales'], axis=1).sum(axis=1)
                    total_profit = pd.concat(values['profit'], axis=1).sum(axis=1)
                    
                    row = {"Sector": sector}
                    # Calculate YoY for last 4 available quarters
                    # Assuming data exists for current and -4 quarters back
                    cols = total_sales.index[-4:] 
                    for col in cols:
                        # Find corresponding quarter last year (4 steps back in Screener index)
                        try:
                            idx = list(total_sales.index).index(col)
                            prev_year_col = total_sales.index[idx-4]
                            
                            s_growth = (total_sales[col] / total_sales[prev_year_col]) - 1
                            p_growth = (total_profit[col] / total_profit[prev_year_col]) - 1
                            
                            row[f"{col} (S/P)"] = f"S: {s_growth:.1%} | P: {p_growth:.1%}"
                        except:
                            row[f"{col} (S/P)"] = "N/A"
                    
                    final_rows.append(row)

                result_df = pd.DataFrame(final_rows)
                st.dataframe(result_df, use_container_width=True)
                
                # Excel Download Logic
                output = io.BytesIO()
                with pd.ExcelWriter(output, engine='openpyxl') as writer:
                    result_df.to_excel(writer, index=False)
                st.download_button("📥 Download Sector Report", output.getvalue(), "Sector_Fundamentals.xlsx")
        else:
            st.warning("Please upload a CSV file first.")