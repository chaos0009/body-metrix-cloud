import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
import sqlite3
import requests
from datetime import datetime, date
from PIL import Image

# 嘗試匯入條碼掃描庫，如果沒安裝則跳過
try:
    from pyzbar.pyzbar import decode
    HAS_PYZBAR = True
except ImportError:
    HAS_PYZBAR = False

# --- 1. 頁面設定 ---
st.set_page_config(page_title="BodyMetrix V3.3", layout="wide", page_icon="🧬")

st.markdown("""
    <style>
    .stApp { background-color: #0F172A; }
    h1, h2, h3, p, div, label, span, th, td { 
        color: #94A3B8 !important; font-family: 'Courier New', monospace; 
    }
    
    /* 隱藏 +/- 按鈕 */
    [data-testid="stNumberInput"] button { display: none !important; }
    input[type=number]::-webkit-inner-spin-button, 
    input[type=number]::-webkit-outer-spin-button { -webkit-appearance: none; margin: 0; }
    input[type=number] { -moz-appearance: textfield; }

    .stTextInput input, .stNumberInput input, .stDateInput input, .stSelectbox > div > div {
        background-color: #1E293B !important; color: #F8FAFC !important; border: 1px solid #334155 !important;
    }
    .stButton > button { 
        background-color: #38BDF8 !important; color: #0F172A !important; border: none; font-weight: bold; 
        width: 100%;
        padding: 10px; /* 手機版更好按 */
    }
    div[data-testid="stDataFrame"] { background-color: #1E293B; border-radius: 5px; }
    .streamlit-expanderHeader { background-color: #1E293B; color: #38BDF8; }
    
    /* 手機版相機優化 */
    div[data-testid="stCameraInput"] {
        border: 2px solid #38BDF8;
        border-radius: 10px;
    }
    </style>
""", unsafe_allow_html=True)

# --- 2. 資料庫邏輯 ---
def init_db():
    conn = sqlite3.connect('body_data.db')
    cursor = conn.cursor()
    cursor.execute('''CREATE TABLE IF NOT EXISTS user_profile
                 (id INTEGER PRIMARY KEY, height REAL, birth_date TEXT, gender TEXT, activity_level REAL, goal TEXT)''')
    cursor.execute('''CREATE TABLE IF NOT EXISTS body_metrics
                 (date TEXT PRIMARY KEY, weight REAL, mood_score INTEGER)''')
    cursor.execute('''CREATE TABLE IF NOT EXISTS food_logs
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, 
                  food_name TEXT, calories REAL, protein REAL, carbs REAL, fat REAL, timestamp TEXT)''')
    cursor.execute('''CREATE TABLE IF NOT EXISTS exercise_logs
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, 
                  exercise_name TEXT, duration INTEGER, calories REAL, timestamp TEXT)''')
    conn.commit()
    conn.close()

def get_profile():
    conn = sqlite3.connect('body_data.db')
    try:
        df = pd.read_sql_query("SELECT * FROM user_profile LIMIT 1", conn)
        if not df.empty and 'goal' not in df.columns:
            df['goal'] = 'Maintain'
        return df.iloc[0] if not df.empty else None
    finally:
        conn.close()

def save_profile(height, birth_date, gender, activity, goal):
    conn = sqlite3.connect('body_data.db')
    cursor = conn.cursor()
    cursor.execute("DROP TABLE IF EXISTS user_profile")
    cursor.execute('''CREATE TABLE IF NOT EXISTS user_profile
                 (id INTEGER PRIMARY KEY, height REAL, birth_date TEXT, gender TEXT, activity_level REAL, goal TEXT)''')
    cursor.execute("INSERT INTO user_profile (height, birth_date, gender, activity_level, goal) VALUES (?, ?, ?, ?, ?)",
              (height, birth_date, gender, activity, goal))
    conn.commit()
    conn.close()

def save_daily_stats(log_date, weight, mood):
    conn = sqlite3.connect('body_data.db')
    cursor = conn.cursor()
    cursor.execute("INSERT OR REPLACE INTO body_metrics (date, weight, mood_score) VALUES (?, ?, ?)",
              (log_date, weight, mood))
    conn.commit()
    conn.close()

