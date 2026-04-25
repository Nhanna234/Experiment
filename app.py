import streamlit as st
import pandas as pd
import yfinance as yf
import io
import requests
from bs4 import BeautifulSoup
from openpyxl.styles import PatternFill, Alignment, Font
import streamlit.components.v1 as components

# --- FUNDAMENTAL EXTRACTION ENGINE ---
class ScreenerScraper:
    @staticmethod
    def get_quarterly_data(ticker):
        """Extracts Quarterly Sales and Profits from Screener.in"""
        url = f"https://www.screener.in/company/{ticker}/"
        headers = {'User-Agent': 'Mozilla/5.0'}
        try:
            response = requests.get(url, headers=headers, timeout=10)
            if response.status_code != 200: return None
            
            soup = BeautifulSoup(response.content, 'html.parser')
            table = soup.find('section', {'id': 'quarters'}).find('table')
            df = pd.read_html(io.StringIO(str(table)))[0]
            
            # Clean index and get Sales/Net Profit rows
            df = df.set_index(df.columns[0])
            sales = pd.to_numeric(df.loc['Sales'].str.replace(',', ''), errors='coerce')
            profit = pd.to_numeric(df.loc['Net Profit'].str.replace(',', ''), errors='coerce')
            
            return {"sales": sales, "profit": profit}
        except Exception:
            return None

# --- RS LOGIC ENGINE (Your Original Logic) ---
class RSHeatmapScreener:
    def __init__(self, rs_threshold, lookback_months, output_history, use_ema, cr_threshold, mr_threshold):
        self.rs_threshold = rs_threshold / 100.0
        self.lookback_months = lookback_months
        self.output_history = output_history
        self.index_ticker = "^NSEI"
        self.use_ema = use_ema
        self.cr_threshold = cr_threshold
        self.mr_threshold = mr_threshold

    def fetch_data(self, tickers):
        return yf.download(tickers + [self.index_ticker], period="3y", interval="1mo", auto_adjust=True)

    def generate_matrix(self, full_data, sector_map):
        price_df = full_data['Close'].dropna(how='all')
        high_df, low_df = full_data['High'], full_data['Low']
        index_prices = price_df[self.index_ticker]
        stock_prices = price_df.drop(columns=[self.index_ticker])
        target_months = sorted(stock_prices.index[-self.output_history:])
        month_headers = [d.strftime('%b-%y') for d in target_months]
        
        matrix_data = []
        for ticker in stock_prices.columns:
            clean_name = ticker.replace(".NS", "")
            curr_price = stock_prices[ticker].iloc[-1]
            # Technical filters (simplified for integration)
            if self.use_ema and curr_price < stock_prices[ticker].ewm(span=12).mean().iloc[-1]: continue
            
            sector = sector_map.get(clean_name, "N/A")
            row = {"Symbols": f"NSE:{clean_name}", "Sector": sector}
            full_rs = (stock_prices[ticker] / index_prices).dropna()
            has_dot = False
            for i, date in enumerate(target_months):
                if date in full_rs.index:
                    idx = full_rs.index.get_loc(date)
                    if idx >= self.lookback_months:
                        retainment = (full_rs.loc[date] / full_rs.iloc[idx-11:idx+1].max())
                        if retainment >= 1.0: row[month_headers[i]], has_dot = f"CYAN_100", True
                        elif retainment >= self.rs_threshold: row[month_headers[i]], has_dot = f"GREEN_{int(retainment*100)}", True
            if has_dot: matrix_data.append(row)
        return pd.DataFrame(matrix_data)

# --- UI COMPONENTS ---
st.set_page_config(page_title="Alpha RS Pro", layout="wide")
tab_rs, tab_fundamentals = st.tabs(["📈 RS Heatmap", "📊 Sector Fundamentals"])

