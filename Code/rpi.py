import time
import random
import sys
import board
import busio
import digitalio
import adafruit_dht
import adafruit_bh1750  # For GY-302
import adafruit_mcp3xxx.mcp3008 as MCP
from adafruit_mcp3xxx.analog_in import AnalogIn
import paho.mqtt.client as mqtt
import gspread
from google.oauth2.service_account import Credentials
from datetime import datetime
import RPi.GPIO as GPIO

# --- 1. SENSOR & HARDWARE CONFIGURATION ---

# BCM PIN ASSIGNMENTS (Based on your CSV)
DHT_PIN = 4
I2C_SCL = 3
I2C_SDA = 2
SPI_CLK = 11
SPI_MISO = 9
SPI_MOSI = 10
SPI_CS = 8

# NEW ACTUATOR PINS (BCM)
SERVO_PIN = 18       # PWM pin for Micro Servo (for both water and fertilizer)

# --- 2. GOOGLE SHEETS CONFIGURATION ---
SCOPE = [
    'https://www.googleapis.com/auth/spreadsheets',
    'https://www.googleapis.com/auth/drive.file'
]
SERVICE_ACCOUNT_FILE = 'service_account.json' # Must be in the same folder
SPREADSHEET_ID = '[insert spreadsheet id]' # From your link
WORKSHEET_NAME = 'Sheet1' # Assumes data is on 'Sheet1'. Change if different.

# --- 3. MQTT CONFIGURATION ---
# !!! IMPORTANT: Change to your MQTT Broker's IP address !!!
MQTT_BROKER = "[insert mqtt broker ip]"
MQTT_PORT = 1883
WATER_TOPIC = "crop/control/water"
FERTILIZER_TOPIC = "crop/control/fertilizer"

# --- 4. GLOBAL STATE VARIABLES ---
# NPK Simulation
current_nitrogen = 2.0
current_phosphorous = 1.78
current_potassium = 0.98

# Sensor Boosts (from MQTT fertilizer command)
moisture_boost = 0.0
temp_boost = 0.0

# Actuator Objects
servo_pwm = None

# --- SENSOR SETUP ---
try:
    # I2C for GY-302 (Light)
    i2c = busio.I2C(board.SCL, board.SDA)
    light_sensor = adafruit_bh1750.BH1750(i2c)

    # SPI for MCP3008 (ADC)
    spi = busio.SPI(clock=board.SCK, MISO=board.MISO, MOSI=board.MOSI)
    cs = digitalio.DigitalInOut(board.D8) # Uses GPIO 8
    mcp = MCP.MCP3008(spi, cs)
    soil_sensor_channel = AnalogIn(mcp, MCP.P0) # Soil sensor on Channel 0

    # GPIO for DHT-22 (Temp)
    dht_device = adafruit_dht.DHT22(board.D4) # Uses GPIO 4

except Exception as e:
    print(f"Error initializing sensors: {e}")
    print("Please check all connections and ensure I2C/SPI are enabled (sudo raspi-config).")
    sys.exit()

# --- ACTUATOR (GPIO) SETUP ---
try:
    GPIO.setmode(GPIO.BCM)
    GPIO.setwarnings(False)
    
    # Servo Setup
    GPIO.setup(SERVO_PIN, GPIO.OUT)
    servo_pwm = GPIO.PWM(SERVO_PIN, 50) # 50Hz frequency
    servo_pwm.start(0) # Start with 0% duty cycle
    
    # Helper to set servo angle
    def set_servo_angle(angle):
        # Duty cycle for 0-180 degrees (approx 2% to 12%)
        duty = (angle / 18) + 2
        GPIO.output(SERVO_PIN, True)
        servo_pwm.ChangeDutyCycle(duty)
        time.sleep(0.5) # Give servo time to move
        GPIO.output(SERVO_PIN, False)
        servo_pwm.ChangeDutyCycle(0)
        
    set_servo_angle(0) # Start at 0 degrees
    print("Servo Actuator Initialized")

except Exception as e:
    print(f"Error initializing RPi.GPIO for actuators: {e}")
    GPIO.cleanup()
    sys.exit()


# --- MQTT FUNCTIONS ---
def on_connect(client, userdata, flags, rc):
    if rc == 0:
        print(f"Connected to MQTT Broker at {MQTT_BROKER}")
        client.subscribe(WATER_TOPIC)
        client.subscribe(FERTILIZER_TOPIC)
    else:
        print(f"Failed to connect to MQTT, return code {rc}")

def on_message(client, userdata, msg):
    payload = msg.payload.decode('utf-8').upper()
    print(f"Received MQTT Message: Topic='{msg.topic}', Payload='{payload}'")
    
    global moisture_boost, temp_boost, current_nitrogen, current_phosphorous, current_potassium

    if msg.topic == FERTILIZER_TOPIC:
        if payload == "ON":
            print("COMMAND: FERTILIZE - Moving servo to 90 degrees")
            set_servo_angle(90) # Move servo to "dispense" position
            
        elif payload == "OFF":
            print("COMMAND: FERTILIZE - Moving servo to 0 degrees")
            set_servo_angle(0) # Return servo to "off" position

    elif msg.topic == WATER_TOPIC:
        if payload == "ON":
            print("COMMAND: WATER - Moving servo to 180 degrees")
            set_servo_angle(180) # Move servo to "water" position
        elif payload == "OFF":
            print("COMMAND: WATER - Moving servo to 0 degrees")
            set_servo_angle(0) # Return servo to "off" position