def add_food_item(log_date, name, cals, p, c, f):
    cals = cals if cals is not None else 0.0
    p = p if p is not None else 0.0
    c = c if c is not None else 0.0
    f = f if f is not None else 0.0
    if cals == 0 and (p > 0 or c > 0 or f > 0):
        cals = (p * 4) + (c * 4) + (f * 9)
    conn = sqlite3.connect('body_data.db')
    cursor = conn.cursor()
    now = datetime.now().strftime("%H:%M:%S")
    cursor.execute("INSERT INTO food_logs (date, food_name, calories, protein, carbs, fat, timestamp) VALUES (?, ?, ?, ?, ?, ?, ?)",
              (log_date, name, cals, p, c, f, now))
    conn.commit()
    conn.close()

def add_exercise_item(log_date, name, duration, cals):
    duration = duration if duration is not None else 0
    cals = cals if cals is not None else 0.0
    conn = sqlite3.connect('body_data.db')
    cursor = conn.cursor()
    now = datetime.now().strftime("%H:%M:%S")
    cursor.execute("INSERT INTO exercise_logs (date, exercise_name, duration, calories, timestamp) VALUES (?, ?, ?, ?, ?)",
              (log_date, name, duration, cals, now))
    conn.commit()
    conn.close()

def delete_item(table, item_id):
    conn = sqlite3.connect('body_data.db')
    cursor = conn.cursor()
    cursor.execute(f"DELETE FROM {table} WHERE id = ?", (item_id,))
    conn.commit()
    conn.close()

def get_frequent_foods():
    conn = sqlite3.connect('body_data.db')
    query = "SELECT food_name, calories, protein, carbs, fat, COUNT(*) as cnt FROM food_logs GROUP BY food_name ORDER BY cnt DESC LIMIT 4"
    try:
        df = pd.read_sql_query(query, conn)
        return df
    except:
        return pd.DataFrame()
    finally:
        conn.close()

# === 條碼掃描與 API 串接 ===
def scan_barcode(image_file):
    if not HAS_PYZBAR:
        return None
    image = Image.open(image_file)
    decoded_objects = decode(image)
    if decoded_objects:
        return decoded_objects[0].data.decode("utf-8")
    return None

def fetch_product_info(barcode):
    # 使用 OpenFoodFacts API
    url = f"https://world.openfoodfacts.org/api/v0/product/{barcode}.json"
    try:
        response = requests.get(url, timeout=5)
        data = response.json()
        if data.get("status") == 1:
            product = data.get("product", {})
            nutrients = product.get("nutriments", {})
            
            # 優先找 "per serving" 數據，如果沒有則找 "100g"
            # 注意：OpenFoodFacts 的欄位名稱
            name = product.get("product_name", "未知商品")
            
            # 嘗試獲取熱量
            cal = nutrients.get("energy-kcal_serving", nutrients.get("energy-kcal_100g", 0))
            p = nutrients.get("proteins_serving", nutrients.get("proteins_100g", 0))
            c = nutrients.get("carbohydrates_serving", nutrients.get("carbohydrates_100g", 0))
            f = nutrients.get("fat_serving", nutrients.get("fat_100g", 0))
            
            return {
                "name": name,
                "cal": float(cal) if cal else 0.0,
                "p": float(p) if p else 0.0,
                "c": float(c) if c else 0.0,
                "f": float(f) if f else 0.0
            }
    except:
        pass
    return None

init_db()

# --- 初始化 Session State (用於自動填表) ---
if 'form_name' not in st.session_state: st.session_state.form_name = ""
if 'form_cal' not in st.session_state: st.session_state.form_cal = None
if 'form_p' not in st.session_state: st.session_state.form_p = None
if 'form_c' not in st.session_state: st.session_state.form_c = None
if 'form_f' not in st.session_state: st.session_state.form_f = None