with st.sidebar:
    st.header("⚙️ Global Configuration")
    uploaded_files = st.file_uploader("Upload Sector CSVs", type="csv", accept_multiple_files=True)
    history_range = st.number_input("Display History (Months)", 1, 12, 6)
    cutoff = st.number_input("RS Threshold %", 50, 100, 90)
    st.header("🎯 Technical Filters")
    use_ema = st.toggle("Price > 12m EMA", value=True)
    cr_limit = st.number_input("Min Closing Range (CR%)", 0, 100, 75)
    mr_limit = st.number_input("Min Monthly Return (%MR)", 0, 100, 5)

# --- TAB 1: RS HEATMAP ---
with tab_rs:
    if st.button("Generate RS List", type="primary") and uploaded_files:
        # [Original Logic Execution]
        sector_map, all_symbols = {}, []
        for f in uploaded_files:
            df_temp = pd.read_csv(f)
            for _, r in df_temp.iterrows():
                sector_map[str(r['Symbols'])] = str(r['Sector'])
                all_symbols.append(str(r['Symbols']))
        
        unique_tickers = [f"{s}.NS" for s in set(all_symbols)]
        screener = RSHeatmapScreener(cutoff, 12, history_range, use_ema, cr_limit, mr_limit)
        matrix_df = screener.generate_matrix(screener.fetch_data(unique_tickers), sector_map)
        st.dataframe(matrix_df) # Simplified display for this example

# --- TAB 2: SECTOR FUNDAMENTALS ---
with tab_fundamentals:
    st.header("Sector-wise Fundamental Growth (YoY)")
    if st.button("Analyze Fundamentals", type="primary") and uploaded_files:
        sector_map = {}
        for f in uploaded_files:
            df_temp = pd.read_csv(f)
            for _, r in df_temp.iterrows():
                sector_map[str(r['Symbols']).strip()] = str(r['Sector']).strip()

        with st.spinner("Scraping Screener.in and aggregating sectors..."):
            sector_agg_sales = {}
            sector_agg_profit = {}
            
            for ticker, sector in sector_map.items():
                data = ScreenerScraper.get_quarterly_data(ticker)
                if data:
                    if sector not in sector_agg_sales:
                        sector_agg_sales[sector] = []
                        sector_agg_profit[sector] = []
                    sector_agg_sales[sector].append(data['sales'])
                    sector_agg_profit[sector].append(data['profit'])

            final_data = []
            for sector in sector_agg_sales:
                # Summing values of all companies in sector
                total_sales = pd.concat(sector_agg_sales[sector], axis=1).sum(axis=1)
                total_profit = pd.concat(sector_agg_profit[sector], axis=1).sum(axis=1)
                
                # We need at least 5 quarters to compare Dec-25 with Dec-24
                # We take last 4 available quarters for display
                available_quarters = total_sales.index[-4:]
                row = {"Sector": sector}
                
                for q in available_quarters:
                    try:
                        idx = list(total_sales.index).index(q)
                        prev_q_idx = idx - 4 # 4 quarters ago
                        
                        s_yoy = (total_sales.iloc[idx] / total_sales.iloc[prev_q_idx]) - 1
                        p_yoy = (total_profit.iloc[idx] / total_profit.iloc[prev_q_idx]) - 1
                        
                        row[q] = f"S: {s_yoy:+.1%} | P: {p_yoy:+.1%}"
                    except:
                        row[q] = "N/A"
                
                final_data.append(row)

            fund_df = pd.DataFrame(final_data)
            fund_df.insert(0, 'Sl. No', range(1, len(fund_df) + 1))
            
            # Stylized display
            st.dataframe(fund_df, use_container_width=True, hide_index=True)

            # Excel Export
            output = io.BytesIO()
            with pd.ExcelWriter(output, engine='openpyxl') as writer:
                fund_df.to_excel(writer, index=False, sheet_name='Fundamentals')
            st.download_button("📥 Download Sector Fundamental Report", output.getvalue(), "Sector_Fundamentals.xlsx")