def setup_mqtt():
    client = mqtt.Client()
    client.on_connect = on_connect
    client.on_message = on_message
    try:
        client.connect(MQTT_BROKER, MQTT_PORT, 60)
        client.loop_start() # Start background thread for MQTT
        return client
    except Exception as e:
        print(f"Could not connect to MQTT broker at {MQTT_BROKER}: {e}")
        return None

# --- GOOGLE SHEETS FUNCTION ---
def setup_gspread():
    try:
        creds = Credentials.from_service_account_file(SERVICE_ACCOUNT_FILE, scopes=SCOPE)
        client = gspread.authorize(creds)
        spreadsheet = client.open_by_key(SPREADSHEET_ID)
        worksheet = spreadsheet.worksheet(WORKSHEET_NAME)
        
        # Check for headers, add them if sheet is empty
        if not worksheet.get_all_values():
            headers = [
                "Timestamp", "Soil Nitrogen (%)", "Soil Phosphorous (%)", 
                "Soil Potassium (%)", "Soil Moisture (mL)", 
                "Light Intensity (Lumens)", "Temperature (C)"
            ]
            worksheet.append_row(headers)
            print("Appended headers to empty Google Sheet.")
            
        print("Successfully connected to Google Sheets.")
        return worksheet
    except Exception as e:
        print(f"Error connecting to Google Sheets: {e}")
        print("Make sure 'service_account.json' is correct and shared with the sheet.")
        return None

# --- SENSOR READING FUNCTIONS ---

def read_temperature():
    try:

        for _ in range(3): # 3 time loop
            temp = dht_device.temperature
            if temp is not None:
                return round(temp, 2)
            time.sleep(0.5)
        return None
    except RuntimeError as e:

        print(f"DHT22 Read Error: {e}. Returning last known good value or None.")
        return None
    except Exception as e:
        print(f"Error reading temperature: {e}")
        return None

def read_light():
    try:
        return round(light_sensor.lux, 2)
    except Exception as e:
        print(f"Error reading light: {e}")
        return None

def read_soil_moisture():
    try:
        # MCP3008 returns a 16-bit scaled value (0-65535)
        raw_value = soil_sensor_channel.value
        # Calibrate!
        DRY_VALUE = 5000
        WET_VALUE = 50000

        clamped_val = max(DRY_VALUE, min(WET_VALUE, raw_value))
        
        # Map
        percentage = (clamped_val - DRY_VALUE) / (WET_VALUE - DRY_VALUE)
        moisture_ml = percentage * 500 # Max 500mL
        
        return round(moisture_ml, 2)
    except Exception as e:
        print(f"Error reading soil moisture: {e}")
        return None

def update_npk():
    # This function is called every loop (3-5 sec)
    global current_nitrogen, current_phosphorous, current_potassium
    
    decay = 0.05
    
    # Ensure NPK doesn't go below 0
    current_nitrogen = max(0, current_nitrogen - decay)
    current_phosphorous = max(0, current_phosphorous - decay)
    current_potassium = max(0, current_potassium - decay)
    
    return (
        round(current_nitrogen, 3),
        round(current_phosphorous, 3),
        round(current_potassium, 3)
    )

# --- MAIN SCRIPT ---
def main():
    print("Starting sensor and control script...")
    
    worksheet = setup_gspread()
    if worksheet is None:
        print("Exiting. Google Sheets connection failed.")
        return

    mqtt_client = setup_mqtt()
    if mqtt_client is None:
        print("Warning: MQTT connection failed. Will proceed without MQTT control.")
    
    # Use a variable to cache last known temp in case of DHT error
    last_good_temp = 25.0 
    
    global moisture_boost, temp_boost
    
    while True:
        try:
            # 1. Read all sensors
            temp_read = read_temperature()
            if temp_read is not None:
                last_good_temp = temp_read
            
            # Apply boost from fertilizer command
            temperature = last_good_temp + temp_boost
            moisture = read_soil_moisture() + moisture_boost
            light = read_light()
            
            # Reset boosts after applying them once
            moisture_boost = 0.0
            temp_boost = 0.0

            # 2. Update simulated NPK
            n, p, k = update_npk()

            # 3. Get timestamp
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            # 4. Format data for Google Sheets
            # Headers: Timestamp, N (%), P (%), K (%), Moisture (mL), Light (Lumens), Temp (C)
            data_row = [
                timestamp,
                n,
                p,
                k,
                moisture if moisture is not None else "N/A",
                light if light is not None else "N/A",
                round(temperature, 2)
            ]

            # 5. Print to console
            print("---")
            print(f"Time: {data_row[0]}")
            print(f"NPK: N={data_row[1]}, P={data_row[2]}, K={data_row[3]}")
            print(f"Moisture: {data_row[4]} mL")
            print(f"Light: {data_row[5]} Lumens")
            print(f"Temp: {data_row[6]} C")

            # 6. Upload to Google Sheets
            worksheet.append_row(data_row)
            print("Data uploaded to Google Sheets.")
            
            # 7. Wait 3-5 seconds (as requested for NPK decay)
            time.sleep(random.uniform(3.0, 5.0))

        except gspread.exceptions.APIError as e:
            print(f"Google Sheets API Error: {e}. Check quota limits. Retrying in 30s.")
            time.sleep(30)
        except Exception as e:
            print(f"An error occurred in the main loop: {e}")
            time.sleep(10)
        except KeyboardInterrupt:
            print("\nScript stopped by user.")
            break

# --- CLEANUP ---
if __name__ == "__main__":
    try:
        main()
    finally:
        # Stop actuators
        if servo_pwm:
            set_servo_angle(0) # Return servo to 0 on exit
            servo_pwm.stop()
        GPIO.cleanup()
        print("Script finished. GPIO cleaned up.")