# --- 3. 側邊欄 ---
with st.sidebar:
    st.header("⚙️ 目標與設定")
    profile = get_profile()
    
    def_h = profile['height'] if profile is not None else 175.0
    def_dob = datetime.strptime(profile['birth_date'], '%Y-%m-%d').date() if profile is not None else date(2000, 1, 1)
    def_g = profile['gender'] if profile is not None else 'Male'
    def_act = profile['activity_level'] if profile is not None else 1.2
    def_goal = profile['goal'] if (profile is not None and 'goal' in profile) else 'Maintain'

    with st.expander("👤 基本資料", expanded=False):
        height = st.number_input("身高 (cm)", value=def_h)
        dob = st.date_input("出生日期", value=def_dob)
        gender = st.selectbox("生理性別", ['Male', 'Female'], index=0 if def_g=='Male' else 1)
        activity = st.selectbox("活動係數", [1.2, 1.375, 1.55, 1.725, 1.9], index=[1.2, 1.375, 1.55, 1.725, 1.9].index(def_act))
    
    st.markdown("### 🎯 階段目標")
    goal_map = {"Cut": "減脂 (Lose Fat)", "Maintain": "維持 (Maintain)", "Bulk": "增肌 (Build Muscle)"}
    reverse_goal_map = {v: k for k, v in goal_map.items()}
    selected_goal_display = st.selectbox("目前計畫", list(goal_map.values()), index=list(goal_map.keys()).index(def_goal))
    selected_goal = reverse_goal_map[selected_goal_display]
    
    if st.button("更新檔案 & 目標"):
        save_profile(height, str(dob), gender, activity, selected_goal)
        st.toast("✅ 設定已更新")
        st.rerun()

    conn = sqlite3.connect('body_data.db')
    try:
        latest_w_df = pd.read_sql_query("SELECT weight FROM body_metrics ORDER BY date DESC LIMIT 1", conn)
        current_weight = float(latest_w_df['weight'][0]) if not latest_w_df.empty else 70.0
    except:
        current_weight = 70.0
    conn.close()

    age = (date.today() - dob).days / 365.25
    s = 5 if gender == 'Male' else -161
    bmr = (10 * current_weight) + (6.25 * height) - (5 * age) + s
    tdee = bmr * activity

    st.markdown("---")
    if selected_goal == "Cut":
        target_cal = tdee - 400
        target_protein = current_weight * 2.2
        advice = "赤字 -400 kcal"
        color = "#F472B6"
    elif selected_goal == "Bulk":
        target_cal = tdee + 300
        target_protein = current_weight * 1.8
        advice = "盈餘 +300 kcal"
        color = "#38BDF8"
    else:
        target_cal = tdee
        target_protein = current_weight * 1.5
        advice = "熱量平衡"
        color = "#94A3B8"

    st.subheader("🔥 每日建議")
    col_t1, col_t2 = st.columns(2)
    col_t1.metric("目標熱量", f"{int(target_cal)}", advice)
    col_t2.metric("目標蛋白", f"{int(target_protein)}g", f"{selected_goal_display[:2]}")
    st.caption(f"TDEE: {int(tdee)} kcal | 體重: {current_weight} kg")

# --- 4. 主控台 ---
st.title("BODY METRIX V3.3")

col_date, col_reset, col_spacer = st.columns([2, 1, 3])
with col_date:
    selected_date = st.date_input("選擇日期", date.today())
with col_reset:
    st.write("")
    st.write("") 
    if st.button("今天"):
        selected_date = date.today()
        st.rerun()

st.markdown("---")

left_panel, right_panel = st.columns([1, 1.5], gap="large")

