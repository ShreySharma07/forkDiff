FROM python:3.12-slim
WORKDIR /app
# Planted defect: the expiry is fixed when the image is built.
RUN python3 -c 'import json, time; json.dump({"user": "asha", "expires": time.time() + 365 * 86400}, open("token.json", "w"))'
