import streamlit as st
import numpy as np
import pandas as pd
import yfinance as yf
import altair as alt
import sqlite3
import os
from yahooquery import search  # pip install yahooquery

st.title('株価可視化アプリ')

st.sidebar.write("""
# 表示設定
こちらは株価可視化ツールです。以下のオプションから表示日数を指定できます。
""")

days = st.sidebar.slider("日数", min_value=1, max_value=50, value=20)
st.sidebar.write(f"### 過去 **{days}日分** の株価を表示します。")

# データベース初期化
def init_db():
    conn = sqlite3.connect('stock_db.sqlite')
    c = conn.cursor()
    # 会社テーブルが存在しない場合は作成
    c.execute('''
        CREATE TABLE IF NOT EXISTS companies 
        (id INTEGER PRIMARY KEY AUTOINCREMENT,
         name TEXT NOT NULL,
         symbol TEXT NOT NULL UNIQUE)
    ''')
    
    # 初期データがなければ挿入
    default_companies = []
    
    for name, symbol in default_companies:
        try:
            c.execute('INSERT OR IGNORE INTO companies (name, symbol) VALUES (?, ?)', 
                     (name, symbol))
        except sqlite3.IntegrityError:
            pass  # 既に存在する場合は無視
    
    conn.commit()
    return conn

# データベース接続
conn = init_db()

# 会社一覧を取得する関数
def get_companies():
    c = conn.cursor()
    c.execute('SELECT name, symbol FROM companies ORDER BY name')
    return {row[0]: row[1] for row in c.fetchall()}

# 会社を追加する関数
def add_company(name, symbol):
    try:
        c = conn.cursor()
        c.execute('INSERT INTO companies (name, symbol) VALUES (?, ?)', 
                 (name, symbol.upper()))
        conn.commit()
        return True, "追加に成功しました"
    except sqlite3.IntegrityError:
        return False, "このティッカーは既に登録されています"
    except Exception as e:
        return False, f"エラーが発生しました: {str(e)}"

# 会社を削除する関数
def delete_company(symbol):
    try:
        c = conn.cursor()
        c.execute('DELETE FROM companies WHERE symbol = ?', (symbol,))
        conn.commit()
        return c.rowcount > 0
    except Exception as e:
        st.error(f"削除中にエラーが発生しました: {e}")
        return False

# セッションステートに会社一覧をロード
if "tickers" not in st.session_state:
    st.session_state.tickers = get_companies()

ymin, ymax = st.sidebar.slider("株価範囲", min_value=0.0, max_value=5000.0, value=(0.0, 3500.0))

# --- 銘柄検索・追加（リアルタイム） ---
with st.sidebar.expander("🔍 銘柄検索・追加"):
    st.write("### 銘柄検索・追加")
    search_key = st.text_input("会社名またはティッカーで検索", "", key="search_input")

    if search_key:
        try:
            results = search(search_key)
            quotes = results.get("quotes", [])
            if quotes:
                options = [f"{q['shortname']} ({q['symbol']})" for q in quotes 
                         if 'shortname' in q and 'symbol' in q]
                if options:
                    choice = st.selectbox("追加する銘柄を選択", options, key="company_select")
                    if st.button("追加"):
                        sym = choice.split("(")[-1].strip(")")
                        name = choice.split("(")[0].strip()
                        success, message = add_company(name, sym)
                        if success:
                            st.success(message)
                            st.session_state.tickers = get_companies()
                            st.rerun()  # 画面を更新
                        else:
                            st.error(message)
                else:
                    st.warning("該当する銘柄が見つかりませんでした。")
            else:
                st.warning("該当する銘柄が見つかりませんでした。")
        except Exception as e:
            st.error(f"検索エラー: {e}")
    
    # 登録済み銘柄の管理
    st.write("### 登録済み銘柄")
    companies = get_companies()
    
    if not companies:
        st.info("登録されている銘柄はありません")
    else:
        for name, symbol in companies.items():
            col1, col2 = st.columns([4, 1])
            with col1:
                st.text(f"{name} ({symbol})")
            with col2:
                if st.button("削除", key=f"del_{symbol}"):
                    if delete_company(symbol):
                        st.success(f"{name} ({symbol}) を削除しました")
                        st.session_state.tickers = get_companies()
                        st.rerun()  # 画面を更新
                    else:
                        st.error("削除に失敗しました")

@st.cache_data
def get_data(days, tickers):
    df = pd.DataFrame()
    for company, symbol in tickers.items():
        try:
            tkr = yf.Ticker(symbol)
            hist = tkr.history(period=f'{days}d')
            hist.index = hist.index.strftime("%Y-%m-%d")
            hist = hist[["Close"]]
            hist.columns = [company]
            hist = hist.T
            hist.index.name = 'Name'
            df = pd.concat([df, hist])
        except Exception as e:
            print(f"Error fetching {symbol}: {e}")
    return df

try:
    df = get_data(days, st.session_state.tickers)

    companies = st.multiselect(
        "株価を表示する会社",
        list(df.index),
        default=list(st.session_state.tickers.keys())  # 全部選択
    )

    if not companies:
        st.error("少なくとも1社は選択してください。")
    else:
        data = df.loc[companies]
        st.write("### 株価（USD）", data.sort_index())
        data = data.T.reset_index().rename(columns={"index": "Date"})
        data = pd.melt(data, id_vars=["Date"], var_name="Name", value_name="Stock Prices(USD)")

        chart = (
            alt.Chart(data)
            .mark_line(opacity=0.8, clip=True)
            .encode(
                x="Date:T",
                y=alt.Y("Stock Prices(USD):Q", scale=alt.Scale(domain=[ymin, ymax])),
                color="Name:N"
            )
        )
        st.altair_chart(chart, use_container_width=True)
except Exception as e:
    st.error(f"エラーが発生しました: {e}")