# === 左側：輸入區 ===
with left_panel:
    tab_food, tab_ex, tab_body = st.tabs(["🍎 單筆飲食", "🏃 單筆運動", "⚖️ 體重/狀態"])
    
    # 1. 飲食
    with tab_food:
        # === V3.3 智慧鏡頭區 ===
        with st.expander("📷 智慧鏡頭 (掃描條碼)", expanded=False):
            if HAS_PYZBAR:
                img_file = st.camera_input("請對準食品條碼")
                if img_file is not None:
                    # 處理影像
                    barcode = scan_barcode(img_file)
                    if barcode:
                        st.success(f"讀取成功！條碼: {barcode}")
                        with st.spinner("查詢營養資料庫中..."):
                            product_info = fetch_product_info(barcode)
                        
                        if product_info:
                            st.toast(f"找到商品: {product_info['name']}")
                            # 更新 Session State 以自動填表
                            st.session_state.form_name = product_info['name']
                            st.session_state.form_cal = product_info['cal']
                            st.session_state.form_p = product_info['p']
                            st.session_state.form_c = product_info['c']
                            st.session_state.form_f = product_info['f']
                            # 這裡不自動 rerun，因為 camera_input 會觸發 rerun，數據會直接帶入下方表單
                        else:
                            st.error("資料庫找不到此商品，請手動輸入。")
                    else:
                        st.warning("無法辨識條碼，請調整角度或光線。")
            else:
                st.error("系統缺少 pyzbar 套件。請在 cmd 輸入: pip install pyzbar requests")

        # === 常用快選 ===
        st.caption("⚡ 快速加入 (常吃 Top 4)")
        freq_foods = get_frequent_foods()
        if not freq_foods.empty:
            cols = st.columns(4)
            for i, row in freq_foods.iterrows():
                with cols[i % 4]:
                    if st.button(f"{row['food_name']}", help=f"{int(row['calories'])} kcal"):
                        add_food_item(str(selected_date), row['food_name'], row['calories'], row['protein'], row['carbs'], row['fat'])
                        st.toast(f"已加入: {row['food_name']}")
                        st.rerun()
        
        st.markdown("---")
        
        # === 飲食表單 (綁定 Session State) ===
        with st.form("food_form", clear_on_submit=True): # clear_on_submit 會清空 session state
            # 如果 session state 有值 (來自掃描)，就用它；否則為空
            # 注意：clear_on_submit=True 會在提交後清空，但掃描後我們需要它保留一次
            # 這裡的邏輯：掃描 -> 寫入 Session -> 渲染 Widget -> 用戶按提交 -> 清空
            
            f_name = st.text_input("食物名稱", value=st.session_state.form_name, placeholder="如: 滷雞腿便當")
            st.caption("👇 智能計算：若不知道熱量，填寫P/C/F，系統自動算！")
            col_f1, col_f2 = st.columns(2)
            
            f_cal = col_f1.number_input("熱量 (kcal)", min_value=0.0, value=st.session_state.form_cal, placeholder="0")
            f_prot = col_f2.number_input("蛋白質 (g)", min_value=0.0, value=st.session_state.form_p, placeholder="0")
            f_carb = col_f1.number_input("碳水 (g)", min_value=0.0, value=st.session_state.form_c, placeholder="0")
            f_fat = col_f2.number_input("脂肪 (g)", min_value=0.0, value=st.session_state.form_f, placeholder="0")
            
            if st.form_submit_button("＋ 加入飲食"):
                if f_name:
                    add_food_item(str(selected_date), f_name, f_cal, f_prot, f_carb, f_fat)
                    # 提交後手動重置 session state (配合 form 的 clear 機制)
                    st.session_state.form_name = ""
                    st.session_state.form_cal = None
                    st.session_state.form_p = None
                    st.session_state.form_c = None
                    st.session_state.form_f = None
                    st.rerun()

    # 2. 運動
    with tab_ex:
        with st.form("exercise_form", clear_on_submit=True):
            st.caption(f"計算基準體重: {current_weight} kg")
            mets_dict = {
                "請選擇...": 0, 
                "休息 (Rest)": 1.0, 
                "散步 (Walking)": 3.0, 
                "快走 (Brisk Walking)": 4.5,
                "重訓: 一般": 3.5, 
                "重訓: 高強度": 5.0, 
                "波比跳 (Burpees)": 8.0, 
                "徒手健身": 4.5, 
                "慢跑": 7.0, 
                "跑步 (10k/h)": 10.0,
                "籃球: 投籃": 4.5, 
                "籃球: 半場": 6.5, 
                "籃球: 全場": 8.0, 
                "HIIT": 8.0, 
                "自行車": 7.5, 
                "游泳": 6.0
            }
            ex_option = st.selectbox("運動類型", list(mets_dict.keys()), index=0)
            
            col_ex1, col_ex2 = st.columns(2)
            default_name = ex_option.split(" (")[0] if ex_option != "請選擇..." else ""
            default_met = mets_dict[ex_option]
            
            final_ex_name = col_ex1.text_input("項目名稱", value=default_name)
            met_value = col_ex2.number_input("強度 (METs)", value=float(default_met))
            
            ex_dur_in = st.number_input("時長 (mins)", min_value=0, value=None, placeholder="0")
            
            calc_dur = ex_dur_in if ex_dur_in is not None else 0
            est_burn = met_value * current_weight * (calc_dur / 60)
            st.info(f"🔥 預估: {int(est_burn)} kcal")
            
            if st.form_submit_button("＋ 加入運動"):
                if final_ex_name and ex_dur_in:
                    add_exercise_item(str(selected_date), final_ex_name, ex_dur_in, est_burn)
                    st.rerun()

    # 3. 每日體重/狀態
    with tab_body:
        conn = sqlite3.connect('body_data.db')
        curr_body = pd.read_sql_query(f"SELECT * FROM body_metrics WHERE date = '{selected_date}'", conn)
        conn.close()
        b_weight = float(curr_body['weight'][0]) if not curr_body.empty else current_weight
        b_mood = int(curr_body['mood_score'][0]) if not curr_body.empty else 7
        
        with st.form("daily_form"):
            weight_in = st.number_input("今日體重 (kg)", value=b_weight)
            mood_in = st.slider("今日體感狀態 (Recovery)", 1, 10, b_mood)
            if st.form_submit_button("更新今日狀態"):
                save_daily_stats(str(selected_date), weight_in, mood_in)
                st.toast("✅ 狀態已更新")
                st.rerun()

