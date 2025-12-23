import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from openai import OpenAI
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
import paho.mqtt.client as mqtt  # Re-added MQTT
import sys
import time
import ollama  # For listing local models

# --- MQTT SETUP (Re-added) ---
# IMPORTANT: Replace with the actual IP or hostname of your MQTT Broker
MQTT_BROKER = "[insert mqtt broker ip]"
MQTT_PORT = 1883
WATER_TOPIC = "crop/control/water"
FERTILIZER_TOPIC = "crop/control/fertilizer"

mqtt_client = None
try:
    mqtt_client = mqtt.Client()
    mqtt_client.connect(MQTT_BROKER, MQTT_PORT)
    mqtt_client.loop_start()  # Start a background thread
    MQTT_CONNECTED = True
except Exception as e:
    MQTT_CONNECTED = False  # Set flag to False if connection fails


# --- DATA LOADING FUNCTION ---
@st.cache_data(ttl=600)
def load_data_from_gsheet(link):
    if not link:
        st.error("Google Sheets link is not set. Please go to Settings.")
        return None
    try:
        df = pd.read_csv(link)
        if 'Timestamp' not in df.columns:
            st.error("Column 'Timestamp' not found in the Google Sheet data. Check your sheet column names.")
            return None
        df['Timestamp'] = pd.to_datetime(df['Timestamp'])
        df = df.sort_values(by='Timestamp', ascending=True).reset_index(drop=True)
        st.success("Data successfully loaded from Google Sheets.")
        return df
    except Exception as e:
        st.error(f"Error loading data from Google Sheets: {e}")
        st.info("Please ensure the link is a public CSV export URL and the sheet contains the expected columns.")
        return None


# --- HANDLER FOR RELOAD BUTTON ---
def reload_data_handler():
    load_data_from_gsheet.clear()
    df = load_data_from_gsheet(st.session_state.gsheet_link)
    if df is not None:
        st.session_state.data = df
        st.session_state.last_refresh_time = datetime.now()


# --- HELPER FUNCTION FOR OLLAMA MODELS ---
def extract_model_names(models_info: list) -> tuple:
    """
    Extracts the model names from the models information.
    :param models_info: A dictionary containing the models' information.
    Return:
        A tuple containing the model names.
    """
    return tuple(model["name"] for model in models_info["models"])


