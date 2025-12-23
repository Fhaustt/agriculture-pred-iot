# agriculture-pred-iot
# Agriculture Predictive IoT Monitoring for Remote Farmers

![Project Setup](Live%20Test.jpg)

> **Empowering small-scale farmers with affordable, AI-driven IoT solutions for precision agriculture.**

## Project Overview
This project is a low-cost, closed-loop IoT system designed to democratize precision farming. It integrates real-time environmental monitoring, Machine Learning (Random Forest) for predictive analysis, and Generative AI (Ollama) to provide actionable insights to farmers.

The system monitors soil and air conditions, predicts crop needs, and automates irrigation and fertilization via a Raspberry Pi-based edge device and a Streamlit dashboard.

![Screenshot of Dashboard](page_ss.png)

**Key Contributions:**
* **SDG 2:** Zero Hunger (Improving yield reliability).
* **SDG 9:** Industry, Innovation, and Infrastructure.
* **SDG 12:** Responsible Consumption (Optimizing water/fertilizer use).

## Features
* **Real-Time Monitoring:** Tracks Temperature, Humidity (DHT22), Light Intensity (BH1750), and Soil Moisture/NPK levels.
* **AI-Powered Dashboard:** A Streamlit interface that visualizes live data and uses **Ollama (LLM)** to answer user queries about crop health.
* **Predictive Analytics:** Uses a **Random Forest Regressor** (benchmarked against Linear Regression, Decision Trees, and ANN) to predict resource requirements.
* **Automated Control:** MQTT-based bidirectional communication allows the dashboard to trigger physical actuators (Servos) for watering and fertilizing.
* **Cloud Integration:** Data is logged securely to Google Sheets for historical analysis.

## Tech Stack & Hardware

### Hardware Components
* **Microcontroller:** Raspberry Pi (Model 3B+ or 5 recommended)
* **Sensors:**
    * `DHT22` (Air Temperature & Humidity)
    * `GY-302 / BH1750` (Light Intensity)
    * `Capacitive Soil Moisture Sensor`
    * `MCP3008` (ADC for analog sensors)
* **Actuators:** Micro Servo Motor (SG90) for valve control.
* **Connectivity:** Wi-Fi / MQTT Broker.

### Software Stack
* **Edge Logic:** Python (`RPi.GPIO`, `adafruit-circuitpython`, `gspread`).
* **Dashboard:** Streamlit.
* **Machine Learning:** Scikit-Learn (Random Forest), Pandas.
* **Generative AI:** Ollama (running locally).
* **Communication:** Paho MQTT.

---

## System Architecture

### 1. Wiring (Pinout)
*Based on `rpi.py` configuration (BCM Mode):*

| Component | Pin / Protocol |
| :--- | :--- |
| **DHT Sensor** | GPIO 4 |
| **Light (GY-302)** | I2C (SDA: GPIO 2, SCL: GPIO 3) |
| **MCP3008 (SPI)** | CLK: 11, MISO: 9, MOSI: 10, CS: 8 |
| **Servo Motor** | GPIO 18 (PWM) |

### 2. Data Flow
1.  **Edge:** `rpi.py` reads sensors and uploads data to **Google Sheets**.
2.  **Cloud/Processing:** `main.py` (Streamlit) fetches data from the Google Sheet.
3.  **Prediction:** The dashboard runs the ML model to analyze plant health.
4.  **Action:** User/Auto-system triggers an action $\rightarrow$ sends **MQTT payload** (`"water"`) $\rightarrow$ `rpi.py` activates the Servo.

---

## Installation & Setup

### Prerequisites
1.  **MQTT Broker:** Ensure you have a broker running (e.g., Mosquitto) or use a public one. Update `MQTT_BROKER` IP in both scripts.
2.  **Google Sheets API:**
    * Create a project in Google Cloud Console.
    * Enable Drive and Sheets APIs.
    * Download `service_account.json` and place it in the project root.
    * Share your Google Sheet with the `client_email` found in the JSON file.
3.  **Ollama:** Install [Ollama](https://ollama.ai/) locally and pull a model (e.g., `ollama pull llama3`).

### Step 1: Raspberry Pi (Edge Node)
Clone the repo to your Raspberry Pi:
```bash
git clone [https://github.com/yourusername/agri-iot-monitoring.git](https://github.com/yourusername/agri-iot-monitoring.git)
cd agri-iot-monitoring