# === 右側：顯示區 ===
with right_panel:
    conn = sqlite3.connect('body_data.db')
    df_food = pd.read_sql_query(f"SELECT * FROM food_logs WHERE date = '{selected_date}' ORDER BY id DESC", conn)
    df_ex = pd.read_sql_query(f"SELECT * FROM exercise_logs WHERE date = '{selected_date}' ORDER BY id DESC", conn)
    conn.close()

    total_cal = df_food['calories'].sum()
    total_p = df_food['protein'].sum()
    total_c = df_food['carbs'].sum()
    total_f = df_food['fat'].sum()
    total_burn = df_ex['calories'].sum()
    net_cal = total_cal - total_burn

    st.subheader("📊 熱量平衡")
    c1, c2, c3 = st.columns(3)
    c1.metric("攝取 (In)", f"{int(total_cal)}")
    c2.metric("消耗 (Out)", f"{int(total_burn)}")
    is_surplus = net_cal > target_cal
    delta_msg = f"{int(net_cal - target_cal)}"
    c3.metric("淨值 vs 目標", f"{int(net_cal)}", delta=delta_msg, delta_color="inverse")

    st.markdown("---")
    
    if total_cal > 0:
        macro_data = pd.DataFrame({
            'Nutrient': ['蛋白質', '碳水', '脂肪'],
            'Amount': [total_p * 4, total_c * 4, total_f * 9]
        })
        fig = px.pie(macro_data, values='Amount', names='Nutrient', hole=0.6,
                     color='Nutrient', color_discrete_map={'蛋白質':'#38BDF8', '碳水':'#94A3B8', '脂肪':'#F472B6'})
        fig.update_layout(showlegend=False, paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)', height=220, margin=dict(t=0, b=0),
            annotations=[dict(text=f"<b>{int(total_cal)}</b><br>kcal", x=0.5, y=0.5, font_size=20, showarrow=False, font_color="#F8FAFC")]
        )
        st.plotly_chart(fig, use_container_width=True)

    st.markdown("### 📝 今日紀錄")
    col_list_food, col_list_ex = st.columns(2)
    
    with col_list_food:
        st.markdown("**🍎 飲食清單**")
        if not df_food.empty:
            st.dataframe(df_food[['food_name', 'calories', 'protein']], use_container_width=True, hide_index=True)
            with st.expander("刪除飲食"):
                del_f_id = st.selectbox("選擇食物", df_food['id'].tolist(), format_func=lambda x: df_food[df_food['id']==x]['food_name'].values[0], key="del_food")
                if st.button("確認刪除", key="btn_del_food"):
                    delete_item("food_logs", del_f_id)
                    st.rerun()
        else:
            st.caption("尚無紀錄")

    with col_list_ex:
        st.markdown("**🏃 運動清單**")
        if not df_ex.empty:
            st.dataframe(df_ex[['exercise_name', 'duration', 'calories']], use_container_width=True, hide_index=True)
            with st.expander("刪除運動"):
                del_e_id = st.selectbox("選擇運動", df_ex['id'].tolist(), format_func=lambda x: df_ex[df_ex['id']==x]['exercise_name'].values[0], key="del_ex")
                if st.button("確認刪除", key="btn_del_ex"):
                    delete_item("exercise_logs", del_e_id)
                    st.rerun()
        else:
            st.caption("尚無紀錄")

