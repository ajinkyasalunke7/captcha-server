import argparse
import numpy as np
from PIL import Image
import io
import base64
import easyocr
import time
from collections import defaultdict
from flask import Flask, request, jsonify
from flask_cors import CORS

reader = easyocr.Reader(["en"], model_storage_directory="./EasyOCR")
app = Flask(__name__)

RATE_LIMIT_PER_MINUTE = 10
RATE_LIMIT_PER_HOUR = 50
ALLOWED_ORIGIN = "https://www.irctc.co.in"

request_counts = defaultdict(lambda: {
    "minute_count": 0, 
    "hour_count": 0,
    "minute_reset": time.time() + 60,
    "hour_reset": time.time() + 3600
})

def check_rate_limit(client_ip):
    current_time = time.time()
    client_data = request_counts[client_ip]
    
    if current_time > client_data["minute_reset"]:
        client_data["minute_count"] = 0
        client_data["minute_reset"] = current_time + 60
    
    if current_time > client_data["hour_reset"]:
        client_data["hour_count"] = 0
        client_data["hour_reset"] = current_time + 3600
    
    if client_data["minute_count"] >= RATE_LIMIT_PER_MINUTE:
        return False, "minute"
    if client_data["hour_count"] >= RATE_LIMIT_PER_HOUR:
        return False, "hour"
    
    client_data["minute_count"] += 1
    client_data["hour_count"] += 1
    return True, None

CORS(app, resources={
    r"/extract-text": {
        "origins": [ALLOWED_ORIGIN],
        "methods": ["POST", "OPTIONS"],
        "allow_headers": ["Content-Type"]
    }
}, supports_credentials=False)

@app.before_request
def enforce_security():
    if request.endpoint == 'health_check':
        return
    
    if request.endpoint == 'extract_text' or request.path == '/extract-text':
        if request.headers.get("Origin") != ALLOWED_ORIGIN:
            return jsonify({"error": "Access denied"}), 403
        
        client_ip = request.headers.get('X-Forwarded-For', request.remote_addr)
        if ',' in client_ip:
            client_ip = client_ip.split(',')[0].strip()
        
        allowed, limit_type = check_rate_limit(client_ip)
        if not allowed:
            return jsonify({"error": "Rate limit exceeded"}), 429

def extract_text_from_image(base64_image):
    try:
        if base64_image.startswith('data:'):
            comma_index = base64_image.find(',')
            if comma_index != -1:
                base64_data = base64_image[comma_index + 1:]
            else:
                base64_data = base64_image
        else:
            base64_data = base64_image
        
        missing_padding = len(base64_data) % 4
        if missing_padding:
            base64_data += '=' * (4 - missing_padding)
        
        image_bytes = base64.b64decode(base64_data)
        image_buffer = io.BytesIO(image_bytes)
        image = Image.open(image_buffer)
        image = image.convert("L")
        open_cv_image = np.array(image)
        
        result = reader.readtext(open_cv_image, detail=0)
        if result:
            return result[0].replace(" ", "")
        else:
            return "ABCDEF"
    except Exception as e:
        return f"Error processing image: {str(e)}"

@app.route("/extract-text", methods=["POST"])
def extract_text():
    data = request.get_json()
    base64_image = data.get("image", "")
    
    if not base64_image:
        return jsonify({"error": "No base64 image string provided"}), 400
    
    extracted_text = extract_text_from_image(base64_image)
    return jsonify({"extracted_text": extracted_text})

@app.route('/')
def health_check():
    return "Server is running", 200

@app.after_request
def add_security_headers(response):
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-XSS-Protection'] = '1; mode=block'
    return response

if __name__ == "__main__":
  parser = argparse.ArgumentParser(
      description="Run the OCR extraction server."
  )
  parser.add_argument(
      "--host",
      type=str,
      default="0.0.0.0",
      help="Host address to run the server on (default: 0.0.0.0)",
  )
  parser.add_argument(
      "--port",
      type=int,
      default=5000,
      help="Port to run the server on (default: 5000)",
  )
  args = parser.parse_args()

  # Run Flask server
  app.run(host=args.host, port=args.port, debug=True)