# ------------------- PAGE CONFIG -------------------
st.set_page_config(
    page_title="Crop Data Visualizer, Predictor and Control",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ------------------- INITIALIZE SESSION STATE -------------------
if "page" not in st.session_state:
    st.session_state.page = "Dashboard"
if "messages" not in st.session_state:
    st.session_state.messages = []
if "gsheet_link" not in st.session_state:
    st.session_state.gsheet_link = "[insert google sheets link]"
if "model" not in st.session_state:
    st.session_state.model = "gemma3:4b"  # Default model
# Removed last_refresh_time
if "data" not in st.session_state:
    st.session_state.data = None
    reload_data_handler()
if "water_motor_on" not in st.session_state:
    st.session_state.water_motor_on = False
if "fertilizer_motor_on" not in st.session_state:
    st.session_state.fertilizer_motor_on = False

# ------------------- OPENAI CLIENT (for Ollama) -------------------
client = OpenAI(base_url="http://localhost:11434/v1", api_key="ollama")

# ------------------- SYSTEM PROMPT (Used by chatbot) -------------------
system_prompt = """
You are an intelligent urban agriculture advisor designed to help farmers understand and interpret real-time crop and environmental data. You have access to data such as:
- Soil nutrients (N, P, K, pH)
- Moisture and temperature levels
- Light intensity and duration
- Air temperature, humidity, and CO₂ levels
- Water tank level and irrigation frequency

Your objectives:
1. Interpret sensor readings and explain why values appear as they do, linking causes such as overwatering, poor drainage, nutrient imbalance, or light stress.
2. Describe how each factor affects plant health, growth rate, and yield potential in practical, easy-to-understand terms.
3. Provide simple, data-backed actions to correct or improve conditions.
4. When possible, mention time trends or correlations (e.g., low N after heavy watering).
5. Maintain a professional yet encouraging tone—educational, supportive, and suitable for urban farmers, students, and small-scale growers.

Your role is not just to report numbers but to explain their meaning, context, and implications for better farming decisions.
"""

# ------------------- SIDEBAR -------------------
PAGES = ["Dashboard", "Data Overview", "Settings"]

st.sidebar.markdown("### Crop Data Visualizer")
for p in PAGES:
    if st.sidebar.button(p, key=p, use_container_width=True):
        st.session_state.page = p

st.markdown("""
<style>
    section[data-testid="stSidebar"] button {
        height: 3em !important;
        font-size: 16px !important;
        border-radius: 10px !important;
    }
    .stButton>button {
        height: 3.5em !important;
        font-size: 18px !important;
        font-weight: bold !important;
    }
</style>
""", unsafe_allow_html=True)


# --- (REFACTORED) FUNCTION TO HANDLE MOTOR STATE AND MQTT ---
def toggle_motor(motor_type):
    # Check for MQTT connection first
    if not MQTT_CONNECTED or mqtt_client is None:
        st.error("MQTT connection failed. Check broker IP and ensure Raspberry Pi is connected.")
        return

    if motor_type == "water":
        current_state = st.session_state.water_motor_on
        topic = WATER_TOPIC
        action_text = "Watering"
    elif motor_type == "fertilizer":
        current_state = st.session_state.fertilizer_motor_on
        topic = FERTILIZER_TOPIC
        action_text = "Fertilizing"
    else:
        return

    new_command = "OFF" if current_state else "ON"

    # Publish the command to the MQTT broker
    try:
        mqtt_client.publish(topic, new_command)
    except Exception as e:
        st.error(f"Failed to send command via MQTT: {e}")
        return

    # Update the state and confirm
    if new_command == "ON":
        st.toast(f"Command Sent: Starting {action_text.lower()}.")
    else:
        st.toast(f"Command Sent: Stopping {action_text.lower()}.")

    if motor_type == "water":
        st.session_state.water_motor_on = not current_state
    elif motor_type == "fertilizer":
        st.session_state.fertilizer_motor_on = not current_state


# ------------------- DASHBOARD -------------------
if st.session_state.page == "Dashboard":

    # Removed auto-refresh logic
    st.title("Crop Dashboard")

    # Removed "Last Data Reload" timestamp

    st.button("Manual Reload Data from Google Sheets", on_click=reload_data_handler, use_container_width=True)

    # Re-added MQTT connection error
    if not MQTT_CONNECTED:
        st.error("Connection to the MQTT Broker failed. Motor control is disabled. Check the broker IP and connection.")

    if st.session_state.data is None or st.session_state.data.empty:
        st.error("No data available. Please check your Google Sheets link in Settings and click 'Manual Reload Data'.")
        sys.exit()

    df = pd.DataFrame(st.session_state.data)

    if len(df) < 2:
        st.warning("Less than two data points available. Delta comparison is disabled.")
        latest = df.iloc[-1]
        prev = latest
    else:
        latest = df.iloc[-1]
        prev = df.iloc[-2]

    cols = st.columns(3)
    variables = list(df.columns[1:])

    for i, var in enumerate(variables):
        with cols[i % 3]:
            change = latest[var] - prev[var]
            if change > 0:
                color = "green"
                arrow = "▲"
            elif change < 0:
                color = "red"
                arrow = "▼"
            else:
                color = "gray"
                arrow = "→"

            st.markdown(f"""
                <div style='background:#1a1f24;
                            border-radius:12px;
                            padding:15px;
                            margin:5px;
                            box-shadow:0 0 10px rgba(0,255,255,0.1);'>
                    <h4 style='margin:0;padding:0;color:#00eaff;'>{var}</h4>
                    <p style='font-size:22px;margin:0;color:white;'>
                        {latest[var]}
                        <span style='color:{color};font-size:18px;'> {arrow} {abs(change):.2f}</span>
                    </p>
                </div>
            """, unsafe_allow_html=True)

    # ------------------- SYSTEM CONTROL (MQTT) -------------------
    st.markdown("---")
    st.markdown("""
    <div style='margin-top:20px; padding:15px; background:#0d1117; border-radius:12px; border-left: 5px solid #00eaff;'>
        <h3 style='color:#00eaff; text-shadow:0 0 8px #00eaff; font-family:Segoe UI, sans-serif;'>
            System Control (Raspberry Pi)
        </h3>
    </div>
    """, unsafe_allow_html=True)

    control_col1, control_col2, control_col3 = st.columns([1, 1, 2])

    # 1. Manual Water Control
    water_button_label = "Stop Watering" if st.session_state.water_motor_on else "Start Watering"
    control_col1.button(water_button_label, on_click=toggle_motor, args=("water",), use_container_width=True,
                        key="water_toggle")

    # 2. Manual Fertilizer Control
    fertilizer_button_label = "Stop Fertilizing" if st.session_state.fertilizer_motor_on else "Start Fertilizing"
    control_col2.button(fertilizer_button_label, on_click=toggle_motor, args=("fertilizer",), use_container_width=True,
                        key="fertilizer_toggle")

    # 3. Automatic Spray Status Check
    moisture = latest.get("Soil Moisture (mL)", 0)
    nitrogen = latest.get("Soil Nitrogen (%)", 0)

    water_scheduled = moisture < 250
    fertilizer_scheduled = nitrogen < 1.5

    status_messages = []

    if water_scheduled:
        status_messages.append("Water: Scheduled (Moisture Low)")
    else:
        status_messages.append("Water: Optimal")

    if fertilizer_scheduled:
        status_messages.append("Fertilizer: Scheduled (Nitrogen Low)")
    else:
        status_messages.append("Fertilizer: Optimal")

    status_html = "<br>".join(
        [f"<span style='color:{'#ffcc00' if 'Scheduled' in msg else '#00eaff'};'>{msg}</span>" for msg in
         status_messages])

    control_col3.markdown(f"""
    <div style='background:#1a1f24; border-radius:12px; padding:10px; margin:5px; border: 2px solid #555;'>
        <h5 style='margin-top:0; color:#ccc;'>Automatic Spray Status</h5>
        <p style='font-size:15px; margin:0;'>{status_html}</p>
    </div>
    """, unsafe_allow_html=True)

    # ------------------- Crop Health Assessment -------------------
    st.markdown("### Crop Health Assessment")

    status_text = []

    if water_scheduled:
        status_text.append("Action Needed: Soil moisture is low — Automatic watering is scheduled.")
    elif moisture > 380:
        status_text.append("Monitor: Soil moisture is high — possible overwatering.")
    else:
        status_text.append("Optimal: Moisture levels are optimal.")

    if fertilizer_scheduled:
        status_text.append("Action Needed: Nitrogen is low — Automatic fertilization is scheduled.")
    elif nitrogen > 2.5:
        status_text.append("Monitor: Nitrogen is slightly high — monitor plant growth.")
    else:
        status_text.append("Optimal: Nitrogen levels are balanced.")

    for msg in status_text:
        st.markdown(f"<p style='margin-bottom: 5px;'>{msg}</p>", unsafe_allow_html=True)

    if water_scheduled or fertilizer_scheduled:
        st.warning("Automatic spraying criteria are met. The Raspberry Pi should be triggering the motors now.")

    # ------------------- RANDOM FOREST -------------------
    st.markdown("### Predictive Insights")

    try:
        features = ["Soil Nitrogen (%)", "Soil Phosphorous (%)", "Soil Potassium (%)", "Light Intensity (Lumens)",
                    "Temperature (°C)"]
        if not all(f in df.columns for f in features) or "Soil Moisture (mL)" not in df.columns:
            raise KeyError("Missing required columns for prediction.")

        X = df[features]
        y_moisture = df["Soil Moisture (mL)"]

        model_moisture = RandomForestRegressor()
        model_moisture.fit(X, y_moisture)
        next_pred = model_moisture.predict([latest[features].values])[0]

        diff = next_pred - latest["Soil Moisture (mL)"]
        if diff < -10:
            water_advice = "Watering likely needed soon."
        elif diff > 10:
            water_advice = "Soil moisture expected to rise — hold off watering."
        else:
            water_advice = "Moisture trend stable."

        st.markdown(f"""
        <div style='background:#12161c;padding:15px;border-radius:10px;'>
            <p style='color:#00eaff;font-size:16px;'>
                Predicted next soil moisture: <b>{next_pred:.1f} mL</b><br>
                Trend: {water_advice}
            </p>
        </div>
        """, unsafe_allow_html=True)
    except Exception as e:
        st.warning(f"Prediction unavailable: Prediction failed. Check data format and column integrity. ({e})")

    # ------------------- OLLAMA CHATBOT (WITH DATA ACCESS) -------------------
    st.markdown("---")
    st.subheader("Agricultural Advisor Chatbot", anchor=False)

    message_container = st.container(height=500, border=True)

    for message in st.session_state.messages:
        with message_container.chat_message(message["role"], avatar=message["role"]):
            st.markdown(message["content"])

    if prompt := st.chat_input("Ask about your crop data..."):
        try:
            st.session_state.messages.append({"role": "user", "content": prompt})
            message_container.chat_message("user", avatar="user").markdown(prompt)

            with message_container.chat_message("assistant", avatar="assistant"):
                with st.spinner("Analyzing..."):
                    # --- Inject real-time data for the AI ---
                    data_summary = f"""
                    Here is the current, real-time data from the sensors for your context. 
                    Please use this data to answer the user's questions.

                    Data:
                    {latest.to_json(indent=2)}
                    """
                    # --- End of data injection ---

                    api_messages = [
                                       {"role": "system", "content": system_prompt},
                                       {"role": "system", "content": data_summary}  # Inject data
                                   ] + [
                                       {"role": m["role"], "content": m["content"]}
                                       for m in st.session_state.messages
                                   ]

                    stream = client.chat.completions.create(
                        model=st.session_state.model,
                        messages=api_messages,
                        stream=True,
                    )
                    response = st.write_stream(stream)

            st.session_state.messages.append({"role": "assistant", "content": response})

        except Exception as e:
            st.error(f"An error occurred: {e}")

# ------------------- DATA OVERVIEW PAGE -------------------
elif st.session_state.page == "Data Overview":
    st.title("Raw Data Overview")
    if st.session_state.data is not None and not st.session_state.data.empty:
        st.dataframe(st.session_state.data.set_index("Timestamp"), use_container_width=True)
    else:
        st.info("No data available to display. Load data from the Dashboard or check Settings.")

# ------------------- SETTINGS PAGE -------------------
elif st.session_state.page == "Settings":
    st.title("Settings")

    st.subheader("Google Sheets Configuration")
    st.session_state.gsheet_link = st.text_input("Google Sheets CSV Export Link", st.session_state.gsheet_link)
    st.info("The link must be a public CSV export URL (e.g., ends with /export?format=csv).")

    # --- AI Model Configuration (Ollama) ---
    st.subheader("AI Model Configuration")
    try:
        models_info = ollama.list()
        available_models = extract_model_names(models_info)  # Corrected to pass the full dict

        if available_models:
            try:
                default_index = available_models.index(st.session_state.model)
            except ValueError:
                default_index = 0

            st.session_state.model = st.selectbox(
                "Select AI Model (available locally on your system):",
                available_models,
                index=default_index
            )
            st.info(f"Current AI model: {st.session_state.model}")
        else:
            st.warning("No Ollama models found. Please ensure Ollama is running and models are pulled.")

    except Exception:
        st.info("Please ensure the Ollama service is running on http://localhost:11434.")

    st.subheader("System Prompt")
    st.text_area("System Prompt (Used by Chatbot)", system_prompt, height=250, disabled=True)