st.markdown("---")
with st.expander("📈 趨勢分析", expanded=True):
    conn = sqlite3.connect('body_data.db')
    df_h_food = pd.read_sql_query("SELECT date, sum(protein) as total_p, sum(carbs) as total_c, sum(fat) as total_f FROM food_logs GROUP BY date", conn)
    df_h_ex = pd.read_sql_query("SELECT date, sum(calories) as ex_burn FROM exercise_logs GROUP BY date", conn)
    df_h_body = pd.read_sql_query("SELECT date, weight FROM body_metrics", conn)
    conn.close()
    
    if not df_h_food.empty or not df_h_body.empty:
        df_merged = df_h_food.merge(df_h_body, on='date', how='outer').merge(df_h_ex, on='date', how='outer').fillna(0).sort_values('date')
        
        df_merged['p_cal'] = df_merged['total_p'] * 4
        df_merged['c_cal'] = df_merged['total_c'] * 4
        df_merged['f_cal'] = df_merged['total_f'] * 9
        df_merged['weight_ma'] = df_merged['weight'].rolling(window=7, min_periods=1).mean()
        
        with st.expander("ℹ️ 圖解", expanded=False):
             st.markdown("""
            * **⚪ 白色粗線**: 7日平均體重。
            * **🟦 藍色虛線**: 蛋白質目標線。
            * **📊 堆疊柱**: 飲食熱量攝取。
            """)
        
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=df_merged['date'], y=df_merged['weight'], name='每日體重', line=dict(color='#38BDF8', width=1), opacity=0.5, yaxis='y1'))
        fig.add_trace(go.Scatter(x=df_merged['date'], y=df_merged['weight_ma'], name='7日平均', line=dict(color='#F8FAFC', width=3), yaxis='y1'))
        
        fig.add_trace(go.Bar(x=df_merged['date'], y=df_merged['f_cal'], name='脂肪', marker_color='#F472B6', yaxis='y2', opacity=0.8))
        fig.add_trace(go.Bar(x=df_merged['date'], y=df_merged['c_cal'], name='碳水', marker_color='#64748B', yaxis='y2', opacity=0.8))
        fig.add_trace(go.Bar(x=df_merged['date'], y=df_merged['p_cal'], name='蛋白質', marker_color='#0EA5E9', yaxis='y2', opacity=0.8))
        
        fig.add_trace(go.Scatter(x=df_merged['date'], y=[target_protein * 4]*len(df_merged), name='蛋白目標', line=dict(color='#0EA5E9', width=2, dash='dot'), yaxis='y2'))

        fig.update_layout(
            barmode='stack', paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)', font=dict(color='#94A3B8'),
            yaxis=dict(title='Weight (kg)', showgrid=False),
            yaxis2=dict(title='Calories (kcal)', overlaying='y', side='right', showgrid=False),
            legend=dict(orientation="h", y=1.1), height=400
        )
        st.plotly_chart(fig, use_container_width=True)